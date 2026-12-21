"""字典项审计写入与 extra 扩展列（收支类别默认科目）。"""

from types import SimpleNamespace

from core.services.data.data_dictionary_service import dictionary_item_audit_fields
from apps.kuaicaiwu.services.finance_misc_category_service import FinanceMiscCategoryService


def _user() -> SimpleNamespace:
    return SimpleNamespace(id=42, full_name="张三", username="zhangsan")


def test_audit_fields_created_writes_all_four():
    fields = dictionary_item_audit_fields(_user(), created=True)
    assert fields == {
        "created_by": 42,
        "created_by_name": "张三",
        "updated_by": 42,
        "updated_by_name": "张三",
    }


def test_audit_fields_update_writes_only_updated():
    fields = dictionary_item_audit_fields(_user(), created=False)
    assert fields == {"updated_by": 42, "updated_by_name": "张三"}


def test_audit_fields_falls_back_to_username():
    user = SimpleNamespace(id=7, full_name=None, username="lisi")
    fields = dictionary_item_audit_fields(user, created=True)
    assert fields["created_by_name"] == "lisi"


def test_audit_fields_empty_without_user():
    assert dictionary_item_audit_fields(None, created=True) == {}
    assert dictionary_item_audit_fields(None, created=False) == {}


def test_audit_fields_empty_without_id():
    assert dictionary_item_audit_fields(SimpleNamespace(id=None), created=True) == {}


def _item(extra) -> SimpleNamespace:
    return SimpleNamespace(
        id=1,
        value="OE-FEE",
        label="银行手续费",
        is_active=True,
        sort_order=1,
        extra=extra,
    )


def test_to_row_reads_gl_account_code_from_extra():
    service = FinanceMiscCategoryService()
    row = service._to_row(_item({"gl_account_code": "6603"}))
    assert row["default_gl_account_code"] == "6603"


def test_to_row_none_without_extra():
    service = FinanceMiscCategoryService()
    assert service._to_row(_item(None))["default_gl_account_code"] is None
    assert service._to_row(_item({}))["default_gl_account_code"] is None
    assert service._to_row(_item({"gl_account_code": "  "}))["default_gl_account_code"] is None
