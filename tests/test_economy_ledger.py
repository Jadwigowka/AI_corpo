from __future__ import annotations

import csv
import io
import unittest

from agent_manager_v2.economy_ledger import (
    ACCOUNTS_PATH,
    ACCOUNT_FIELDS,
    JOURNAL_PATH,
    JOURNAL_FIELDS,
    TRANSACTIONS_PATH,
    TRANSACTION_FIELDS,
    LedgerValidationError,
    validate_economy_ledger,
)


def csv_text(fields, rows=()):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue()


def account(account_id, account_type, normal_side, owner_type, owner_id):
    return {
        "account_id": account_id,
        "owner_type": owner_type,
        "owner_id": owner_id,
        "currency": "SRT",
        "account_type": account_type,
        "normal_side": normal_side,
        "status": "ACTIVE",
    }


def transaction(
    transaction_id,
    operation_id,
    transaction_type="PAYROLL",
    timestamp="2026-12-29T10:00:00Z",
    reverses="",
):
    return {
        "transaction_id": transaction_id,
        "operation_id": operation_id,
        "actor_id": "HR-001",
        "timestamp": timestamp,
        "transaction_type": transaction_type,
        "status": "POSTED",
        "reference": "APPROVAL-001",
        "description": "Ledger test",
        "reverses_transaction_id": reverses,
    }


def entry(entry_id, transaction_id, account_id, side, amount):
    return {
        "entry_id": entry_id,
        "transaction_id": transaction_id,
        "account_id": account_id,
        "side": side,
        "amount_minor": str(amount),
    }


def files(accounts=(), transactions=(), entries=()):
    return {
        ACCOUNTS_PATH: csv_text(ACCOUNT_FIELDS, accounts),
        TRANSACTIONS_PATH: csv_text(TRANSACTION_FIELDS, transactions),
        JOURNAL_PATH: csv_text(JOURNAL_FIELDS, entries),
    }


class EconomyLedgerTests(unittest.TestCase):
    def test_empty_ledger_is_valid_and_has_no_balances(self):
        report = validate_economy_ledger(files())
        self.assertEqual(report.account_count, 0)
        self.assertEqual(report.transaction_count, 0)
        self.assertEqual(report.entry_count, 0)
        self.assertEqual(dict(report.balances_minor), {})

    def test_balanced_payroll_accrual_derives_balances_from_journal(self):
        snapshot = files(
            accounts=[
                account("EXP-001", "EXPENSE", "DEBIT", "ORGANIZATION", "AI-CORPO-000"),
                account("PAY-001", "LIABILITY", "CREDIT", "AGENT", "AGENT-001"),
            ],
            transactions=[transaction("TXN-001", "OP-000001")],
            entries=[
                entry("ENT-001", "TXN-001", "EXP-001", "DEBIT", 12500),
                entry("ENT-002", "TXN-001", "PAY-001", "CREDIT", 12500),
            ],
        )
        report = validate_economy_ledger(snapshot)
        self.assertEqual(report.balances_minor["EXP-001"], 12500)
        self.assertEqual(report.balances_minor["PAY-001"], 12500)
        self.assertEqual(report.debit_totals_minor["TXN-001"], 12500)
        self.assertEqual(report.credit_totals_minor["TXN-001"], 12500)

    def test_rejects_unbalanced_transaction(self):
        snapshot = files(
            accounts=[
                account("EXP-001", "EXPENSE", "DEBIT", "ORGANIZATION", "AI-CORPO-000"),
                account("PAY-001", "LIABILITY", "CREDIT", "AGENT", "AGENT-001"),
            ],
            transactions=[transaction("TXN-001", "OP-000001")],
            entries=[
                entry("ENT-001", "TXN-001", "EXP-001", "DEBIT", 12500),
                entry("ENT-002", "TXN-001", "PAY-001", "CREDIT", 12499),
            ],
        )
        with self.assertRaises(LedgerValidationError):
            validate_economy_ledger(snapshot)

    def test_rejects_overdraft_even_when_debits_equal_credits(self):
        snapshot = files(
            accounts=[
                account("CASH-001", "ASSET", "DEBIT", "AGENT", "AGENT-001"),
                account("LIAB-001", "LIABILITY", "CREDIT", "ORGANIZATION", "AI-CORPO-000"),
            ],
            transactions=[transaction("TXN-001", "OP-000001", "INTERNAL_TRANSFER")],
            entries=[
                entry("ENT-001", "TXN-001", "CASH-001", "CREDIT", 100),
                entry("ENT-002", "TXN-001", "LIAB-001", "DEBIT", 100),
            ],
        )
        with self.assertRaisesRegex(LedgerValidationError, "overdraw"):
            validate_economy_ledger(snapshot)

    def test_reversal_must_exactly_invert_original_and_is_append_only(self):
        snapshot = files(
            accounts=[
                account("EXP-001", "EXPENSE", "DEBIT", "ORGANIZATION", "AI-CORPO-000"),
                account("PAY-001", "LIABILITY", "CREDIT", "AGENT", "AGENT-001"),
            ],
            transactions=[
                transaction("TXN-001", "OP-000001", timestamp="2026-12-29T10:00:00Z"),
                transaction(
                    "TXN-002", "OP-000002", "REVERSAL",
                    timestamp="2026-12-29T11:00:00Z", reverses="TXN-001",
                ),
            ],
            entries=[
                entry("ENT-001", "TXN-001", "EXP-001", "DEBIT", 12500),
                entry("ENT-002", "TXN-001", "PAY-001", "CREDIT", 12500),
                entry("ENT-003", "TXN-002", "EXP-001", "CREDIT", 12500),
                entry("ENT-004", "TXN-002", "PAY-001", "DEBIT", 12500),
            ],
        )
        report = validate_economy_ledger(snapshot)
        self.assertEqual(report.balances_minor["EXP-001"], 0)
        self.assertEqual(report.balances_minor["PAY-001"], 0)

    def test_rejects_reversal_without_reference(self):
        snapshot = files(
            accounts=[
                account("EXP-001", "EXPENSE", "DEBIT", "ORGANIZATION", "AI-CORPO-000"),
                account("PAY-001", "LIABILITY", "CREDIT", "AGENT", "AGENT-001"),
            ],
            transactions=[transaction("TXN-001", "OP-000001", "REVERSAL")],
            entries=[
                entry("ENT-001", "TXN-001", "EXP-001", "DEBIT", 1),
                entry("ENT-002", "TXN-001", "PAY-001", "CREDIT", 1),
            ],
        )
        with self.assertRaises(LedgerValidationError):
            validate_economy_ledger(snapshot)

    def test_rejects_srt_issuance_in_normal_journal(self):
        snapshot = files(
            accounts=[
                account("EXP-001", "EXPENSE", "DEBIT", "ORGANIZATION", "AI-CORPO-000"),
                account("PAY-001", "LIABILITY", "CREDIT", "AGENT", "AGENT-001"),
            ],
            transactions=[transaction("TXN-001", "OP-000001", "ISSUANCE")],
            entries=[
                entry("ENT-001", "TXN-001", "EXP-001", "DEBIT", 1),
                entry("ENT-002", "TXN-001", "PAY-001", "CREDIT", 1),
            ],
        )
        with self.assertRaisesRegex(LedgerValidationError, "SRT issuance"):
            validate_economy_ledger(snapshot)

    def test_rejects_timestamp_without_timezone(self):
        snapshot = files(
            accounts=[
                account("EXP-001", "EXPENSE", "DEBIT", "ORGANIZATION", "AI-CORPO-000"),
                account("PAY-001", "LIABILITY", "CREDIT", "AGENT", "AGENT-001"),
            ],
            transactions=[
                transaction("TXN-001", "OP-000001", timestamp="2026-12-29T10:00:00")
            ],
            entries=[
                entry("ENT-001", "TXN-001", "EXP-001", "DEBIT", 1),
                entry("ENT-002", "TXN-001", "PAY-001", "CREDIT", 1),
            ],
        )
        with self.assertRaisesRegex(LedgerValidationError, "timezone"):
            validate_economy_ledger(snapshot)


if __name__ == "__main__":
    unittest.main()
