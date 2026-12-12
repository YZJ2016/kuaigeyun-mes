"""生产领料/其他出库打印日期与红框日期绑定。"""

from datetime import date, datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from apps.kuaizhizao.models.other_outbound_item import OtherOutboundItem
from apps.kuaizhizao.models.production_picking_item import ProductionPickingItem
from apps.kuaizhizao.print.designer_presets import build_designer_schema_for_document_type
from apps.kuaizhizao.print.red_voucher_presets import (
    patch_other_outbound_red_voucher_pick_date_html,
    patch_production_picking_red_voucher_business_date_html,
    patch_red_voucher_meta_three_columns_html,
)
from apps.kuaizhizao.services.print_service import DocumentPrintService
from apps.kuaizhizao.services.print_template_presets import (
    upgrade_kingdee_bill_no_print_fields,
    upgrade_kuaizhizao_red_voucher_print_templates,
)
from core.models.print_template import PrintTemplate


class _AwaitableQuery:
    def __init__(self, rows):
        self.rows = rows

    def order_by(self, *_args, **_kwargs):
        return self

    def __await__(self):
        async def _rows():
            return self.rows

        return _rows().__await__()


def _patch_item_filter(monkeypatch, model, rows):
    query = _AwaitableQuery(rows)
    monkeypatch.setattr(model, "filter", staticmethod(lambda **_kwargs: query))


def _patch_reviewer(monkeypatch):
    monkeypatch.setattr(
        DocumentPrintService,
        "_resolve_print_reviewer_name",
        AsyncMock(return_value="审核人"),
    )


@pytest.mark.asyncio
async def test_production_picking_print_data_exposes_red_voucher_fields(monkeypatch):
    item = SimpleNamespace(
        material_code="M001",
        material_name="物料",
        material_spec="Spec",
        material_unit="pcs",
        required_quantity=5,
        picked_quantity=0,
        remaining_quantity=5,
        warehouse_name="发料仓",
        location_code="L01",
        batch_number="B01",
        status="待领料",
        notes="",
    )
    _patch_item_filter(monkeypatch, ProductionPickingItem, [item])
    _patch_reviewer(monkeypatch)
    picking = SimpleNamespace(
        tenant_id=1,
        id=11,
        picking_code="PP001",
        work_order_code="WO001",
        workshop_name="一车间",
        pick_department_name="生产部",
        status="待领料",
        picker_name="张三",
        reviewer_name="",
        picking_time=None,
        created_at=None,
        created_by_name="制单人",
    )

    data = await DocumentPrintService()._format_production_picking_data(picking)

    assert data["bill_type_label"] == "标准生产领料单"
    assert data["pick_department_name"] == "生产部"
    assert data["reviewer_name"] == "审核人"
    assert data["created_by_name"] == "制单人"
    assert data["total_quantity"] == "5"
    assert data["items"][0]["quantity"] == "5"
    assert data["items"][0]["material_spec"] == "Spec"
    assert data["picking_time"] is None


@pytest.mark.asyncio
async def test_other_outbound_pick_date_is_independent_from_delivery_time(monkeypatch):
    item = SimpleNamespace(
        material_code="M001",
        material_name="物料",
        material_spec="Spec",
        material_unit="pcs",
        outbound_quantity=2,
        unit_price=3,
        total_amount=6,
        warehouse_name="行仓",
        location_code="L01",
        batch_number="B01",
        notes="",
    )
    _patch_item_filter(monkeypatch, OtherOutboundItem, [item])
    _patch_reviewer(monkeypatch)
    outbound = SimpleNamespace(
        tenant_id=1,
        id=21,
        outbound_code="OO001",
        reason_type="领用",
        reason_desc="",
        warehouse_name="主仓",
        pick_department_name="生产部",
        picker_name="李四",
        pick_date=date(2026, 3, 5),
        reviewer_name="",
        created_by_name="制单人",
        total_quantity=2,
        total_amount=6,
        status="已出库",
        deliverer_name="王五",
        delivery_time=datetime(2026, 3, 6, 2, 0, tzinfo=timezone.utc),
        notes="",
        created_at=datetime(2026, 3, 1, 2, 0, tzinfo=timezone.utc),
    )

    data = await DocumentPrintService()._format_other_outbound_data(outbound)

    assert data["pick_date"] == "2026-03-05"
    assert data["delivery_time"] == "2026-03-06 10:00:00"
    assert data["items"][0]["material_spec"] == "Spec"
    assert data["items"][0]["warehouse_name"] == "行仓"


def test_other_outbound_designer_preset_binds_pick_date_and_delivery_time():
    outbound_schema = build_designer_schema_for_document_type("other_outbound")

    assert "pick_date" in str(outbound_schema)
    assert "delivery_time" in str(outbound_schema)


def test_other_outbound_red_voucher_date_patch_is_scoped_and_idempotent():
    outbound_html = '''<div><span class="label">日期：</span><span class="value">{{ ((delivery_time or created_at) or "")[:10] or "—" }}</span></div><h1>其他出库单</h1>'''
    patched_out, changed_out = patch_other_outbound_red_voucher_pick_date_html(outbound_html)
    assert changed_out
    assert "pick_date" in patched_out
    assert "delivery_time" not in patched_out
    assert patch_other_outbound_red_voucher_pick_date_html(patched_out) == (patched_out, False)

    unrelated = outbound_html.replace("其他出库单", "自定义单据")
    assert patch_other_outbound_red_voucher_pick_date_html(unrelated) == (unrelated, False)


@pytest.mark.asyncio
async def test_other_outbound_red_voucher_upgrade_exact_system_code_only(monkeypatch):
    source_html = (
        '<h1 class="title">其他出库单</h1>'
        '<div><span class="label">日期：</span><span class="value">'
        '{{ ((delivery_time or created_at) or "")[:10] or "—" }}'
        '</span></div>'
        '<div><span class="label">金蝶单号：</span><span class="value">{{ kingdee_bill_no or "—" }}</span></div>'
    )

    def tpl(code: str):
        return SimpleNamespace(
            name="红框其他出库单",
            code=code,
            content=source_html,
            config={
                "document_type": "other_outbound",
                "designer_schema": {"blocks": [{"type": "text", "content": source_html}]},
            },
            save=AsyncMock(),
        )

    exact = tpl("OTHER_OUTBOUND_PRINT_002")
    custom_copy = tpl("OTHER_OUTBOUND_PRINT_002_001")

    class _Query:
        async def all(self):
            return [exact, custom_copy]

    monkeypatch.setattr(PrintTemplate, "filter", staticmethod(lambda **_kwargs: _Query()))

    upgraded = await upgrade_kuaizhizao_red_voucher_print_templates(1)

    assert upgraded == 1
    assert "pick_date" in exact.content
    exact.save.assert_awaited_once()
    assert custom_copy.content == source_html
    custom_copy.save.assert_not_called()


@pytest.mark.asyncio
async def test_red_voucher_kingdee_patch_only_hits_exact_system_code(monkeypatch):
    """金蝶单号补丁不得覆盖用户复制模板：副本缺金蝶单号也不补，系统实例缺则补。"""
    html_without_kingdee = (
        '<h1 class="title">生产领料单</h1>\n'
        '<div class="meta">\n'
        '    <div><span class="label">编号：</span><span class="value">{{ code or "—" }}</span></div>\n'
        '  </div>\n'
        '  <table class="grid">\n'
    )

    def tpl(code: str):
        return SimpleNamespace(
            name="红框生产领料单",
            code=code,
            content=html_without_kingdee,
            config={
                "document_type": "production_picking",
                "designer_schema": {"blocks": [{"type": "text", "content": html_without_kingdee}]},
            },
            save=AsyncMock(),
        )

    exact = tpl("PRODUCTION_PICKING_PRINT_002")
    user_copy = tpl("PRODUCTION_PICKING_PRINT_003")

    class _Query:
        async def all(self):
            return [exact, user_copy]

    monkeypatch.setattr(PrintTemplate, "filter", staticmethod(lambda **_kwargs: _Query()))

    upgraded = await upgrade_kuaizhizao_red_voucher_print_templates(1)

    assert upgraded == 1
    assert "金蝶单号" in exact.content
    exact.save.assert_awaited_once()
    assert "金蝶单号" not in user_copy.content
    user_copy.save.assert_not_called()


@pytest.mark.asyncio
async def test_generic_kingdee_upgrade_skips_red_voucher_user_copies(monkeypatch):
    """通用金蝶单号升级链同样不得覆盖红框用户副本，但 exact 系统实例仍可升级。"""
    html_without_kingdee = (
        '<h1 class="title">其他出库单</h1>\n'
        '<div class="meta">\n'
        '    <div><span class="label">编号：</span><span class="value">{{ code or "—" }}</span></div>\n'
        '  </div>\n'
        '  <table class="grid">\n'
    )

    def tpl(code: str):
        return SimpleNamespace(
            name="红框其他出库单",
            code=code,
            content=html_without_kingdee,
            config={"document_type": "other_outbound"},
            save=AsyncMock(),
        )

    exact = tpl("OTHER_OUTBOUND_PRINT_002")
    user_copy = tpl("OTHER_OUTBOUND_PRINT_005")

    class _Query:
        async def all(self):
            return [exact, user_copy]

    monkeypatch.setattr(PrintTemplate, "filter", staticmethod(lambda **_kwargs: _Query()))

    upgraded = await upgrade_kingdee_bill_no_print_fields(1)

    assert upgraded == 1
    assert "金蝶单号" in exact.content
    exact.save.assert_awaited_once()
    assert "金蝶单号" not in user_copy.content
    user_copy.save.assert_not_called()


def _picking_ns(**overrides):
    base = dict(
        tenant_id=1,
        id=11,
        picking_code="PP001",
        work_order_code="WO001",
        workshop_name="一车间",
        pick_department_name="生产部",
        status="待领料",
        picker_name="张三",
        reviewer_name="",
        picking_time=None,
        picking_date=None,
        created_at=None,
        created_by_name="制单人",
    )
    base.update(overrides)
    return SimpleNamespace(**base)


@pytest.mark.asyncio
async def test_picking_business_date_prefers_independent_picking_date(monkeypatch):
    _patch_item_filter(monkeypatch, ProductionPickingItem, [])
    _patch_reviewer(monkeypatch)
    picking = _picking_ns(
        picking_date=date(2026, 3, 5),
        picking_time=datetime(2026, 1, 2, 16, 30, tzinfo=timezone.utc),
    )

    data = await DocumentPrintService()._format_production_picking_data(picking)

    assert data["picking_business_date"] == "2026-03-05"
    assert data["picking_date"] == "2026-03-05"


@pytest.mark.asyncio
async def test_picking_business_date_falls_back_to_picking_time_site_date(monkeypatch):
    _patch_item_filter(monkeypatch, ProductionPickingItem, [])
    _patch_reviewer(monkeypatch)
    # UTC 2026-01-02 16:30 在站点时区（默认上海）为 2026-01-03 00:30
    picking = _picking_ns(
        picking_date=None,
        picking_time=datetime(2026, 1, 2, 16, 30, tzinfo=timezone.utc),
    )

    data = await DocumentPrintService()._format_production_picking_data(picking)

    assert data["picking_business_date"] == "2026-01-03"
    assert data["picking_date"] is None


@pytest.mark.asyncio
async def test_picking_business_date_never_substitutes_today(monkeypatch):
    _patch_item_filter(monkeypatch, ProductionPickingItem, [])
    _patch_reviewer(monkeypatch)
    picking = _picking_ns(picking_date=None, picking_time=None)

    data = await DocumentPrintService()._format_production_picking_data(picking)

    assert data["picking_business_date"] is None
    assert data["picking_time"] is None


def test_production_picking_designer_preset_binds_business_date():
    schema = build_designer_schema_for_document_type("production_picking")

    assert "picking_business_date" in str(schema)
    assert "picking_time" in str(schema)


def test_production_picking_red_voucher_date_patch_is_scoped_and_idempotent():
    picking_html = (
        '<div><span class="label">日期：</span><span class="value">'
        '{{ ((picking_time or created_at) or "")[:10] or "—" }}'
        '</span></div><h1>生产领料单</h1>'
    )
    patched, changed = patch_production_picking_red_voucher_business_date_html(picking_html)
    assert changed
    assert "picking_business_date" in patched
    assert "picking_time" not in patched
    assert patch_production_picking_red_voucher_business_date_html(patched) == (patched, False)

    unrelated = picking_html.replace("生产领料单", "自定义单据")
    assert patch_production_picking_red_voucher_business_date_html(unrelated) == (unrelated, False)


_RED_FRAME_FAMILY_HTML = """<style>
  .meta {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 4px 20px;
  }}
  .meta .value {{ color: #000; border-bottom: 1px solid #c00000; padding: 0 3px; }}
</style>
<div class="voucher">
  <h1 class="title">{title}</h1>
  <div class="meta">
    <div><span class="label">单据类型：</span><span class="value">{{{{ bill_type_label }}}}</span></div>
    <div><span class="label">编号：</span><span class="value">{{{{ code }}}}</span></div>
    <div><span class="label">领料部门：</span><span class="value">{{{{ dept }}}}</span></div>
    <div><span class="label">日期：</span><span class="value">{{{{ d }}}}</span></div>
    <div><span class="label">金蝶单号：</span><span class="value">{{{{ k }}}}</span></div>
  </div>
  <table class="grid">
"""


def test_red_voucher_meta_three_columns_reorders_and_widens_kingdee():
    html = _RED_FRAME_FAMILY_HTML.format(title="生产领料单")
    out, changed = patch_red_voucher_meta_three_columns_html(html, title="生产领料单")

    assert changed
    assert "grid-template-columns: 1fr 1fr 1fr" in out
    meta = out.split('<div class="meta">')[1]
    positions = {
        label: meta.index(f"<span class=\"label\">{label}：")
        for label in ("编号", "单据类型", "日期", "领料部门", "金蝶单号")
    }
    assert positions["编号"] < positions["单据类型"] < positions["日期"]
    assert positions["日期"] < positions["领料部门"] < positions["金蝶单号"]
    assert 'grid-column: span 2' in meta
    assert "word-break: break-all" in out


def test_red_voucher_meta_three_columns_is_idempotent():
    html = _RED_FRAME_FAMILY_HTML.format(title="生产领料单")
    once, changed1 = patch_red_voucher_meta_three_columns_html(html, title="生产领料单")
    assert changed1
    twice, changed2 = patch_red_voucher_meta_three_columns_html(once, title="生产领料单")
    assert not changed2
    assert twice == once


def test_red_voucher_meta_three_columns_skips_unknown_structure():
    html = '<h1>生产领料单</h1><div class="meta"><table><tr><td>x</td></tr></table></div>'
    out, changed = patch_red_voucher_meta_three_columns_html(html, title="生产领料单")
    assert not changed
    assert out == html

    unrelated = _RED_FRAME_FAMILY_HTML.format(title="自定义单据")
    out2, changed2 = patch_red_voucher_meta_three_columns_html(unrelated, title="生产领料单")
    assert not changed2
    assert out2 == unrelated


@pytest.mark.asyncio
async def test_production_picking_red_voucher_upgrade_applies_date_and_layout(monkeypatch):
    source_html = (
        "<style>\n"
        "  .meta {\n"
        "    display: grid;\n"
        "    grid-template-columns: 1fr 1fr;\n"
        "  }\n"
        "  .meta .value { color: #000; }\n"
        "</style>\n"
        '<h1 class="title">生产领料单</h1>\n'
        '<div class="meta">\n'
        '    <div><span class="label">编号：</span><span class="value">{{ code or "—" }}</span></div>\n'
        '    <div><span class="label">日期：</span><span class="value">{{ ((picking_time or created_at) or "")[:10] or "—" }}</span></div>\n'
        '    <div><span class="label">金蝶单号：</span><span class="value">{{ kingdee_bill_no or "—" }}</span></div>\n'
        '  </div>\n'
        '  <table class="grid">\n'
    )

    def tpl(code: str):
        return SimpleNamespace(
            name="红框生产领料单",
            code=code,
            content=source_html,
            config={
                "document_type": "production_picking",
                "designer_schema": {"blocks": [{"type": "text", "content": source_html}]},
            },
            save=AsyncMock(),
        )

    exact = tpl("PRODUCTION_PICKING_PRINT_002")
    user_copy = tpl("PRODUCTION_PICKING_PRINT_007")

    class _Query:
        async def all(self):
            return [exact, user_copy]

    monkeypatch.setattr(PrintTemplate, "filter", staticmethod(lambda **_kwargs: _Query()))

    upgraded = await upgrade_kuaizhizao_red_voucher_print_templates(1)

    assert upgraded == 1
    assert "picking_business_date" in exact.content
    assert "grid-template-columns: 1fr 1fr 1fr" in exact.content
    exact.save.assert_awaited_once()
    assert user_copy.content == source_html
    user_copy.save.assert_not_called()


def test_picking_date_field_in_create_update_and_confirmation_schemas():
    from apps.kuaizhizao.schemas.warehouse import (
        OutboundConfirmationRequest,
        ProductionPickingCreate,
        ProductionPickingPullFromMaterialCallRequest,
        ProductionPickingPullFromWorkOrderRequest,
        ProductionPickingResponse,
        ProductionPickingUpdate,
    )

    for schema in (
        ProductionPickingCreate,
        ProductionPickingUpdate,
        ProductionPickingResponse,
        ProductionPickingPullFromWorkOrderRequest,
        ProductionPickingPullFromMaterialCallRequest,
        OutboundConfirmationRequest,
    ):
        assert "picking_date" in schema.model_fields, schema.__name__
