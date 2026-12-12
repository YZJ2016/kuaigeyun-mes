"""采购询价多供应商 PDF 并行渲染调度。"""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from apps.kuaizhizao.services import purchase_inquiry_vendor_pdf as pdf_module
from infra.exceptions.exceptions import BusinessLogicError


class _AwaitableQuery:
    def __init__(self, rows):
        self.rows = rows

    def order_by(self, *_args, **_kwargs):
        return self

    def __await__(self):
        async def _rows():
            return self.rows

        return _rows().__await__()


def _install_query_stubs(monkeypatch, vendors):
    monkeypatch.setattr(
        pdf_module.PurchaseInquiryVendor,
        "filter",
        staticmethod(lambda **_kwargs: _AwaitableQuery(vendors)),
    )
    monkeypatch.setattr(
        pdf_module.PurchaseInquiryItem,
        "filter",
        staticmethod(lambda **_kwargs: _AwaitableQuery([])),
    )
    monkeypatch.setattr(
        pdf_module.Supplier,
        "filter",
        staticmethod(lambda **_kwargs: _AwaitableQuery([])),
    )


def _vendors(count=3):
    names = ["甲供应商", "乙供应商", "丙供应商", "丁供应商", "戊供应商", "己供应商", "庚供应商"]
    return [
        SimpleNamespace(id=index + 1, supplier_id=index + 1, supplier_name=names[index])
        for index in range(count)
    ]


def _inquiry():
    return SimpleNamespace(
        id=9,
        tenant_id=1,
        inquiry_code="PI20261210-001",
        demand_party_id=None,
    )


@pytest.mark.asyncio
async def test_vendor_pdfs_render_in_parallel_and_keep_vendor_order(monkeypatch):
    vendors = _vendors(3)
    _install_query_stubs(monkeypatch, vendors)
    active = 0
    max_active = 0
    completion_order = []

    async def fake_render(*, tenant_id, inquiry, vendor, items, demand_party=None, supplier=None):
        nonlocal active, max_active
        active += 1
        max_active = max(max_active, active)
        delay = {"甲供应商": 0.05, "乙供应商": 0.01, "丙供应商": 0.02}[vendor.supplier_name]
        try:
            await asyncio.sleep(delay)
            completion_order.append(vendor.supplier_name)
            return f"pdf-{vendor.supplier_name}".encode()
        finally:
            active -= 1

    saved = []

    async def fake_save(**kwargs):
        saved.append(kwargs)
        return SimpleNamespace(uuid=f"uuid-{len(saved)}")

    monkeypatch.setattr(pdf_module, "render_vendor_inquiry_pdf", fake_render)
    monkeypatch.setattr(
        pdf_module.FileService,
        "save_uploaded_file",
        AsyncMock(side_effect=fake_save),
    )

    attachments = await pdf_module.generate_purchase_inquiry_vendor_attachments(
        tenant_id=1,
        inquiry=_inquiry(),
        user_id=7,
    )

    assert max_active >= 2
    assert completion_order[0] == "乙供应商"
    assert [row["supplier_id"] for row in attachments] == [1, 2, 3]
    assert [row["name"] for row in attachments] == [
        "PI20261210-001-甲供应商.pdf",
        "PI20261210-001-乙供应商.pdf",
        "PI20261210-001-丙供应商.pdf",
    ]
    assert len(saved) == 3


@pytest.mark.asyncio
async def test_vendor_pdf_failure_saves_no_attachments_and_names_vendor(monkeypatch):
    vendors = _vendors(3)
    _install_query_stubs(monkeypatch, vendors)

    async def fake_render(*, tenant_id, inquiry, vendor, items, demand_party=None, supplier=None):
        await asyncio.sleep(0.01)
        if vendor.supplier_name == "乙供应商":
            raise RuntimeError("render boom")
        return f"pdf-{vendor.supplier_name}".encode()

    save_mock = AsyncMock()
    monkeypatch.setattr(pdf_module, "render_vendor_inquiry_pdf", fake_render)
    monkeypatch.setattr(pdf_module.FileService, "save_uploaded_file", save_mock)

    with pytest.raises(BusinessLogicError, match="乙供应商"):
        await pdf_module.generate_purchase_inquiry_vendor_attachments(
            tenant_id=1,
            inquiry=_inquiry(),
            user_id=7,
        )

    save_mock.assert_not_called()


def test_vendor_pdf_render_concurrency_defaults_to_3(monkeypatch):
    monkeypatch.delenv("RIVEREDGE_INQUIRY_VENDOR_PDF_CONCURRENCY", raising=False)
    assert pdf_module.vendor_pdf_render_concurrency() == 3


def test_vendor_pdf_render_concurrency_env_override(monkeypatch):
    monkeypatch.setenv("RIVEREDGE_INQUIRY_VENDOR_PDF_CONCURRENCY", "2")
    assert pdf_module.vendor_pdf_render_concurrency() == 2


def test_vendor_pdf_render_concurrency_rejects_invalid_env(monkeypatch):
    monkeypatch.setenv("RIVEREDGE_INQUIRY_VENDOR_PDF_CONCURRENCY", "abc")
    with pytest.raises(RuntimeError, match="RIVEREDGE_INQUIRY_VENDOR_PDF_CONCURRENCY"):
        pdf_module.vendor_pdf_render_concurrency()
    monkeypatch.setenv("RIVEREDGE_INQUIRY_VENDOR_PDF_CONCURRENCY", "0")
    with pytest.raises(RuntimeError, match="RIVEREDGE_INQUIRY_VENDOR_PDF_CONCURRENCY"):
        pdf_module.vendor_pdf_render_concurrency()


@pytest.mark.asyncio
async def test_vendor_pdf_parallelism_respects_concurrency_cap(monkeypatch):
    vendors = _vendors(6)
    _install_query_stubs(monkeypatch, vendors)
    monkeypatch.setenv("RIVEREDGE_INQUIRY_VENDOR_PDF_CONCURRENCY", "2")
    active = 0
    max_active = 0

    async def fake_render(*, tenant_id, inquiry, vendor, items, demand_party=None, supplier=None):
        nonlocal active, max_active
        active += 1
        max_active = max(max_active, active)
        try:
            await asyncio.sleep(0.01)
            return b"pdf"
        finally:
            active -= 1

    async def fake_save(**kwargs):
        return SimpleNamespace(uuid="u")

    monkeypatch.setattr(pdf_module, "render_vendor_inquiry_pdf", fake_render)
    monkeypatch.setattr(pdf_module.FileService, "save_uploaded_file", AsyncMock(side_effect=fake_save))

    attachments = await pdf_module.generate_purchase_inquiry_vendor_attachments(
        tenant_id=1,
        inquiry=_inquiry(),
        user_id=7,
    )

    assert len(attachments) == 6
    assert max_active == 2
