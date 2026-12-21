"""单据物料外部同步一致性校验。

458 提供「物料是否可对外同步」的唯一事实源；本模块只承载整单一致性规则和
对外发送门禁，不自行发明物料分组字段或继承算法。

集成合同：
- 主数据侧实现 ``MaterialExternalSyncStateProvider``，按租户批量返回物料有效同步状态；
- 单据保存、供应商合并、订单变更生效在最终整单明细确定后调用
  ``validate_document_material_sync_consistency``；
- 外发前在上述整单校验之外再调用 ``assert_document_materials_pushable``。
  因此「全部不可同步」可以保存，但不能外发；「混合」保存与外发都被阻止。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, List, Mapping, Optional, Protocol, Sequence

from infra.exceptions.exceptions import ValidationError


@dataclass(frozen=True)
class MaterialExternalSyncState:
    """物料在当前租户下的有效外部同步状态。

    ``sync_enabled`` 必须是 458 归一后的最终有效值（含任一级分组关闭的继承结果），
    调用方不得只传当前分组原始开关。
    """

    material_id: int
    sync_enabled: bool
    material_code: str = ""
    material_name: str = ""
    group_id: Optional[int] = None
    group_code: str = ""
    group_name: str = ""


class MaterialExternalSyncStateProvider(Protocol):
    """458 主数据事实源适配接口。

    实现方批量查询并补齐缺失分组继承；不得由单据服务逐行猜测分组层级。
    """

    async def get_material_external_sync_states(
        self,
        tenant_id: int,
        material_ids: Sequence[int],
    ) -> Mapping[int, MaterialExternalSyncState]:
        """返回 ``material_id -> 有效同步状态``。"""


@dataclass(frozen=True)
class DocumentMaterialSyncLine:
    """一行最终整单明细的同步判定输入。"""

    material_id: int
    sync_enabled: bool
    material_code: str = ""
    material_name: str = ""
    group_id: Optional[int] = None
    group_code: str = ""
    group_name: str = ""
    line_no: Optional[int] = None

    @classmethod
    def from_state(
        cls,
        state: MaterialExternalSyncState,
        *,
        line_no: Optional[int] = None,
    ) -> "DocumentMaterialSyncLine":
        return cls(
            material_id=int(state.material_id),
            sync_enabled=bool(state.sync_enabled),
            material_code=state.material_code,
            material_name=state.material_name,
            group_id=state.group_id,
            group_code=state.group_code,
            group_name=state.group_name,
            line_no=line_no,
        )


def _material_label(line: DocumentMaterialSyncLine) -> str:
    code = str(line.material_code or "").strip()
    name = str(line.material_name or "").strip()
    if code and name:
        return f"{code} {name}"
    return code or name or f"物料ID {int(line.material_id)}"


def _group_label(line: DocumentMaterialSyncLine) -> str:
    code = str(line.group_code or "").strip()
    name = str(line.group_name or "").strip()
    if code and name:
        return f"{code} {name}"
    if code or name:
        return code or name
    if line.group_id:
        return f"分组ID {int(line.group_id)}"
    return "未分组"


def _material_with_group(line: DocumentMaterialSyncLine) -> str:
    return f"{_material_label(line)}（分组：{_group_label(line)}）"


def _unique_lines(
    lines: Iterable[DocumentMaterialSyncLine],
) -> List[DocumentMaterialSyncLine]:
    """按物料保留首次出现行，避免同一物料多行重复刷屏。"""
    result: List[DocumentMaterialSyncLine] = []
    seen: set[int] = set()
    for line in lines:
        mid = int(line.material_id or 0)
        if mid <= 0 or mid in seen:
            continue
        seen.add(mid)
        result.append(line)
    return result


def _join_labels(lines: Sequence[DocumentMaterialSyncLine], *, limit: int = 5) -> str:
    labels = [_material_with_group(line) for line in lines[:limit]]
    if len(lines) > limit:
        labels.append(f"等 {len(lines)} 项")
    return "；".join(labels)


def split_document_materials_by_sync_state(
    lines: Iterable[DocumentMaterialSyncLine],
) -> tuple[List[DocumentMaterialSyncLine], List[DocumentMaterialSyncLine]]:
    """返回（可同步物料、不可同步物料），按物料去重。"""
    enabled: List[DocumentMaterialSyncLine] = []
    disabled: List[DocumentMaterialSyncLine] = []
    for line in _unique_lines(lines):
        if line.sync_enabled:
            enabled.append(line)
        else:
            disabled.append(line)
    return enabled, disabled


def validate_document_material_sync_consistency(
    lines: Iterable[DocumentMaterialSyncLine],
    *,
    document_label: str = "单据",
) -> None:
    """校验最终整单物料要么全部可同步、要么全部不可同步。

    混合时抛出 ``ValidationError``，消息同时给出具体物料与所属分组。
    空明细不在这里拦截，仍由各单据既有明细必填规则处理。
    """
    enabled, disabled = split_document_materials_by_sync_state(lines)
    if enabled and disabled:
        raise ValidationError(
            f"{document_label}不能混用可同步与不可同步物料。"
            f"可同步物料：{_join_labels(enabled)}；"
            f"不可同步物料：{_join_labels(disabled)}。"
            "请调整物料或物料分组后再保存"
        )


def assert_document_materials_pushable(
    lines: Iterable[DocumentMaterialSyncLine],
    *,
    document_label: str = "单据",
    target_label: str = "外部系统",
) -> None:
    """外发门禁：先整单一致性，再要求至少存在一个可同步物料。

    因一致性规则保证整单同质，「存在任一可同步」即代表整单可同步。
    """
    material_lines = _unique_lines(lines)
    validate_document_material_sync_consistency(
        material_lines,
        document_label=document_label,
    )
    if not material_lines:
        raise ValidationError(f"{document_label}没有可外发明细")
    enabled, _ = split_document_materials_by_sync_state(material_lines)
    if not enabled:
        _, disabled = split_document_materials_by_sync_state(material_lines)
        raise ValidationError(
            f"{document_label}的物料均不允许同步到{target_label}："
            f"{_join_labels(disabled)}"
        )


async def load_document_material_sync_lines(
    *,
    tenant_id: int,
    material_ids: Sequence[int],
    provider: MaterialExternalSyncStateProvider,
) -> List[DocumentMaterialSyncLine]:
    """通过 458 事实源批量加载最终同步状态。

    有物料缺少状态时直接报错，禁止把未知当作可同步或不可同步。
    """
    ids = sorted({int(mid) for mid in material_ids if int(mid or 0) > 0})
    if not ids:
        return []
    states = await provider.get_material_external_sync_states(tenant_id, ids)
    missing = [mid for mid in ids if mid not in states]
    if missing:
        raise ValidationError(
            "无法确认物料外部同步状态：物料ID " + "、".join(str(mid) for mid in missing)
        )
    return [DocumentMaterialSyncLine.from_state(states[mid]) for mid in ids]


class MaterialGroupSyncStateProvider:
    """把 458 ``list_material_sync_states`` 接到 459 校验接口。"""

    async def get_material_external_sync_states(
        self,
        tenant_id: int,
        material_ids: Sequence[int],
    ) -> Mapping[int, MaterialExternalSyncState]:
        from apps.master_data.models.material import Material, MaterialGroup
        from apps.master_data.services.material_group_sync_state import (
            list_material_sync_states,
        )

        ids = [int(mid) for mid in material_ids if int(mid or 0) > 0]
        if not ids:
            return {}
        sync_states = await list_material_sync_states(tenant_id, ids)
        materials = await Material.filter(
            tenant_id=tenant_id,
            id__in=ids,
            deleted_at__isnull=True,
        ).only("id", "main_code", "code", "name", "group_id")
        group_ids = sorted(
            {int(row.group_id) for row in materials if getattr(row, "group_id", None)}
        )
        groups = {}
        if group_ids:
            group_rows = await MaterialGroup.filter(
                tenant_id=tenant_id,
                id__in=group_ids,
                deleted_at__isnull=True,
            ).only("id", "code", "name")
            groups = {int(row.id): row for row in group_rows}

        result: dict[int, MaterialExternalSyncState] = {}
        for material in materials:
            state = sync_states.get(int(material.id))
            if state is None:
                continue
            group = groups.get(int(material.group_id)) if material.group_id else None
            result[int(material.id)] = MaterialExternalSyncState(
                material_id=int(material.id),
                sync_enabled=bool(state.effective_sync_enabled),
                material_code=str(material.main_code or material.code or ""),
                material_name=str(material.name or ""),
                group_id=int(material.group_id) if material.group_id else None,
                group_code=str(getattr(group, "code", "") or ""),
                group_name=str(getattr(group, "name", "") or ""),
            )
        return result


_MATERIAL_SYNC_PROVIDER = MaterialGroupSyncStateProvider()


async def validate_saved_document_material_sync(
    *,
    tenant_id: int,
    material_ids: Sequence[int],
    document_label: str,
) -> None:
    """保存/变更生效：最终整单物料必须全部可同步或全部不可同步。"""
    lines = await load_document_material_sync_lines(
        tenant_id=tenant_id,
        material_ids=material_ids,
        provider=_MATERIAL_SYNC_PROVIDER,
    )
    validate_document_material_sync_consistency(lines, document_label=document_label)


async def assert_saved_document_materials_pushable(
    *,
    tenant_id: int,
    material_ids: Sequence[int],
    document_label: str,
    target_label: str = "外部系统",
) -> None:
    """外发：先整单一致性，再要求整单可同步。"""
    lines = await load_document_material_sync_lines(
        tenant_id=tenant_id,
        material_ids=material_ids,
        provider=_MATERIAL_SYNC_PROVIDER,
    )
    assert_document_materials_pushable(
        lines,
        document_label=document_label,
        target_label=target_label,
    )
