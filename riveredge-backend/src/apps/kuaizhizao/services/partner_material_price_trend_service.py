"""客商物料价格趋势查询服务。"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, List, Optional

from apps.kuaizhizao.constants import LEGACY_AUDITED_VALUES
from apps.kuaizhizao.models.purchase_order import PurchaseOrder, PurchaseOrderItem
from apps.kuaizhizao.models.sales_order import SalesOrder
from apps.kuaizhizao.models.sales_order_item import SalesOrderItem
from apps.kuaizhizao.schemas.partner_material_price_trend import (
    PartnerMaterialPriceTrendItem,
    PartnerMaterialPriceTrendPoint,
    PartnerMaterialPriceTrendResponse,
)

DEFAULT_LIMIT = 10
MAX_LIMIT = 50
_SALES_ORDER_SCAN = 200
# 采购趋势禁止 hydrate 完整 PurchaseOrder / select_related("order")：
# Tortoise 对 prepayment_bank_account_id 等长字段别名截断后，
# _init_from_db 会 KeyError('prepayment_bank_acc')（有成交行时必现）。
_PURCHASE_ORDER_SCAN = 200
_PURCHASE_ORDER_TREND_FIELDS = (
    "id",
    "order_code",
    "order_date",
    "supplier_id",
    "supplier_name",
    "price_type",
)
_PURCHASE_ITEM_TREND_FIELDS = (
    "id",
    "order_id",
    "unit_price",
    "display_unit_price",
    "ordered_quantity",
    "tax_rate",
)


def _clamp_limit(limit: int) -> int:
    return max(1, min(MAX_LIMIT, int(limit or DEFAULT_LIMIT)))


def _aggregate_prices(prices: List[Decimal]) -> tuple[Decimal, Decimal, Decimal]:
    if not prices:
        return Decimal(0), Decimal(0), Decimal(0)
    return (
        sum(prices) / len(prices),
        min(prices),
        max(prices),
    )


def _build_trend_points(items: List[PartnerMaterialPriceTrendItem]) -> List[PartnerMaterialPriceTrendPoint]:
    chronological = sorted(items, key=lambda row: (row.order_date, row.order_id))
    return [
        PartnerMaterialPriceTrendPoint(
            date=row.order_date,
            price=row.unit_price,
            order_code=row.order_code,
        )
        for row in chronological
    ]


class PartnerMaterialPriceTrendService:
    """按客商 + 物料查询已审核订单历史成交价。"""

    async def get_latest_sales_unit_price(
        self,
        tenant_id: int,
        material_id: int,
        customer_id: int,
    ) -> Optional[Decimal]:
        exclusive, _tax = await self.get_latest_sales_exclusive_unit_price(
            tenant_id, material_id, customer_id
        )
        return exclusive

    async def get_latest_sales_exclusive_unit_price(
        self,
        tenant_id: int,
        material_id: int,
        customer_id: int,
    ) -> tuple[Optional[Decimal], Optional[Decimal]]:
        """取价用：返回（未税单价, 行税率%）。趋势图仍展示订单录入价。"""
        from apps.master_data.services.partner_material_price_defaults import (
            normalize_stored_unit_price_to_exclusive,
        )

        orders = await SalesOrder.filter(
            tenant_id=tenant_id,
            customer_id=customer_id,
            status__in=LEGACY_AUDITED_VALUES,
        ).order_by("-order_date", "-id").limit(_SALES_ORDER_SCAN).all()
        if not orders:
            return None, None

        order_map = {order.id: order for order in orders}
        raw_items = await SalesOrderItem.filter(
            tenant_id=tenant_id,
            material_id=material_id,
            sales_order_id__in=list(order_map.keys()),
            is_gift=False,
        ).all()
        if not raw_items:
            return None, None

        ranked = []
        for item in raw_items:
            order = order_map.get(item.sales_order_id)
            if order is None:
                continue
            ranked.append((order.order_date, order.id, item, order))
        if not ranked:
            return None, None
        ranked.sort(key=lambda row: (row[0], row[1]), reverse=True)
        _order_date, _order_id, item, order = ranked[0]
        raw_price = Decimal(str(item.unit_price or 0))
        if raw_price <= 0:
            return None, None
        tax_rate = Decimal(str(item.tax_rate or 0))
        price_type = getattr(order, "price_type", None) or "tax_inclusive"
        exclusive = normalize_stored_unit_price_to_exclusive(raw_price, tax_rate, price_type)
        return exclusive, tax_rate if tax_rate > 0 else None

    async def get_latest_purchase_exclusive_unit_prices(
        self,
        tenant_id: int,
        pairs: List[tuple[int, int]],
    ) -> Dict[tuple[int, int], tuple[Optional[Decimal], Optional[Decimal]]]:
        """批量取（供应商, 物料）最近成交未税价与税率。

        每个供应商仍只扫描其最近 _PURCHASE_ORDER_SCAN 张已审核订单，语义与
        get_latest_purchase_exclusive_unit_price 一致；SQL 分区计数避免把
        一个供应商的扫描额度挤占另一个供应商。
        """
        normalized_pairs = sorted({(int(sid), int(mid)) for sid, mid in pairs if sid and mid})
        if not normalized_pairs:
            return {}
        from tortoise import Tortoise

        from apps.master_data.services.partner_material_price_defaults import (
            normalize_stored_unit_price_to_exclusive,
        )

        supplier_ids = sorted({sid for sid, _mid in normalized_pairs})
        material_ids = sorted({mid for _sid, mid in normalized_pairs})
        conn = Tortoise.get_connection("default")
        rows = await conn.execute_query_dict(
            """
            WITH ranked_orders AS (
              SELECT
                id,
                supplier_id,
                order_date,
                price_type,
                ROW_NUMBER() OVER (
                  PARTITION BY supplier_id
                  ORDER BY order_date DESC, id DESC
                ) AS order_rn
              FROM apps_kuaizhizao_purchase_orders
              WHERE tenant_id = $1
                AND supplier_id = ANY($2::int[])
                AND status = ANY($3::text[])
                AND deleted_at IS NULL
            ),
            scoped_orders AS (
              SELECT * FROM ranked_orders WHERE order_rn <= $5
            ),
            ranked_items AS (
              SELECT
                o.supplier_id,
                i.material_id,
                i.unit_price,
                i.display_unit_price,
                i.tax_rate,
                o.price_type,
                ROW_NUMBER() OVER (
                  PARTITION BY o.supplier_id, i.material_id
                  ORDER BY o.order_date DESC, o.id DESC, i.created_at DESC, i.id DESC
                ) AS item_rn
              FROM scoped_orders o
              JOIN apps_kuaizhizao_purchase_order_items i ON i.order_id = o.id
              WHERE i.tenant_id = $1
                AND i.material_id = ANY($4::int[])
                AND i.deleted_at IS NULL
            )
            SELECT
              supplier_id,
              material_id,
              unit_price,
              display_unit_price,
              tax_rate,
              price_type
            FROM ranked_items
            WHERE item_rn = 1
            """,
            [
                tenant_id,
                supplier_ids,
                list(LEGACY_AUDITED_VALUES),
                material_ids,
                _PURCHASE_ORDER_SCAN,
            ],
        )
        latest_by_pair: Dict[tuple[int, int], tuple[Optional[Decimal], Optional[Decimal]]] = {}
        row_by_pair = {
            (int(row["supplier_id"]), int(row["material_id"])): row
            for row in rows
        }
        for pair in normalized_pairs:
            row = row_by_pair.get(pair)
            if row is None:
                latest_by_pair[pair] = (None, None)
                continue
            raw_price = Decimal(str(row.get("unit_price") or 0))
            display_price = Decimal(str(row.get("display_unit_price") or 0))
            if raw_price <= 0 and display_price <= 0:
                latest_by_pair[pair] = (None, None)
                continue
            tax_rate = Decimal(str(row.get("tax_rate") or 0))
            price_type = row.get("price_type") or "tax_inclusive"
            if price_type == "tax_inclusive":
                if display_price > 0:
                    exclusive = normalize_stored_unit_price_to_exclusive(
                        display_price, tax_rate, price_type
                    )
                else:
                    exclusive = raw_price
            else:
                exclusive = raw_price if raw_price > 0 else display_price
            latest_by_pair[pair] = (exclusive, tax_rate if tax_rate > 0 else None)
        return latest_by_pair

    async def get_latest_sales_exclusive_unit_prices(
        self,
        tenant_id: int,
        pairs: List[tuple[int, int]],
    ) -> Dict[tuple[int, int], tuple[Optional[Decimal], Optional[Decimal]]]:
        """批量取（客户, 物料）最近成交未税价与税率，语义同单行销售入口。"""
        normalized_pairs = sorted({(int(cid), int(mid)) for cid, mid in pairs if cid and mid})
        if not normalized_pairs:
            return {}
        from tortoise import Tortoise

        from apps.master_data.services.partner_material_price_defaults import (
            normalize_stored_unit_price_to_exclusive,
        )

        customer_ids = sorted({cid for cid, _mid in normalized_pairs})
        material_ids = sorted({mid for _cid, mid in normalized_pairs})
        conn = Tortoise.get_connection("default")
        rows = await conn.execute_query_dict(
            """
            WITH ranked_orders AS (
              SELECT
                id,
                customer_id,
                order_date,
                price_type,
                ROW_NUMBER() OVER (
                  PARTITION BY customer_id
                  ORDER BY order_date DESC, id DESC
                ) AS order_rn
              FROM apps_kuaizhizao_sales_orders
              WHERE tenant_id = $1
                AND customer_id = ANY($2::int[])
                AND status = ANY($3::text[])
            ),
            scoped_orders AS (
              SELECT * FROM ranked_orders WHERE order_rn <= $5
            ),
            ranked_items AS (
              SELECT
                o.customer_id,
                i.material_id,
                i.unit_price,
                i.tax_rate,
                o.price_type,
                ROW_NUMBER() OVER (
                  PARTITION BY o.customer_id, i.material_id
                  ORDER BY o.order_date DESC, o.id DESC, i.created_at DESC, i.id DESC
                ) AS item_rn
              FROM scoped_orders o
              JOIN apps_kuaizhizao_sales_order_items i ON i.sales_order_id = o.id
              WHERE i.tenant_id = $1
                AND i.material_id = ANY($4::int[])
                AND i.is_gift = FALSE
            )
            SELECT customer_id, material_id, unit_price, tax_rate, price_type
            FROM ranked_items
            WHERE item_rn = 1
            """,
            [
                tenant_id,
                customer_ids,
                list(LEGACY_AUDITED_VALUES),
                material_ids,
                _SALES_ORDER_SCAN,
            ],
        )
        latest_by_pair: Dict[tuple[int, int], tuple[Optional[Decimal], Optional[Decimal]]] = {}
        row_by_pair = {
            (int(row["customer_id"]), int(row["material_id"])): row
            for row in rows
        }
        for pair in normalized_pairs:
            row = row_by_pair.get(pair)
            if row is None:
                latest_by_pair[pair] = (None, None)
                continue
            raw_price = Decimal(str(row.get("unit_price") or 0))
            if raw_price <= 0:
                latest_by_pair[pair] = (None, None)
                continue
            tax_rate = Decimal(str(row.get("tax_rate") or 0))
            price_type = row.get("price_type") or "tax_inclusive"
            exclusive = normalize_stored_unit_price_to_exclusive(raw_price, tax_rate, price_type)
            latest_by_pair[pair] = (exclusive, tax_rate if tax_rate > 0 else None)
        return latest_by_pair

    async def get_latest_purchase_unit_price(
        self,
        tenant_id: int,
        material_id: int,
        supplier_id: int,
    ) -> Optional[Decimal]:
        exclusive, _tax = await self.get_latest_purchase_exclusive_unit_price(
            tenant_id, material_id, supplier_id
        )
        return exclusive

    async def get_latest_purchase_exclusive_unit_price(
        self,
        tenant_id: int,
        material_id: int,
        supplier_id: int,
    ) -> tuple[Optional[Decimal], Optional[Decimal]]:
        """取价用：返回（未税单价, 行税率%）。趋势图仍展示订单录入价。"""
        from apps.master_data.services.partner_material_price_defaults import (
            normalize_stored_unit_price_to_exclusive,
        )

        order_rows: List[Dict[str, Any]] = await PurchaseOrder.filter(
            tenant_id=tenant_id,
            supplier_id=supplier_id,
            status__in=LEGACY_AUDITED_VALUES,
            deleted_at__isnull=True,
        ).order_by("-order_date", "-id").limit(_PURCHASE_ORDER_SCAN).values(*_PURCHASE_ORDER_TREND_FIELDS)
        if not order_rows:
            return None, None

        order_map = {row["id"]: row for row in order_rows}
        item_rows: List[Dict[str, Any]] = await PurchaseOrderItem.filter(
            tenant_id=tenant_id,
            material_id=material_id,
            order_id__in=list(order_map.keys()),
            deleted_at__isnull=True,
        ).values(*_PURCHASE_ITEM_TREND_FIELDS)
        if not item_rows:
            return None, None

        ranked: List[tuple] = []
        for item in item_rows:
            order = order_map.get(item["order_id"])
            if order is None:
                continue
            ranked.append((order["order_date"], order["id"], item, order))
        if not ranked:
            return None, None
        ranked.sort(key=lambda row: (row[0], row[1]), reverse=True)
        _order_date, _order_id, item, order = ranked[0]
        raw_price = Decimal(str(item.get("unit_price") or 0))
        display_price = Decimal(str(item.get("display_unit_price") or 0))
        if raw_price <= 0 and display_price <= 0:
            return None, None
        tax_rate = Decimal(str(item.get("tax_rate") or 0))
        price_type = order.get("price_type") or "tax_inclusive"
        if price_type == "tax_inclusive":
            if display_price > 0:
                exclusive = normalize_stored_unit_price_to_exclusive(
                    display_price, tax_rate, price_type
                )
            else:
                # 兼容仅存 unit_price（UI/金蝶写路径已存未税价），禁止二次剥税
                exclusive = raw_price
        else:
            exclusive = raw_price if raw_price > 0 else display_price
        return exclusive, tax_rate if tax_rate > 0 else None

    async def get_sales_price_trend(
        self,
        tenant_id: int,
        material_id: int,
        customer_id: int,
        limit: int = DEFAULT_LIMIT,
    ) -> PartnerMaterialPriceTrendResponse:
        limit = _clamp_limit(limit)
        orders = await SalesOrder.filter(
            tenant_id=tenant_id,
            customer_id=customer_id,
            status__in=LEGACY_AUDITED_VALUES,
        ).order_by("-order_date", "-id").limit(_SALES_ORDER_SCAN).all()
        if not orders:
            return PartnerMaterialPriceTrendResponse(
                side="sales",
                material_id=material_id,
                partner_id=customer_id,
            )

        order_map = {order.id: order for order in orders}
        order_ids = list(order_map.keys())
        raw_items = await SalesOrderItem.filter(
            tenant_id=tenant_id,
            material_id=material_id,
            sales_order_id__in=order_ids,
            is_gift=False,
        ).all()

        ranked: List[tuple] = []
        for item in raw_items:
            order = order_map.get(item.sales_order_id)
            if order is None:
                continue
            ranked.append((order.order_date, order.id, item, order))

        ranked.sort(key=lambda row: (row[0], row[1]), reverse=True)
        ranked = ranked[:limit]

        history_items: List[PartnerMaterialPriceTrendItem] = []
        prices: List[Decimal] = []
        partner_name: Optional[str] = None
        for order_date, _order_id, item, order in ranked:
            partner_name = order.customer_name
            unit_price = Decimal(str(item.unit_price or 0))
            history_items.append(
                PartnerMaterialPriceTrendItem(
                    order_id=order.id,
                    order_code=order.order_code,
                    order_date=order_date,
                    partner_id=order.customer_id,
                    partner_name=order.customer_name,
                    unit_price=unit_price,
                    quantity=Decimal(str(item.order_quantity or 0)),
                )
            )
            prices.append(unit_price)

        average_price, min_price, max_price = _aggregate_prices(prices)
        return PartnerMaterialPriceTrendResponse(
            side="sales",
            material_id=material_id,
            partner_id=customer_id,
            partner_name=partner_name,
            history_items=history_items,
            trend_points=_build_trend_points(history_items),
            average_price=average_price,
            min_price=min_price,
            max_price=max_price,
        )

    async def get_purchase_price_trend(
        self,
        tenant_id: int,
        material_id: int,
        supplier_id: int,
        limit: int = DEFAULT_LIMIT,
    ) -> PartnerMaterialPriceTrendResponse:
        limit = _clamp_limit(limit)
        order_rows: List[Dict[str, Any]] = await PurchaseOrder.filter(
            tenant_id=tenant_id,
            supplier_id=supplier_id,
            status__in=LEGACY_AUDITED_VALUES,
            deleted_at__isnull=True,
        ).order_by("-order_date", "-id").limit(_PURCHASE_ORDER_SCAN).values(*_PURCHASE_ORDER_TREND_FIELDS)
        if not order_rows:
            return PartnerMaterialPriceTrendResponse(
                side="purchase",
                material_id=material_id,
                partner_id=supplier_id,
            )

        order_map = {row["id"]: row for row in order_rows}
        item_rows: List[Dict[str, Any]] = await PurchaseOrderItem.filter(
            tenant_id=tenant_id,
            material_id=material_id,
            order_id__in=list(order_map.keys()),
            deleted_at__isnull=True,
        ).values(*_PURCHASE_ITEM_TREND_FIELDS)

        ranked: List[tuple] = []
        for item in item_rows:
            order = order_map.get(item["order_id"])
            if order is None:
                continue
            ranked.append((order["order_date"], order["id"], item, order))

        ranked.sort(key=lambda row: (row[0], row[1]), reverse=True)
        ranked = ranked[:limit]

        history_items: List[PartnerMaterialPriceTrendItem] = []
        prices: List[Decimal] = []
        partner_name: Optional[str] = None
        for order_date, _order_id, item, order in ranked:
            partner_name = order.get("supplier_name") or ""
            unit_price = Decimal(str(item.get("unit_price") or 0))
            history_items.append(
                PartnerMaterialPriceTrendItem(
                    order_id=order["id"],
                    order_code=order["order_code"],
                    order_date=order_date,
                    partner_id=order["supplier_id"],
                    partner_name=partner_name,
                    unit_price=unit_price,
                    quantity=Decimal(str(item.get("ordered_quantity") or 0)),
                )
            )
            prices.append(unit_price)

        average_price, min_price, max_price = _aggregate_prices(prices)
        return PartnerMaterialPriceTrendResponse(
            side="purchase",
            material_id=material_id,
            partner_id=supplier_id,
            partner_name=partner_name,
            history_items=history_items,
            trend_points=_build_trend_points(history_items),
            average_price=average_price,
            min_price=min_price,
            max_price=max_price,
        )

    async def get_purchase_price_history_all_suppliers(
        self,
        tenant_id: int,
        material_id: int,
        limit: int = DEFAULT_LIMIT,
    ) -> PartnerMaterialPriceTrendResponse:
        """兼容旧 material-price-history：不限供应商。"""
        limit = _clamp_limit(limit)
        order_rows: List[Dict[str, Any]] = await PurchaseOrder.filter(
            tenant_id=tenant_id,
            status__in=LEGACY_AUDITED_VALUES,
            deleted_at__isnull=True,
        ).order_by("-order_date", "-id").limit(_PURCHASE_ORDER_SCAN).values(*_PURCHASE_ORDER_TREND_FIELDS)
        if not order_rows:
            return PartnerMaterialPriceTrendResponse(
                side="purchase",
                material_id=material_id,
                partner_id=0,
            )

        order_map = {row["id"]: row for row in order_rows}
        item_rows: List[Dict[str, Any]] = await PurchaseOrderItem.filter(
            tenant_id=tenant_id,
            material_id=material_id,
            order_id__in=list(order_map.keys()),
            deleted_at__isnull=True,
        ).values(*_PURCHASE_ITEM_TREND_FIELDS)

        ranked: List[tuple] = []
        for item in item_rows:
            order = order_map.get(item["order_id"])
            if order is None:
                continue
            ranked.append((order["order_date"], order["id"], item, order))

        ranked.sort(key=lambda row: (row[0], row[1]), reverse=True)
        ranked = ranked[:limit]

        history_items: List[PartnerMaterialPriceTrendItem] = []
        prices: List[Decimal] = []
        for order_date, _order_id, item, order in ranked:
            unit_price = Decimal(str(item.get("unit_price") or 0))
            history_items.append(
                PartnerMaterialPriceTrendItem(
                    order_id=order["id"],
                    order_code=order["order_code"],
                    order_date=order_date,
                    partner_id=order["supplier_id"],
                    partner_name=order.get("supplier_name") or "",
                    unit_price=unit_price,
                    quantity=Decimal(str(item.get("ordered_quantity") or 0)),
                )
            )
            prices.append(unit_price)

        average_price, min_price, max_price = _aggregate_prices(prices)
        return PartnerMaterialPriceTrendResponse(
            side="purchase",
            material_id=material_id,
            partner_id=0,
            partner_name=None,
            history_items=history_items,
            trend_points=_build_trend_points(history_items),
            average_price=average_price,
            min_price=min_price,
            max_price=max_price,
        )

