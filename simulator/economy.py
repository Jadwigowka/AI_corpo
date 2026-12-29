from __future__ import annotations

import csv
import io
import re
from typing import Any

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
from .engine import SimulationEngine, SimulationError
from .store import utc_iso


_IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{2,127}$")
_ALLOWED_OWNER_TYPES = {"AGENT", "ORGANIZATION", "GOVERNMENT", "BANK", "SYSTEM"}


class EconomyError(SimulationError):
    """Raised when a sandbox economy operation violates ledger rules."""


def _csv_content(fields: tuple[str, ...], rows: list[dict[str, Any]]) -> str:
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue()


def _require_identifier(value: str, label: str) -> str:
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise EconomyError(f"{label} must be a safe identifier.")
    return value


def _format_srt(amount_minor: int) -> str:
    return f"{amount_minor // 100}.{amount_minor % 100:02d}"


class EconomySimulator:
    """Sandbox-only SRT accounts and internal transfers backed by the world event log.

    This module deliberately has no issuance, payroll, tax, loan or reward operation.
    Account balances are always derived from the validated double-entry journal.
    """

    def __init__(self, engine: SimulationEngine):
        if not isinstance(engine, SimulationEngine):
            raise EconomyError("EconomySimulator requires a SimulationEngine.")
        if not engine.sandbox:
            raise EconomyError("The economy ledger is restricted to the isolated sandbox.")
        self.engine = engine
        self._load_snapshot()

    def _load_snapshot(self) -> tuple[
        list[dict[str, str]],
        list[dict[str, str]],
        list[dict[str, str]],
        Any,
    ]:
        self.engine.state = self.engine.replay()
        accounts: list[dict[str, str]] = []
        transactions: list[dict[str, str]] = []
        entries: list[dict[str, str]] = []

        for event in self.engine.state["domain_events"]:
            event_type = event["event_type"]
            payload = event["payload"]
            if event_type == "economy.account_opened":
                account = payload.get("account")
                if not isinstance(account, dict):
                    raise EconomyError("Stored account event has an invalid payload.")
                accounts.append({field: str(account.get(field, "")) for field in ACCOUNT_FIELDS})
            elif event_type == "economy.transaction_posted":
                transaction = payload.get("transaction")
                posted_entries = payload.get("entries")
                if not isinstance(transaction, dict) or not isinstance(posted_entries, list):
                    raise EconomyError("Stored transaction event has an invalid payload.")
                transactions.append({
                    field: str(transaction.get(field, ""))
                    for field in TRANSACTION_FIELDS
                })
                for entry in posted_entries:
                    if not isinstance(entry, dict):
                        raise EconomyError("Stored journal entry has an invalid payload.")
                    entries.append({
                        field: str(entry.get(field, ""))
                        for field in JOURNAL_FIELDS
                    })

        files = {
            ACCOUNTS_PATH: _csv_content(ACCOUNT_FIELDS, accounts),
            TRANSACTIONS_PATH: _csv_content(TRANSACTION_FIELDS, transactions),
            JOURNAL_PATH: _csv_content(JOURNAL_FIELDS, entries),
        }
        try:
            report = validate_economy_ledger(files)
        except LedgerValidationError as exc:
            raise EconomyError(f"Sandbox economy ledger validation failed: {exc}") from exc
        return accounts, transactions, entries, report

    def report(self) -> dict[str, Any]:
        accounts, transactions, entries, ledger = self._load_snapshot()
        account_rows = []
        total_assets_minor = 0
        for account in ledger.accounts:
            balance = ledger.balances_minor[account.account_id]
            if account.account_type == "ASSET":
                total_assets_minor += balance
            account_rows.append({
                "account_id": account.account_id,
                "owner_type": account.owner_type,
                "owner_id": account.owner_id,
                "currency": account.currency,
                "account_type": account.account_type,
                "status": account.status,
                "balance_minor": balance,
                "balance_srt": _format_srt(balance),
            })
        return {
            "mode": "SANDBOX",
            "currency": "SRT",
            "minor_units_per_srt": 100,
            "account_count": len(accounts),
            "transaction_count": len(transactions),
            "journal_entry_count": len(entries),
            "total_asset_balances_minor": total_assets_minor,
            "total_asset_balances_srt": _format_srt(total_assets_minor),
            "accounts": account_rows,
            "transactions": [
                {
                    "transaction_id": item.transaction_id,
                    "operation_id": item.operation_id,
                    "actor_id": item.actor_id,
                    "timestamp": item.timestamp,
                    "transaction_type": item.transaction_type,
                    "reference": item.reference,
                    "description": item.description,
                }
                for item in ledger.transactions
            ],
            "money_issuance_enabled": False,
            "payroll_enabled": False,
            "tax_collection_enabled": False,
            "official_world_modified": False,
        }

    def open_account(
        self,
        account_id: str,
        owner_type: str,
        owner_id: str,
        actor_id: str,
    ) -> dict[str, Any]:
        account_id = _require_identifier(account_id, "account_id")
        owner_id = _require_identifier(owner_id, "owner_id")
        actor_id = _require_identifier(actor_id, "actor_id")
        owner_type = str(owner_type).strip().upper()
        if owner_type not in _ALLOWED_OWNER_TYPES:
            raise EconomyError("Unsupported account owner_type.")
        if actor_id not in {owner_id, "OWNER"}:
            raise EconomyError("Only the account owner or sandbox owner may open this account.")

        accounts, _, _, _ = self._load_snapshot()
        if any(item["account_id"] == account_id for item in accounts):
            raise EconomyError(f"Account already exists: {account_id}")

        account = {
            "account_id": account_id,
            "owner_type": owner_type,
            "owner_id": owner_id,
            "currency": "SRT",
            "account_type": "ASSET",
            "normal_side": "DEBIT",
            "status": "ACTIVE",
            "closed_at": "",
        }
        self.engine.record_domain_event(
            "economy.account_opened",
            {"account": account, "actor_id": actor_id},
        )
        return {
            "created": True,
            "account": account,
            "balance_minor": 0,
            "balance_srt": "0.00",
        }

    def transfer(
        self,
        source_account_id: str,
        destination_account_id: str,
        amount_minor: int,
        actor_id: str,
        operation_id: str,
        reference: str,
        description: str = "",
    ) -> dict[str, Any]:
        source_account_id = _require_identifier(source_account_id, "source_account_id")
        destination_account_id = _require_identifier(destination_account_id, "destination_account_id")
        actor_id = _require_identifier(actor_id, "actor_id")
        operation_id = _require_identifier(operation_id, "operation_id")
        if source_account_id == destination_account_id:
            raise EconomyError("Source and destination accounts must be different.")
        if isinstance(amount_minor, bool) or not isinstance(amount_minor, int) or amount_minor <= 0:
            raise EconomyError("amount_minor must be a positive whole number of SRT minor units.")
        if not isinstance(reference, str) or not reference.strip():
            raise EconomyError("A non-empty transaction reference is required.")
        if not isinstance(description, str):
            raise EconomyError("description must be a string.")

        accounts, transactions, entries, ledger = self._load_snapshot()
        existing = next(
            (item for item in transactions if item["operation_id"] == operation_id),
            None,
        )
        expected_entries = sorted([
            (source_account_id, "CREDIT", str(amount_minor)),
            (destination_account_id, "DEBIT", str(amount_minor)),
        ])
        if existing is not None:
            prior_entries = sorted(
                (item["account_id"], item["side"], item["amount_minor"])
                for item in entries
                if item["transaction_id"] == existing["transaction_id"]
            )
            same_request = (
                existing["actor_id"] == actor_id
                and existing["reference"] == reference.strip()
                and existing["description"] == description.strip()
                and prior_entries == expected_entries
            )
            if not same_request:
                raise EconomyError("operation_id was already used for a different transfer.")
            return {
                "created": False,
                "idempotent_replay": True,
                "transaction_id": existing["transaction_id"],
                "operation_id": operation_id,
                "amount_minor": amount_minor,
                "amount_srt": _format_srt(amount_minor),
            }

        account_index = {item["account_id"]: item for item in accounts}
        source = account_index.get(source_account_id)
        destination = account_index.get(destination_account_id)
        if source is None or destination is None:
            raise EconomyError("Both transfer accounts must exist.")
        if source["status"] != "ACTIVE" or destination["status"] != "ACTIVE":
            raise EconomyError("Transfers require two ACTIVE accounts.")
        if source["account_type"] != "ASSET" or destination["account_type"] != "ASSET":
            raise EconomyError("Internal transfers require two asset accounts.")
        if actor_id not in {source["owner_id"], "OWNER"}:
            raise EconomyError("Only the source account owner or sandbox owner may transfer these funds.")

        transaction_number = len(transactions) + 1
        transaction_id = f"TXN-{transaction_number:08d}"
        entry_number = len(entries) + 1
        timestamp = utc_iso(self.engine.simulation_time)
        transaction = {
            "transaction_id": transaction_id,
            "operation_id": operation_id,
            "actor_id": actor_id,
            "timestamp": timestamp,
            "transaction_type": "INTERNAL_TRANSFER",
            "status": "POSTED",
            "reference": reference.strip(),
            "description": description.strip(),
            "reverses_transaction_id": "",
        }
        posted_entries = [
            {
                "entry_id": f"ENT-{entry_number:08d}",
                "transaction_id": transaction_id,
                "account_id": source_account_id,
                "side": "CREDIT",
                "amount_minor": str(amount_minor),
            },
            {
                "entry_id": f"ENT-{entry_number + 1:08d}",
                "transaction_id": transaction_id,
                "account_id": destination_account_id,
                "side": "DEBIT",
                "amount_minor": str(amount_minor),
            },
        ]

        prospective_files = {
            ACCOUNTS_PATH: _csv_content(ACCOUNT_FIELDS, accounts),
            TRANSACTIONS_PATH: _csv_content(
                TRANSACTION_FIELDS, transactions + [transaction],
            ),
            JOURNAL_PATH: _csv_content(
                JOURNAL_FIELDS, entries + posted_entries,
            ),
        }
        try:
            validate_economy_ledger(prospective_files)
        except LedgerValidationError as exc:
            raise EconomyError(str(exc)) from exc

        self.engine.record_domain_event(
            "economy.transaction_posted",
            {"transaction": transaction, "entries": posted_entries},
        )
        return {
            "created": True,
            "idempotent_replay": False,
            "transaction_id": transaction_id,
            "operation_id": operation_id,
            "source_account_id": source_account_id,
            "destination_account_id": destination_account_id,
            "amount_minor": amount_minor,
            "amount_srt": _format_srt(amount_minor),
            "timestamp": timestamp,
        }
