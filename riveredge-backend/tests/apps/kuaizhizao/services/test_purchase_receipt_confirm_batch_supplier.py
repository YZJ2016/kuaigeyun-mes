"""采购入库原材料批号：草稿不发正式号，确认与过账使用本单供应商。"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

_WAREHOUSE_SERVICE = (
    Path(__file__).resolve().parents[4]
    / "src"
    / "apps"
    / "kuaizhizao"
    / "services"
    / "warehouse_service.py"
)
_INVENTORY_SERVICE = (
    Path(__file__).resolve().parents[4]
    / "src"
    / "apps"
    / "kuaizhizao"
    / "services"
    / "inventory_service.py"
)
_PURCHASE_SERVICE = (
    Path(__file__).resolve().parents[4]
    / "src"
    / "apps"
    / "kuaizhizao"
    / "services"
    / "purchase_service.py"
)


@pytest.fixture(scope="module")
def warehouse_tree() -> ast.Module:
    return ast.parse(_WAREHOUSE_SERVICE.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def inventory_tree() -> ast.Module:
    return ast.parse(_INVENTORY_SERVICE.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def purchase_tree() -> ast.Module:
    return ast.parse(_PURCHASE_SERVICE.read_text(encoding="utf-8"))


def _class_method(tree: ast.Module, class_name: str, method_name: str) -> ast.AsyncFunctionDef:
    svc = next(
        node
        for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == class_name
    )
    return next(
        node
        for node in svc.body
        if isinstance(node, ast.AsyncFunctionDef) and node.name == method_name
    )


def _calls_named(func: ast.AST, callee: str) -> list[ast.Call]:
    calls: list[ast.Call] = []
    for node in ast.walk(func):
        if not isinstance(node, ast.Call):
            continue
        target = node.func
        name = None
        if isinstance(target, ast.Name):
            name = target.id
        elif isinstance(target, ast.Attribute):
            name = target.attr
        if name == callee:
            calls.append(node)
    return calls


def _keyword_names(call: ast.Call) -> set[str]:
    return {kw.arg for kw in call.keywords if kw.arg}


def test_purchase_receipt_create_and_update_do_not_generate_batch(
    warehouse_tree: ast.Module,
) -> None:
    create_fn = _class_method(warehouse_tree, "PurchaseReceiptService", "create_purchase_receipt")
    update_fn = _class_method(warehouse_tree, "PurchaseReceiptService", "update_purchase_receipt")
    assert _calls_named(create_fn, "ensure_batch_no_for_item") == []
    assert _calls_named(update_fn, "ensure_batch_no_for_item") == []
    assert _calls_named(create_fn, "generate_batch_no") == []
    assert _calls_named(update_fn, "generate_batch_no") == []


def test_confirm_receipt_posting_passes_inbound_supplier_code(
    warehouse_tree: ast.Module,
) -> None:
    confirm_fn = _class_method(warehouse_tree, "PurchaseReceiptService", "_confirm_receipt_posting")
    src = ast.get_source_segment(
        _WAREHOUSE_SERVICE.read_text(encoding="utf-8"), confirm_fn
    ) or ""
    assert "receipt.supplier_id" in src or 'getattr(receipt, "supplier_id"' in src
    assert "Supplier.get_or_none" in src
    assert "supplier.code" in src

    calls = _calls_named(confirm_fn, "ensure_batch_no_for_item")
    assert calls, "采购入库确认须调用 ensure_batch_no_for_item 补齐缺失批号"
    for call in calls:
        assert "supplier_code" in _keyword_names(call)

    posting_calls = _calls_named(confirm_fn, "_increase_stock_no_atomic")
    assert posting_calls, "采购入库确认须过账库存"
    for call in posting_calls:
        assert "supplier_code" in _keyword_names(call)


def test_confirm_receipt_posting_does_not_generate_serials(
    warehouse_tree: ast.Module,
) -> None:
    confirm_fn = _class_method(warehouse_tree, "PurchaseReceiptService", "_confirm_receipt_posting")
    assert _calls_named(confirm_fn, "ensure_serial_nos_for_item") == []


def test_inventory_fallback_forwards_optional_supplier_code(
    inventory_tree: ast.Module,
) -> None:
    increase_fn = _class_method(inventory_tree, "InventoryService", "_increase_stock_no_atomic")
    arg_names = [arg.arg for arg in increase_fn.args.args] + [
        arg.arg for arg in increase_fn.args.kwonlyargs
    ]
    assert "supplier_code" in arg_names

    calls = _calls_named(increase_fn, "generate_batch_no")
    assert calls, "库存过账空批号兜底须走 generate_batch_no"
    for call in calls:
        assert "supplier_code" in _keyword_names(call)


def test_push_to_receipt_preview_uses_preview_generation(
    purchase_tree: ast.Module,
) -> None:
    preview_fn = _class_method(purchase_tree, "PurchaseService", "push_to_receipt_preview")
    assert _calls_named(preview_fn, "ensure_batch_no_for_item") == []
    calls = _calls_named(preview_fn, "generate_batch_no")
    assert calls, "下推预览须走 generate_batch_no"
    for call in calls:
        preview_kw = next((kw for kw in call.keywords if kw.arg == "preview"), None)
        assert preview_kw is not None
        assert isinstance(preview_kw.value, ast.Constant) and preview_kw.value.value is True
        assert "supplier_code" in _keyword_names(call)
