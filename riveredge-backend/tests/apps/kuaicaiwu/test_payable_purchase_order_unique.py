"""应付采购订单展示：只有一张时才有订单号。"""

from apps.kuaicaiwu.services.payable_prepayment_apply_service import (
    PayablePrepaymentApplyService,
)


def test_single_purchase_order_id_requires_exactly_one():
    pick = PayablePrepaymentApplyService.single_purchase_order_id
    assert pick(set()) is None
    assert pick({8}) == 8
    assert pick({3, 9}) is None
