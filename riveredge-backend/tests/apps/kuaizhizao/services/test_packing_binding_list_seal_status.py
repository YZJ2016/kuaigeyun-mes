"""装箱绑定列表封箱状态：保留单值 seal_status，多值走 seal_status_in。"""

from __future__ import annotations

from apps.kuaizhizao.services.packing_binding_service import PackingBindingService


class _FakeQuery:
    def __init__(self):
        self.filters = []

    def filter(self, *args, **kwargs):
        self.filters.append((args, kwargs))
        return self


def test_packing_binding_list_keeps_single_seal_status(monkeypatch):
    fake = _FakeQuery()
    monkeypatch.setattr(
        "apps.kuaizhizao.services.packing_binding_service.PackingBinding.filter",
        lambda **kwargs: fake,
    )
    PackingBindingService()._build_packing_binding_list_query(
        tenant_id=1,
        seal_status="sealed",
    )
    assert ((), {"seal_status": "sealed"}) in fake.filters
    assert not any("seal_status__in" in kwargs for _, kwargs in fake.filters)


def test_packing_binding_list_accepts_seal_status_in(monkeypatch):
    fake = _FakeQuery()
    monkeypatch.setattr(
        "apps.kuaizhizao.services.packing_binding_service.PackingBinding.filter",
        lambda **kwargs: fake,
    )
    PackingBindingService()._build_packing_binding_list_query(
        tenant_id=1,
        seal_status="bound",
        seal_status_in="bound,sealed",
    )
    assert ((), {"seal_status__in": ["bound", "sealed"]}) in fake.filters
