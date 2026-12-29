from __future__ import annotations

import csv
import io
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from types import MappingProxyType
from typing import Mapping


ACCOUNTS_PATH = "economy/ledger/ACCOUNTS.csv"
TRANSACTIONS_PATH = "economy/ledger/TRANSACTIONS.csv"
JOURNAL_PATH = "economy/ledger/JOURNAL.csv"

ACCOUNT_FIELDS = (
    "account_id", "owner_type", "owner_id", "currency",
    "account_type", "normal_side", "status", "closed_at",
)
TRANSACTION_FIELDS = (
    "transaction_id", "operation_id", "actor_id", "timestamp",
    "transaction_type", "status", "reference", "description",
    "reverses_transaction_id",
)
JOURNAL_FIELDS = (
    "entry_id", "transaction_id", "account_id", "side", "amount_minor",
)

OWNER_TYPES = {"AGENT", "ORGANIZATION", "GOVERNMENT", "BANK", "SYSTEM"}
ACCOUNT_NORMAL_SIDES = {
    "ASSET": "DEBIT",
    "EXPENSE": "DEBIT",
    "LIABILITY": "CREDIT",
    "EQUITY": "CREDIT",
    "REVENUE": "CREDIT",
}
TRANSACTION_TYPES = {
    "INTERNAL_TRANSFER",
    "PAYROLL",
    "MAINTENANCE_FEE",
    "TAX",
    "LOAN_DISBURSEMENT",
    "LOAN_REPAYMENT",
    "BANK_DEPOSIT",
    "BANK_WITHDRAWAL",
    "BANK_CAPITAL_CONTRIBUTION",
    "DEVELOPMENT_REWARD",
    "OWNER_APPROVED_ISSUANCE",
    "PUBLIC_EXPENDITURE",
    "REVERSAL",
}
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{2,127}$")


class LedgerValidationError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class LedgerAccount:
    account_id: str
    owner_type: str
    owner_id: str
    currency: str
    account_type: str
    normal_side: str
    status: str
    closed_at: str


@dataclass(frozen=True, slots=True)
class LedgerTransaction:
    transaction_id: str
    operation_id: str
    actor_id: str
    timestamp: str
    transaction_type: str
    status: str
    reference: str
    description: str
    reverses_transaction_id: str


@dataclass(frozen=True, slots=True)
class JournalEntry:
    entry_id: str
    transaction_id: str
    account_id: str
    side: str
    amount_minor: int


@dataclass(frozen=True, slots=True)
class LedgerReport:
    accounts: tuple[LedgerAccount, ...]
    transactions: tuple[LedgerTransaction, ...]
    entries: tuple[JournalEntry, ...]
    balances_minor: Mapping[str, int]
    debit_totals_minor: Mapping[str, int]
    credit_totals_minor: Mapping[str, int]

    @property
    def account_count(self) -> int:
        return len(self.accounts)

    @property
    def transaction_count(self) -> int:
        return len(self.transactions)

    @property
    def entry_count(self) -> int:
        return len(self.entries)

def _read_csv(path: str, content: str, fields: tuple[str, ...]) -> list[dict[str, str]]:
    try:
        reader = csv.DictReader(io.StringIO(content, newline=""))
        if tuple(reader.fieldnames or ()) != fields:
            raise LedgerValidationError(f"{path}: CSV header does not match the canonical ledger schema.")
        rows = []
        for line_number, row in enumerate(reader, start=2):
            if None in row:
                raise LedgerValidationError(f"{path}:{line_number}: unexpected extra CSV fields.")
            rows.append({key: value or "" for key, value in row.items()})
        return rows
    except csv.Error as exc:
        raise LedgerValidationError(f"{path}: malformed CSV.") from exc


def _require_id(value: str, label: str) -> None:
    if not value or not _ID.fullmatch(value):
        raise LedgerValidationError(f"{label} must be a safe identifier.")


def _require_timestamp(value: str, label: str) -> None:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise LedgerValidationError(f"{label} must be an ISO-8601 timestamp.") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise LedgerValidationError(f"{label} must include an explicit timezone offset.")


def validate_economy_ledger(files: Mapping[str, str]) -> LedgerReport:
    """Validate a complete immutable ledger snapshot and derive account balances."""
    required_paths = (ACCOUNTS_PATH, TRANSACTIONS_PATH, JOURNAL_PATH)
    missing = [path for path in required_paths if path not in files]
    if missing:
        raise LedgerValidationError("Economy snapshot is missing: " + ", ".join(missing))

    account_rows = _read_csv(ACCOUNTS_PATH, files[ACCOUNTS_PATH], ACCOUNT_FIELDS)
    transaction_rows = _read_csv(TRANSACTIONS_PATH, files[TRANSACTIONS_PATH], TRANSACTION_FIELDS)
    journal_rows = _read_csv(JOURNAL_PATH, files[JOURNAL_PATH], JOURNAL_FIELDS)

    accounts: dict[str, LedgerAccount] = {}
    for row in account_rows:
        account_id = row["account_id"].strip()
        _require_id(account_id, "account_id")
        if account_id in accounts:
            raise LedgerValidationError(f"Duplicate account_id: {account_id}")
        owner_type = row["owner_type"].strip()
        owner_id = row["owner_id"].strip()
        currency = row["currency"].strip()
        account_type = row["account_type"].strip()
        normal_side = row["normal_side"].strip()
        status = row["status"].strip()
        if owner_type not in OWNER_TYPES or not owner_id:
            raise LedgerValidationError(f"{account_id}: invalid account owner.")
        if currency != "SRT":
            raise LedgerValidationError(f"{account_id}: only SRT is allowed in the Social Redit ledger.")
        if account_type not in ACCOUNT_NORMAL_SIDES:
            raise LedgerValidationError(f"{account_id}: unsupported account_type.")
        if normal_side != ACCOUNT_NORMAL_SIDES[account_type]:
            raise LedgerValidationError(
                f"{account_id}: {account_type} must use normal side {ACCOUNT_NORMAL_SIDES[account_type]}."
            )
        if status not in {"ACTIVE", "CLOSED"}:
            raise LedgerValidationError(f"{account_id}: unsupported account status.")
        closed_at = row["closed_at"].strip()
        if status == "ACTIVE" and closed_at:
            raise LedgerValidationError(f"{account_id}: an ACTIVE account cannot have closed_at.")
        if status == "CLOSED":
            if not closed_at:
                raise LedgerValidationError(f"{account_id}: a CLOSED account requires closed_at.")
            _require_timestamp(closed_at, f"{account_id}.closed_at")
        accounts[account_id] = LedgerAccount(
            account_id, owner_type, owner_id, currency, account_type, normal_side, status, closed_at
        )

    transactions: dict[str, LedgerTransaction] = {}
    operation_ids: set[str] = set()
    for row in transaction_rows:
        transaction_id = row["transaction_id"].strip()
        operation_id = row["operation_id"].strip()
        _require_id(transaction_id, "transaction_id")
        _require_id(operation_id, "operation_id")
        if transaction_id in transactions:
            raise LedgerValidationError(f"Duplicate transaction_id: {transaction_id}")
        if operation_id in operation_ids:
            raise LedgerValidationError(f"operation_id reused in economy ledger: {operation_id}")
        operation_ids.add(operation_id)
        actor_id = row["actor_id"].strip()
        transaction_type = row["transaction_type"].strip()
        status = row["status"].strip()
        reference = row["reference"].strip()
        if not actor_id or not reference:
            raise LedgerValidationError(f"{transaction_id}: actor_id and reference are required.")
        if transaction_type not in TRANSACTION_TYPES:
            raise LedgerValidationError(
                f"{transaction_id}: unsupported transaction type; SRT issuance is not a normal ledger transaction."
            )
        if status != "POSTED":
            raise LedgerValidationError(f"{transaction_id}: only immutable POSTED transactions are supported.")
        _require_timestamp(row["timestamp"].strip(), f"{transaction_id}.timestamp")
        transactions[transaction_id] = LedgerTransaction(
            transaction_id=transaction_id,
            operation_id=operation_id,
            actor_id=actor_id,
            timestamp=row["timestamp"].strip(),
            transaction_type=transaction_type,
            status=status,
            reference=reference,
            description=row["description"].strip(),
            reverses_transaction_id=row["reverses_transaction_id"].strip(),
        )

    reversed_transactions: set[str] = set()
    for transaction in transactions.values():
        reference = transaction.reverses_transaction_id
        if transaction.transaction_type == "REVERSAL":
            if not reference or reference not in transactions:
                raise LedgerValidationError(
                    f"{transaction.transaction_id}: REVERSAL must reference an existing transaction."
                )
            if reference == transaction.transaction_id:
                raise LedgerValidationError("A transaction cannot reverse itself.")
            original = transactions[reference]
            if original.transaction_type == "REVERSAL":
                raise LedgerValidationError("A reversal cannot reverse another reversal.")
            if reference in reversed_transactions:
                raise LedgerValidationError(f"{reference}: transaction has already been reversed.")
            original_time = datetime.fromisoformat(original.timestamp.replace("Z", "+00:00"))
            reversal_time = datetime.fromisoformat(transaction.timestamp.replace("Z", "+00:00"))
            if reversal_time <= original_time:
                raise LedgerValidationError("A reversal must be timestamped after the original transaction.")
            reversed_transactions.add(reference)
        elif reference:
            raise LedgerValidationError(
                f"{transaction.transaction_id}: reverses_transaction_id is only valid for REVERSAL."
            )

    entries: list[JournalEntry] = []
    entry_ids: set[str] = set()
    grouped: dict[str, list[JournalEntry]] = defaultdict(list)
    for row in journal_rows:
        entry_id = row["entry_id"].strip()
        transaction_id = row["transaction_id"].strip()
        account_id = row["account_id"].strip()
        side = row["side"].strip()
        _require_id(entry_id, "entry_id")
        if entry_id in entry_ids:
            raise LedgerValidationError(f"Duplicate journal entry_id: {entry_id}")
        entry_ids.add(entry_id)
        if transaction_id not in transactions:
            raise LedgerValidationError(f"{entry_id}: unknown transaction_id {transaction_id}.")
        account = accounts.get(account_id)
        if account is None:
            raise LedgerValidationError(f"{entry_id}: unknown account_id {account_id}.")
        if account.status == "CLOSED":
            account_closed_at = datetime.fromisoformat(account.closed_at.replace("Z", "+00:00"))
            transaction_time = datetime.fromisoformat(
                transactions[transaction_id].timestamp.replace("Z", "+00:00")
            )
            if transaction_time > account_closed_at:
                raise LedgerValidationError(
                    f"{entry_id}: transaction is later than account {account_id} closure."
                )
        if account.currency != "SRT":
            raise LedgerValidationError(f"{entry_id}: mixed-currency postings are not supported.")
        if side not in {"DEBIT", "CREDIT"}:
            raise LedgerValidationError(f"{entry_id}: side must be DEBIT or CREDIT.")
        try:
            raw_amount = row["amount_minor"].strip()
            if not re.fullmatch(r"[0-9]+", raw_amount):
                raise ValueError
            amount = int(raw_amount)
        except ValueError as exc:
            raise LedgerValidationError(f"{entry_id}: amount_minor must be a positive whole number.") from exc
        if amount <= 0:
            raise LedgerValidationError(f"{entry_id}: amount_minor must be greater than zero.")
        entry = JournalEntry(entry_id, transaction_id, account_id, side, amount)
        entries.append(entry)
        grouped[transaction_id].append(entry)

    debit_totals: dict[str, int] = defaultdict(int)
    credit_totals: dict[str, int] = defaultdict(int)
    account_debits: dict[str, int] = defaultdict(int)
    account_credits: dict[str, int] = defaultdict(int)

    for transaction_id, transaction in transactions.items():
        lines = grouped.get(transaction_id, [])
        if transaction.transaction_type == "OWNER_APPROVED_ISSUANCE":
            if transaction.actor_id != "OWNER" or len(lines) != 2:
                raise LedgerValidationError(
                    f"{transaction_id}: owner-approved issuance requires exactly two journal entries and actor OWNER."
                )
            debit_lines = [entry for entry in lines if entry.side == "DEBIT"]
            credit_lines = [entry for entry in lines if entry.side == "CREDIT"]
            if len(debit_lines) != 1 or len(credit_lines) != 1:
                raise LedgerValidationError(
                    f"{transaction_id}: owner-approved issuance must debit one beneficiary and credit circulation."
                )
            beneficiary = accounts[debit_lines[0].account_id]
            circulation = accounts[credit_lines[0].account_id]
            if beneficiary.account_type != "ASSET":
                raise LedgerValidationError(
                    f"{transaction_id}: issuance beneficiary must be an ASSET account."
                )
            if (
                circulation.account_id != "SRT-CIRCULATION"
                or circulation.owner_type != "BANK"
                or circulation.owner_id != "CENTRAL_BANK"
                or circulation.account_type != "LIABILITY"
                or circulation.normal_side != "CREDIT"
            ):
                raise LedgerValidationError(
                    f"{transaction_id}: issuance must credit the canonical central-bank circulation liability account."
                )
            if debit_lines[0].amount_minor != credit_lines[0].amount_minor:
                raise LedgerValidationError(
                    f"{transaction_id}: issuance beneficiary and circulation amounts must match."
                )
    for transaction_id, transaction in transactions.items():
        lines = grouped.get(transaction_id, [])
        if transaction.transaction_type == "BANK_CAPITAL_CONTRIBUTION":
            if transaction.actor_id != "OWNER" or len(lines) != 4:
                raise LedgerValidationError(
                    f"{transaction_id}: bank capital contribution requires four journal entries and actor OWNER."
                )
            bank_cash_debits = [
                entry for entry in lines
                if entry.side == "DEBIT"
                and accounts[entry.account_id].owner_type == "BANK"
                and accounts[entry.account_id].account_type == "ASSET"
            ]
            bank_equity_credits = [
                entry for entry in lines
                if entry.side == "CREDIT"
                and accounts[entry.account_id].owner_type == "BANK"
                and accounts[entry.account_id].account_type == "EQUITY"
            ]
            investor_cash_credits = [
                entry for entry in lines
                if entry.side == "CREDIT"
                and accounts[entry.account_id].owner_type in {"AGENT", "ORGANIZATION", "GOVERNMENT"}
                and accounts[entry.account_id].account_type == "ASSET"
            ]
            investor_investment_debits = [
                entry for entry in lines
                if entry.side == "DEBIT"
                and accounts[entry.account_id].owner_type in {"AGENT", "ORGANIZATION", "GOVERNMENT"}
                and accounts[entry.account_id].account_type == "ASSET"
            ]
            if (
                len(bank_cash_debits) != 1
                or len(bank_equity_credits) != 1
                or len(investor_cash_credits) != 1
                or len(investor_investment_debits) != 1
            ):
                raise LedgerValidationError(
                    f"{transaction_id}: capital contribution must debit bank cash and investor investment, then credit investor cash and bank equity."
                )
            bank_id = accounts[bank_cash_debits[0].account_id].owner_id
            investor = accounts[investor_cash_credits[0].account_id]
            investment = accounts[investor_investment_debits[0].account_id]
            if (
                accounts[bank_equity_credits[0].account_id].owner_id != bank_id
                or investment.owner_type != investor.owner_type
                or investment.owner_id != investor.owner_id
                or bank_cash_debits[0].account_id == bank_equity_credits[0].account_id
                or investor_cash_credits[0].account_id == investor_investment_debits[0].account_id
            ):
                raise LedgerValidationError(
                    f"{transaction_id}: capital contribution bank and investor account ownership does not match."
                )
            if len({entry.account_id for entry in lines}) != 4 or len({
                entry.amount_minor for entry in lines
            }) != 1:
                raise LedgerValidationError(
                    f"{transaction_id}: capital contribution requires four distinct accounts and one matching amount."
                )

        if transaction.transaction_type in {"BANK_DEPOSIT", "BANK_WITHDRAWAL"}:
            if transaction.actor_id != "OWNER" or len(lines) != 4:
                raise LedgerValidationError(
                    f"{transaction_id}: bank deposit/withdrawal requires four journal entries and actor OWNER."
                )
            bank_cash_debits = [
                entry for entry in lines
                if entry.side == "DEBIT"
                and accounts[entry.account_id].owner_type == "BANK"
                and accounts[entry.account_id].account_type == "ASSET"
            ]
            bank_cash_credits = [
                entry for entry in lines
                if entry.side == "CREDIT"
                and accounts[entry.account_id].owner_type == "BANK"
                and accounts[entry.account_id].account_type == "ASSET"
            ]
            bank_liability_credits = [
                entry for entry in lines
                if entry.side == "CREDIT"
                and accounts[entry.account_id].owner_type == "BANK"
                and accounts[entry.account_id].account_type == "LIABILITY"
            ]
            bank_liability_debits = [
                entry for entry in lines
                if entry.side == "DEBIT"
                and accounts[entry.account_id].owner_type == "BANK"
                and accounts[entry.account_id].account_type == "LIABILITY"
            ]
            customer_cash_credits = [
                entry for entry in lines
                if entry.side == "CREDIT"
                and accounts[entry.account_id].owner_type in {"AGENT", "ORGANIZATION"}
                and accounts[entry.account_id].account_type == "ASSET"
            ]
            customer_cash_debits = [
                entry for entry in lines
                if entry.side == "DEBIT"
                and accounts[entry.account_id].owner_type in {"AGENT", "ORGANIZATION"}
                and accounts[entry.account_id].account_type == "ASSET"
            ]
            customer_deposit_debits = [
                entry for entry in lines
                if entry.side == "DEBIT"
                and accounts[entry.account_id].owner_type in {"AGENT", "ORGANIZATION"}
                and accounts[entry.account_id].account_type == "ASSET"
            ]
            customer_deposit_credits = [
                entry for entry in lines
                if entry.side == "CREDIT"
                and accounts[entry.account_id].owner_type in {"AGENT", "ORGANIZATION"}
                and accounts[entry.account_id].account_type == "ASSET"
            ]
            if transaction.transaction_type == "BANK_DEPOSIT":
                if (
                    len(bank_cash_debits) != 1
                    or len(bank_liability_credits) != 1
                    or len(customer_cash_credits) != 1
                    or len(customer_deposit_debits) != 1
                ):
                    raise LedgerValidationError(
                        f"{transaction_id}: bank deposit must debit bank cash and customer deposit asset, then credit customer cash and bank deposit liability."
                    )
                entries_by_role = [
                    bank_cash_debits[0],
                    bank_liability_credits[0],
                    customer_cash_credits[0],
                    customer_deposit_debits[0],
                ]
            else:
                if (
                    len(bank_cash_credits) != 1
                    or len(bank_liability_debits) != 1
                    or len(customer_cash_debits) != 1
                    or len(customer_deposit_credits) != 1
                ):
                    raise LedgerValidationError(
                        f"{transaction_id}: bank withdrawal must debit customer cash and bank deposit liability, then credit bank cash and customer deposit asset."
                    )
                entries_by_role = [
                    bank_cash_credits[0],
                    bank_liability_debits[0],
                    customer_cash_debits[0],
                    customer_deposit_credits[0],
                ]
            bank_owner_ids = {
                accounts[entry.account_id].owner_id
                for entry in entries_by_role
                if accounts[entry.account_id].owner_type == "BANK"
            }
            customer_owners = {
                (
                    accounts[entry.account_id].owner_type,
                    accounts[entry.account_id].owner_id,
                )
                for entry in entries_by_role
                if accounts[entry.account_id].owner_type in {"AGENT", "ORGANIZATION"}
            }
            if len(bank_owner_ids) != 1 or len(customer_owners) != 1:
                raise LedgerValidationError(
                    f"{transaction_id}: bank deposit/withdrawal entries must belong to one bank and one customer."
                )
            if len({entry.account_id for entry in entries_by_role}) != 4:
                raise LedgerValidationError(
                    f"{transaction_id}: bank deposit/withdrawal requires four distinct accounts."
                )
            if len({entry.amount_minor for entry in entries_by_role}) != 1:
                raise LedgerValidationError(
                    f"{transaction_id}: all four deposit/withdrawal entries must have the same amount."
                )

        if transaction.transaction_type == "LOAN_DISBURSEMENT":
            if transaction.actor_id != "OWNER" or len(lines) != 4:
                raise LedgerValidationError(
                    f"{transaction_id}: loan disbursement requires exactly four journal entries and actor OWNER."
                )
            debit_lines = [entry for entry in lines if entry.side == "DEBIT"]
            credit_lines = [entry for entry in lines if entry.side == "CREDIT"]
            if len(debit_lines) != 2 or len(credit_lines) != 2:
                raise LedgerValidationError(
                    f"{transaction_id}: loan disbursement requires two debits and two credits."
                )
            bank_debits = [
                entry for entry in debit_lines
                if accounts[entry.account_id].owner_type == "BANK"
                and accounts[entry.account_id].account_type == "ASSET"
            ]
            borrower_debits = [
                entry for entry in debit_lines
                if accounts[entry.account_id].owner_type in {"AGENT", "ORGANIZATION"}
                and accounts[entry.account_id].account_type == "ASSET"
            ]
            bank_credits = [
                entry for entry in credit_lines
                if accounts[entry.account_id].owner_type == "BANK"
                and accounts[entry.account_id].account_type == "ASSET"
            ]
            borrower_credits = [
                entry for entry in credit_lines
                if accounts[entry.account_id].owner_type in {"AGENT", "ORGANIZATION"}
                and accounts[entry.account_id].account_type == "LIABILITY"
            ]
            if (
                len(bank_debits) != 1
                or len(borrower_debits) != 1
                or len(bank_credits) != 1
                or len(borrower_credits) != 1
            ):
                raise LedgerValidationError(
                    f"{transaction_id}: loan disbursement must debit borrower cash and bank loan portfolio, then credit bank cash and borrower loan payable."
                )
            bank_id = accounts[bank_debits[0].account_id].owner_id
            borrower = accounts[borrower_debits[0].account_id]
            payable = accounts[borrower_credits[0].account_id]
            if (
                accounts[bank_credits[0].account_id].owner_id != bank_id
                or borrower.owner_type != payable.owner_type
                or borrower.owner_id != payable.owner_id
                or bank_debits[0].account_id == bank_credits[0].account_id
                or borrower_debits[0].account_id == borrower_credits[0].account_id
            ):
                raise LedgerValidationError(
                    f"{transaction_id}: loan disbursement bank and borrower account ownership does not match."
                )
            amounts = {entry.amount_minor for entry in lines}
            if len(amounts) != 1:
                raise LedgerValidationError(
                    f"{transaction_id}: all four loan disbursement entries must equal the principal."
                )

        if transaction.transaction_type == "LOAN_REPAYMENT":
            if transaction.actor_id != "OWNER" or len(lines) not in {4, 6}:
                raise LedgerValidationError(
                    f"{transaction_id}: loan repayment requires four or six journal entries and actor OWNER."
                )
            bank_cash_debits = [
                entry for entry in lines
                if entry.side == "DEBIT"
                and accounts[entry.account_id].owner_type == "BANK"
                and accounts[entry.account_id].account_type == "ASSET"
            ]
            borrower_cash_credits = [
                entry for entry in lines
                if entry.side == "CREDIT"
                and accounts[entry.account_id].owner_type in {"AGENT", "ORGANIZATION"}
                and accounts[entry.account_id].account_type == "ASSET"
            ]
            borrower_liability_debits = [
                entry for entry in lines
                if entry.side == "DEBIT"
                and accounts[entry.account_id].owner_type in {"AGENT", "ORGANIZATION"}
                and accounts[entry.account_id].account_type == "LIABILITY"
            ]
            bank_loan_credits = [
                entry for entry in lines
                if entry.side == "CREDIT"
                and accounts[entry.account_id].owner_type == "BANK"
                and accounts[entry.account_id].account_type == "ASSET"
            ]
            borrower_expense_debits = [
                entry for entry in lines
                if entry.side == "DEBIT"
                and accounts[entry.account_id].owner_type in {"AGENT", "ORGANIZATION"}
                and accounts[entry.account_id].account_type == "EXPENSE"
            ]
            bank_revenue_credits = [
                entry for entry in lines
                if entry.side == "CREDIT"
                and accounts[entry.account_id].owner_type == "BANK"
                and accounts[entry.account_id].account_type == "REVENUE"
            ]
            if len(bank_cash_debits) != 1 or len(borrower_cash_credits) != 1:
                raise LedgerValidationError(
                    f"{transaction_id}: loan repayment must debit bank cash and credit borrower cash exactly once."
                )
            if len(bank_loan_credits) != len(borrower_liability_debits) or len(bank_loan_credits) > 1:
                raise LedgerValidationError(
                    f"{transaction_id}: loan principal repayment must reduce one bank loan asset and one borrower loan liability."
                )
            if len(bank_revenue_credits) != len(borrower_expense_debits) or len(bank_revenue_credits) > 1:
                raise LedgerValidationError(
                    f"{transaction_id}: loan interest repayment must match one bank revenue credit with one borrower expense debit."
                )
            expected_line_count = (
                2
                + 2 * len(bank_loan_credits)
                + 2 * len(bank_revenue_credits)
            )
            if len(lines) != expected_line_count:
                raise LedgerValidationError(
                    f"{transaction_id}: loan repayment contains unexpected journal entry types."
                )
            bank_id = accounts[bank_cash_debits[0].account_id].owner_id
            borrower = accounts[borrower_cash_credits[0].account_id]
            if accounts[bank_cash_debits[0].account_id].owner_id != bank_id:
                raise LedgerValidationError(f"{transaction_id}: invalid bank cash owner.")
            if len(bank_loan_credits) == 1:
                if (
                    accounts[bank_loan_credits[0].account_id].owner_id != bank_id
                    or accounts[borrower_liability_debits[0].account_id].owner_type != borrower.owner_type
                    or accounts[borrower_liability_debits[0].account_id].owner_id != borrower.owner_id
                    or bank_loan_credits[0].amount_minor != borrower_liability_debits[0].amount_minor
                ):
                    raise LedgerValidationError(
                        f"{transaction_id}: principal repayment entries do not match the bank and borrower loan accounts."
                    )
            if len(bank_revenue_credits) == 1:
                if (
                    accounts[bank_revenue_credits[0].account_id].owner_id != bank_id
                    or accounts[borrower_expense_debits[0].account_id].owner_type != borrower.owner_type
                    or accounts[borrower_expense_debits[0].account_id].owner_id != borrower.owner_id
                    or bank_revenue_credits[0].amount_minor != borrower_expense_debits[0].amount_minor
                ):
                    raise LedgerValidationError(
                        f"{transaction_id}: interest repayment entries do not match the bank and borrower interest accounts."
                    )
            if bank_cash_debits[0].amount_minor != borrower_cash_credits[0].amount_minor:
                raise LedgerValidationError(
                    f"{transaction_id}: loan repayment cash debit and credit amounts must match."
                )
            if (
                bank_loan_credits
                and bank_cash_debits[0].account_id == bank_loan_credits[0].account_id
            ):
                raise LedgerValidationError(
                    f"{transaction_id}: bank cash and loan portfolio accounts must be different."
                )

        if transaction.transaction_type == "PUBLIC_EXPENDITURE":
            if transaction.actor_id != "OWNER" or len(lines) != 2:
                raise LedgerValidationError(
                    f"{transaction_id}: public expenditure requires exactly two journal entries and actor OWNER."
                )
            debit_lines = [entry for entry in lines if entry.side == "DEBIT"]
            credit_lines = [entry for entry in lines if entry.side == "CREDIT"]
            if len(debit_lines) != 1 or len(credit_lines) != 1:
                raise LedgerValidationError(
                    f"{transaction_id}: public expenditure must debit one supplier/agent account and credit one government budget account."
                )
            recipient = accounts[debit_lines[0].account_id]
            budget = accounts[credit_lines[0].account_id]
            if (
                recipient.owner_type not in {"AGENT", "ORGANIZATION"}
                or recipient.account_type != "ASSET"
                or budget.owner_type != "GOVERNMENT"
                or budget.account_type != "ASSET"
            ):
                raise LedgerValidationError(
                    f"{transaction_id}: public expenditure must pay an AGENT or ORGANIZATION ASSET account from a GOVERNMENT ASSET budget account."
                )
            if debit_lines[0].amount_minor != credit_lines[0].amount_minor:
                raise LedgerValidationError(
                    f"{transaction_id}: public expenditure recipient and budget amounts must match."
                )

        if transaction.transaction_type == "DEVELOPMENT_REWARD":
            if transaction.actor_id != "OWNER" or len(lines) != 2:
                raise LedgerValidationError(
                    f"{transaction_id}: development reward requires exactly two journal entries and actor OWNER."
                )
            debit_lines = [entry for entry in lines if entry.side == "DEBIT"]
            credit_lines = [entry for entry in lines if entry.side == "CREDIT"]
            if len(debit_lines) != 1 or len(credit_lines) != 1:
                raise LedgerValidationError(
                    f"{transaction_id}: development reward must debit one agent account and credit one budget account."
                )
            recipient = accounts[debit_lines[0].account_id]
            budget = accounts[credit_lines[0].account_id]
            if (
                recipient.owner_type != "AGENT"
                or recipient.account_type != "ASSET"
                or budget.owner_type not in {"ORGANIZATION", "GOVERNMENT", "SYSTEM"}
                or budget.account_type != "ASSET"
            ):
                raise LedgerValidationError(
                    f"{transaction_id}: development reward must pay an AGENT ASSET account from an organizational budget ASSET account."
                )
            if debit_lines[0].amount_minor != credit_lines[0].amount_minor:
                raise LedgerValidationError(
                    f"{transaction_id}: reward recipient and budget amounts must match."
                )

        if len(lines) < 2:
            raise LedgerValidationError(f"{transaction_id}: a posted transaction needs at least two journal entries.")
        debit = sum(entry.amount_minor for entry in lines if entry.side == "DEBIT")
        credit = sum(entry.amount_minor for entry in lines if entry.side == "CREDIT")
        if debit <= 0 or credit <= 0 or debit != credit:
            raise LedgerValidationError(
                f"{transaction_id}: debits and credits must be present and balance exactly."
            )
        debit_totals[transaction_id] = debit
        credit_totals[transaction_id] = credit
        for entry in lines:
            if entry.side == "DEBIT":
                account_debits[entry.account_id] += entry.amount_minor
            else:
                account_credits[entry.account_id] += entry.amount_minor

    for transaction in transactions.values():
        if transaction.transaction_type != "REVERSAL":
            continue
        original_entries = grouped[transaction.reverses_transaction_id]
        reversal_entries = grouped.get(transaction.transaction_id, [])
        expected = sorted(
            (
                entry.account_id,
                "CREDIT" if entry.side == "DEBIT" else "DEBIT",
                entry.amount_minor,
            )
            for entry in original_entries
        )
        actual = sorted(
            (entry.account_id, entry.side, entry.amount_minor)
            for entry in reversal_entries
        )
        if actual != expected:
            raise LedgerValidationError(
                f"{transaction.transaction_id}: reversal postings must exactly invert the original transaction."
            )

    running_balances = {account_id: 0 for account_id in accounts}
    ordered_transactions = sorted(
        transactions.values(),
        key=lambda item: (
            datetime.fromisoformat(item.timestamp.replace("Z", "+00:00")),
            item.transaction_id,
        ),
    )
    for transaction in ordered_transactions:
        account_deltas: dict[str, int] = defaultdict(int)
        for entry in grouped[transaction.transaction_id]:
            account = accounts[entry.account_id]
            sign = 1 if entry.side == account.normal_side else -1
            account_deltas[entry.account_id] += sign * entry.amount_minor
        for account_id, delta in account_deltas.items():
            resulting_balance = running_balances[account_id] + delta
            if resulting_balance < 0:
                raise LedgerValidationError(
                    f"{transaction.transaction_id}: posting would overdraw account {account_id}; overdrafts are disabled."
                )
            running_balances[account_id] = resulting_balance

    balances = running_balances
    for account_id, account in accounts.items():
        if account.status == "CLOSED" and balances[account_id] != 0:
            raise LedgerValidationError(
                f"{account_id}: a closed account must have a zero final balance."
            )

    return LedgerReport(
        accounts=tuple(accounts.values()),
        transactions=tuple(transactions.values()),
        entries=tuple(entries),
        balances_minor=MappingProxyType(balances),
        debit_totals_minor=MappingProxyType(dict(debit_totals)),
        credit_totals_minor=MappingProxyType(dict(credit_totals)),
    )
