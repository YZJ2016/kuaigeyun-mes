"""物料分组外部同步有效状态判定（spec 458）。

规则：分组 sync_enabled 默认开启；任一级上级关闭时，本组及所有后代分组对外发送均被阻断。
有效状态沿祖先链计算（含环防御），供两个方向共用同一口径：

- outbound：主数据/单据对外发送（金蝶推送等）前必须查询；
- inbound：主数据接入编排如需按同一口径判断时使用同一入口。

spec 459 通过 list_material_sync_states 批量取物料级有效状态与阻断分组信息，
禁止各自重读祖先链导致口径漂移。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Literal, Optional

from apps.master_data.models.material import Material, MaterialGroup

MaterialGroupSyncDirection = Literal["inbound", "outbound"]


@dataclass(frozen=True)
class MaterialGroupSyncState:
    """单个分组的有效同步状态。"""

    group_id: int
    sync_enabled: bool
    effective_sync_enabled: bool
    # 阻断链路的最近分组（自身或祖先）；未被阻断时为 None
    blocking_group_id: Optional[int] = None
    blocking_group_code: Optional[str] = None
    blocking_group_name: Optional[str] = None


@dataclass(frozen=True)
class MaterialSyncState:
    """物料级有效同步状态（供 spec 459 与对外推送共用）。"""

    material_id: int
    group_id: Optional[int]
    # 未分组物料不受分组开关约束，视为可同步
    effective_sync_enabled: bool
    blocking_group_id: Optional[int] = None
    blocking_group_code: Optional[str] = None
    blocking_group_name: Optional[str] = None


async def _load_group_rows(
    tenant_id: int,
) -> list[MaterialGroup]:
    return await MaterialGroup.filter(
        tenant_id=tenant_id,
        deleted_at__isnull=True,
    ).only("id", "parent_id", "code", "name", "sync_enabled")


def _build_effective_states(
    rows: Iterable[MaterialGroup],
) -> dict[int, MaterialGroupSyncState]:
    """按祖先链计算每个分组的有效状态；父链断环防御，缺失父节点按开启处理。"""
    by_id = {row.id: row for row in rows}
    states: dict[int, MaterialGroupSyncState] = {}

    def resolve(group_id: int, visiting: frozenset[int]) -> MaterialGroupSyncState:
        if group_id in states:
            return states[group_id]
        row = by_id[group_id]
        own_enabled = bool(getattr(row, "sync_enabled", True))
        blocking_id: Optional[int] = None
        blocking_code: Optional[str] = None
        blocking_name: Optional[str] = None

        if not own_enabled:
            blocking_id, blocking_code, blocking_name = row.id, row.code, row.name
        else:
            parent_id = getattr(row, "parent_id", None)
            if parent_id and parent_id in by_id and parent_id not in visiting:
                parent_state = resolve(parent_id, visiting | {group_id})
                if not parent_state.effective_sync_enabled:
                    blocking_id = parent_state.blocking_group_id
                    blocking_code = parent_state.blocking_group_code
                    blocking_name = parent_state.blocking_group_name

        state = MaterialGroupSyncState(
            group_id=row.id,
            sync_enabled=own_enabled,
            effective_sync_enabled=blocking_id is None,
            blocking_group_id=blocking_id,
            blocking_group_code=blocking_code,
            blocking_group_name=blocking_name,
        )
        states[group_id] = state
        return state

    for gid in by_id:
        if gid not in states:
            resolve(gid, frozenset())
    return states


async def list_group_sync_states(
    tenant_id: int,
    *,
    direction: MaterialGroupSyncDirection = "outbound",
) -> dict[int, MaterialGroupSyncState]:
    """全量分组有效状态映射（group_id → state）。direction 仅作调用语义标记，口径一致。"""
    rows = await _load_group_rows(tenant_id)
    return _build_effective_states(rows)


async def get_group_sync_state(
    tenant_id: int,
    group_id: int,
    *,
    direction: MaterialGroupSyncDirection = "outbound",
) -> MaterialGroupSyncState:
    """单个分组有效状态；分组不存在时按可同步处理（调用方自行校验存在性）。"""
    states = await list_group_sync_states(tenant_id, direction=direction)
    state = states.get(group_id)
    if state is not None:
        return state
    return MaterialGroupSyncState(
        group_id=group_id,
        sync_enabled=True,
        effective_sync_enabled=True,
    )


async def get_material_sync_state(
    tenant_id: int,
    material_id: int,
    *,
    direction: MaterialGroupSyncDirection = "outbound",
    material: Optional[Material] = None,
) -> MaterialSyncState:
    """单个物料有效状态。未分组物料视为可同步。"""
    if material is None:
        material = await Material.get_or_none(
            id=material_id, tenant_id=tenant_id, deleted_at__isnull=True
        )
    if material is None:
        return MaterialSyncState(
            material_id=material_id,
            group_id=None,
            effective_sync_enabled=True,
        )
    group_id = getattr(material, "group_id", None)
    if not group_id:
        return MaterialSyncState(
            material_id=material.id,
            group_id=None,
            effective_sync_enabled=True,
        )
    state = await get_group_sync_state(tenant_id, group_id, direction=direction)
    return MaterialSyncState(
        material_id=material.id,
        group_id=group_id,
        effective_sync_enabled=state.effective_sync_enabled,
        blocking_group_id=state.blocking_group_id,
        blocking_group_code=state.blocking_group_code,
        blocking_group_name=state.blocking_group_name,
    )


async def list_material_sync_states(
    tenant_id: int,
    material_ids: Iterable[int],
    *,
    direction: MaterialGroupSyncDirection = "outbound",
) -> dict[int, MaterialSyncState]:
    """批量物料有效状态（spec 459 入口）：一次加载分组链，避免逐物料查询。"""
    ids = [int(mid) for mid in dict.fromkeys(material_ids) if mid]
    if not ids:
        return {}
    materials = await Material.filter(
        tenant_id=tenant_id,
        id__in=ids,
        deleted_at__isnull=True,
    ).only("id", "group_id")
    group_states = await list_group_sync_states(tenant_id, direction=direction)

    result: dict[int, MaterialSyncState] = {}
    for material in materials:
        group_id = getattr(material, "group_id", None)
        state = group_states.get(group_id) if group_id else None
        if state is None:
            result[material.id] = MaterialSyncState(
                material_id=material.id,
                group_id=group_id,
                effective_sync_enabled=True,
            )
        else:
            result[material.id] = MaterialSyncState(
                material_id=material.id,
                group_id=group_id,
                effective_sync_enabled=state.effective_sync_enabled,
                blocking_group_id=state.blocking_group_id,
                blocking_group_code=state.blocking_group_code,
                blocking_group_name=state.blocking_group_name,
            )
    # 不存在/已删除的物料不进入结果；调用方按缺失键自行决定口径
    return result
