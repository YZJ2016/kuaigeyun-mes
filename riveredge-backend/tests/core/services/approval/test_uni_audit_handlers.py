"""统一审核分发动作覆盖。"""

from unittest.mock import AsyncMock, patch

import pytest

from apps.kuaizhizao.services.reporting_service import ReportingService
from core.services.approval.uni_audit_handlers import _dispatch_reporting_record


@pytest.mark.asyncio
async def test_reporting_record_submit_review_dispatches_business_submit_review():
    submit_review = AsyncMock(return_value={"ok": True})
    with patch.object(
        ReportingService,
        "submit_reporting_record_for_review",
        new=submit_review,
    ):
        result = await _dispatch_reporting_record(
            "submit_review",
            tenant_id=1,
            entity_id=23,
            user_id=9,
            reason=None,
        )

    assert result == {"ok": True}
    submit_review.assert_awaited_once_with(1, 23, 9)


@pytest.mark.asyncio
async def test_reporting_record_submit_dispatches_commit_not_one_step_review():
    commit = AsyncMock(return_value={"ok": True})
    one_step = AsyncMock()
    with (
        patch.object(ReportingService, "commit_reporting_record", new=commit),
        patch.object(ReportingService, "submit_reporting_record", new=one_step),
    ):
        result = await _dispatch_reporting_record(
            "submit",
            tenant_id=1,
            entity_id=23,
            user_id=9,
            reason=None,
        )

    assert result == {"ok": True}
    commit.assert_awaited_once_with(1, 23, 9)
    one_step.assert_not_awaited()
