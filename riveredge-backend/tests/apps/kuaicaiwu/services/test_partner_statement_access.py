from apps.kuaicaiwu.services.partner_statement_access import (
    statement_action_codes,
)


def test_legacy_and_typed_codes_are_both_accepted_for_one_kind():
    codes = statement_action_codes("read", "Customer")
    assert codes == [
        "kuaicaiwu:partner-statement:read",
        "kuaicaiwu:customer-statement:read",
    ]


def test_untyped_action_lists_legacy_and_all_three_kinds():
    codes = statement_action_codes("export")
    assert codes[0] == "kuaicaiwu:partner-statement:export"
    assert "kuaicaiwu:customer-statement:export" in codes
    assert "kuaicaiwu:supplier-statement:export" in codes
    assert "kuaicaiwu:outsource-statement:export" in codes
    assert len(codes) == 4


def test_single_kind_codes_do_not_include_other_kinds():
    codes = statement_action_codes("read", "Supplier")
    assert "kuaicaiwu:customer-statement:read" not in codes
    assert "kuaicaiwu:outsource-statement:read" not in codes
