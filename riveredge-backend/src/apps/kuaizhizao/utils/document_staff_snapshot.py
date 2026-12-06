"""单据表头「业务员 / 部门」快照（写路径真源）。

业务员、部门一律 id + 姓名 / 名称快照成对，建单时落库，下游单据从来源单据带过来：

- 请求体带了部门：名称以部门主数据为准（快照），部门不存在直接报错；
- 来源单据（报价 / 合同 / 订单）没带部门：取业务员所在部门，业务员没有部门（或没有业务员）时取制单人所在部门；
- 下游单据（通知 / 出库 / 退货 / 送货单 / 变更单）没带时取来源单据上的快照，不在读侧回查上游。

Author: RiverEdge Team
Date: 2026-12-06
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from infra.exceptions.exceptions import ValidationError

STAFF_SNAPSHOT_FIELDS = ("salesman_id", "salesman_name", "department_id", "department_name")


def _positive_int(value: Any) -> Optional[int]:
    if value is None or value == "":
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def staff_snapshot_kwargs(source: Any, data: Any = None) -> Dict[str, Any]:
    """业务员 / 部门四个字段的建单关键字：请求体显式传了的用请求体的，否则取来源单据上的快照。

    id 与姓名成对：请求体改了业务员 / 部门，姓名以请求体为准；请求体只传了 id 且与来源是同一个 id 时
    沿用来源的姓名，不会出现「请求体的 id 配来源的姓名」。source 为 None 时只认请求体。
    """
    fields_set = set(getattr(data, "model_fields_set", set()) or set()) if data is not None else set()
    out: Dict[str, Any] = {}
    for id_field, name_field in (("salesman_id", "salesman_name"), ("department_id", "department_name")):
        if id_field in fields_set or name_field in fields_set:
            row_id = getattr(data, id_field, None)
            row_name = getattr(data, name_field, None)
            if row_name is None and row_id is not None and row_id == getattr(source, id_field, None):
                row_name = getattr(source, name_field, None)
            out[id_field], out[name_field] = row_id, row_name
        else:
            out[id_field] = getattr(source, id_field, None)
            out[name_field] = getattr(source, name_field, None)
    return out


async def resolve_staff_snapshot_for_create(
    *,
    data: Any = None,
    source: Any = None,
    created_by: Any = None,
    created_by_name: Any = None,
) -> Dict[str, Any]:
    """下游单据建单时落库的业务员 / 部门快照（四字段齐全的 create 关键字）。

    - 请求体显式传了的字段用请求体的；
    - 否则取 source（已加载的来源单据）上的快照；
    - 没有来源单据（空白建单）：业务员回填制单人，部门取制单人所在部门——
      列表「我的」按销售员口径过滤，业务员为空的单据对制单人不可见。
    """
    snapshot = staff_snapshot_kwargs(source, data)
    fields_set = set(getattr(data, "model_fields_set", set()) or set()) if data is not None else set()
    if source is None and _positive_int(created_by) is not None:
        if "salesman_id" not in fields_set and not _positive_int(snapshot["salesman_id"]):
            snapshot["salesman_id"] = _positive_int(created_by)
            if "salesman_name" not in fields_set:
                snapshot["salesman_name"] = str(created_by_name or "").strip() or None
        if "department_id" not in fields_set and not _positive_int(snapshot["department_id"]):
            snapshot.update(
                await resolve_department_snapshot(
                    department_id=None,
                    staff_user_id=snapshot["salesman_id"],
                    fallback_user_id=created_by,
                )
            )
    return snapshot


async def _department_snapshot(department_id: int) -> Optional[Dict[str, Any]]:
    from core.models.department import Department

    department = await Department.get_or_none(id=department_id, deleted_at__isnull=True)
    if department is None:
        return None
    return {
        "department_id": department_id,
        "department_name": str(department.name or "").strip() or None,
    }


async def snapshot_department_field(department_id: Any) -> Dict[str, Any]:
    """请求体显式传了部门（含传空）：有值时名称取部门主数据快照，传空即清空，部门不存在直接报错。"""
    requested = _positive_int(department_id)
    if requested is None:
        if department_id not in (None, ""):
            raise ValidationError(f"部门 ID 非法: {department_id}")
        return {"department_id": None, "department_name": None}
    snapshot = await _department_snapshot(requested)
    if snapshot is None:
        raise ValidationError(f"部门不存在或已删除: {requested}")
    return snapshot


async def optional_department_snapshot(department_id: Any) -> Dict[str, Any]:
    """按 id 取部门名称快照；部门不存在时两项留空。

    用于「来源单据 / 主数据带过来的部门」：不该因为那条主数据失效就让建单失败，也不拿别的部门顶替。
    """
    requested = _positive_int(department_id)
    if requested is None:
        return {"department_id": None, "department_name": None}
    return await _department_snapshot(requested) or {"department_id": None, "department_name": None}


async def resolve_department_snapshot(
    *,
    department_id: Any,
    staff_user_id: Any,
    fallback_user_id: Any = None,
) -> Dict[str, Any]:
    """来源单据建单时的部门快照：传了部门用部门主数据的名称，没传按「业务员 → 制单人」的所在部门取。"""
    from infra.models.user import User

    if department_id not in (None, ""):
        return await snapshot_department_field(department_id)

    user_ids: list[int] = []
    for raw in (staff_user_id, fallback_user_id):
        user_id = _positive_int(raw)
        if user_id is not None and user_id not in user_ids:
            user_ids.append(user_id)
    if not user_ids:
        return {"department_id": None, "department_name": None}

    rows = await User.filter(id__in=user_ids).values_list("id", "department_id")
    department_by_user = {int(row[0]): _positive_int(row[1]) for row in rows}
    for user_id in user_ids:
        department_id = department_by_user.get(user_id)
        if department_id is None:
            continue
        snapshot = await _department_snapshot(department_id)
        if snapshot is not None:
            return snapshot
    return {"department_id": None, "department_name": None}


async def resolve_operator_snapshot(
    *,
    tenant_id: int,
    operator_id: Any,
    operator_name: Any,
    fallback_user_id: Any = None,
    fallback_user_name: Any = None,
    label: str = "经办人",
) -> Dict[str, Any]:
    """单据表头经办人（id + 姓名快照）：没传取制单人；只传了 id 时姓名按用户主数据，用户不存在直接报错。"""
    from infra.services.user_service import UserService

    row_id = _positive_int(operator_id)
    row_name = str(operator_name or "").strip() or None
    if row_id is None:
        return {
            "operator_id": _positive_int(fallback_user_id),
            "operator_name": str(fallback_user_name or "").strip() or None,
        }
    if row_name is None:
        user = await UserService().get_user_by_id(row_id, tenant_id=tenant_id)
        if not user:
            raise ValidationError(f"{label}不存在: {operator_id}")
        row_name = str(getattr(user, "full_name", None) or getattr(user, "username", None) or "").strip() or None
    return {"operator_id": row_id, "operator_name": row_name}
