from core.utils.list_query_csv import parse_csv_query, resolve_single_or_in


def test_parse_csv_query_keeps_order_and_drops_blanks():
    assert parse_csv_query(" draft, posted, ,draft ") == ["draft", "posted"]


def test_resolve_single_or_in_prefers_multi_and_keeps_single():
    assert resolve_single_or_in("draft", None) == ["draft"]
    assert resolve_single_or_in("draft", "posted,reviewing") == ["posted", "reviewing"]
    assert resolve_single_or_in(None, ["待入库", "已入库"]) == ["待入库", "已入库"]
    assert resolve_single_or_in(None, None) == []
