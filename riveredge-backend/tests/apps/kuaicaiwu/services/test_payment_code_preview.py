"""spec 553 付款单表头预览与保存单号：PAYMENT_CODE 预览值在占号链路中校验。"""

from __future__ import annotations

import asyncio

import pytest

from apps.kuaicaiwu.services import finance_voucher_codes
from infra.exceptions.exceptions import BusinessLogicError


class _FakeSequence:
    """模拟 PAYMENT_CODE 序号：test_generate 不占号，generate 加锁占号。"""

    def __init__(self, prefix: str = "FK-") -> None:
        self.prefix = prefix
        self.current = 0
        self.lock = asyncio.Lock()
        self.test_calls = 0
        self.generate_calls = 0
        self.contexts: list[dict] = []

    def render(self, seq: int) -> str:
        return f"{self.prefix}{seq:04d}"

    async def test_generate_code(self, tenant_id, rule_code, context=None, **kwargs):
        assert rule_code == "PAYMENT_CODE"
        self.test_calls += 1
        self.contexts.append(dict(context or {}))
        return self.render(self.current + 1)

    async def generate_code(self, tenant_id, rule_code, context=None):
        assert rule_code == "PAYMENT_CODE"
        self.generate_calls += 1
        self.contexts.append(dict(context or {}))
        async with self.lock:
            await asyncio.sleep(0)
            self.current += 1
            return self.render(self.current)


@pytest.fixture
def fake_seq(monkeypatch):
    seq = _FakeSequence()

    async def _no_ensure(tenant_id, rule_code, page_code):
        return None

    monkeypatch.setattr(finance_voucher_codes, "_ensure_rule", _no_ensure)
    monkeypatch.setattr(
        finance_voucher_codes.CodeGenerationService,
        "test_generate_code",
        staticmethod(seq.test_generate_code),
    )
    monkeypatch.setattr(
        finance_voucher_codes.CodeGenerationService,
        "generate_code",
        staticmethod(seq.generate_code),
    )
    return seq


@pytest.mark.asyncio
async def test_preview_matches_saved_code(fake_seq):
    """自定义规则下：按预览保存，占到的号与预览一致。"""
    preview = await fake_seq.test_generate_code(1, "PAYMENT_CODE")
    code = await finance_voucher_codes.allocate_payment_code(1, expected_code=preview)
    assert code == preview == "FK-0001"
    # 预览与正式占号使用同一上下文
    assert fake_seq.contexts[-1] == fake_seq.contexts[-2]


@pytest.mark.asyncio
async def test_legacy_call_without_preview_still_allocates(fake_seq):
    """无预览的旧调用（取单、下推、合并核销等）照常分配，不做预览核对。"""
    code = await finance_voucher_codes.allocate_payment_code(1)
    assert code == "FK-0001"
    assert fake_seq.test_calls == 0
    blank = await finance_voucher_codes.allocate_payment_code(1, expected_code="  ")
    assert blank == "FK-0002"
    assert fake_seq.test_calls == 0


@pytest.mark.asyncio
async def test_consecutive_creates_do_not_share_code(fake_seq):
    """连续新建两张单：各自预览、各自保存，不串号。"""
    first_preview = await fake_seq.test_generate_code(1, "PAYMENT_CODE")
    first = await finance_voucher_codes.allocate_payment_code(1, expected_code=first_preview)
    second_preview = await fake_seq.test_generate_code(1, "PAYMENT_CODE")
    second = await finance_voucher_codes.allocate_payment_code(1, expected_code=second_preview)
    assert (first, second) == ("FK-0001", "FK-0002")


@pytest.mark.asyncio
async def test_stale_preview_rejected_without_consuming_sequence(fake_seq):
    """预览后被其它会话先占号：拒绝保存，且不额外消耗序号。"""
    stale = await fake_seq.test_generate_code(1, "PAYMENT_CODE")
    await finance_voucher_codes.allocate_payment_code(1)
    with pytest.raises(BusinessLogicError) as exc:
        await finance_voucher_codes.allocate_payment_code(1, expected_code=stale)
    assert stale in str(exc.value)
    assert fake_seq.current == 1


@pytest.mark.asyncio
async def test_client_code_not_trusted(fake_seq):
    """客户端传入非可用号不得写入。"""
    with pytest.raises(BusinessLogicError):
        await finance_voucher_codes.allocate_payment_code(1, expected_code="FK-9999")
    assert fake_seq.generate_calls == 0


@pytest.mark.asyncio
async def test_concurrent_same_preview_only_one_succeeds(fake_seq):
    """两个会话并发保存同一预览号：只有一个拿到该号，另一个报错，不静默换号。"""
    preview = await fake_seq.test_generate_code(1, "PAYMENT_CODE")
    results = await asyncio.gather(
        finance_voucher_codes.allocate_payment_code(1, expected_code=preview),
        finance_voucher_codes.allocate_payment_code(1, expected_code=preview),
        return_exceptions=True,
    )
    ok = [r for r in results if isinstance(r, str)]
    errors = [r for r in results if isinstance(r, BusinessLogicError)]
    assert ok == [preview]
    assert len(errors) == 1
    assert preview in str(errors[0])


def test_update_schema_does_not_accept_payment_code():
    """编辑不开放改号：更新 DTO 不含 payment_code。"""
    from apps.kuaicaiwu.schemas.finance import PaymentVoucherCreate, PaymentVoucherUpdate

    assert "payment_code" not in PaymentVoucherUpdate.model_fields
    assert "payment_code" in PaymentVoucherCreate.model_fields
    assert PaymentVoucherCreate.model_fields["payment_code"].is_required() is False
