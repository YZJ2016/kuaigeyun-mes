import asyncio
import importlib.util
from pathlib import Path


def _load_migration_module():
    path = (
        Path(__file__).resolve().parents[3]
        / "migrations"
        / "models"
        / "20261204100000_sync_settled_misc_vouchers.py"
    )
    spec = importlib.util.spec_from_file_location("sync_settled_misc_vouchers", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_document_relations_migration_does_not_reference_missing_soft_delete_column():
    migration = _load_migration_module()
    sql = asyncio.run(migration.upgrade(db=None))
    assert 'rel."deleted_at"' not in sql
    assert '"relation_desc" = \'其他费用支出确认付款\'' in sql
    assert '"relation_desc" = \'其他费用收入确认收款\'' in sql
    assert 'e."status" <> \'Cancelled\'' in sql
    assert 'i."status" <> \'Cancelled\'' in sql


def test_document_relation_model_has_no_soft_delete_contract():
    from apps.kuaizhizao.models.document_relation import DocumentRelation

    assert "deleted_at" not in DocumentRelation._meta.fields_map
