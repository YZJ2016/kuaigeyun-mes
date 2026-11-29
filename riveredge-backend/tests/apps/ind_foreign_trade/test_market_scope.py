"""spec 231 G5-FT-CRM：ind_foreign_trade market_scope 去硬编码单测。

覆盖：
- _market_scope 查询参数闭集校验（all/export/domestic，非法 400）
- _service_market_scope 服务层 token 映射（all → crm，与服务层口径一致）
- _row_market_scope 行级回退（空值 → domestic，与 kuaizhizao 序列化同口径）
"""

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from apps.ind_foreign_trade.api.router import (
    _market_scope,
    _row_market_scope,
    _service_market_scope,
    VALID_MARKET_SCOPES,
)


class TestMarketScopeQuery:
    @pytest.mark.parametrize("value,expected", [
        (None, "all"),
        ("", "all"),
        ("all", "all"),
        ("export", "export"),
        ("domestic", "domestic"),
        ("EXPORT", "export"),
        (" domestic ", "domestic"),
    ])
    def test_valid_values(self, value, expected):
        assert _market_scope(value) == expected

    @pytest.mark.parametrize("value", ["internal", "内销", "exp", "all1"])
    def test_invalid_values_raise_400(self, value):
        with pytest.raises(HTTPException) as exc:
            _market_scope(value)
        assert exc.value.status_code == 400

    def test_valid_market_scopes_closed_set(self):
        assert set(VALID_MARKET_SCOPES) == {"all", "export", "domestic"}


class TestServiceMarketScope:
    """API 闭集值翻译为 kuaizhizao 服务层 token：all → crm（export+domestic）。"""

    @pytest.mark.parametrize("value,expected", [
        (None, "crm"),
        ("", "crm"),
        ("all", "crm"),
        ("export", "export"),
        ("domestic", "domestic"),
    ])
    def test_all_maps_to_crm_token(self, value, expected):
        assert _service_market_scope(value) == expected

    def test_invalid_values_raise_400(self):
        with pytest.raises(HTTPException) as exc:
            _service_market_scope("internal")
        assert exc.value.status_code == 400


class TestRowMarketScope:
    def test_empty_scope_falls_back_domestic(self):
        row = SimpleNamespace(market_scope=None)
        assert _row_market_scope(row) == "domestic"

    def test_blank_scope_falls_back_domestic(self):
        row = SimpleNamespace(market_scope="  ")
        assert _row_market_scope(row) == "domestic"

    @pytest.mark.parametrize("scope", ["export", "domestic"])
    def test_explicit_scope_preserved(self, scope):
        row = SimpleNamespace(market_scope=scope.upper())
        assert _row_market_scope(row) == scope

    def test_missing_attr_falls_back_domestic(self):
        assert _row_market_scope(SimpleNamespace()) == "domestic"
