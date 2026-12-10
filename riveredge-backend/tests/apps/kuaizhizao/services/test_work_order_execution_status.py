"""工单拆分与开工的状态资格。"""

from types import SimpleNamespace

import pytest

from apps.kuaizhizao.services.document_action_policy.work_order import (
    assert_work_order_can_start,
    assert_work_order_split_status,
)
from infra.exceptions.exceptions import BusinessLogicError


def test_split_status_allows_draft_released_and_follow_up() -> None:
    assert assert_work_order_split_status(SimpleNamespace(status="draft")) is False
    assert assert_work_order_split_status(SimpleNamespace(status="released")) is False
    assert assert_work_order_split_status(SimpleNamespace(status="split")) is True


def test_split_status_rejects_in_progress() -> None:
    with pytest.raises(BusinessLogicError, match="只能拆分草稿"):
        assert_work_order_split_status(SimpleNamespace(status="in_progress"))


def test_start_allows_released_and_rejects_split_host() -> None:
    assert_work_order_can_start(SimpleNamespace(status="released"))
    assert_work_order_can_start(SimpleNamespace(status="in_progress"))
    with pytest.raises(BusinessLogicError, match="已拆分主工单不可开工"):
        assert_work_order_can_start(SimpleNamespace(status="split"))
    with pytest.raises(BusinessLogicError, match="需要先下达工单才能开工"):
        assert_work_order_can_start(SimpleNamespace(status="draft"))
