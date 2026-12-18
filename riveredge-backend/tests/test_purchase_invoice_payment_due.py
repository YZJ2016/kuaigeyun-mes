from datetime import date

from apps.kuaicaiwu.services.purchase_invoice_payment_due import (
    suggest_payment_due_date,
    unify_source_payment_terms_days,
)


def test_same_source_terms_are_kept():
    assert unify_source_payment_terms_days([30, 30], 15) == 30


def test_sources_without_terms_use_supplier():
    assert unify_source_payment_terms_days([None, None], 15) == 15


def test_supplier_without_terms_stays_empty():
    assert unify_source_payment_terms_days([None], None) is None


def test_inconsistent_source_terms_stay_empty():
    assert unify_source_payment_terms_days([30, 45], 15) is None
    assert unify_source_payment_terms_days([30, None], 15) is None


def test_no_source_uses_supplier_without_default_thirty():
    assert unify_source_payment_terms_days([], None) is None
    assert unify_source_payment_terms_days([], 20) == 20


def test_by_invoice_counts_from_invoice_date():
    due = suggest_payment_due_date(
        terms_days=10,
        ledger_posting_mode="by_invoice",
        invoice_date=date(2026, 12, 1),
        settlement_closing_date=date(2026, 11, 30),
        from_partner_statement=False,
    )
    assert due == date(2026, 12, 11)


def test_partner_statement_counts_from_closing_date():
    due = suggest_payment_due_date(
        terms_days=10,
        ledger_posting_mode="by_invoice",
        invoice_date=date(2026, 12, 1),
        settlement_closing_date=date(2026, 11, 30),
        from_partner_statement=True,
    )
    assert due == date(2026, 12, 10)


def test_immediate_does_not_calculate_due_date():
    due = suggest_payment_due_date(
        terms_days=10,
        ledger_posting_mode="immediate",
        invoice_date=date(2026, 12, 1),
        settlement_closing_date=date(2026, 11, 30),
        from_partner_statement=False,
    )
    assert due is None


def test_missing_terms_does_not_calculate_due_date():
    due = suggest_payment_due_date(
        terms_days=None,
        ledger_posting_mode="by_invoice",
        invoice_date=date(2026, 12, 1),
        settlement_closing_date=None,
        from_partner_statement=False,
    )
    assert due is None
