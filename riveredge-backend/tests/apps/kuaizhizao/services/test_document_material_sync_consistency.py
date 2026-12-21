import pytest

from apps.kuaizhizao.services.document_material_sync_consistency import (
    DocumentMaterialSyncLine,
    MaterialGroupSyncStateProvider,
    assert_document_materials_pushable,
    split_document_materials_by_sync_state,
    validate_document_material_sync_consistency,
    validate_saved_document_material_sync,
)
from infra.exceptions.exceptions import ValidationError


def _line(
    material_id: int,
    enabled: bool,
    *,
    code: str = "",
    name: str = "",
    group_code: str = "",
    group_name: str = "",
) -> DocumentMaterialSyncLine:
    return DocumentMaterialSyncLine(
        material_id=material_id,
        sync_enabled=enabled,
        material_code=code or f"MAT-{material_id}",
        material_name=name or f"物料{material_id}",
        group_code=group_code or f"G{material_id}",
        group_name=group_name or f"分组{material_id}",
    )


def test_validate_document_material_sync_consistency_accepts_uniform_enabled():
    validate_document_material_sync_consistency(
        [_line(1, True), _line(2, True)],
        document_label="采购订单",
    )


def test_validate_document_material_sync_consistency_accepts_uniform_disabled_for_save():
    validate_document_material_sync_consistency(
        [_line(1, False), _line(2, False)],
        document_label="采购订单",
    )


def test_validate_document_material_sync_consistency_rejects_mixed_with_material_and_group():
    with pytest.raises(ValidationError) as exc:
        validate_document_material_sync_consistency(
            [
                _line(1, True, code="MAT-A", name="铝件", group_code="RAW", group_name="原材料"),
                _line(2, False, code="MAT-B", name="辅料", group_code="AUX", group_name="辅料组"),
            ],
            document_label="采购订单",
        )

    message = str(exc.value)
    assert "不能混用可同步与不可同步物料" in message
    assert "MAT-A 铝件" in message
    assert "RAW 原材料" in message
    assert "MAT-B 辅料" in message
    assert "AUX 辅料组" in message


def test_assert_document_materials_pushable_rejects_all_disabled():
    with pytest.raises(ValidationError) as exc:
        assert_document_materials_pushable(
            [_line(1, False, code="MAT-B", name="辅料", group_code="AUX", group_name="辅料组")],
            document_label="销售订单",
            target_label="金蝶",
        )

    message = str(exc.value)
    assert "均不允许同步到金蝶" in message
    assert "MAT-B 辅料" in message
    assert "AUX 辅料组" in message


def test_assert_document_materials_pushable_rejects_mixed_before_push():
    with pytest.raises(ValidationError) as exc:
        assert_document_materials_pushable(
            [_line(1, True), _line(2, False)],
            document_label="销售订单",
        )

    assert "不能混用" in str(exc.value)


def test_split_document_materials_by_sync_state_deduplicates_material():
    enabled, disabled = split_document_materials_by_sync_state(
        [_line(1, True), _line(1, True), _line(2, False), _line(2, False)]
    )

    assert [line.material_id for line in enabled] == [1]
    assert [line.material_id for line in disabled] == [2]


@pytest.mark.asyncio
async def test_validate_saved_document_material_sync_skips_empty_material_ids():
    await validate_saved_document_material_sync(
        tenant_id=1,
        material_ids=[],
        document_label="采购订单",
    )


def test_material_group_sync_state_provider_exposes_batch_lookup():
    provider = MaterialGroupSyncStateProvider()
    assert hasattr(provider, "get_material_external_sync_states")
