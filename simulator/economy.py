from __future__ import annotations

import csv
import hashlib
import hmac
import io
import json
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from agent_manager_v2.economy_ledger import (
    ACCOUNTS_PATH,
    ACCOUNT_FIELDS,
    ACCOUNT_NORMAL_SIDES,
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
CIRCULATION_ACCOUNT_ID = "SRT-CIRCULATION"
_PUBLIC_EXPENDITURE_CATEGORIES = {
    "PROCUREMENT",
    "INFRASTRUCTURE",
    "EDUCATION",
    "HEALTH",
    "TRANSPORT",
    "ADMINISTRATION",
    "WELFARE",
    "MAINTENANCE",
    "OTHER",
}


def _require_text(value: str, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise EconomyError(f"{label} must be a non-empty string.")
    return value.strip()


def _require_amount(amount_minor: int) -> int:
    if isinstance(amount_minor, bool) or not isinstance(amount_minor, int) or amount_minor <= 0:
        raise EconomyError("amount_minor must be a positive whole number of SRT minor units.")
    return amount_minor


def _issuance_operation_id(request_id: str) -> str:
    digest = hashlib.sha256(request_id.encode("utf-8")).hexdigest()[:32]
    return f"ISS-{digest}"


def _issuance_approval_phrase(request: dict[str, Any]) -> str:
    return (
        f"APPROVE SRT ISSUANCE {request['request_id']} "
        f"{request['amount_minor']} {request['beneficiary_account_id']}"
    )


def _issuance_execution_phrase(request_id: str) -> str:
    return f"EXECUTE APPROVED SRT ISSUANCE {request_id}"


def _reward_contract_id(work_item_id: str) -> str:
    digest = hashlib.sha256(work_item_id.encode("utf-8")).hexdigest()[:24]
    return f"RWD-{digest}"


def _reward_operation_id(contract_id: str) -> str:
    digest = hashlib.sha256(contract_id.encode("utf-8")).hexdigest()[:32]
    return f"REWARD-{digest}"


def _sale_operation_id(order_id: str) -> str:
    digest = hashlib.sha256(order_id.encode("utf-8")).hexdigest()[:32]
    return f"SALE-{digest}"


def _tax_operation_id(policy_id: str, sale_event_id: str) -> str:
    digest = hashlib.sha256(f"{policy_id}:{sale_event_id}".encode("utf-8")).hexdigest()[:32]
    return f"TAX-{digest}"


def _public_expenditure_operation_id(contract_id: str) -> str:
    digest = hashlib.sha256(contract_id.encode("utf-8")).hexdigest()[:32]
    return f"PUBEXP-{digest}"


def _loan_operation_id(loan_id: str, action: str) -> str:
    digest = hashlib.sha256(f"{loan_id}:{action}".encode("utf-8")).hexdigest()[:32]
    return f"LOAN-{digest}"


def _loan_payment_operation_id(loan_id: str, payment_number: int) -> str:
    digest = hashlib.sha256(f"{loan_id}:PAYMENT:{payment_number}".encode("utf-8")).hexdigest()[:32]
    return f"LOANPAY-{digest}"


def _bank_deposit_operation_id(
    deposit_account_id: str,
    action: str,
    payment_reference: str,
) -> str:
    digest = hashlib.sha256(
        f"{deposit_account_id}:{action}:{payment_reference}".encode("utf-8")
    ).hexdigest()[:32]
    return f"BANKDEP-{digest}"


def _bank_capital_operation_id(
    capital_account_id: str,
    contribution_reference: str,
) -> str:
    digest = hashlib.sha256(
        f"{capital_account_id}:{contribution_reference}".encode("utf-8")
    ).hexdigest()[:32]
    return f"BANKCAP-{digest}"


def _parse_utc_timestamp(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError) as exc:
        raise EconomyError("Loan timestamps must be valid ISO-8601 values.") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise EconomyError("Loan timestamps must include a timezone.")
    return parsed.astimezone(timezone.utc)


def _loan_interest_minor(
    principal_minor: int,
    annual_rate_bps: int,
    start_at: str,
    end_at: str,
) -> int:
    if type(principal_minor) is not int or principal_minor < 0:
        raise EconomyError("Loan principal must be a non-negative integer.")
    if type(annual_rate_bps) is not int or not 0 <= annual_rate_bps <= 10000:
        raise EconomyError("Annual loan rate must be between 0 and 10000 basis points.")
    start = _parse_utc_timestamp(start_at)
    end = _parse_utc_timestamp(end_at)
    elapsed_seconds = max(0, int((end - start).total_seconds() + 0.5))
    return (
        principal_minor
        * annual_rate_bps
        * elapsed_seconds
        // (10000 * 365 * 24 * 60 * 60)
    )


def _sales_tax_amount_minor(tax_base_minor: int, rate_bps: int) -> int:
    if type(tax_base_minor) is not int or tax_base_minor < 0:
        raise EconomyError("Sales tax base must be a non-negative integer.")
    if type(rate_bps) is not int or not 0 <= rate_bps <= 10000:
        raise EconomyError("Sales tax rate must be between 0 and 10000 basis points.")
    return tax_base_minor * rate_bps // 10000


def _sales_tax_policy_for_sale(
    policies: dict[str, dict[str, Any]],
    sale: dict[str, Any],
) -> dict[str, Any] | None:
    eligible = [
        policy for policy in policies.values()
        if policy["event_sequence"] < sale["event_sequence"]
    ]
    if not eligible:
        return None
    return max(eligible, key=lambda policy: policy["event_sequence"])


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


def _financial_account_identifier(account_type: str, owner_type: str, owner_id: str) -> str:
    role = str(account_type).strip().upper()
    prefixes = {
        "EXPENSE": "FIN-EXP",
        "REVENUE": "FIN-REV",
        "LIABILITY": "FIN-LIAB",
    }
    prefix = prefixes.get(role)
    if prefix is None:
        raise EconomyError("Financial account identifiers support EXPENSE, REVENUE or LIABILITY.")
    identity = f"{role}:{str(owner_type).strip().upper()}:{owner_id}"
    digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:24].upper()
    return f"{prefix}-{digest}"


def _format_srt(amount_minor: int) -> str:
    return f"{amount_minor // 100}.{amount_minor % 100:02d}"


def _next_transaction_timestamp(
    simulation_time: datetime,
    transactions: list[dict[str, str]],
) -> str:
    target = simulation_time.astimezone(timezone.utc)
    latest = None
    for transaction in transactions:
        raw = transaction.get("timestamp", "")
        try:
            timestamp = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except (TypeError, ValueError):
            continue
        if timestamp.tzinfo is None or timestamp.utcoffset() is None:
            continue
        timestamp = timestamp.astimezone(timezone.utc)
        if latest is None or timestamp > latest:
            latest = timestamp
    if latest is not None and target <= latest:
        target = latest + timedelta(microseconds=1)
    return utc_iso(target)


class EconomySimulator:
    """Sandbox-only SRT ledger with internal transfers and owner-approved issuance.

    Proposals and approvals never change balances. Issuance is a separate, explicit
    owner operation and credits the central-bank circulation liability account.
    """

    def __init__(
        self,
        engine: SimulationEngine,
        *,
        eager_load: bool = True,
    ):
        if not isinstance(engine, SimulationEngine):
            raise EconomyError("EconomySimulator requires a SimulationEngine.")
        if not engine.sandbox:
            raise EconomyError("The economy ledger is restricted to the isolated sandbox.")
        self.engine = engine
        if eager_load:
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
        issuance_requests: dict[str, dict[str, Any]] = {}
        issuance_approvals: dict[str, dict[str, Any]] = {}
        issuance_executions: set[str] = set()
        reward_contracts: dict[str, dict[str, Any]] = {}
        reward_waiting: set[str] = set()
        reward_paid: set[str] = set()
        work_items: dict[str, dict[str, Any]] = {}
        accepted_work_events: dict[str, dict[str, Any]] = {}
        product_prices: dict[str, dict[str, Any]] = {}
        customer_orders: dict[str, dict[str, Any]] = {}
        settled_customer_orders: set[str] = set()
        market_sales: list[dict[str, Any]] = []
        sales_tax_policies: dict[str, dict[str, Any]] = {}
        sales_tax_collections: dict[str, dict[str, Any]] = {}
        public_expenditure_contracts: dict[str, dict[str, Any]] = {}
        bank_loans: dict[str, dict[str, Any]] = {}
        bank_deposit_accounts: dict[str, dict[str, Any]] = {}
        bank_capital_accounts: dict[str, dict[str, Any]] = {}

        for event_sequence, event in enumerate(self.engine.state["domain_events"], start=1):
            event_type = event["event_type"]
            payload = event["payload"]

            if event_type == "company.customer_order_created":
                order = payload.get("order")
                if not isinstance(order, dict):
                    raise EconomyError("Stored customer order has an invalid payload.")
                order_id = _require_identifier(order.get("order_id"), "order_id")
                if order_id in customer_orders:
                    raise EconomyError(f"Duplicate customer order: {order_id}")
                customer_orders[order_id] = {
                    "order_id": order_id,
                    "product_id": _require_identifier(order.get("product_id"), "product_id"),
                    "organization_id": _require_identifier(order.get("organization_id"), "organization_id"),
                    "quantity": order.get("quantity"),
                    "buyer": str(order.get("buyer", "")),
                    "buyer_account_id": order.get("buyer_account_id"),
                    "buyer_owner_type": order.get("buyer_owner_type"),
                    "buyer_owner_id": order.get("buyer_owner_id"),
                    "seller_account_id": order.get("seller_account_id"),
                    "unit_price_minor": order.get("unit_price_minor"),
                    "total_price_minor": order.get("total_price_minor"),
                    "currency": order.get("currency"),
                    "status": "REQUESTED",
                }
                for field in ("buyer_expense_account_id", "seller_revenue_account_id"):
                    if order.get(field) is not None:
                        customer_orders[order_id][field] = _require_identifier(
                            order.get(field), field,
                        )
                if "buyer_account_id" in order:
                    price = product_prices.get(order["product_id"])
                    if price is None:
                        raise EconomyError("A priced customer order requires an active SRT product price.")
                    expected_total = price["unit_price_minor"] * order["quantity"]
                    if (
                        order.get("seller_account_id") != price["seller_account_id"]
                        or order.get("unit_price_minor") != price["unit_price_minor"]
                        or order.get("total_price_minor") != expected_total
                        or order.get("currency") != "SRT"
                    ):
                        raise EconomyError("Customer order price snapshot does not match the active product price.")
                    has_expense_account = bool(order.get("buyer_expense_account_id"))
                    has_revenue_account = bool(order.get("seller_revenue_account_id"))
                    if has_expense_account != has_revenue_account:
                        raise EconomyError("Priced customer orders must configure both expense and revenue accounts.")
                    if has_expense_account:
                        buyer_expense = next(
                            (item for item in accounts
                             if item["account_id"] == order["buyer_expense_account_id"]),
                            None,
                        )
                        seller_revenue = next(
                            (item for item in accounts
                             if item["account_id"] == order["seller_revenue_account_id"]),
                            None,
                        )
                        if buyer_expense is None or (
                            buyer_expense["owner_type"] != order.get("buyer_owner_type")
                            or buyer_expense["owner_id"] != order.get("buyer_owner_id")
                            or buyer_expense["account_type"] != "EXPENSE"
                            or buyer_expense["currency"] != "SRT"
                            or buyer_expense["status"] != "ACTIVE"
                        ):
                            raise EconomyError("Customer purchase expense account must be an active SRT expense account owned by the buyer.")
                        if seller_revenue is None or (
                            seller_revenue["owner_type"] != "ORGANIZATION"
                            or seller_revenue["owner_id"] != order["organization_id"]
                            or seller_revenue["account_type"] != "REVENUE"
                            or seller_revenue["currency"] != "SRT"
                            or seller_revenue["status"] != "ACTIVE"
                        ):
                            raise EconomyError("Customer sale revenue account must be an active SRT revenue account owned by the seller organization.")
                        priced_revenue_id = price.get("seller_revenue_account_id")
                        if priced_revenue_id and priced_revenue_id != order["seller_revenue_account_id"]:
                            raise EconomyError("Customer order revenue account does not match the active product price configuration.")
            elif event_type == "company.customer_order_accepted":
                order = customer_orders.get(payload.get("order_id"))
                if order is not None:
                    if order["status"] != "REQUESTED":
                        raise EconomyError("Only a REQUESTED customer order can be accepted.")
                    order["status"] = "ACCEPTED"
            elif event_type == "company.customer_order_cancelled":
                order = customer_orders.get(payload.get("order_id"))
                if order is not None:
                    if order["status"] not in {"REQUESTED", "ACCEPTED"}:
                        raise EconomyError("Only a requested or accepted customer order can be cancelled.")
                    order["status"] = "CANCELLED"
            elif event_type == "company.customer_order_delivered":
                order = customer_orders.get(payload.get("order_id"))
                if order is not None:
                    if order.get("buyer_account_id"):
                        raise EconomyError("A priced customer order must settle SRT at delivery.")
                    order["status"] = "DELIVERED"
            elif event_type in {
                "company.customer_order_settled",
                "company.intercompany.shipment_delivered",
                "company.transport.intercompany_shipment_arrived",
            } and isinstance(payload.get("settlement"), dict):
                self._verify_owner_payload_signature(event_type, payload)
                settlement = payload.get("settlement")
                transaction = payload.get("transaction")
                posted_entries = payload.get("entries")
                if not isinstance(settlement, dict) or not isinstance(transaction, dict) or not isinstance(posted_entries, list):
                    raise EconomyError("Customer sale settlement has an invalid payload.")
                order_id = _require_identifier(settlement.get("order_id"), "order_id")
                order = customer_orders.get(order_id)
                if order is None or order["status"] != "ACCEPTED":
                    raise EconomyError("Only an accepted customer order can be settled.")
                if order_id in settled_customer_orders:
                    raise EconomyError(f"Customer order was settled more than once: {order_id}")
                required_fields = (
                    "product_id", "organization_id", "buyer_account_id",
                    "seller_account_id", "quantity", "unit_price_minor",
                    "total_price_minor", "currency",
                )
                if any(settlement.get(key) != order.get(key) for key in required_fields):
                    raise EconomyError("Sale settlement does not match the customer's frozen order terms.")
                if event_type in {
                    "company.intercompany.shipment_delivered",
                    "company.transport.intercompany_shipment_arrived",
                }:
                    buyer_organization_id = _require_identifier(
                        payload.get("organization_id"), "buyer_organization_id"
                    )
                    trade_order_id = _require_identifier(
                        payload.get("trade_order_id"), "trade_order_id"
                    )
                    shipment_id = _require_identifier(
                        payload.get("shipment_id"), "shipment_id"
                    )
                    if (
                        payload.get("order_id") != order_id
                        or payload.get("product_id") != order["product_id"]
                        or payload.get("quantity") != order["quantity"]
                        or payload.get("actor_id") != "OWNER"
                        or payload.get("status") != "DELIVERED"
                        or order.get("buyer") != buyer_organization_id
                        or order.get("buyer_owner_type") != "ORGANIZATION"
                        or order.get("buyer_owner_id") != buyer_organization_id
                    ):
                        raise EconomyError("Inter-company delivery event does not match the signed buyer, supplier and order.")
                    if settlement.get("sale_channel") != "INTERCOMPANY" or settlement.get("buyer_organization_id") != buyer_organization_id:
                        raise EconomyError("Inter-company settlement is missing its buyer organization reference.")
                if settlement.get("currency") != "SRT":
                    raise EconomyError("Only SRT customer sale settlements are supported.")
                amount = _require_amount(settlement.get("total_price_minor"))
                if (
                    type(settlement.get("quantity")) is not int
                    or settlement["quantity"] < 1
                    or type(settlement.get("unit_price_minor")) is not int
                    or settlement["unit_price_minor"] < 1
                    or settlement["unit_price_minor"] * settlement["quantity"] != amount
                ):
                    raise EconomyError("Customer sale total does not equal quantity multiplied by unit price.")
                expected_entries = [
                    (settlement["buyer_account_id"], "CREDIT", str(amount)),
                    (settlement["seller_account_id"], "DEBIT", str(amount)),
                ]
                if "buyer_expense_account_id" in order or "seller_revenue_account_id" in order:
                    if (
                        not order.get("buyer_expense_account_id")
                        or not order.get("seller_revenue_account_id")
                        or settlement.get("buyer_expense_account_id") != order["buyer_expense_account_id"]
                        or settlement.get("seller_revenue_account_id") != order["seller_revenue_account_id"]
                    ):
                        raise EconomyError("Sale accounting accounts do not match the accepted order.")
                    buyer_expense = next(
                        (item for item in accounts
                         if item["account_id"] == order["buyer_expense_account_id"]),
                        None,
                    )
                    seller_revenue = next(
                        (item for item in accounts
                         if item["account_id"] == order["seller_revenue_account_id"]),
                        None,
                    )
                    if buyer_expense is None or (
                        buyer_expense["owner_type"] != order.get("buyer_owner_type")
                        or buyer_expense["owner_id"] != order.get("buyer_owner_id")
                        or buyer_expense["account_type"] != "EXPENSE"
                        or buyer_expense["currency"] != "SRT"
                        or buyer_expense["status"] != "ACTIVE"
                    ):
                        raise EconomyError("Sale settlement buyer expense account is invalid.")
                    if seller_revenue is None or (
                        seller_revenue["owner_type"] != "ORGANIZATION"
                        or seller_revenue["owner_id"] != order["organization_id"]
                        or seller_revenue["account_type"] != "REVENUE"
                        or seller_revenue["currency"] != "SRT"
                        or seller_revenue["status"] != "ACTIVE"
                    ):
                        raise EconomyError("Sale settlement seller revenue account is invalid.")
                    expected_entries.extend([
                        (order["buyer_expense_account_id"], "DEBIT", str(amount)),
                        (order["seller_revenue_account_id"], "CREDIT", str(amount)),
                    ])
                elif settlement.get("buyer_expense_account_id") or settlement.get("seller_revenue_account_id"):
                    raise EconomyError("Legacy sale settlements cannot add unconfigured accounting accounts.")
                expected_entries = sorted(expected_entries)
                actual_entries = []
                for entry in posted_entries:
                    if not isinstance(entry, dict):
                        raise EconomyError("Customer sale journal entry is invalid.")
                    actual_entries.append((
                        str(entry.get("account_id", "")),
                        str(entry.get("side", "")),
                        str(entry.get("amount_minor", "")),
                    ))
                if len(posted_entries) != len(expected_entries) or sorted(actual_entries) != expected_entries:
                    raise EconomyError("Customer sale journal entries do not match the accepted order and its accounting recognition.")
                if (
                    transaction.get("transaction_type") != "INTERNAL_TRANSFER"
                    or transaction.get("status") != "POSTED"
                    or transaction.get("actor_id") != "OWNER"
                    or transaction.get("operation_id") != _sale_operation_id(order_id)
                    or transaction.get("reference") != order_id
                    or transaction.get("description") != f"Customer sale settlement for {order_id}"
                    or transaction.get("timestamp") != event["occurred_at"]
                    or transaction.get("reverses_transaction_id")
                ):
                    raise EconomyError("Customer sale transaction does not match its signed settlement event.")
                transactions.append({
                    field: str(transaction.get(field, ""))
                    for field in TRANSACTION_FIELDS
                })
                for entry in posted_entries:
                    entries.append({
                        field: str(entry.get(field, ""))
                        for field in JOURNAL_FIELDS
                    })
                settled_customer_orders.add(order_id)
                order["status"] = "DELIVERED"
                order["settlement"] = dict(settlement)
                market_sales.append({
                    **settlement,
                    "sale_channel": settlement.get("sale_channel", "CUSTOMER"),
                    "transaction_id": transaction["transaction_id"],
                    "event_id": event["event_id"],
                    "event_sequence": event_sequence,
                    "settled_at": event["occurred_at"],
                })
            elif event_type == "company.work_item_created":
                item = payload.get("work_item")
                if isinstance(item, dict):
                    work_items[item["work_item_id"]] = {
                        "status": item.get("status", "OPEN"),
                        "assignee_id": item.get("assignee_id"),
                        "organization_id": item.get("organization_id"),
                    }
            elif event_type == "company.work_item_assigned":
                item = work_items.get(payload.get("work_item_id"))
                if item is not None:
                    contract = reward_contracts.get(payload["work_item_id"])
                    if (
                        contract
                        and contract["status"] != "CANCELLED"
                        and payload.get("assignee_id") != contract["agent_id"]
                    ):
                        raise EconomyError("A reward-contracted task cannot be reassigned to another agent.")
                    item["assignee_id"] = payload.get("assignee_id")
                    item["status"] = "ASSIGNED"
            elif event_type == "company.work_item_started":
                item = work_items.get(payload.get("work_item_id"))
                if item is not None:
                    item["status"] = "IN_PROGRESS"
                    contract = reward_contracts.get(payload["work_item_id"])
                    if contract:
                        contract["status"] = "IN_PROGRESS"
            elif event_type == "company.work_item_submitted":
                item = work_items.get(payload.get("work_item_id"))
                if item is not None:
                    item["status"] = "SUBMITTED_FOR_REVIEW"
                    contract = reward_contracts.get(payload["work_item_id"])
                    if contract:
                        contract["status"] = "SUBMITTED_FOR_ACCEPTANCE"
            elif event_type == "company.work_item_reviewed":
                work_item_id = payload.get("work_item_id")
                contract = reward_contracts.get(work_item_id)
                if (
                    payload.get("decision") == "ACCEPTED"
                    and contract is not None
                    and contract["status"] != "CANCELLED"
                ):
                    self._verify_owner_payload_signature(event_type, payload)
                item = work_items.get(work_item_id)
                if item is not None:
                    item["status"] = payload.get("decision")
                    item["reviewer_id"] = payload.get("reviewer_id")
                    if payload.get("decision") == "ACCEPTED":
                        accepted_work_events[work_item_id] = event
                        contract = reward_contracts.get(work_item_id)
                        if (
                            contract
                            and contract["status"] != "CANCELLED"
                            and work_item_id not in reward_paid
                        ):
                            contract["status"] = "ACCEPTED_AWAITING_FUNDS"
                    elif payload.get("decision") == "CHANGES_REQUESTED":
                        contract = reward_contracts.get(work_item_id)
                        if contract:
                            contract["status"] = "IN_PROGRESS"
            if event_type == "economy.account_opened":
                account = payload.get("account")
                if not isinstance(account, dict):
                    raise EconomyError("Stored account event has an invalid payload.")
                accounts.append({field: str(account.get(field, "")) for field in ACCOUNT_FIELDS})
            elif event_type == "economy.product_price_set":
                self._verify_owner_payload_signature(event_type, payload)
                price = payload.get("price")
                if not isinstance(price, dict):
                    raise EconomyError("Stored SRT product price has an invalid payload.")
                product_id = _require_identifier(price.get("product_id"), "product_id")
                product_prices[product_id] = {
                    "product_id": product_id,
                    "organization_id": _require_identifier(price.get("organization_id"), "organization_id"),
                    "product_name": _require_text(price.get("product_name"), "product_name"),
                    "seller_account_id": _require_identifier(price.get("seller_account_id"), "seller_account_id"),
                    "unit_price_minor": _require_amount(price.get("unit_price_minor")),
                    "currency": price.get("currency"),
                    "approval_reference": _require_text(price.get("approval_reference"), "approval_reference"),
                    "set_by": price.get("set_by"),
                    "set_at": event["occurred_at"],
                    "event_id": event["event_id"],
                }
                if price.get("seller_revenue_account_id"):
                    product_prices[product_id]["seller_revenue_account_id"] = _require_identifier(
                        price["seller_revenue_account_id"], "seller_revenue_account_id",
                    )
                if price.get("currency") != "SRT" or price.get("set_by") != "OWNER":
                    raise EconomyError("Product prices require SRT currency and owner approval.")
                revenue_account_id = product_prices[product_id].get("seller_revenue_account_id")
                if revenue_account_id:
                    revenue_account = next(
                        (item for item in accounts if item["account_id"] == revenue_account_id),
                        None,
                    )
                    if revenue_account is None or (
                        revenue_account["owner_type"] != "ORGANIZATION"
                        or revenue_account["owner_id"] != product_prices[product_id]["organization_id"]
                        or revenue_account["account_type"] != "REVENUE"
                        or revenue_account["currency"] != "SRT"
                        or revenue_account["status"] != "ACTIVE"
                    ):
                        raise EconomyError("Product price revenue account must be an active SRT revenue account owned by the seller organization.")
            elif event_type == "economy.sales_tax_policy_set":
                self._verify_owner_payload_signature(event_type, payload)
                policy = payload.get("policy")
                if not isinstance(policy, dict):
                    raise EconomyError("Stored sales tax policy has an invalid payload.")
                policy_id = _require_identifier(policy.get("policy_id"), "policy_id")
                if policy_id in sales_tax_policies:
                    raise EconomyError(f"Duplicate sales tax policy: {policy_id}")
                rate_bps = policy.get("rate_bps")
                if type(rate_bps) is not int or not 0 <= rate_bps <= 10000:
                    raise EconomyError("Sales tax rate must be an integer from 0 to 10000 basis points.")
                if policy.get("tax_type") != "SALES_TAX" or policy.get("currency") != "SRT":
                    raise EconomyError("Only SRT SALES_TAX policies are supported.")
                if policy.get("approved_by") != "OWNER":
                    raise EconomyError("Sales tax policies require owner approval.")
                legal_basis_law_id = _require_identifier(
                    policy.get("legal_basis_law_id"), "legal_basis_law_id"
                )
                legal_basis = self._require_active_tax_law(
                    legal_basis_law_id,
                    event["occurred_at"],
                    event_sequence,
                )
                if policy.get("legal_basis_publication_reference") != legal_basis["publication_reference"]:
                    raise EconomyError("Sales tax policy legal publication reference does not match the promulgated act.")
                sales_tax_policies[policy_id] = {
                    "policy_id": policy_id,
                    "tax_type": "SALES_TAX",
                    "rate_bps": rate_bps,
                    "government_account_id": _require_identifier(
                        policy.get("government_account_id"), "government_account_id"
                    ),
                    "approval_reference": _require_text(
                        policy.get("approval_reference"), "approval_reference"
                    ),
                    "legal_basis_law_id": legal_basis_law_id,
                    "currency": "SRT",
                    "approved_by": "OWNER",
                    "event_id": event["event_id"],
                    "event_sequence": event_sequence,
                    "effective_at": event["occurred_at"],
                }

            elif event_type == "economy.sales_tax_collected":
                self._verify_owner_payload_signature(event_type, payload)
                sale_event_id = _require_identifier(payload.get("sale_event_id"), "sale_event_id")
                if sale_event_id in sales_tax_collections:
                    raise EconomyError(f"Sales tax was collected more than once for sale {sale_event_id}.")
                sale = next(
                    (item for item in market_sales if item["event_id"] == sale_event_id),
                    None,
                )
                if sale is None:
                    raise EconomyError("Sales tax collection references an unknown or unsettled sale.")
                policy = _sales_tax_policy_for_sale(sales_tax_policies, sale)
                if policy is None or policy["policy_id"] != payload.get("policy_id"):
                    raise EconomyError("Sales tax collection does not reference the policy effective for this sale.")
                expected_base = sale["total_price_minor"]
                expected_amount = _sales_tax_amount_minor(expected_base, policy["rate_bps"])
                if expected_amount <= 0:
                    raise EconomyError("A zero-value sales tax assessment cannot be collected.")
                if (
                    payload.get("collected_by") != "OWNER"
                    or payload.get("tax_base_minor") != expected_base
                    or payload.get("rate_bps") != policy["rate_bps"]
                    or payload.get("amount_minor") != expected_amount
                    or payload.get("seller_account_id") != sale["seller_account_id"]
                    or payload.get("government_account_id") != policy["government_account_id"]
                ):
                    raise EconomyError("Sales tax collection does not match the effective policy and settled sale.")
                transaction = payload.get("transaction")
                posted_entries = payload.get("entries")
                if not isinstance(transaction, dict) or not isinstance(posted_entries, list):
                    raise EconomyError("Sales tax collection has an invalid journal payload.")
                expected_entries = sorted([
                    (sale["seller_account_id"], "CREDIT", str(expected_amount)),
                    (policy["government_account_id"], "DEBIT", str(expected_amount)),
                ])
                actual_entries = []
                for entry in posted_entries:
                    if not isinstance(entry, dict):
                        raise EconomyError("Sales tax journal entry is invalid.")
                    actual_entries.append((
                        str(entry.get("account_id", "")),
                        str(entry.get("side", "")),
                        str(entry.get("amount_minor", "")),
                    ))
                mismatches = []
                if transaction.get("transaction_type") != "TAX":
                    mismatches.append("transaction_type")
                if transaction.get("status") != "POSTED":
                    mismatches.append("status")
                if transaction.get("actor_id") != "OWNER":
                    mismatches.append("actor_id")
                if transaction.get("operation_id") != _tax_operation_id(policy["policy_id"], sale_event_id):
                    mismatches.append("operation_id")
                if transaction.get("reference") != sale_event_id:
                    mismatches.append("reference")
                if transaction.get("description") != f"Sales tax {policy['policy_id']} for sale {sale_event_id}":
                    mismatches.append("description")
                if transaction.get("timestamp") != event["occurred_at"]:
                    mismatches.append("timestamp")
                if transaction.get("reverses_transaction_id"):
                    mismatches.append("reverses_transaction_id")
                if len(posted_entries) != 2:
                    mismatches.append("entry_count")
                if sorted(actual_entries) != expected_entries:
                    mismatches.append("journal_entries")
                if mismatches:
                    raise EconomyError(
                        "Sales tax journal does not match its signed assessment: "
                        + ", ".join(mismatches)
                    )
                transactions.append({
                    field: str(transaction.get(field, ""))
                    for field in TRANSACTION_FIELDS
                })
                for entry in posted_entries:
                    entries.append({
                        field: str(entry.get(field, ""))
                        for field in JOURNAL_FIELDS
                    })
                sales_tax_collections[sale_event_id] = {
                    "sale_event_id": sale_event_id,
                    "policy_id": policy["policy_id"],
                    "tax_base_minor": expected_base,
                    "rate_bps": policy["rate_bps"],
                    "amount_minor": expected_amount,
                    "seller_account_id": sale["seller_account_id"],
                    "government_account_id": policy["government_account_id"],
                    "transaction_id": transaction["transaction_id"],
                    "event_id": event["event_id"],
                    "collected_at": event["occurred_at"],
                }

            elif event_type == "economy.bank_capital_account_opened":
                self._verify_owner_payload_signature(event_type, payload)
                capital = payload.get("capital_account")
                if not isinstance(capital, dict):
                    raise EconomyError("Stored bank capital account relationship is invalid.")
                capital_account_id = _require_identifier(
                    capital.get("capital_account_id"), "capital_account_id"
                )
                if capital_account_id in bank_capital_accounts:
                    raise EconomyError(
                        f"Duplicate bank capital account relationship: {capital_account_id}"
                    )
                investor_owner_type = str(
                    capital.get("investor_owner_type", "")
                ).strip().upper()
                if investor_owner_type not in {"AGENT", "ORGANIZATION", "GOVERNMENT"}:
                    raise EconomyError("Bank capital investors must be agents, organizations or government.")
                if capital.get("opened_by") != "OWNER":
                    raise EconomyError("Bank capital account relationship requires owner approval.")
                bank_capital_accounts[capital_account_id] = {
                    "capital_account_id": capital_account_id,
                    "bank_id": _require_identifier(capital.get("bank_id"), "bank_id"),
                    "bank_cash_account_id": _require_identifier(
                        capital.get("bank_cash_account_id"), "bank_cash_account_id"
                    ),
                    "bank_equity_account_id": _require_identifier(
                        capital.get("bank_equity_account_id"), "bank_equity_account_id"
                    ),
                    "investor_owner_type": investor_owner_type,
                    "investor_owner_id": _require_identifier(
                        capital.get("investor_owner_id"), "investor_owner_id"
                    ),
                    "investor_cash_account_id": _require_identifier(
                        capital.get("investor_cash_account_id"), "investor_cash_account_id"
                    ),
                    "investor_investment_asset_account_id": _require_identifier(
                        capital.get("investor_investment_asset_account_id"),
                        "investor_investment_asset_account_id",
                    ),
                    "approval_reference": _require_text(
                        capital.get("approval_reference"), "approval_reference"
                    ),
                    "opened_by": "OWNER",
                    "event_id": event["event_id"],
                    "opened_at": event["occurred_at"],
                    "status": "ACTIVE",
                    "contributions": [],
                }

            elif event_type == "economy.bank_capital_contribution_posted":
                self._verify_owner_payload_signature(event_type, payload)
                capital_id = _require_identifier(
                    payload.get("capital_account_id"), "capital_account_id"
                )
                capital = bank_capital_accounts.get(capital_id)
                if capital is None or capital["status"] != "ACTIVE":
                    raise EconomyError("Bank capital contribution requires an active capital relationship.")
                if payload.get("contributed_by") != "OWNER":
                    raise EconomyError("Bank capital contributions require owner authorization.")
                contribution_reference = _require_identifier(
                    payload.get("contribution_reference"), "contribution_reference"
                )
                if any(
                    item["contribution_reference"] == contribution_reference
                    for item in capital["contributions"]
                ):
                    raise EconomyError(
                        f"Duplicate bank capital contribution reference: {contribution_reference}"
                    )
                amount_minor = _require_amount(payload.get("amount_minor"))
                transaction = payload.get("transaction")
                posted_entries = payload.get("entries")
                if not isinstance(transaction, dict) or not isinstance(posted_entries, list):
                    raise EconomyError("Bank capital contribution has an invalid journal payload.")
                expected_entries = [
                    (capital["bank_cash_account_id"], "DEBIT", str(amount_minor)),
                    (capital["investor_cash_account_id"], "CREDIT", str(amount_minor)),
                    (capital["investor_investment_asset_account_id"], "DEBIT", str(amount_minor)),
                    (capital["bank_equity_account_id"], "CREDIT", str(amount_minor)),
                ]
                actual_entries = []
                for entry in posted_entries:
                    if not isinstance(entry, dict):
                        raise EconomyError("Bank capital journal entry is invalid.")
                    actual_entries.append((
                        str(entry.get("account_id", "")),
                        str(entry.get("side", "")),
                        str(entry.get("amount_minor", "")),
                    ))
                mismatches = []
                if transaction.get("transaction_type") != "BANK_CAPITAL_CONTRIBUTION":
                    mismatches.append("transaction_type")
                if transaction.get("status") != "POSTED":
                    mismatches.append("status")
                if transaction.get("actor_id") != "OWNER":
                    mismatches.append("actor_id")
                if transaction.get("operation_id") != _bank_capital_operation_id(
                    capital_id, contribution_reference
                ):
                    mismatches.append("operation_id")
                if transaction.get("reference") != capital_id:
                    mismatches.append("reference")
                if transaction.get("description") != (
                    f"Bank capital contribution {capital_id}: {contribution_reference}"
                ):
                    mismatches.append("description")
                if transaction.get("timestamp") != event["occurred_at"]:
                    mismatches.append("timestamp")
                if transaction.get("reverses_transaction_id"):
                    mismatches.append("reverses_transaction_id")
                if len(posted_entries) != 4:
                    mismatches.append("entry_count")
                if sorted(actual_entries) != sorted(expected_entries):
                    mismatches.append("journal_entries")
                if mismatches:
                    raise EconomyError(
                        "Bank capital contribution does not match its approved relationship: "
                        + ", ".join(mismatches)
                    )
                transactions.append({
                    field: str(transaction.get(field, ""))
                    for field in TRANSACTION_FIELDS
                })
                for entry in posted_entries:
                    entries.append({
                        field: str(entry.get(field, ""))
                        for field in JOURNAL_FIELDS
                    })
                capital["contributions"].append({
                    "contribution_reference": contribution_reference,
                    "amount_minor": amount_minor,
                    "transaction_id": transaction["transaction_id"],
                    "event_id": event["event_id"],
                    "contributed_at": event["occurred_at"],
                })

            elif event_type == "economy.bank_deposit_account_opened":
                self._verify_owner_payload_signature(event_type, payload)
                deposit = payload.get("deposit_account")
                if not isinstance(deposit, dict):
                    raise EconomyError("Stored bank deposit account is invalid.")
                deposit_id = _require_identifier(
                    deposit.get("deposit_account_id"), "deposit_account_id"
                )
                if deposit_id in bank_deposit_accounts:
                    raise EconomyError(f"Duplicate bank deposit account: {deposit_id}")
                customer_owner_type = str(
                    deposit.get("customer_owner_type", "")
                ).strip().upper()
                if customer_owner_type not in {"AGENT", "ORGANIZATION"}:
                    raise EconomyError("Bank deposit accounts may belong only to agents or organizations.")
                if deposit.get("opened_by") != "OWNER":
                    raise EconomyError("Bank deposit account opening requires owner approval.")
                bank_deposit_accounts[deposit_id] = {
                    "deposit_account_id": deposit_id,
                    "bank_id": _require_identifier(deposit.get("bank_id"), "bank_id"),
                    "bank_cash_account_id": _require_identifier(
                        deposit.get("bank_cash_account_id"), "bank_cash_account_id"
                    ),
                    "bank_deposit_liability_account_id": _require_identifier(
                        deposit.get("bank_deposit_liability_account_id"),
                        "bank_deposit_liability_account_id",
                    ),
                    "customer_owner_type": customer_owner_type,
                    "customer_owner_id": _require_identifier(
                        deposit.get("customer_owner_id"), "customer_owner_id"
                    ),
                    "customer_cash_account_id": _require_identifier(
                        deposit.get("customer_cash_account_id"), "customer_cash_account_id"
                    ),
                    "customer_deposit_asset_account_id": _require_identifier(
                        deposit.get("customer_deposit_asset_account_id"),
                        "customer_deposit_asset_account_id",
                    ),
                    "approval_reference": _require_text(
                        deposit.get("approval_reference"), "approval_reference"
                    ),
                    "opened_by": "OWNER",
                    "event_id": event["event_id"],
                    "opened_at": event["occurred_at"],
                    "status": "ACTIVE",
                    "payments": [],
                }

            elif event_type in {
                "economy.bank_deposit_posted",
                "economy.bank_withdrawal_posted",
            }:
                self._verify_owner_payload_signature(event_type, payload)
                deposit_id = _require_identifier(
                    payload.get("deposit_account_id"), "deposit_account_id"
                )
                deposit = bank_deposit_accounts.get(deposit_id)
                if deposit is None or deposit["status"] != "ACTIVE":
                    raise EconomyError("Bank deposit operation requires an active deposit account.")
                if payload.get("processed_by") != "OWNER":
                    raise EconomyError("Bank deposit operations require owner authorization.")
                payment_reference = _require_identifier(
                    payload.get("payment_reference"), "payment_reference"
                )
                if any(
                    item["payment_reference"] == payment_reference
                    for item in deposit["payments"]
                ):
                    raise EconomyError(
                        f"Duplicate bank deposit payment reference: {payment_reference}"
                    )
                amount_minor = _require_amount(payload.get("amount_minor"))
                transaction = payload.get("transaction")
                posted_entries = payload.get("entries")
                if not isinstance(transaction, dict) or not isinstance(posted_entries, list):
                    raise EconomyError("Bank deposit operation has an invalid journal payload.")
                if event_type == "economy.bank_deposit_posted":
                    transaction_type = "BANK_DEPOSIT"
                    action = "DEPOSIT"
                    expected_entries = [
                        (deposit["bank_cash_account_id"], "DEBIT", str(amount_minor)),
                        (deposit["customer_cash_account_id"], "CREDIT", str(amount_minor)),
                        (deposit["customer_deposit_asset_account_id"], "DEBIT", str(amount_minor)),
                        (deposit["bank_deposit_liability_account_id"], "CREDIT", str(amount_minor)),
                    ]
                else:
                    transaction_type = "BANK_WITHDRAWAL"
                    action = "WITHDRAWAL"
                    expected_entries = [
                        (deposit["customer_cash_account_id"], "DEBIT", str(amount_minor)),
                        (deposit["bank_cash_account_id"], "CREDIT", str(amount_minor)),
                        (deposit["bank_deposit_liability_account_id"], "DEBIT", str(amount_minor)),
                        (deposit["customer_deposit_asset_account_id"], "CREDIT", str(amount_minor)),
                    ]
                actual_entries = []
                for entry in posted_entries:
                    if not isinstance(entry, dict):
                        raise EconomyError("Bank deposit journal entry is invalid.")
                    actual_entries.append((
                        str(entry.get("account_id", "")),
                        str(entry.get("side", "")),
                        str(entry.get("amount_minor", "")),
                    ))
                mismatches = []
                if transaction.get("transaction_type") != transaction_type:
                    mismatches.append("transaction_type")
                if transaction.get("status") != "POSTED":
                    mismatches.append("status")
                if transaction.get("actor_id") != "OWNER":
                    mismatches.append("actor_id")
                if transaction.get("operation_id") != _bank_deposit_operation_id(
                    deposit_id, action, payment_reference
                ):
                    mismatches.append("operation_id")
                if transaction.get("reference") != deposit_id:
                    mismatches.append("reference")
                if transaction.get("description") != (
                    f"Bank {action.lower()} {deposit_id}: {payment_reference}"
                ):
                    mismatches.append("description")
                if transaction.get("timestamp") != event["occurred_at"]:
                    mismatches.append("timestamp")
                if transaction.get("reverses_transaction_id"):
                    mismatches.append("reverses_transaction_id")
                if len(posted_entries) != 4:
                    mismatches.append("entry_count")
                if sorted(actual_entries) != sorted(expected_entries):
                    mismatches.append("journal_entries")
                if mismatches:
                    raise EconomyError(
                        "Bank deposit/withdrawal does not match the deposit account: "
                        + ", ".join(mismatches)
                    )
                transactions.append({
                    field: str(transaction.get(field, ""))
                    for field in TRANSACTION_FIELDS
                })
                for entry in posted_entries:
                    entries.append({
                        field: str(entry.get(field, ""))
                        for field in JOURNAL_FIELDS
                    })
                deposit["payments"].append({
                    "payment_reference": payment_reference,
                    "action": action,
                    "amount_minor": amount_minor,
                    "transaction_id": transaction["transaction_id"],
                    "event_id": event["event_id"],
                    "occurred_at": event["occurred_at"],
                })

            elif event_type == "economy.bank_loan_contract_approved":
                self._verify_owner_payload_signature(event_type, payload)
                loan = payload.get("loan")
                if not isinstance(loan, dict):
                    raise EconomyError("Stored bank loan contract is invalid.")
                loan_id = _require_identifier(loan.get("loan_id"), "loan_id")
                if loan_id in bank_loans:
                    raise EconomyError(f"Duplicate bank loan contract: {loan_id}")
                borrower_owner_type = str(loan.get("borrower_owner_type", "")).strip().upper()
                if borrower_owner_type not in {"AGENT", "ORGANIZATION"}:
                    raise EconomyError("Bank loans may be issued only to agents or organizations.")
                rate_bps = loan.get("annual_interest_bps")
                term_days = loan.get("term_days")
                if type(rate_bps) is not int or not 0 <= rate_bps <= 10000:
                    raise EconomyError("Annual loan rate must be an integer from 0 to 10000 basis points.")
                if type(term_days) is not int or not 1 <= term_days <= 3650:
                    raise EconomyError("Loan term must be between 1 and 3650 days.")
                if loan.get("approved_by") != "OWNER":
                    raise EconomyError("Bank loan contracts require owner approval.")
                bank_loans[loan_id] = {
                    "loan_id": loan_id,
                    "bank_id": _require_identifier(loan.get("bank_id"), "bank_id"),
                    "bank_cash_account_id": _require_identifier(
                        loan.get("bank_cash_account_id"), "bank_cash_account_id"
                    ),
                    "bank_loan_asset_account_id": _require_identifier(
                        loan.get("bank_loan_asset_account_id"), "bank_loan_asset_account_id"
                    ),
                    "bank_interest_revenue_account_id": _require_identifier(
                        loan.get("bank_interest_revenue_account_id"), "bank_interest_revenue_account_id"
                    ),
                    "borrower_owner_type": borrower_owner_type,
                    "borrower_owner_id": _require_identifier(
                        loan.get("borrower_owner_id"), "borrower_owner_id"
                    ),
                    "borrower_cash_account_id": _require_identifier(
                        loan.get("borrower_cash_account_id"), "borrower_cash_account_id"
                    ),
                    "borrower_loan_liability_account_id": _require_identifier(
                        loan.get("borrower_loan_liability_account_id"), "borrower_loan_liability_account_id"
                    ),
                    "borrower_interest_expense_account_id": _require_identifier(
                        loan.get("borrower_interest_expense_account_id"), "borrower_interest_expense_account_id"
                    ),
                    "principal_minor": _require_amount(loan.get("principal_minor")),
                    "annual_interest_bps": rate_bps,
                    "term_days": term_days,
                    "approval_reference": _require_text(
                        loan.get("approval_reference"), "approval_reference"
                    ),
                    "approved_by": "OWNER",
                    "approval_event_id": event["event_id"],
                    "approved_at": event["occurred_at"],
                    "status": "APPROVED",
                    "transaction_id": "",
                    "disbursed_at": "",
                    "due_at": "",
                    "principal_outstanding_minor": 0,
                    "accrued_interest_minor": 0,
                    "last_interest_at": "",
                    "payment_count": 0,
                    "payments": [],
                }

            elif event_type == "economy.bank_loan_contract_cancelled":
                self._verify_owner_payload_signature(event_type, payload)
                loan_id = _require_identifier(payload.get("loan_id"), "loan_id")
                loan = bank_loans.get(loan_id)
                if loan is None or loan["status"] != "APPROVED":
                    raise EconomyError("Only an approved, undistributed bank loan contract can be cancelled.")
                if payload.get("approval_event_id") != loan["approval_event_id"]:
                    raise EconomyError("Bank loan cancellation references the wrong approval event.")
                if payload.get("cancelled_by") != "OWNER":
                    raise EconomyError("Only OWNER may cancel a bank loan contract.")
                loan["status"] = "CANCELLED"
                loan["cancelled_at"] = event["occurred_at"]
                loan["cancellation_reason"] = _require_text(
                    payload.get("reason"), "cancellation reason"
                )

            elif event_type == "economy.bank_loan_disbursed":
                self._verify_owner_payload_signature(event_type, payload)
                loan_id = _require_identifier(payload.get("loan_id"), "loan_id")
                loan = bank_loans.get(loan_id)
                if loan is None or loan["status"] != "APPROVED":
                    raise EconomyError("Only an approved, undisbursed bank loan can be disbursed.")
                if payload.get("approval_event_id") != loan["approval_event_id"]:
                    raise EconomyError("Loan disbursement references the wrong approval event.")
                if payload.get("disbursed_by") != "OWNER":
                    raise EconomyError("Bank loan disbursement requires owner authorization.")
                expected_due_at = utc_iso(
                    _parse_utc_timestamp(event["occurred_at"])
                    + timedelta(days=loan["term_days"])
                )
                if payload.get("due_at") != expected_due_at:
                    raise EconomyError("Loan due date does not match the approved term.")
                transaction = payload.get("transaction")
                posted_entries = payload.get("entries")
                if not isinstance(transaction, dict) or not isinstance(posted_entries, list):
                    raise EconomyError("Bank loan disbursement has an invalid journal payload.")
                principal = loan["principal_minor"]
                expected_entries = sorted([
                    (loan["borrower_cash_account_id"], "DEBIT", str(principal)),
                    (loan["bank_loan_asset_account_id"], "DEBIT", str(principal)),
                    (loan["bank_cash_account_id"], "CREDIT", str(principal)),
                    (loan["borrower_loan_liability_account_id"], "CREDIT", str(principal)),
                ])
                actual_entries = []
                for entry in posted_entries:
                    if not isinstance(entry, dict):
                        raise EconomyError("Bank loan disbursement journal entry is invalid.")
                    actual_entries.append((
                        str(entry.get("account_id", "")),
                        str(entry.get("side", "")),
                        str(entry.get("amount_minor", "")),
                    ))
                mismatches = []
                if transaction.get("transaction_type") != "LOAN_DISBURSEMENT":
                    mismatches.append("transaction_type")
                if transaction.get("status") != "POSTED":
                    mismatches.append("status")
                if transaction.get("actor_id") != "OWNER":
                    mismatches.append("actor_id")
                if transaction.get("operation_id") != _loan_operation_id(loan_id, "DISBURSE"):
                    mismatches.append("operation_id")
                if transaction.get("reference") != loan_id:
                    mismatches.append("reference")
                if transaction.get("description") != f"Loan disbursement {loan_id}":
                    mismatches.append("description")
                if transaction.get("timestamp") != event["occurred_at"]:
                    mismatches.append("timestamp")
                if transaction.get("reverses_transaction_id"):
                    mismatches.append("reverses_transaction_id")
                if len(posted_entries) != 4:
                    mismatches.append("entry_count")
                if sorted(actual_entries) != expected_entries:
                    mismatches.append("journal_entries")
                if mismatches:
                    raise EconomyError(
                        "Loan disbursement does not match its approved contract: "
                        + ", ".join(mismatches)
                    )
                transactions.append({
                    field: str(transaction.get(field, ""))
                    for field in TRANSACTION_FIELDS
                })
                for entry in posted_entries:
                    entries.append({
                        field: str(entry.get(field, ""))
                        for field in JOURNAL_FIELDS
                    })
                loan["status"] = "ACTIVE"
                loan["transaction_id"] = transaction["transaction_id"]
                loan["disbursed_at"] = event["occurred_at"]
                loan["due_at"] = expected_due_at
                loan["principal_outstanding_minor"] = principal
                loan["accrued_interest_minor"] = 0
                loan["last_interest_at"] = event["occurred_at"]

            elif event_type == "economy.bank_loan_repaid":
                self._verify_owner_payload_signature(event_type, payload)
                loan_id = _require_identifier(payload.get("loan_id"), "loan_id")
                loan = bank_loans.get(loan_id)
                if loan is None or loan["status"] != "ACTIVE":
                    raise EconomyError("Only an active bank loan can receive a repayment.")
                if payload.get("paid_by") != "OWNER":
                    raise EconomyError("Bank loan repayment requires owner authorization.")
                payment_reference = _require_identifier(
                    payload.get("payment_reference"), "payment_reference"
                )
                if any(item["payment_reference"] == payment_reference for item in loan["payments"]):
                    raise EconomyError(f"Duplicate bank loan payment reference: {payment_reference}")
                sequence = loan["payment_count"] + 1
                payment_minor = _require_amount(payload.get("payment_minor"))
                calculated_interest = _loan_interest_minor(
                    loan["principal_outstanding_minor"],
                    loan["annual_interest_bps"],
                    loan["last_interest_at"],
                    event["occurred_at"],
                )
                interest_due = loan["accrued_interest_minor"] + calculated_interest
                expected_interest_payment = min(payment_minor, interest_due)
                expected_principal_payment = payment_minor - expected_interest_payment
                if expected_principal_payment > loan["principal_outstanding_minor"]:
                    raise EconomyError("Loan repayment exceeds the outstanding principal and accrued interest.")
                if (
                    payload.get("payment_number") != sequence
                    or payload.get("calculated_interest_minor") != calculated_interest
                    or payload.get("interest_due_minor") != interest_due
                    or payload.get("interest_paid_minor") != expected_interest_payment
                    or payload.get("principal_paid_minor") != expected_principal_payment
                ):
                    raise EconomyError("Loan repayment allocation does not match the loan rate and elapsed time.")

                transaction = payload.get("transaction")
                posted_entries = payload.get("entries")
                if not isinstance(transaction, dict) or not isinstance(posted_entries, list):
                    raise EconomyError("Bank loan repayment has an invalid journal payload.")
                expected_entries = [
                    (loan["bank_cash_account_id"], "DEBIT", str(payment_minor)),
                    (loan["borrower_cash_account_id"], "CREDIT", str(payment_minor)),
                ]
                if expected_principal_payment:
                    expected_entries.extend([
                        (loan["bank_loan_asset_account_id"], "CREDIT", str(expected_principal_payment)),
                        (loan["borrower_loan_liability_account_id"], "DEBIT", str(expected_principal_payment)),
                    ])
                if expected_interest_payment:
                    expected_entries.extend([
                        (loan["borrower_interest_expense_account_id"], "DEBIT", str(expected_interest_payment)),
                        (loan["bank_interest_revenue_account_id"], "CREDIT", str(expected_interest_payment)),
                    ])
                actual_entries = []
                for entry in posted_entries:
                    if not isinstance(entry, dict):
                        raise EconomyError("Bank loan repayment journal entry is invalid.")
                    actual_entries.append((
                        str(entry.get("account_id", "")),
                        str(entry.get("side", "")),
                        str(entry.get("amount_minor", "")),
                    ))
                mismatches = []
                if transaction.get("transaction_type") != "LOAN_REPAYMENT":
                    mismatches.append("transaction_type")
                if transaction.get("status") != "POSTED":
                    mismatches.append("status")
                if transaction.get("actor_id") != "OWNER":
                    mismatches.append("actor_id")
                if transaction.get("operation_id") != _loan_payment_operation_id(loan_id, payment_reference):
                    mismatches.append("operation_id")
                if transaction.get("reference") != loan_id:
                    mismatches.append("reference")
                if transaction.get("description") != f"Loan repayment {loan_id}: {payment_reference}":
                    mismatches.append("description")
                if transaction.get("timestamp") != event["occurred_at"]:
                    mismatches.append("timestamp")
                if transaction.get("reverses_transaction_id"):
                    mismatches.append("reverses_transaction_id")
                if len(posted_entries) != len(expected_entries):
                    mismatches.append("entry_count")
                if sorted(actual_entries) != sorted(expected_entries):
                    mismatches.append("journal_entries")
                if mismatches:
                    raise EconomyError(
                        "Bank loan repayment does not match the contract: "
                        + ", ".join(mismatches)
                    )
                transactions.append({
                    field: str(transaction.get(field, ""))
                    for field in TRANSACTION_FIELDS
                })
                for entry in posted_entries:
                    entries.append({
                        field: str(entry.get(field, ""))
                        for field in JOURNAL_FIELDS
                    })
                loan["principal_outstanding_minor"] -= expected_principal_payment
                loan["accrued_interest_minor"] = interest_due - expected_interest_payment
                loan["last_interest_at"] = event["occurred_at"]
                loan["payment_count"] = sequence
                loan["payments"].append({
                    "payment_reference": payment_reference,
                    "payment_minor": payment_minor,
                    "principal_paid_minor": expected_principal_payment,
                    "interest_paid_minor": expected_interest_payment,
                    "calculated_interest_minor": calculated_interest,
                    "transaction_id": transaction["transaction_id"],
                    "paid_at": event["occurred_at"],
                })
                if (
                    loan["principal_outstanding_minor"] == 0
                    and loan["accrued_interest_minor"] == 0
                ):
                    loan["status"] = "PAID"

            elif event_type == "economy.public_expenditure_contract_approved":
                self._verify_owner_payload_signature(event_type, payload)
                contract = payload.get("contract")
                if not isinstance(contract, dict):
                    raise EconomyError("Stored public expenditure contract is invalid.")
                contract_id = _require_identifier(contract.get("contract_id"), "contract_id")
                if contract_id in public_expenditure_contracts:
                    raise EconomyError(f"Duplicate public expenditure contract: {contract_id}")
                category = str(contract.get("category", "")).strip().upper()
                if category not in _PUBLIC_EXPENDITURE_CATEGORIES:
                    raise EconomyError("Unsupported public expenditure category.")
                if contract.get("approved_by") != "OWNER":
                    raise EconomyError("Public expenditure contracts require owner approval.")
                legal_basis_law_id = contract.get("legal_basis_law_id")
                if legal_basis_law_id:
                    legal_basis = self._require_active_public_finance_law(
                        legal_basis_law_id,
                        event["occurred_at"],
                        event_sequence,
                    )
                    publication_reference = _require_text(
                        contract.get("legal_basis_publication_reference"),
                        "legal_basis_publication_reference",
                    )
                    if publication_reference != legal_basis["publication_reference"]:
                        raise EconomyError("Public expenditure legal publication reference does not match the promulgated act.")
                else:
                    legal_basis_law_id = ""
                    publication_reference = ""
                public_expenditure_contracts[contract_id] = {
                    "contract_id": contract_id,
                    "budget_account_id": _require_identifier(
                        contract.get("budget_account_id"), "budget_account_id"
                    ),
                    "payee_account_id": _require_identifier(
                        contract.get("payee_account_id"), "payee_account_id"
                    ),
                    "amount_minor": _require_amount(contract.get("amount_minor")),
                    "category": category,
                    "purpose": _require_text(contract.get("purpose"), "purpose"),
                    "deliverable": _require_text(contract.get("deliverable"), "deliverable"),
                    "approval_reference": _require_text(
                        contract.get("approval_reference"), "approval_reference"
                    ),
                    "legal_basis_law_id": legal_basis_law_id,
                    "legal_basis_publication_reference": publication_reference,
                    "approved_by": "OWNER",
                    "approval_event_id": event["event_id"],
                    "approved_at": event["occurred_at"],
                    "status": "APPROVED",
                    "transaction_id": "",
                    "paid_at": "",
                    "acceptance_reference": "",
                }

            elif event_type == "economy.public_expenditure_contract_cancelled":
                self._verify_owner_payload_signature(event_type, payload)
                contract_id = _require_identifier(payload.get("contract_id"), "contract_id")
                contract = public_expenditure_contracts.get(contract_id)
                if contract is None:
                    raise EconomyError("Public expenditure cancellation references an unknown contract.")
                if contract["status"] == "PAID":
                    raise EconomyError("A paid public expenditure contract cannot be cancelled.")
                if contract["status"] == "CANCELLED":
                    raise EconomyError("A public expenditure contract cannot be cancelled twice.")
                if payload.get("approval_event_id") != contract["approval_event_id"]:
                    raise EconomyError("Public expenditure cancellation references the wrong approval event.")
                if payload.get("cancelled_by") != "OWNER":
                    raise EconomyError("Only OWNER may cancel a public expenditure contract.")
                contract["status"] = "CANCELLED"
                contract["cancelled_at"] = event["occurred_at"]
                contract["cancellation_reason"] = _require_text(
                    payload.get("reason"), "cancellation reason"
                )

            elif event_type == "economy.public_expenditure_paid":
                self._verify_owner_payload_signature(event_type, payload)
                contract_id = _require_identifier(payload.get("contract_id"), "contract_id")
                contract = public_expenditure_contracts.get(contract_id)
                if contract is None or contract["status"] != "APPROVED":
                    raise EconomyError("Only an approved unpaid public expenditure can be paid.")
                if payload.get("approval_event_id") != contract["approval_event_id"]:
                    raise EconomyError("Public expenditure payment references the wrong contract approval.")
                if payload.get("paid_by") != "OWNER":
                    raise EconomyError("Public expenditure payment requires owner authorization.")
                acceptance_reference = _require_text(
                    payload.get("acceptance_reference"), "acceptance_reference"
                )
                transaction = payload.get("transaction")
                posted_entries = payload.get("entries")
                if not isinstance(transaction, dict) or not isinstance(posted_entries, list):
                    raise EconomyError("Public expenditure payment has an invalid journal payload.")
                amount = contract["amount_minor"]
                expected_entries = sorted([
                    (contract["payee_account_id"], "DEBIT", str(amount)),
                    (contract["budget_account_id"], "CREDIT", str(amount)),
                ])
                actual_entries = []
                for entry in posted_entries:
                    if not isinstance(entry, dict):
                        raise EconomyError("Public expenditure journal entry is invalid.")
                    actual_entries.append((
                        str(entry.get("account_id", "")),
                        str(entry.get("side", "")),
                        str(entry.get("amount_minor", "")),
                    ))
                mismatches = []
                if transaction.get("transaction_type") != "PUBLIC_EXPENDITURE":
                    mismatches.append("transaction_type")
                if transaction.get("status") != "POSTED":
                    mismatches.append("status")
                if transaction.get("actor_id") != "OWNER":
                    mismatches.append("actor_id")
                if transaction.get("operation_id") != _public_expenditure_operation_id(contract_id):
                    mismatches.append("operation_id")
                if transaction.get("reference") != contract_id:
                    mismatches.append("reference")
                if transaction.get("description") != f"Public expenditure {contract_id}: {contract['purpose']}":
                    mismatches.append("description")
                if transaction.get("timestamp") != event["occurred_at"]:
                    mismatches.append("timestamp")
                if transaction.get("reverses_transaction_id"):
                    mismatches.append("reverses_transaction_id")
                if len(posted_entries) != 2:
                    mismatches.append("entry_count")
                if sorted(actual_entries) != expected_entries:
                    mismatches.append("journal_entries")
                if mismatches:
                    raise EconomyError(
                        "Public expenditure payment does not match its approved contract: "
                        + ", ".join(mismatches)
                    )
                transactions.append({
                    field: str(transaction.get(field, ""))
                    for field in TRANSACTION_FIELDS
                })
                for entry in posted_entries:
                    entries.append({
                        field: str(entry.get(field, ""))
                        for field in JOURNAL_FIELDS
                    })
                contract["status"] = "PAID"
                contract["transaction_id"] = transaction["transaction_id"]
                contract["paid_at"] = event["occurred_at"]
                contract["acceptance_reference"] = acceptance_reference

            elif event_type == "economy.transaction_posted":
                self._verify_owner_payload_signature(event_type, payload)
                transaction = payload.get("transaction")
                posted_entries = payload.get("entries")
                if not isinstance(transaction, dict) or not isinstance(posted_entries, list):
                    raise EconomyError("Stored transaction event has an invalid payload.")
                if transaction.get("transaction_type") not in {"INTERNAL_TRANSFER", "PAYROLL"}:
                    raise EconomyError("Unsupported transaction type for a normal economy posting.")
                if (
                    transaction.get("status") != "POSTED"
                    or transaction.get("reverses_transaction_id")
                ):
                    raise EconomyError("Stored economy transaction metadata is invalid.")
                accounting = payload.get("accounting")
                if transaction.get("transaction_type") == "PAYROLL":
                    if (
                        transaction.get("actor_id") != "OWNER"
                        or transaction.get("timestamp") != event["occurred_at"]
                    ):
                        raise EconomyError("PAYROLL transactions require OWNER authorization and a matching posting timestamp.")
                    if accounting is None:
                        if len(posted_entries) != 2:
                            raise EconomyError("A legacy payroll payment must contain exactly two journal entries.")
                        payroll_rows = []
                        for entry in posted_entries:
                            if not isinstance(entry, dict):
                                raise EconomyError("Stored payroll journal entry is invalid.")
                            account_id = str(entry.get("account_id", ""))
                            account = next((item for item in accounts if item["account_id"] == account_id), None)
                            try:
                                amount = int(entry.get("amount_minor"))
                            except (TypeError, ValueError):
                                amount = 0
                            if account is None or account.get("status") != "ACTIVE" or account.get("currency") != "SRT" or account.get("account_type") != "ASSET" or amount <= 0:
                                raise EconomyError("Payroll journal entries require active SRT asset accounts and positive amounts.")
                            payroll_rows.append((account.get("owner_type"), str(entry.get("side", "")), amount))
                        credits = [item for item in payroll_rows if item[1] == "CREDIT"]
                        debits = [item for item in payroll_rows if item[1] == "DEBIT"]
                        if len(credits) != 1 or len(debits) != 1 or credits[0][0] != "ORGANIZATION" or debits[0][0] != "AGENT" or credits[0][2] != debits[0][2]:
                            raise EconomyError("PAYROLL must credit one organization asset account and debit one agent asset account for the same amount.")
                    else:
                        if not isinstance(accounting, dict) or accounting.get("kind") != "PAYROLL_WAGE":
                            raise EconomyError("PAYROLL accounting metadata is invalid.")
                        organization_id = _require_identifier(accounting.get("organization_id"), "payroll organization_id")
                        employee_id = _require_identifier(accounting.get("employee_id"), "payroll employee_id")
                        gross = accounting.get("gross_amount_minor")
                        withheld = accounting.get("withheld_amount_minor")
                        if type(gross) is not int or gross <= 0 or type(withheld) is not int or withheld < 0:
                            raise EconomyError("Payroll accounting gross and withholding amounts are invalid.")
                        actual = []
                        for entry in posted_entries:
                            if not isinstance(entry, dict):
                                raise EconomyError("Stored payroll journal entry is invalid.")
                            account_id = str(entry.get("account_id", ""))
                            account = next((item for item in accounts if item["account_id"] == account_id), None)
                            try:
                                amount = int(entry.get("amount_minor"))
                            except (TypeError, ValueError):
                                amount = 0
                            if account is None or account.get("status") != "ACTIVE" or account.get("currency") != "SRT" or amount <= 0:
                                raise EconomyError("Payroll accounting entries require active SRT accounts and positive amounts.")
                            actual.append((account_id, str(entry.get("side", "")), str(amount)))
                        asset_entries = [
                            item for item in posted_entries
                            if next((a for a in accounts if a["account_id"] == str(item.get("account_id", ""))), {}).get("account_type") == "ASSET"
                        ]
                        credits = [item for item in asset_entries if item.get("side") == "CREDIT"]
                        debits = [item for item in asset_entries if item.get("side") == "DEBIT"]
                        if len(asset_entries) != 2 or len(credits) != 1 or len(debits) != 1:
                            raise EconomyError("Recognized payroll must contain exactly two cash asset entries.")
                        source_id = str(credits[0].get("account_id", ""))
                        destination_id = str(debits[0].get("account_id", ""))
                        source = next((a for a in accounts if a["account_id"] == source_id), None)
                        destination = next((a for a in accounts if a["account_id"] == destination_id), None)
                        net = int(credits[0]["amount_minor"])
                        if source is None or destination is None or source.get("owner_type") != "ORGANIZATION" or source.get("owner_id") != organization_id or destination.get("owner_type") != "AGENT" or destination.get("owner_id") != employee_id or net != int(debits[0]["amount_minor"]) or gross != net + withheld:
                            raise EconomyError("Recognized payroll cash entries and gross salary do not reconcile.")
                        expense_id = _require_identifier(accounting.get("employer_expense_account_id"), "employer_expense_account_id")
                        income_id = _require_identifier(accounting.get("employee_income_account_id"), "employee_income_account_id")
                        expected = [
                            (source_id, "CREDIT", str(net)),
                            (destination_id, "DEBIT", str(net)),
                            (expense_id, "DEBIT", str(gross)),
                            (income_id, "CREDIT", str(gross)),
                        ]
                        def require_account(account_id: str, owner_type: str, owner_id: str, account_type: str) -> None:
                            account = next((a for a in accounts if a["account_id"] == account_id), None)
                            if account is None or account.get("owner_type") != owner_type or account.get("owner_id") != owner_id or account.get("account_type") != account_type or account.get("currency") != "SRT" or account.get("status") != "ACTIVE":
                                raise EconomyError(f"Payroll {account_type} account ownership or status is invalid.")
                        require_account(expense_id, "ORGANIZATION", organization_id, "EXPENSE")
                        require_account(income_id, "AGENT", employee_id, "REVENUE")
                        liability_id = accounting.get("employer_tax_payable_account_id") or ""
                        employee_tax_id = accounting.get("employee_tax_expense_account_id") or ""
                        if withheld:
                            liability_id = _require_identifier(liability_id, "employer_tax_payable_account_id")
                            employee_tax_id = _require_identifier(employee_tax_id, "employee_tax_expense_account_id")
                            require_account(liability_id, "ORGANIZATION", organization_id, "LIABILITY")
                            require_account(employee_tax_id, "AGENT", employee_id, "EXPENSE")
                            expected.extend([(liability_id, "CREDIT", str(withheld)), (employee_tax_id, "DEBIT", str(withheld))])
                        elif liability_id or employee_tax_id:
                            raise EconomyError("Zero-withholding payroll must not post tax accounting accounts.")
                        if sorted(actual) != sorted(expected):
                            raise EconomyError("Recognized payroll journal entries do not match gross pay, withholding and cash transfer.")
                elif accounting is not None:
                    if not isinstance(accounting, dict) or accounting.get("kind") != "PAYROLL_TAX_REMITTANCE" or transaction.get("actor_id") != "OWNER" or transaction.get("timestamp") != event["occurred_at"] or transaction.get("transaction_type") != "INTERNAL_TRANSFER" or not str(transaction.get("operation_id", "")).startswith("PAYROLLTAX-") or not str(transaction.get("reference", "")).startswith("PAYROLL-TAX-"):
                        raise EconomyError("Payroll tax remittance accounting metadata is invalid.")
                    organization_id = _require_identifier(accounting.get("organization_id"), "payroll organization_id")
                    government_id = _require_identifier(accounting.get("government_id"), "payroll government_id")
                    actual = []
                    for entry in posted_entries:
                        if not isinstance(entry, dict):
                            raise EconomyError("Stored payroll tax remittance journal entry is invalid.")
                        account_id = str(entry.get("account_id", ""))
                        account = next((a for a in accounts if a["account_id"] == account_id), None)
                        try:
                            amount = int(entry.get("amount_minor"))
                        except (TypeError, ValueError):
                            amount = 0
                        if account is None or account.get("status") != "ACTIVE" or account.get("currency") != "SRT" or amount <= 0:
                            raise EconomyError("Payroll tax remittance requires active SRT accounts and positive amounts.")
                        actual.append((account_id, str(entry.get("side", "")), str(amount)))
                    asset_entries = [
                        item for item in posted_entries
                        if next((a for a in accounts if a["account_id"] == str(item.get("account_id", ""))), {}).get("account_type") == "ASSET"
                    ]
                    credits = [item for item in asset_entries if item.get("side") == "CREDIT"]
                    debits = [item for item in asset_entries if item.get("side") == "DEBIT"]
                    if len(asset_entries) != 2 or len(credits) != 1 or len(debits) != 1:
                        raise EconomyError("Payroll tax remittance must contain exactly two cash asset entries.")
                    source_id, destination_id = str(credits[0]["account_id"]), str(debits[0]["account_id"])
                    source = next((a for a in accounts if a["account_id"] == source_id), None)
                    destination = next((a for a in accounts if a["account_id"] == destination_id), None)
                    amount = int(credits[0]["amount_minor"])
                    if source is None or destination is None or source.get("owner_type") != "ORGANIZATION" or source.get("owner_id") != organization_id or destination.get("owner_type") != "GOVERNMENT" or destination.get("owner_id") != government_id or amount != int(debits[0]["amount_minor"]):
                        raise EconomyError("Payroll tax remittance cash entries must transfer the correct amount from employer to government.")
                    liability_id = _require_identifier(accounting.get("employer_tax_payable_account_id"), "employer_tax_payable_account_id")
                    revenue_id = _require_identifier(accounting.get("government_tax_revenue_account_id"), "government_tax_revenue_account_id")
                    expected = sorted([
                        (source_id, "CREDIT", str(amount)),
                        (destination_id, "DEBIT", str(amount)),
                        (liability_id, "DEBIT", str(amount)),
                        (revenue_id, "CREDIT", str(amount)),
                    ])
                    liability = next((a for a in accounts if a["account_id"] == liability_id), None)
                    revenue = next((a for a in accounts if a["account_id"] == revenue_id), None)
                    if liability is None or liability.get("owner_type") != "ORGANIZATION" or liability.get("owner_id") != organization_id or liability.get("account_type") != "LIABILITY" or liability.get("currency") != "SRT" or liability.get("status") != "ACTIVE":
                        raise EconomyError("Payroll tax payable account must belong to the employer.")
                    if revenue is None or revenue.get("owner_type") != "GOVERNMENT" or revenue.get("owner_id") != government_id or revenue.get("account_type") != "REVENUE" or revenue.get("currency") != "SRT" or revenue.get("status") != "ACTIVE":
                        raise EconomyError("Payroll tax revenue account must belong to the receiving government.")
                    if sorted(actual) != expected:
                        raise EconomyError("Payroll tax remittance journal entries do not match the authorized accounts and amount.")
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

            elif event_type == "economy.payroll_withholding_reversed":
                self._verify_owner_payload_signature(event_type, payload)
                transaction = payload.get("transaction")
                posted_entries = payload.get("entries")
                original_transaction_id = payload.get("original_transaction_id")
                reason = payload.get("reason")
                if (
                    not isinstance(transaction, dict)
                    or not isinstance(posted_entries, list)
                    or not isinstance(original_transaction_id, str)
                    or not original_transaction_id.strip()
                    or not isinstance(reason, str)
                    or not reason.strip()
                    or len(reason) > 1000
                ):
                    raise EconomyError("Stored payroll withholding reversal payload is invalid.")
                original = next(
                    (
                        item for item in transactions
                        if item["transaction_id"] == original_transaction_id
                    ),
                    None,
                )
                if original is None or (
                    original["transaction_type"] != "INTERNAL_TRANSFER"
                    or not original["operation_id"].startswith("PAYROLLTAX-")
                    or not original["reference"].startswith("PAYROLL-TAX-")
                    or original["actor_id"] != "OWNER"
                ):
                    raise EconomyError(
                        "Only an owner-authorized payroll withholding transfer may be reversed."
                    )
                if any(
                    item["transaction_type"] == "REVERSAL"
                    and item["reverses_transaction_id"] == original_transaction_id
                    for item in transactions
                ):
                    raise EconomyError("Payroll withholding transaction has already been reversed.")
                expected_reference = f"PAYROLL-TAX-REVERSAL-{original_transaction_id}"
                expected_description = (
                    f"Payroll withholding reversal for {original_transaction_id}: {reason.strip()}"
                )
                if (
                    transaction.get("actor_id") != "OWNER"
                    or transaction.get("operation_id")
                    != f"PAYROLL-WITHHOLDING-REVERSAL-{original_transaction_id}"
                    or transaction.get("transaction_type") != "REVERSAL"
                    or transaction.get("status") != "POSTED"
                    or transaction.get("timestamp") != event["occurred_at"]
                    or transaction.get("reverses_transaction_id") != original_transaction_id
                    or transaction.get("reference") != expected_reference
                    or transaction.get("description") != expected_description
                ):
                    raise EconomyError("Stored payroll withholding reversal metadata is invalid.")
                original_entries = [
                    item for item in entries
                    if item["transaction_id"] == original_transaction_id
                ]
                expected_entries = sorted(
                    (
                        item["account_id"],
                        "CREDIT" if item["side"] == "DEBIT" else "DEBIT",
                        item["amount_minor"],
                    )
                    for item in original_entries
                )
                actual_entries = []
                for item in posted_entries:
                    if not isinstance(item, dict):
                        raise EconomyError("Stored payroll withholding reversal entry is invalid.")
                    actual_entries.append((
                        str(item.get("account_id", "")),
                        str(item.get("side", "")),
                        str(item.get("amount_minor", "")),
                    ))
                if sorted(actual_entries) != expected_entries:
                    raise EconomyError(
                        "Payroll withholding reversal entries must exactly invert the original transfer."
                    )
                transactions.append({
                    field: str(transaction.get(field, ""))
                    for field in TRANSACTION_FIELDS
                })
                for item in posted_entries:
                    entries.append({
                        field: str(item.get(field, ""))
                        for field in JOURNAL_FIELDS
                    })

            elif event_type == "economy.issuance_requested":
                request = payload.get("request")
                if not isinstance(request, dict):
                    raise EconomyError("Stored issuance request has an invalid payload.")
                request_id = _require_identifier(request.get("request_id"), "request_id")
                if request_id in issuance_requests:
                    raise EconomyError(f"Duplicate issuance request: {request_id}")
                normalized = {
                    "request_id": request_id,
                    "requester_id": _require_identifier(request.get("requester_id"), "requester_id"),
                    "beneficiary_account_id": _require_identifier(
                        request.get("beneficiary_account_id"), "beneficiary_account_id"
                    ),
                    "amount_minor": _require_amount(request.get("amount_minor")),
                    "purpose": _require_text(request.get("purpose"), "purpose"),
                    "justification": _require_text(request.get("justification"), "justification"),
                    "reference": _require_text(request.get("reference"), "reference"),
                    "created_at": str(request.get("created_at", "")),
                    "event_id": event["event_id"],
                    "status": "PROPOSED",
                }
                issuance_requests[request_id] = normalized

            elif event_type == "economy.development_reward_contract_approved":
                self._verify_owner_payload_signature(event_type, payload)
                contract = payload.get("contract")
                if not isinstance(contract, dict):
                    raise EconomyError("Stored development reward contract is invalid.")
                work_item_id = _require_identifier(contract.get("work_item_id"), "work_item_id")
                if work_item_id in reward_contracts:
                    raise EconomyError(f"A development reward contract already exists for {work_item_id}.")
                contract_id = _require_identifier(contract.get("contract_id"), "contract_id")
                agent_id = _require_identifier(contract.get("agent_id"), "agent_id")
                agent_account_id = _require_identifier(contract.get("agent_account_id"), "agent_account_id")
                budget_account_id = _require_identifier(contract.get("budget_account_id"), "budget_account_id")
                amount_minor = _require_amount(contract.get("amount_minor"))
                acceptance_criteria = _require_text(contract.get("acceptance_criteria"), "acceptance_criteria")
                approval_reference = _require_text(contract.get("approval_reference"), "approval_reference")
                task = work_items.get(work_item_id)
                if task is None or task["status"] != "ASSIGNED" or task["assignee_id"] != agent_id:
                    raise EconomyError("A reward contract must be approved for the assigned agent before work starts.")
                if contract_id != _reward_contract_id(work_item_id):
                    raise EconomyError("Development reward contract ID does not match its work item.")
                if contract.get("approved_by") != "OWNER":
                    raise EconomyError("Development reward contracts require owner approval.")
                reward_contracts[work_item_id] = {
                    "contract_id": contract_id,
                    "work_item_id": work_item_id,
                    "organization_id": _require_identifier(contract.get("organization_id"), "organization_id"),
                    "agent_id": agent_id,
                    "agent_account_id": agent_account_id,
                    "budget_account_id": budget_account_id,
                    "amount_minor": amount_minor,
                    "acceptance_criteria": acceptance_criteria,
                    "approval_reference": approval_reference,
                    "approved_by": "OWNER",
                    "approved_at": event["occurred_at"],
                    "event_id": event["event_id"],
                    "status": "CONTRACT_APPROVED",
                    "transaction_id": "",
                    "paid_at": "",
                }

            elif event_type == "economy.development_reward_waiting_for_funds":
                work_item_id = _require_identifier(payload.get("work_item_id"), "work_item_id")
                contract = reward_contracts.get(work_item_id)
                accepted_event = accepted_work_events.get(work_item_id)
                if contract is None or accepted_event is None:
                    raise EconomyError("A reward can wait for funds only after owner acceptance.")
                if payload.get("acceptance_event_id") != accepted_event["event_id"]:
                    raise EconomyError("Reward funding notice references the wrong acceptance event.")
                if payload.get("contract_id") != contract["contract_id"]:
                    raise EconomyError("Reward funding notice references the wrong contract.")
                reward_waiting.add(work_item_id)
                contract["status"] = "ACCEPTED_AWAITING_FUNDS"

            elif event_type == "economy.development_reward_contract_cancelled":
                self._verify_owner_payload_signature(event_type, payload)
                work_item_id = _require_identifier(payload.get("work_item_id"), "work_item_id")
                contract = reward_contracts.get(work_item_id)
                if contract is None or work_item_id in reward_paid:
                    raise EconomyError("Only an unpaid development reward contract can be cancelled.")
                if work_item_id in accepted_work_events:
                    raise EconomyError("An owner-accepted development reward is already owed and cannot be cancelled.")
                if payload.get("contract_id") != contract["contract_id"]:
                    raise EconomyError("Reward contract cancellation references the wrong contract.")
                if payload.get("contract_event_id") != contract["event_id"]:
                    raise EconomyError("Reward contract cancellation does not reference its approval event.")
                if payload.get("cancelled_by") != "OWNER":
                    raise EconomyError("Only OWNER may cancel a development reward contract.")
                contract["status"] = "CANCELLED"
                contract["cancelled_at"] = event["occurred_at"]
                contract["cancellation_reason"] = _require_text(
                    payload.get("reason"), "cancellation reason"
                )
                reward_waiting.discard(work_item_id)

            elif event_type == "economy.development_reward_paid":
                self._verify_owner_payload_signature(event_type, payload)
                work_item_id = _require_identifier(payload.get("work_item_id"), "work_item_id")
                contract = reward_contracts.get(work_item_id)
                accepted_event = accepted_work_events.get(work_item_id)
                if contract is None or accepted_event is None:
                    raise EconomyError("A development reward can be paid only after an approved contract and owner acceptance.")
                if work_item_id in reward_paid:
                    raise EconomyError(f"Development reward already paid for {work_item_id}.")
                if payload.get("contract_id") != contract["contract_id"]:
                    raise EconomyError("Development reward payout references the wrong contract.")
                if payload.get("contract_event_id") != contract["event_id"]:
                    raise EconomyError("Development reward payout does not reference its approved contract.")
                if payload.get("acceptance_event_id") != accepted_event["event_id"]:
                    raise EconomyError("Development reward payout does not reference owner acceptance.")
                if payload.get("paid_by") != "OWNER":
                    raise EconomyError("Development reward payout requires owner authorization.")
                transaction = payload.get("transaction")
                posted_entries = payload.get("entries")
                if not isinstance(transaction, dict) or not isinstance(posted_entries, list):
                    raise EconomyError("Development reward payout has an invalid journal payload.")
                expected_entries = sorted([
                    (contract["agent_account_id"], "DEBIT", str(contract["amount_minor"])),
                    (contract["budget_account_id"], "CREDIT", str(contract["amount_minor"])),
                ])
                actual_entries = []
                for entry in posted_entries:
                    if not isinstance(entry, dict):
                        raise EconomyError("Development reward journal entry is invalid.")
                    actual_entries.append((
                        str(entry.get("account_id", "")),
                        str(entry.get("side", "")),
                        str(entry.get("amount_minor", "")),
                    ))
                mismatches = []
                if transaction.get("transaction_type") != "DEVELOPMENT_REWARD":
                    mismatches.append("transaction_type")
                if transaction.get("status") != "POSTED":
                    mismatches.append("status")
                if transaction.get("actor_id") != "OWNER":
                    mismatches.append("actor_id")
                if transaction.get("operation_id") != _reward_operation_id(contract["contract_id"]):
                    mismatches.append("operation_id")
                if transaction.get("reference") != contract["work_item_id"]:
                    mismatches.append("reference")
                if transaction.get("description") != f"Development reward {contract['contract_id']} for {contract['work_item_id']}":
                    mismatches.append("description")
                if transaction.get("timestamp") != event["occurred_at"]:
                    mismatches.append("timestamp")
                if transaction.get("reverses_transaction_id"):
                    mismatches.append("reverses_transaction_id")
                if len(posted_entries) != 2:
                    mismatches.append("entry_count")
                if sorted(actual_entries) != expected_entries:
                    mismatches.append("journal_entries")
                if mismatches:
                    raise EconomyError(
                        "Development reward payout does not match its approved contract: "
                        + ", ".join(mismatches)
                    )
                transactions.append({
                    field: str(transaction.get(field, ""))
                    for field in TRANSACTION_FIELDS
                })
                for entry in posted_entries:
                    entries.append({
                        field: str(entry.get(field, ""))
                        for field in JOURNAL_FIELDS
                    })
                reward_paid.add(work_item_id)
                reward_waiting.discard(work_item_id)
                contract["status"] = "PAID"
                contract["transaction_id"] = transaction["transaction_id"]
                contract["paid_at"] = event["occurred_at"]

            elif event_type == "economy.issuance_approved":
                self._verify_owner_payload_signature(event_type, payload)
                approval = payload.get("approval")
                if not isinstance(approval, dict):
                    raise EconomyError("Stored issuance approval has an invalid payload.")
                request_id = _require_identifier(approval.get("request_id"), "request_id")
                request = issuance_requests.get(request_id)
                if request is None:
                    raise EconomyError("Issuance approval references an unknown request.")
                if request["status"] != "PROPOSED" or request_id in issuance_approvals:
                    raise EconomyError("Issuance request was approved more than once or is no longer PROPOSED.")
                if approval.get("approver_id") != "OWNER":
                    raise EconomyError("Only OWNER may approve an SRT issuance.")
                if approval.get("request_event_id") != request["event_id"]:
                    raise EconomyError("Issuance approval does not match the original request event.")
                if approval.get("owner_confirmation") != _issuance_approval_phrase(request):
                    raise EconomyError("Issuance approval confirmation does not match the exact request.")
                frozen_fields = (
                    "beneficiary_account_id", "amount_minor", "purpose",
                    "justification", "reference",
                )
                if any(approval.get(field) != request[field] for field in frozen_fields):
                    raise EconomyError("Issuance approval cannot alter the requested terms.")
                approval_record = {
                    "request_id": request_id,
                    "approver_id": "OWNER",
                    "request_event_id": request["event_id"],
                    "approval_reference": _require_text(
                        approval.get("approval_reference"), "approval_reference"
                    ),
                    "event_id": event["event_id"],
                    "approved_at": event["occurred_at"],
                    "status": "APPROVED",
                }
                issuance_approvals[request_id] = approval_record
                request["status"] = "APPROVED"

            elif event_type == "economy.issuance_executed":
                self._verify_owner_payload_signature(event_type, payload)
                request_id = _require_identifier(payload.get("request_id"), "request_id")
                request = issuance_requests.get(request_id)
                approval = issuance_approvals.get(request_id)
                if request is None or approval is None or request["status"] != "APPROVED":
                    raise EconomyError("Issuance execution requires an owner-approved request.")
                if request_id in issuance_executions:
                    raise EconomyError(f"Issuance request was executed more than once: {request_id}")
                if payload.get("approval_event_id") != approval["event_id"]:
                    raise EconomyError("Issuance execution does not reference its owner approval.")
                transaction = payload.get("transaction")
                posted_entries = payload.get("entries")
                if not isinstance(transaction, dict) or not isinstance(posted_entries, list):
                    raise EconomyError("Stored issuance execution has an invalid journal payload.")
                if (
                    transaction.get("transaction_type") != "OWNER_APPROVED_ISSUANCE"
                    or transaction.get("status") != "POSTED"
                    or transaction.get("actor_id") != "OWNER"
                    or transaction.get("operation_id") != _issuance_operation_id(request_id)
                    or transaction.get("reference") != approval["approval_reference"]
                    or transaction.get("description") != f"Owner-approved SRT issuance: {request['purpose']}"
                    or transaction.get("timestamp") != event["occurred_at"]
                    or transaction.get("reverses_transaction_id")
                ):
                    raise EconomyError("Issuance transaction does not match its approved request.")
                expected_entries = sorted([
                    (request["beneficiary_account_id"], "DEBIT", str(request["amount_minor"])),
                    (CIRCULATION_ACCOUNT_ID, "CREDIT", str(request["amount_minor"])),
                ])
                actual_entries = []
                for entry in posted_entries:
                    if not isinstance(entry, dict):
                        raise EconomyError("Stored issuance journal entry has an invalid payload.")
                    actual_entries.append((
                        str(entry.get("account_id", "")),
                        str(entry.get("side", "")),
                        str(entry.get("amount_minor", "")),
                    ))
                if len(posted_entries) != 2 or sorted(actual_entries) != expected_entries:
                    raise EconomyError(
                        "Issuance must debit the approved beneficiary and credit circulation by the exact amount."
                    )
                transactions.append({
                    field: str(transaction.get(field, ""))
                    for field in TRANSACTION_FIELDS
                })
                for entry in posted_entries:
                    entries.append({
                        field: str(entry.get(field, ""))
                        for field in JOURNAL_FIELDS
                    })
                issuance_executions.add(request_id)
                request["status"] = "EXECUTED"

        files = {
            ACCOUNTS_PATH: _csv_content(ACCOUNT_FIELDS, accounts),
            TRANSACTIONS_PATH: _csv_content(TRANSACTION_FIELDS, transactions),
            JOURNAL_PATH: _csv_content(JOURNAL_FIELDS, entries),
        }
        try:
            report = validate_economy_ledger(files)
        except LedgerValidationError as exc:
            raise EconomyError(f"Sandbox economy ledger validation failed: {exc}") from exc

        account_index = {item["account_id"]: item for item in accounts}
        for request_id, request in issuance_requests.items():
            beneficiary = account_index.get(request["beneficiary_account_id"])
            if beneficiary is None or beneficiary["account_type"] != "ASSET":
                raise EconomyError(
                    f"Issuance request {request_id} must target an existing ASSET account."
                )
        if issuance_executions:
            circulation = account_index.get(CIRCULATION_ACCOUNT_ID)
            if circulation is None or (
                circulation["owner_type"] != "BANK"
                or circulation["owner_id"] != "CENTRAL_BANK"
                or circulation["account_type"] != "LIABILITY"
                or circulation["normal_side"] != "CREDIT"
            ):
                raise EconomyError("Executed issuance requires the canonical circulation liability account.")
        for contract_id, contract in public_expenditure_contracts.items():
            budget = account_index.get(contract["budget_account_id"])
            payee = account_index.get(contract["payee_account_id"])
            if budget is None or (
                budget["owner_type"] != "GOVERNMENT"
                or budget["account_type"] != "ASSET"
                or budget["currency"] != "SRT"
                or budget["status"] != "ACTIVE"
            ):
                raise EconomyError(
                    f"Public expenditure contract {contract_id} requires an ACTIVE GOVERNMENT SRT asset budget account."
                )
            if payee is None or (
                payee["owner_type"] not in {"AGENT", "ORGANIZATION"}
                or payee["account_type"] != "ASSET"
                or payee["currency"] != "SRT"
                or payee["status"] != "ACTIVE"
            ):
                raise EconomyError(
                    f"Public expenditure contract {contract_id} requires an ACTIVE AGENT or ORGANIZATION SRT asset payee account."
                )
        for loan_id, loan in bank_loans.items():
            expected_accounts = (
                (
                    "bank_cash_account_id", "BANK", loan["bank_id"], "ASSET",
                    "Bank cash account",
                ),
                (
                    "bank_loan_asset_account_id", "BANK", loan["bank_id"], "ASSET",
                    "Bank loan portfolio account",
                ),
                (
                    "bank_interest_revenue_account_id", "BANK", loan["bank_id"], "REVENUE",
                    "Bank interest revenue account",
                ),
                (
                    "borrower_cash_account_id", loan["borrower_owner_type"],
                    loan["borrower_owner_id"], "ASSET", "Borrower cash account",
                ),
                (
                    "borrower_loan_liability_account_id", loan["borrower_owner_type"],
                    loan["borrower_owner_id"], "LIABILITY", "Borrower loan liability account",
                ),
                (
                    "borrower_interest_expense_account_id", loan["borrower_owner_type"],
                    loan["borrower_owner_id"], "EXPENSE", "Borrower interest expense account",
                ),
            )
            for field, owner_type, owner_id, account_type, label in expected_accounts:
                account = account_index.get(loan[field])
                if account is None or (
                    account["owner_type"] != owner_type
                    or account["owner_id"] != owner_id
                    or account["account_type"] != account_type
                    or account["currency"] != "SRT"
                    or account["status"] != "ACTIVE"
                ):
                    raise EconomyError(
                        f"Bank loan {loan_id} requires {label} owned by {owner_type} {owner_id} with type {account_type}."
                    )
            if len({
                loan["bank_cash_account_id"],
                loan["bank_loan_asset_account_id"],
                loan["bank_interest_revenue_account_id"],
                loan["borrower_cash_account_id"],
                loan["borrower_loan_liability_account_id"],
                loan["borrower_interest_expense_account_id"],
            }) != 6:
                raise EconomyError(f"Bank loan {loan_id} must use six distinct ledger accounts.")

        linked_investment_asset_accounts: set[str] = set()
        linked_bank_equity_accounts: set[str] = set()
        for capital_id, capital in bank_capital_accounts.items():
            expected_accounts = (
                ("bank_cash_account_id", "BANK", capital["bank_id"], "ASSET", "bank cash"),
                ("bank_equity_account_id", "BANK", capital["bank_id"], "EQUITY", "bank equity"),
                ("investor_cash_account_id", capital["investor_owner_type"], capital["investor_owner_id"], "ASSET", "investor cash"),
                ("investor_investment_asset_account_id", capital["investor_owner_type"], capital["investor_owner_id"], "ASSET", "investor bank investment"),
            )
            for field, owner_type, owner_id, account_type, label in expected_accounts:
                account = account_index.get(capital[field])
                if account is None or (
                    account["owner_type"] != owner_type
                    or account["owner_id"] != owner_id
                    or account["account_type"] != account_type
                    or account["currency"] != "SRT"
                    or account["status"] != "ACTIVE"
                ):
                    raise EconomyError(
                        f"Bank capital relationship {capital_id} requires an ACTIVE SRT {account_type} account for {label} owned by {owner_type} {owner_id}."
                    )
            if len({
                capital["bank_cash_account_id"],
                capital["bank_equity_account_id"],
                capital["investor_cash_account_id"],
                capital["investor_investment_asset_account_id"],
            }) != 4:
                raise EconomyError(
                    f"Bank capital relationship {capital_id} must use four distinct accounts."
                )
            if capital["investor_investment_asset_account_id"] in linked_investment_asset_accounts:
                raise EconomyError("An investor bank investment asset account cannot back more than one capital relationship.")
            linked_investment_asset_accounts.add(capital["investor_investment_asset_account_id"])
            linked_bank_equity_accounts.add(capital["bank_equity_account_id"])

        linked_customer_deposit_accounts: set[str] = set()
        for deposit_id, deposit in bank_deposit_accounts.items():
            expected_accounts = (
                ("bank_cash_account_id", "BANK", deposit["bank_id"], "ASSET", "bank cash"),
                ("bank_deposit_liability_account_id", "BANK", deposit["bank_id"], "LIABILITY", "bank deposit liability"),
                ("customer_cash_account_id", deposit["customer_owner_type"], deposit["customer_owner_id"], "ASSET", "customer cash"),
                ("customer_deposit_asset_account_id", deposit["customer_owner_type"], deposit["customer_owner_id"], "ASSET", "customer deposit claim"),
            )
            for field, owner_type, owner_id, account_type, label in expected_accounts:
                account = account_index.get(deposit[field])
                if account is None or (
                    account["owner_type"] != owner_type
                    or account["owner_id"] != owner_id
                    or account["account_type"] != account_type
                    or account["currency"] != "SRT"
                    or account["status"] != "ACTIVE"
                ):
                    raise EconomyError(
                        f"Bank deposit account {deposit_id} requires an ACTIVE SRT {account_type} account for {label} owned by {owner_type} {owner_id}."
                    )
            if len({
                deposit["bank_cash_account_id"],
                deposit["bank_deposit_liability_account_id"],
                deposit["customer_cash_account_id"],
                deposit["customer_deposit_asset_account_id"],
            }) != 4:
                raise EconomyError(
                    f"Bank deposit account {deposit_id} must use four distinct ledger accounts."
                )
            if deposit["customer_deposit_asset_account_id"] in linked_customer_deposit_accounts:
                raise EconomyError("A customer deposit asset account cannot back more than one bank deposit account.")
            linked_customer_deposit_accounts.add(deposit["customer_deposit_asset_account_id"])

        linked_deposit_assets = {
            deposit["customer_deposit_asset_account_id"]
            for deposit in bank_deposit_accounts.values()
        }
        linked_deposit_liabilities = {
            deposit["bank_deposit_liability_account_id"]
            for deposit in bank_deposit_accounts.values()
        }
        transaction_types = {
            transaction["transaction_id"]: transaction["transaction_type"]
            for transaction in transactions
        }
        for entry in entries:
            transaction_type = transaction_types.get(entry["transaction_id"])
            if (
                entry["account_id"] in linked_deposit_assets | linked_deposit_liabilities
                and transaction_type not in {"BANK_DEPOSIT", "BANK_WITHDRAWAL"}
            ):
                raise EconomyError(
                    "Linked bank deposit asset and liability accounts can be changed only by signed bank deposit/withdrawal events."
                )
            if (
                entry["account_id"] in linked_investment_asset_accounts | linked_bank_equity_accounts
                and transaction_type != "BANK_CAPITAL_CONTRIBUTION"
            ):
                raise EconomyError(
                    "Linked bank equity and investor investment accounts can be changed only by signed capital contribution events."
                )

        for policy_id, policy in sales_tax_policies.items():
            tax_account = account_index.get(policy["government_account_id"])
            if tax_account is None or (
                tax_account["owner_type"] != "GOVERNMENT"
                or tax_account["account_type"] != "ASSET"
                or tax_account["currency"] != "SRT"
                or tax_account["status"] != "ACTIVE"
            ):
                raise EconomyError(
                    f"Sales tax policy {policy_id} requires an ACTIVE GOVERNMENT SRT asset account."
                )
        for sale_event_id, collection in sales_tax_collections.items():
            sale = next(
                (item for item in market_sales if item["event_id"] == sale_event_id),
                None,
            )
            seller = account_index.get(collection["seller_account_id"])
            if sale is None or seller is None or (
                seller["owner_type"] != "ORGANIZATION"
                or seller["owner_id"] != sale["organization_id"]
                or seller["account_type"] != "ASSET"
                or seller["status"] != "ACTIVE"
            ):
                raise EconomyError("Collected sales tax must debit the active selling organization's SRT asset account.")
        for product_id, price in product_prices.items():
            seller = account_index.get(price["seller_account_id"])
            if seller is None or (
                seller["owner_type"] != "ORGANIZATION"
                or seller["owner_id"] != price["organization_id"]
                or seller["account_type"] != "ASSET"
                or seller["status"] != "ACTIVE"
            ):
                raise EconomyError(
                    f"Product price {product_id} requires an ACTIVE SRT asset account owned by its organization."
                )
        for order_id, order in customer_orders.items():
            if order["buyer_account_id"] is None:
                continue
            buyer = account_index.get(order["buyer_account_id"])
            seller = account_index.get(order["seller_account_id"])
            if buyer is None or buyer["status"] != "ACTIVE" or buyer["account_type"] != "ASSET":
                raise EconomyError(f"Customer order {order_id} has no active SRT buyer asset account.")
            if (
                order["buyer_owner_type"] != buyer["owner_type"]
                or order["buyer_owner_id"] != buyer["owner_id"]
            ):
                raise EconomyError(f"Customer order {order_id} buyer account ownership changed after order creation.")
            if seller is None or (
                seller["owner_type"] != "ORGANIZATION"
                or seller["owner_id"] != order["organization_id"]
                or seller["status"] != "ACTIVE"
                or seller["account_type"] != "ASSET"
            ):
                raise EconomyError(f"Customer order {order_id} has no active seller SRT account.")
        for work_item_id, contract in reward_contracts.items():
            task = work_items.get(work_item_id)
            recipient = account_index.get(contract["agent_account_id"])
            budget = account_index.get(contract["budget_account_id"])
            if task is None:
                raise EconomyError("Reward contract references a missing work item.")
            if contract["status"] != "CANCELLED" and task["assignee_id"] != contract["agent_id"]:
                raise EconomyError("Reward contract agent no longer matches the assigned work item.")
            if recipient is None or (
                recipient["owner_type"] != "AGENT"
                or recipient["owner_id"] != contract["agent_id"]
                or recipient["account_type"] != "ASSET"
                or recipient["status"] != "ACTIVE"
            ):
                raise EconomyError("Reward contract recipient must be an active SRT asset account owned by its agent.")
            if budget is None or (
                budget["owner_type"] not in {"ORGANIZATION", "GOVERNMENT", "SYSTEM"}
                or budget["account_type"] != "ASSET"
                or budget["status"] != "ACTIVE"
            ):
                raise EconomyError("Reward contract budget must be an active organizational asset account.")

        self._issuance_requests = issuance_requests
        self._issuance_approvals = issuance_approvals
        self._issuance_executions = issuance_executions
        self._development_reward_contracts = reward_contracts
        self._development_reward_waiting = reward_waiting
        self._development_reward_paid = reward_paid
        development_reserved: dict[str, int] = {}
        public_expenditure_reserved: dict[str, int] = {}
        bank_loan_reserved: dict[str, int] = {}
        reserved_by_budget: dict[str, int] = {}
        for contract in reward_contracts.values():
            if contract["status"] not in {"PAID", "CANCELLED"}:
                budget_id = contract["budget_account_id"]
                development_reserved[budget_id] = (
                    development_reserved.get(budget_id, 0) + contract["amount_minor"]
                )
        for contract in public_expenditure_contracts.values():
            if contract["status"] == "APPROVED":
                budget_id = contract["budget_account_id"]
                public_expenditure_reserved[budget_id] = (
                    public_expenditure_reserved.get(budget_id, 0) + contract["amount_minor"]
                )
        for loan in bank_loans.values():
            if loan["status"] == "APPROVED":
                bank_account_id = loan["bank_cash_account_id"]
                bank_loan_reserved[bank_account_id] = (
                    bank_loan_reserved.get(bank_account_id, 0) + loan["principal_minor"]
                )
        for budget_id, amount in development_reserved.items():
            reserved_by_budget[budget_id] = reserved_by_budget.get(budget_id, 0) + amount
        for budget_id, amount in public_expenditure_reserved.items():
            reserved_by_budget[budget_id] = reserved_by_budget.get(budget_id, 0) + amount
        for bank_account_id, amount in bank_loan_reserved.items():
            reserved_by_budget[bank_account_id] = reserved_by_budget.get(bank_account_id, 0) + amount
        self._development_reward_reserved = development_reserved
        self._public_expenditure_reserved = public_expenditure_reserved
        self._bank_loan_reserved = bank_loan_reserved
        self._reserved_funds_by_account = reserved_by_budget
        self._product_prices = product_prices
        self._customer_orders = customer_orders
        self._settled_customer_orders = settled_customer_orders
        self._market_sales = market_sales
        self._sales_tax_policies = sales_tax_policies
        self._sales_tax_collections = sales_tax_collections
        self._public_expenditure_contracts = public_expenditure_contracts
        self._bank_loans = bank_loans
        self._bank_capital_accounts = bank_capital_accounts
        self._bank_deposit_accounts = bank_deposit_accounts
        self._protected_bank_deposit_accounts = {
            account_id
            for deposit in bank_deposit_accounts.values()
            for account_id in (
                deposit["bank_deposit_liability_account_id"],
                deposit["customer_deposit_asset_account_id"],
            )
        }
        self._protected_bank_capital_accounts = {
            account_id
            for capital in bank_capital_accounts.values()
            for account_id in (
                capital["bank_equity_account_id"],
                capital["investor_investment_asset_account_id"],
            )
        }
        assessments = []
        for sale in market_sales:
            policy = _sales_tax_policy_for_sale(sales_tax_policies, sale)
            if policy is None:
                continue
            try:
                self._require_active_tax_law(
                    policy["legal_basis_law_id"],
                    sale["settled_at"],
                    sale["event_sequence"],
                )
            except EconomyError:
                policy = None
            if policy is None:
                continue
            tax_amount = _sales_tax_amount_minor(sale["total_price_minor"], policy["rate_bps"])
            if tax_amount <= 0:
                continue
            collection = sales_tax_collections.get(sale["event_id"])
            assessments.append({
                "sale_event_id": sale["event_id"],
                "sale_order_id": sale["order_id"],
                "organization_id": sale["organization_id"],
                "seller_account_id": sale["seller_account_id"],
                "government_account_id": policy["government_account_id"],
                "policy_id": policy["policy_id"],
                "legal_basis_law_id": policy["legal_basis_law_id"],
                "tax_base_minor": sale["total_price_minor"],
                "tax_base_srt": _format_srt(sale["total_price_minor"]),
                "rate_bps": policy["rate_bps"],
                "amount_minor": tax_amount,
                "amount_srt": _format_srt(tax_amount),
                "status": "PAID" if collection else "DUE",
                "transaction_id": collection["transaction_id"] if collection else "",
                "collected_at": collection["collected_at"] if collection else "",
            })
        self._sales_tax_assessments = assessments
        return accounts, transactions, entries, report

    @property
    def owner_auth_path(self):
        return self.engine.root / "agent_manager_data" / "security" / "owner_auth.json"

    def configure_owner_auth(self, secret: str, confirmation: str) -> dict[str, Any]:
        if not isinstance(secret, str) or len(secret) < 20:
            raise EconomyError("Owner secret must contain at least 20 characters.")
        if not hmac.compare_digest(secret, confirmation if isinstance(confirmation, str) else ""):
            raise EconomyError("Owner secret confirmation does not match.")
        path = self.owner_auth_path
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            raise EconomyError(
                "Owner authorization is already configured. Reset it manually while the sandbox is stopped."
            )
        salt = os.urandom(16)
        digest = hashlib.scrypt(
            secret.encode("utf-8"),
            salt=salt,
            n=2**14,
            r=8,
            p=1,
            dklen=32,
        )
        payload = {
            "version": 1,
            "algorithm": "scrypt",
            "salt": salt.hex(),
            "digest": digest.hex(),
            "n": 2**14,
            "r": 8,
            "p": 1,
        }
        try:
            with path.open("x", encoding="utf-8") as stream:
                json.dump(payload, stream, sort_keys=True)
                stream.write("\n")
            os.chmod(path, 0o600)
        except FileExistsError as exc:
            raise EconomyError("Owner authorization was configured concurrently.") from exc
        return {
            "configured": True,
            "secret_stored_in_plaintext": False,
            "credential_path": "agent_manager_data/security/owner_auth.json",
            "credential_is_git_ignored": True,
        }

    def _read_owner_credential(self) -> dict[str, Any]:
        try:
            payload = json.loads(self.owner_auth_path.read_text(encoding="utf-8"))
            if (
                not isinstance(payload, dict)
                or payload.get("version") != 1
                or payload.get("algorithm") != "scrypt"
                or payload.get("n") != 2**14
                or payload.get("r") != 8
                or payload.get("p") != 1
            ):
                raise ValueError("Unsupported owner-auth configuration.")
            salt = bytes.fromhex(payload["salt"])
            digest = bytes.fromhex(payload["digest"])
            if len(salt) != 16 or len(digest) != 32:
                raise ValueError("Invalid owner-auth credential lengths.")
            return payload
        except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
            raise EconomyError(
                "Owner authorization is not configured or its local credential file is invalid."
            ) from exc

    def _verify_owner_secret(self, secret: str) -> None:
        if not isinstance(secret, str) or not secret:
            raise EconomyError("Owner authorization secret is required for this operation.")
        payload = self._read_owner_credential()
        salt = bytes.fromhex(payload["salt"])
        expected = bytes.fromhex(payload["digest"])
        actual = hashlib.scrypt(
            secret.encode("utf-8"),
            salt=salt,
            n=payload["n"],
            r=payload["r"],
            p=payload["p"],
            dklen=32,
        )
        if not hmac.compare_digest(actual, expected):
            raise EconomyError("Owner authorization failed.")

    def _owner_signature_message(self, event_type: str, payload: dict[str, Any]) -> bytes:
        if not isinstance(event_type, str) or not isinstance(payload, dict):
            raise EconomyError("Owner signature requires an event type and payload object.")
        unsigned_payload = {
            key: value for key, value in payload.items()
            if key != "owner_signature"
        }
        try:
            envelope = json.dumps(
                {
                    "world_id": self.engine.world_id,
                    "event_type": event_type,
                    "payload": unsigned_payload,
                },
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            )
        except (TypeError, ValueError) as exc:
            raise EconomyError("Owner-signed event payload must be canonical JSON.") from exc
        return envelope.encode("utf-8")

    def _sign_owner_payload(
        self,
        event_type: str,
        payload: dict[str, Any],
        owner_secret: str,
    ) -> str:
        self._verify_owner_secret(owner_secret)
        credential = self._read_owner_credential()
        key = bytes.fromhex(credential["digest"])
        message = self._owner_signature_message(event_type, payload)
        return hmac.new(key, message, hashlib.sha256).hexdigest()

    def _verify_owner_payload_signature(
        self,
        event_type: str,
        payload: dict[str, Any],
    ) -> None:
        signature = payload.get("owner_signature") if isinstance(payload, dict) else None
        if not isinstance(signature, str) or len(signature) != 64:
            raise EconomyError(
                f"{event_type}: missing or invalid local owner HMAC signature."
            )
        credential = self._read_owner_credential()
        key = bytes.fromhex(credential["digest"])
        message = self._owner_signature_message(event_type, payload)
        expected = hmac.new(key, message, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise EconomyError(
                f"{event_type}: local owner HMAC signature verification failed."
            )

    def report(self) -> dict[str, Any]:
        accounts, transactions, entries, ledger = self._load_snapshot()
        account_rows = []
        total_assets_minor = 0
        circulation_liability_minor = 0
        for account in ledger.accounts:
            balance = ledger.balances_minor[account.account_id]
            if account.account_type == "ASSET":
                total_assets_minor += balance
            if account.account_id == CIRCULATION_ACCOUNT_ID:
                circulation_liability_minor = balance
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
            "circulation_liability_minor": circulation_liability_minor,
            "circulation_liability_srt": _format_srt(circulation_liability_minor),
            "accounts": account_rows,
            "reserved_funds_by_budget": [
                {
                    "budget_account_id": budget_id,
                    "reserved_minor": amount,
                    "reserved_srt": _format_srt(amount),
                    "development_reward_reserved_minor": self._development_reward_reserved.get(budget_id, 0),
                    "public_expenditure_reserved_minor": self._public_expenditure_reserved.get(budget_id, 0),
                    "balance_minor": ledger.balances_minor.get(budget_id, 0),
                    "available_minor": ledger.balances_minor.get(budget_id, 0) - amount,
                }
                for budget_id, amount in sorted(self._reserved_funds_by_account.items())
            ],
            "development_reward_contracts": [
                {
                    **contract,
                    "amount_srt": _format_srt(contract["amount_minor"]),
                }
                for contract in self._development_reward_contracts.values()
            ],
            "public_expenditure_contracts": [
                {
                    **contract,
                    "amount_srt": _format_srt(contract["amount_minor"]),
                }
                for contract in self._public_expenditure_contracts.values()
            ],
            "public_expenditure_committed_minor": sum(
                contract["amount_minor"]
                for contract in self._public_expenditure_contracts.values()
                if contract["status"] == "APPROVED"
            ),
            "public_expenditure_paid_minor": sum(
                contract["amount_minor"]
                for contract in self._public_expenditure_contracts.values()
                if contract["status"] == "PAID"
            ),
            "bank_deposit_accounts": [
                {
                    **deposit,
                    "balance_minor": ledger.balances_minor.get(
                        deposit["customer_deposit_asset_account_id"], 0
                    ),
                    "balance_srt": _format_srt(
                        ledger.balances_minor.get(
                            deposit["customer_deposit_asset_account_id"], 0
                        )
                    ),
                    "bank_liability_balance_minor": ledger.balances_minor.get(
                        deposit["bank_deposit_liability_account_id"], 0
                    ),
                    "payment_count": len(deposit["payments"]),
                }
                for deposit in self._bank_deposit_accounts.values()
            ],
            "bank_deposit_balance_total_minor": sum(
                ledger.balances_minor.get(
                    deposit["customer_deposit_asset_account_id"], 0
                )
                for deposit in self._bank_deposit_accounts.values()
            ),
            "bank_capital_accounts": [
                {
                    **capital,
                    "equity_balance_minor": ledger.balances_minor.get(
                        capital["bank_equity_account_id"], 0
                    ),
                    "equity_balance_srt": _format_srt(
                        ledger.balances_minor.get(
                            capital["bank_equity_account_id"], 0
                        )
                    ),
                    "investor_investment_balance_minor": ledger.balances_minor.get(
                        capital["investor_investment_asset_account_id"], 0
                    ),
                    "investor_investment_balance_srt": _format_srt(
                        ledger.balances_minor.get(
                            capital["investor_investment_asset_account_id"], 0
                        )
                    ),
                    "contribution_count": len(capital["contributions"]),
                    "capital_contributed_minor": sum(
                        item["amount_minor"] for item in capital["contributions"]
                    ),
                }
                for capital in self._bank_capital_accounts.values()
            ],
            "bank_loans": [
                {
                    **loan,
                    "principal_srt": _format_srt(loan["principal_minor"]),
                    "principal_outstanding_srt": _format_srt(
                        loan["principal_outstanding_minor"]
                    ),
                    "accrued_interest_srt": _format_srt(
                        loan["accrued_interest_minor"]
                    ),
                    "annual_interest_percent": loan["annual_interest_bps"] / 100,
                    "estimated_interest_due_minor": (
                        loan["accrued_interest_minor"]
                        + _loan_interest_minor(
                            loan["principal_outstanding_minor"],
                            loan["annual_interest_bps"],
                            loan["last_interest_at"],
                            utc_iso(self.engine.simulation_time),
                        )
                        if loan["status"] == "ACTIVE"
                        else loan["accrued_interest_minor"]
                    ),
                    "is_overdue": (
                        loan["status"] == "ACTIVE"
                        and self.engine.simulation_time > _parse_utc_timestamp(loan["due_at"])
                    ),
                }
                for loan in self._bank_loans.values()
            ],
            "bank_loan_committed_minor": sum(
                loan["principal_minor"]
                for loan in self._bank_loans.values()
                if loan["status"] == "APPROVED"
            ),
            "bank_loan_outstanding_principal_minor": sum(
                loan["principal_outstanding_minor"]
                for loan in self._bank_loans.values()
                if loan["status"] == "ACTIVE"
            ),
            "bank_loan_accrued_interest_minor": sum(
                loan["accrued_interest_minor"]
                for loan in self._bank_loans.values()
                if loan["status"] == "ACTIVE"
            ),
            "product_prices": [
                {
                    **price,
                    "unit_price_srt": _format_srt(price["unit_price_minor"]),
                }
                for price in self._product_prices.values()
            ],
            "market_sales": [
                {
                    **sale,
                    "unit_price_srt": _format_srt(sale["unit_price_minor"]),
                    "total_price_srt": _format_srt(sale["total_price_minor"]),
                }
                for sale in self._market_sales
            ],
            "market_sales_count": len(self._market_sales),
            "market_sales_total_minor": sum(item["total_price_minor"] for item in self._market_sales),
            "sales_tax_policies": [
                {
                    **policy,
                    "rate_percent": policy["rate_bps"] / 100,
                }
                for policy in self._sales_tax_policies.values()
            ],
            "sales_tax_assessments": list(self._sales_tax_assessments),
            "sales_tax_due_minor": sum(
                item["amount_minor"]
                for item in self._sales_tax_assessments
                if item["status"] == "DUE"
            ),
            "sales_tax_collected_minor": sum(
                item["amount_minor"]
                for item in self._sales_tax_assessments
                if item["status"] == "PAID"
            ),
            "sales_tax_due_srt": _format_srt(sum(
                item["amount_minor"]
                for item in self._sales_tax_assessments
                if item["status"] == "DUE"
            )),
            "sales_tax_collected_srt": _format_srt(sum(
                item["amount_minor"]
                for item in self._sales_tax_assessments
                if item["status"] == "PAID"
            )),
            "sales_tax_collection_count": len(self._sales_tax_collections),
            "issuance_requests": [
                {
                    "request_id": request["request_id"],
                    "requester_id": request["requester_id"],
                    "beneficiary_account_id": request["beneficiary_account_id"],
                    "amount_minor": request["amount_minor"],
                    "amount_srt": _format_srt(request["amount_minor"]),
                    "purpose": request["purpose"],
                    "justification": request["justification"],
                    "reference": request["reference"],
                    "created_at": request["created_at"],
                    "status": request["status"],
                    "approval_reference": self._issuance_approvals.get(request["request_id"], {}).get("approval_reference", ""),
                    "approved_at": self._issuance_approvals.get(request["request_id"], {}).get("approved_at", ""),
                }
                for request in self._issuance_requests.values()
            ],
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
            "sandbox_owner_approved_issuance_supported": True,
            "owner_approval_required_for_issuance": True,
            "payroll_enabled": True,
            "payroll_execution_scope": "SANDBOX_ONLY",
            "payroll_requires_owner_approved_salary_policy": True,
            "tax_collection_enabled": False,
            "sandbox_sales_tax_collection_supported": True,
            "official_world_modified": False,
        }

    def ensure_financial_account(
        self,
        owner_type: str,
        owner_id: str,
        account_type: str,
    ) -> dict[str, Any]:
        """Return a stable owner-specific EXPENSE or REVENUE account, creating it if needed."""
        owner_type = str(owner_type).strip().upper()
        owner_id = _require_identifier(owner_id, "owner_id")
        account_type = str(account_type).strip().upper()
        if account_type not in {"EXPENSE", "REVENUE", "LIABILITY"}:
            raise EconomyError("Financial accounts must be EXPENSE, REVENUE or LIABILITY.")
        if owner_type not in _ALLOWED_OWNER_TYPES:
            raise EconomyError("Unsupported financial account owner_type.")
        account_id = _financial_account_identifier(account_type, owner_type, owner_id)
        accounts, _, _, _ = self._load_snapshot()
        existing = next(
            (item for item in accounts if item["account_id"] == account_id),
            None,
        )
        if existing is not None:
            if (
                existing["owner_type"] != owner_type
                or existing["owner_id"] != owner_id
                or existing["account_type"] != account_type
                or existing["currency"] != "SRT"
                or existing["status"] != "ACTIVE"
            ):
                raise EconomyError("Existing financial account does not match its deterministic owner and type.")
            return {"account_id": account_id, "created": False, "account": existing}
        opened = self.open_account(
            account_id, owner_type, owner_id, "OWNER", account_type,
        )
        return {
            "account_id": account_id,
            "created": True,
            "account": opened["account"],
        }

    def open_account(
        self,
        account_id: str,
        owner_type: str,
        owner_id: str,
        actor_id: str,
        account_type: str = "ASSET",
    ) -> dict[str, Any]:
        account_id = _require_identifier(account_id, "account_id")
        owner_id = _require_identifier(owner_id, "owner_id")
        actor_id = _require_identifier(actor_id, "actor_id")
        owner_type = str(owner_type).strip().upper()
        account_type = str(account_type).strip().upper()
        if owner_type not in _ALLOWED_OWNER_TYPES:
            raise EconomyError("Unsupported account owner_type.")
        if account_type not in ACCOUNT_NORMAL_SIDES:
            raise EconomyError("Unsupported account_type.")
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
            "account_type": account_type,
            "normal_side": ACCOUNT_NORMAL_SIDES[account_type],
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
        owner_secret: str | None = None,
        transaction_type: str = "INTERNAL_TRANSFER",
        accounting: dict[str, Any] | None = None,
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
        if transaction_type not in {"INTERNAL_TRANSFER", "PAYROLL"}:
            raise EconomyError("transfer transaction_type must be INTERNAL_TRANSFER or PAYROLL.")
        if transaction_type == "PAYROLL" and actor_id != "OWNER":
            raise EconomyError("PAYROLL transfers require OWNER authorization.")
        if accounting is not None and not isinstance(accounting, dict):
            raise EconomyError("accounting must be an object when supplied.")
        self._verify_owner_secret(owner_secret or "")

        accounts, transactions, entries, ledger = self._load_snapshot()
        protected_deposit_accounts = self._protected_bank_deposit_accounts
        protected_capital_accounts = self._protected_bank_capital_accounts
        if (
            source_account_id in protected_deposit_accounts
            or destination_account_id in protected_deposit_accounts
        ):
            raise EconomyError(
                "Bank deposit asset and liability accounts can be changed only through bank deposit/withdrawal operations."
            )
        if (
            source_account_id in protected_capital_accounts
            or destination_account_id in protected_capital_accounts
        ):
            raise EconomyError(
                "Bank equity and investor investment accounts can be changed only through signed capital contribution operations."
            )
        posting_specs = [
            (source_account_id, "CREDIT", amount_minor),
            (destination_account_id, "DEBIT", amount_minor),
        ]
        accounting_payload = None
        if accounting is not None:
            accounting_payload = dict(accounting)
            kind = accounting_payload.get("kind")
            if kind == "PAYROLL_WAGE" and transaction_type == "PAYROLL":
                organization_id = _require_identifier(
                    accounting_payload.get("organization_id"), "payroll organization_id",
                )
                employee_id = _require_identifier(
                    accounting_payload.get("employee_id"), "payroll employee_id",
                )
                gross = _require_amount(accounting_payload.get("gross_amount_minor"))
                withheld = accounting_payload.get("withheld_amount_minor")
                if type(withheld) is not int or withheld < 0 or gross != amount_minor + withheld:
                    raise EconomyError("Payroll gross pay must equal net payment plus withholding.")
                expense_id = _require_identifier(
                    accounting_payload.get("employer_expense_account_id"),
                    "employer_expense_account_id",
                )
                income_id = _require_identifier(
                    accounting_payload.get("employee_income_account_id"),
                    "employee_income_account_id",
                )
                posting_specs.extend([
                    (expense_id, "DEBIT", gross),
                    (income_id, "CREDIT", gross),
                ])
                liability_id = accounting_payload.get("employer_tax_payable_account_id")
                employee_tax_id = accounting_payload.get("employee_tax_expense_account_id")
                if withheld:
                    liability_id = _require_identifier(
                        liability_id, "employer_tax_payable_account_id",
                    )
                    employee_tax_id = _require_identifier(
                        employee_tax_id, "employee_tax_expense_account_id",
                    )
                    posting_specs.extend([
                        (liability_id, "CREDIT", withheld),
                        (employee_tax_id, "DEBIT", withheld),
                    ])
                elif liability_id or employee_tax_id:
                    raise EconomyError("Zero-withholding payroll must not post tax accounts.")
                accounting_payload = {
                    "kind": "PAYROLL_WAGE",
                    "organization_id": organization_id,
                    "employee_id": employee_id,
                    "gross_amount_minor": gross,
                    "withheld_amount_minor": withheld,
                    "employer_expense_account_id": expense_id,
                    "employee_income_account_id": income_id,
                    "employer_tax_payable_account_id": liability_id or "",
                    "employee_tax_expense_account_id": employee_tax_id or "",
                }
            elif kind == "PAYROLL_TAX_REMITTANCE" and transaction_type == "INTERNAL_TRANSFER":
                if (
                    actor_id != "OWNER"
                    or not operation_id.startswith("PAYROLLTAX-")
                    or not reference.strip().startswith("PAYROLL-TAX-")
                ):
                    raise EconomyError("Payroll tax remittance requires the owner payroll-tax operation and reference.")
                organization_id = _require_identifier(
                    accounting_payload.get("organization_id"), "payroll organization_id",
                )
                government_id = _require_identifier(
                    accounting_payload.get("government_id"), "payroll government_id",
                )
                liability_id = _require_identifier(
                    accounting_payload.get("employer_tax_payable_account_id"),
                    "employer_tax_payable_account_id",
                )
                revenue_id = _require_identifier(
                    accounting_payload.get("government_tax_revenue_account_id"),
                    "government_tax_revenue_account_id",
                )
                posting_specs.extend([
                    (liability_id, "DEBIT", amount_minor),
                    (revenue_id, "CREDIT", amount_minor),
                ])
                accounting_payload = {
                    "kind": "PAYROLL_TAX_REMITTANCE",
                    "organization_id": organization_id,
                    "government_id": government_id,
                    "employer_tax_payable_account_id": liability_id,
                    "government_tax_revenue_account_id": revenue_id,
                }
            else:
                raise EconomyError("Unsupported accounting recognition for this transfer.")
        expected_entries = sorted(
            (account_id, side, str(value))
            for account_id, side, value in posting_specs
        )
        existing = next(
            (item for item in transactions if item["operation_id"] == operation_id),
            None,
        )
        if existing is not None:
            prior_entries = sorted(
                (item["account_id"], item["side"], item["amount_minor"])
                for item in entries
                if item["transaction_id"] == existing["transaction_id"]
            )
            same_request = (
                existing["actor_id"] == actor_id
                and existing["transaction_type"] == transaction_type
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
            raise EconomyError("Transfers require two asset accounts.")
        if transaction_type == "PAYROLL" and (
            source["owner_type"] != "ORGANIZATION"
            or destination["owner_type"] != "AGENT"
        ):
            raise EconomyError("PAYROLL must transfer from an organization asset account to an agent asset account.")
        if accounting_payload is not None:
            kind = accounting_payload["kind"]

            def require_financial_account(
                account_id: str,
                owner_type: str,
                owner_id: str,
                account_type: str,
            ) -> None:
                account = account_index.get(account_id)
                if account is None or (
                    account["owner_type"] != owner_type
                    or account["owner_id"] != owner_id
                    or account["account_type"] != account_type
                    or account["currency"] != "SRT"
                    or account["status"] != "ACTIVE"
                ):
                    raise EconomyError(
                        f"{account_type} accounting account must be an ACTIVE SRT account owned by {owner_type} {owner_id}."
                    )

            if kind == "PAYROLL_WAGE":
                if (
                    source["owner_id"] != accounting_payload["organization_id"]
                    or destination["owner_id"] != accounting_payload["employee_id"]
                ):
                    raise EconomyError("Payroll accounting owners must match the employer and employee asset accounts.")
                require_financial_account(
                    accounting_payload["employer_expense_account_id"],
                    "ORGANIZATION", accounting_payload["organization_id"], "EXPENSE",
                )
                require_financial_account(
                    accounting_payload["employee_income_account_id"],
                    "AGENT", accounting_payload["employee_id"], "REVENUE",
                )
                if accounting_payload["withheld_amount_minor"]:
                    require_financial_account(
                        accounting_payload["employer_tax_payable_account_id"],
                        "ORGANIZATION", accounting_payload["organization_id"], "LIABILITY",
                    )
                    require_financial_account(
                        accounting_payload["employee_tax_expense_account_id"],
                        "AGENT", accounting_payload["employee_id"], "EXPENSE",
                    )
            elif kind == "PAYROLL_TAX_REMITTANCE":
                if (
                    source["owner_type"] != "ORGANIZATION"
                    or source["owner_id"] != accounting_payload["organization_id"]
                    or destination["owner_type"] != "GOVERNMENT"
                    or destination["owner_id"] != accounting_payload["government_id"]
                ):
                    raise EconomyError("Payroll tax accounting owners must match the employer and government asset accounts.")
                require_financial_account(
                    accounting_payload["employer_tax_payable_account_id"],
                    "ORGANIZATION", accounting_payload["organization_id"], "LIABILITY",
                )
                require_financial_account(
                    accounting_payload["government_tax_revenue_account_id"],
                    "GOVERNMENT", accounting_payload["government_id"], "REVENUE",
                )
        if actor_id not in {source["owner_id"], "OWNER"}:
            raise EconomyError("Only the source account owner or sandbox owner may transfer these funds.")
        reserved_minor = self._reserved_funds_by_account.get(source_account_id, 0)
        available_minor = ledger.balances_minor.get(source_account_id, 0) - reserved_minor
        if amount_minor > available_minor:
            raise EconomyError(
                f"Transfer would overdraw or spend reserved budget funds: requested {amount_minor}, available {max(available_minor, 0)}."
            )

        transaction_number = len(transactions) + 1
        transaction_id = f"TXN-{transaction_number:08d}"
        entry_number = len(entries) + 1
        timestamp = _next_transaction_timestamp(self.engine.simulation_time, transactions)
        transaction = {
            "transaction_id": transaction_id,
            "operation_id": operation_id,
            "actor_id": actor_id,
            "timestamp": timestamp,
            "transaction_type": transaction_type,
            "status": "POSTED",
            "reference": reference.strip(),
            "description": description.strip(),
            "reverses_transaction_id": "",
        }
        posted_entries = [
            {
                "entry_id": f"ENT-{entry_number + index:08d}",
                "transaction_id": transaction_id,
                "account_id": account_id,
                "side": side,
                "amount_minor": str(value),
            }
            for index, (account_id, side, value) in enumerate(posting_specs)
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

        posting_payload = {"transaction": transaction, "entries": posted_entries}
        if accounting_payload is not None:
            posting_payload["accounting"] = accounting_payload
        posting_payload["owner_signature"] = self._sign_owner_payload(
            "economy.transaction_posted",
            posting_payload,
            owner_secret or "",
        )
        self.engine.record_domain_event(
            "economy.transaction_posted",
            posting_payload,
            occurred_at=timestamp,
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


    def reverse_payroll_withholding(
        self,
        transaction_id: str,
        reason: str,
        owner_secret: str,
    ) -> dict[str, Any]:
        self._verify_owner_secret(owner_secret)
        transaction_id = _require_identifier(transaction_id, "transaction_id")
        reason = _require_text(reason, "reversal reason")
        if len(reason) > 1000:
            raise EconomyError("Payroll withholding reversal reason must not exceed 1000 characters.")

        accounts, transactions, entries, _ = self._load_snapshot()
        original = next(
            (item for item in transactions if item["transaction_id"] == transaction_id),
            None,
        )
        if original is None or (
            original["transaction_type"] != "INTERNAL_TRANSFER"
            or not original["operation_id"].startswith("PAYROLLTAX-")
            or not original["reference"].startswith("PAYROLL-TAX-")
            or original["actor_id"] != "OWNER"
        ):
            raise EconomyError(
                "Only an owner-authorized payroll withholding transfer may be reversed."
            )

        operation_id = f"PAYROLL-WITHHOLDING-REVERSAL-{transaction_id}"
        reference = f"PAYROLL-TAX-REVERSAL-{transaction_id}"
        description = f"Payroll withholding reversal for {transaction_id}: {reason}"
        existing = next(
            (item for item in transactions if item["operation_id"] == operation_id),
            None,
        )
        if existing is not None:
            if (
                existing["transaction_type"] == "REVERSAL"
                and existing["reverses_transaction_id"] == transaction_id
                and existing["reference"] == reference
                and existing["description"] == description
            ):
                return {
                    "reversed": True,
                    "created": False,
                    "idempotent_replay": True,
                    "transaction_id": existing["transaction_id"],
                    "original_transaction_id": transaction_id,
                    "timestamp": existing["timestamp"],
                    "official_world_modified": False,
                }
            raise EconomyError("Payroll withholding reversal operation ID already exists with different details.")

        if any(
            item["transaction_type"] == "REVERSAL"
            and item["reverses_transaction_id"] == transaction_id
            for item in transactions
        ):
            raise EconomyError("Payroll withholding transaction has already been reversed.")

        original_entries = [
            item for item in entries
            if item["transaction_id"] == transaction_id
        ]
        if len(original_entries) not in {2, 4}:
            raise EconomyError("Payroll withholding transfer must have two legacy or four recognized journal entries.")
        account_index = {item["account_id"]: item for item in accounts}
        for entry in original_entries:
            account = account_index.get(entry["account_id"])
            if account is None or account["status"] != "ACTIVE":
                raise EconomyError(
                    "Payroll withholding cannot be reversed after an involved account has been closed."
                )

        transaction_number = len(transactions) + 1
        reversal_id = f"TXN-{transaction_number:08d}"
        entry_number = len(entries) + 1
        timestamp = _next_transaction_timestamp(self.engine.simulation_time, transactions)
        reversal = {
            "transaction_id": reversal_id,
            "operation_id": operation_id,
            "actor_id": "OWNER",
            "timestamp": timestamp,
            "transaction_type": "REVERSAL",
            "status": "POSTED",
            "reference": reference,
            "description": description,
            "reverses_transaction_id": transaction_id,
        }
        reversal_entries = [
            {
                "entry_id": f"ENT-{entry_number + index:08d}",
                "transaction_id": reversal_id,
                "account_id": item["account_id"],
                "side": "CREDIT" if item["side"] == "DEBIT" else "DEBIT",
                "amount_minor": item["amount_minor"],
            }
            for index, item in enumerate(original_entries)
        ]
        prospective_files = {
            ACCOUNTS_PATH: _csv_content(ACCOUNT_FIELDS, accounts),
            TRANSACTIONS_PATH: _csv_content(
                TRANSACTION_FIELDS, transactions + [reversal],
            ),
            JOURNAL_PATH: _csv_content(
                JOURNAL_FIELDS, entries + reversal_entries,
            ),
        }
        try:
            validate_economy_ledger(prospective_files)
        except LedgerValidationError as exc:
            raise EconomyError(str(exc)) from exc

        payload = {
            "transaction": reversal,
            "entries": reversal_entries,
            "original_transaction_id": transaction_id,
            "reason": reason,
        }
        payload["owner_signature"] = self._sign_owner_payload(
            "economy.payroll_withholding_reversed",
            payload,
            owner_secret,
        )
        self.engine.record_domain_event(
            "economy.payroll_withholding_reversed",
            payload,
            occurred_at=timestamp,
        )
        return {
            "reversed": True,
            "created": True,
            "idempotent_replay": False,
            "transaction_id": reversal_id,
            "original_transaction_id": transaction_id,
            "amount_minor": sum(int(item["amount_minor"]) for item in original_entries),
            "timestamp": timestamp,
            "official_world_modified": False,
        }

    def open_circulation_account(self, actor_id: str, owner_secret: str) -> dict[str, Any]:
        if actor_id != "OWNER":
            raise EconomyError("Only OWNER may initialize the central-bank circulation account.")
        self._verify_owner_secret(owner_secret)
        accounts, _, _, _ = self._load_snapshot()
        expected = {
            "account_id": CIRCULATION_ACCOUNT_ID,
            "owner_type": "BANK",
            "owner_id": "CENTRAL_BANK",
            "currency": "SRT",
            "account_type": "LIABILITY",
            "normal_side": "CREDIT",
            "status": "ACTIVE",
            "closed_at": "",
        }
        existing = next(
            (item for item in accounts if item["account_id"] == CIRCULATION_ACCOUNT_ID),
            None,
        )
        if existing is not None:
            if existing != expected:
                raise EconomyError("The circulation account exists with conflicting properties.")
            return {"created": False, "account": existing, "balance_minor": 0}
        self.engine.record_domain_event(
            "economy.account_opened",
            {"account": expected, "actor_id": "OWNER"},
        )
        return {"created": True, "account": expected, "balance_minor": 0}

    def request_issuance(
        self,
        request_id: str,
        requester_id: str,
        beneficiary_account_id: str,
        amount_minor: int,
        purpose: str,
        justification: str,
        reference: str,
    ) -> dict[str, Any]:
        request_id = _require_identifier(request_id, "request_id")
        requester_id = _require_identifier(requester_id, "requester_id")
        beneficiary_account_id = _require_identifier(
            beneficiary_account_id, "beneficiary_account_id"
        )
        amount_minor = _require_amount(amount_minor)
        purpose = _require_text(purpose, "purpose")
        justification = _require_text(justification, "justification")
        reference = _require_text(reference, "reference")

        accounts, _, _, _ = self._load_snapshot()
        if request_id in self._issuance_requests:
            raise EconomyError(f"Issuance request already exists: {request_id}")
        account = next(
            (item for item in accounts if item["account_id"] == beneficiary_account_id),
            None,
        )
        if account is None or account["status"] != "ACTIVE" or account["account_type"] != "ASSET":
            raise EconomyError("Issuance beneficiary must be an existing ACTIVE ASSET account.")

        request = {
            "request_id": request_id,
            "requester_id": requester_id,
            "beneficiary_account_id": beneficiary_account_id,
            "amount_minor": amount_minor,
            "purpose": purpose,
            "justification": justification,
            "reference": reference,
            "created_at": utc_iso(self.engine.simulation_time),
        }
        event = self.engine.record_domain_event(
            "economy.issuance_requested",
            {"request": request},
        )
        return {
            "created": True,
            "status": "PROPOSED",
            "request": request,
            "request_event_id": event.event_id,
            "owner_approval_phrase": _issuance_approval_phrase(request),
            "approval_changes_no_balance": True,
            "execution_is_separate": True,
        }

    def approve_issuance(
        self,
        request_id: str,
        owner_secret: str,
        owner_confirmation: str,
        approval_reference: str,
    ) -> dict[str, Any]:
        request_id = _require_identifier(request_id, "request_id")
        self._verify_owner_secret(owner_secret)
        approval_reference = _require_text(approval_reference, "approval_reference")
        self._load_snapshot()
        request = self._issuance_requests.get(request_id)
        if request is None:
            raise EconomyError(f"Unknown issuance request: {request_id}")
        if request["status"] != "PROPOSED":
            raise EconomyError("Only a PROPOSED issuance request can be approved.")
        expected = _issuance_approval_phrase(request)
        if owner_confirmation != expected:
            raise EconomyError(
                "Owner confirmation must exactly match the request ID, amount and beneficiary."
            )
        approval = {
            "request_id": request_id,
            "approver_id": "OWNER",
            "request_event_id": request["event_id"],
            "beneficiary_account_id": request["beneficiary_account_id"],
            "amount_minor": request["amount_minor"],
            "purpose": request["purpose"],
            "justification": request["justification"],
            "reference": request["reference"],
            "approval_reference": approval_reference,
            "owner_confirmation": expected,
        }
        approval_payload = {"approval": approval}
        approval_payload["owner_signature"] = self._sign_owner_payload(
            "economy.issuance_approved",
            approval_payload,
            owner_secret,
        )
        event = self.engine.record_domain_event(
            "economy.issuance_approved",
            approval_payload,
        )
        return {
            "approved": True,
            "status": "APPROVED",
            "request_id": request_id,
            "amount_minor": request["amount_minor"],
            "approval_reference": approval_reference,
            "approval_event_id": event.event_id,
            "balance_changed": False,
            "execution_is_separate": True,
        }

    def execute_issuance(
        self,
        request_id: str,
        owner_secret: str,
        execution_confirmation: str,
    ) -> dict[str, Any]:
        request_id = _require_identifier(request_id, "request_id")
        self._verify_owner_secret(owner_secret)
        self._load_snapshot()
        request = self._issuance_requests.get(request_id)
        approval = self._issuance_approvals.get(request_id)
        if request_id in self._issuance_executions:
            raise EconomyError(f"Issuance request was already executed: {request_id}")
        if request is None or approval is None or request["status"] != "APPROVED":
            raise EconomyError("Issuance execution requires an APPROVED request.")
        expected_confirmation = _issuance_execution_phrase(request_id)
        if execution_confirmation != expected_confirmation:
            raise EconomyError(
                "Execution confirmation must exactly match the approved issuance request."
            )

        accounts, transactions, entries, _ = self._load_snapshot()
        account_index = {item["account_id"]: item for item in accounts}
        beneficiary = account_index.get(request["beneficiary_account_id"])
        circulation = account_index.get(CIRCULATION_ACCOUNT_ID)
        if beneficiary is None or beneficiary["status"] != "ACTIVE" or beneficiary["account_type"] != "ASSET":
            raise EconomyError("Approved issuance beneficiary is no longer an ACTIVE ASSET account.")
        if circulation is None or (
            circulation["owner_type"] != "BANK"
            or circulation["owner_id"] != "CENTRAL_BANK"
            or circulation["account_type"] != "LIABILITY"
            or circulation["normal_side"] != "CREDIT"
            or circulation["status"] != "ACTIVE"
        ):
            raise EconomyError("Initialize the canonical central-bank circulation account first.")

        amount_minor = request["amount_minor"]
        timestamp = _next_transaction_timestamp(self.engine.simulation_time, transactions)
        transaction_id = f"TXN-{len(transactions) + 1:08d}"
        entry_number = len(entries) + 1
        transaction = {
            "transaction_id": transaction_id,
            "operation_id": _issuance_operation_id(request_id),
            "actor_id": "OWNER",
            "timestamp": timestamp,
            "transaction_type": "OWNER_APPROVED_ISSUANCE",
            "status": "POSTED",
            "reference": approval["approval_reference"],
            "description": f"Owner-approved SRT issuance: {request['purpose']}",
            "reverses_transaction_id": "",
        }
        posted_entries = [
            {
                "entry_id": f"ENT-{entry_number:08d}",
                "transaction_id": transaction_id,
                "account_id": request["beneficiary_account_id"],
                "side": "DEBIT",
                "amount_minor": str(amount_minor),
            },
            {
                "entry_id": f"ENT-{entry_number + 1:08d}",
                "transaction_id": transaction_id,
                "account_id": CIRCULATION_ACCOUNT_ID,
                "side": "CREDIT",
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

        execution_payload = {
            "request_id": request_id,
            "approval_event_id": approval["event_id"],
            "transaction": transaction,
            "entries": posted_entries,
        }
        execution_payload["owner_signature"] = self._sign_owner_payload(
            "economy.issuance_executed",
            execution_payload,
            owner_secret,
        )
        event = self.engine.record_domain_event(
            "economy.issuance_executed",
            execution_payload,
            occurred_at=timestamp,
        )
        return {
            "executed": True,
            "status": "EXECUTED",
            "request_id": request_id,
            "transaction_id": transaction_id,
            "amount_minor": amount_minor,
            "amount_srt": _format_srt(amount_minor),
            "beneficiary_account_id": request["beneficiary_account_id"],
            "circulation_account_id": CIRCULATION_ACCOUNT_ID,
            "event_id": event.event_id,
        }


    def get_development_reward_contract(self, work_item_id: str) -> dict[str, Any] | None:
        work_item_id = _require_identifier(work_item_id, "work_item_id")
        self._load_snapshot()
        contract = self._development_reward_contracts.get(work_item_id)
        return dict(contract) if contract is not None else None

    def create_development_reward_contract(
        self,
        work_item_id: str,
        agent_id: str,
        agent_account_id: str,
        budget_account_id: str,
        amount_minor: int,
        acceptance_criteria: str,
        approval_reference: str,
        owner_secret: str,
    ) -> dict[str, Any]:
        self._verify_owner_secret(owner_secret)
        work_item_id = _require_identifier(work_item_id, "work_item_id")
        agent_id = _require_identifier(agent_id, "agent_id")
        agent_account_id = _require_identifier(agent_account_id, "agent_account_id")
        budget_account_id = _require_identifier(budget_account_id, "budget_account_id")
        amount_minor = _require_amount(amount_minor)
        acceptance_criteria = _require_text(acceptance_criteria, "acceptance_criteria")
        approval_reference = _require_text(approval_reference, "approval_reference")
        if len(acceptance_criteria) < 12 or len(acceptance_criteria) > 2000:
            raise EconomyError("Acceptance criteria must contain 12–2000 characters.")

        accounts, _, _, ledger = self._load_snapshot()
        if work_item_id in self._development_reward_contracts:
            raise EconomyError(f"A development reward contract already exists for {work_item_id}.")

        from .companies import CompanySimulator

        company = CompanySimulator(self.engine)
        item = next(
            (work for work in company.list_work_items() if work["work_item_id"] == work_item_id),
            None,
        )
        if item is None:
            raise EconomyError(f"Unknown work item: {work_item_id}")
        if item["status"] != "ASSIGNED":
            raise EconomyError("A reward contract must be approved after assignment and before work starts.")
        if item.get("assignee_id") != agent_id:
            raise EconomyError("Reward contract agent must match the assigned agent.")
        account_index = {account["account_id"]: account for account in accounts}
        agent_account = account_index.get(agent_account_id)
        budget_account = account_index.get(budget_account_id)
        if agent_account is None or (
            agent_account["owner_type"] != "AGENT"
            or agent_account["owner_id"] != agent_id
            or agent_account["account_type"] != "ASSET"
            or agent_account["status"] != "ACTIVE"
        ):
            raise EconomyError("Agent account must be an ACTIVE SRT ASSET account owned by the assigned agent.")
        if budget_account is None or (
            budget_account["owner_type"] not in {"ORGANIZATION", "GOVERNMENT", "SYSTEM"}
            or budget_account["account_type"] != "ASSET"
            or budget_account["status"] != "ACTIVE"
        ):
            raise EconomyError("Reward budget must be an ACTIVE organizational ASSET account.")
        if (
            budget_account["owner_type"] == "ORGANIZATION"
            and budget_account["owner_id"] != item["organization_id"]
        ):
            raise EconomyError("An organization may fund only reward contracts for its own work items.")
        if (
            budget_account["owner_type"] == "SYSTEM"
            and budget_account["owner_id"] not in {"SIMULATOR-DEVELOPMENT-BUDGET", "TREASURY"}
        ):
            raise EconomyError("SYSTEM reward funding must use the designated development budget or treasury account.")

        reserved_minor = self._reserved_funds_by_account.get(budget_account_id, 0)
        balance_minor = ledger.balances_minor.get(budget_account_id, 0)
        available_minor = balance_minor - reserved_minor
        if amount_minor > available_minor:
            raise EconomyError(
                f"Insufficient unreserved development budget: requested {amount_minor}, available {max(available_minor, 0)}."
            )

        contract_id = _reward_contract_id(work_item_id)
        contract = {
            "contract_id": contract_id,
            "work_item_id": work_item_id,
            "organization_id": item["organization_id"],
            "agent_id": agent_id,
            "agent_account_id": agent_account_id,
            "budget_account_id": budget_account_id,
            "amount_minor": amount_minor,
            "acceptance_criteria": acceptance_criteria,
            "approval_reference": approval_reference,
            "approved_by": "OWNER",
        }
        contract_payload = {"contract": contract}
        contract_payload["owner_signature"] = self._sign_owner_payload(
            "economy.development_reward_contract_approved",
            contract_payload,
            owner_secret,
        )
        event = self.engine.record_domain_event(
            "economy.development_reward_contract_approved",
            contract_payload,
        )
        return {
            "created": True,
            "status": "CONTRACT_APPROVED",
            **contract,
            "amount_srt": _format_srt(amount_minor),
            "event_id": event.event_id,
            "funds_reserved": True,
            "work_item_started": False,
        }

    def pay_development_reward(
        self,
        work_item_id: str,
        owner_secret: str,
    ) -> dict[str, Any]:
        self._verify_owner_secret(owner_secret)
        work_item_id = _require_identifier(work_item_id, "work_item_id")
        accounts, transactions, entries, ledger = self._load_snapshot()
        contract = self._development_reward_contracts.get(work_item_id)
        if contract is None:
            raise EconomyError(f"No approved development reward contract exists for {work_item_id}.")
        if contract["status"] == "CANCELLED":
            raise EconomyError("A cancelled development reward contract cannot be paid.")
        if work_item_id in self._development_reward_paid:
            return {
                "paid": True,
                "idempotent_replay": True,
                "status": "PAID",
                "transaction_id": contract["transaction_id"],
                "amount_minor": contract["amount_minor"],
                "amount_srt": _format_srt(contract["amount_minor"]),
            }

        from .companies import CompanySimulator

        company = CompanySimulator(self.engine)
        item = next(
            (work for work in company.list_work_items() if work["work_item_id"] == work_item_id),
            None,
        )
        if item is None or item["status"] != "ACCEPTED":
            raise EconomyError("A development reward can be paid only after the work item is accepted.")
        if item.get("assignee_id") != contract["agent_id"] or item.get("reviewer_id") != "OWNER":
            raise EconomyError("The accepted work item must match the contracted agent and owner reviewer.")

        acceptance_event = next(
            (
                event for event in reversed(self.engine.state["domain_events"])
                if event["event_type"] == "company.work_item_reviewed"
                and event["payload"].get("work_item_id") == work_item_id
                and event["payload"].get("decision") == "ACCEPTED"
                and event["payload"].get("reviewer_id") == "OWNER"
            ),
            None,
        )
        if acceptance_event is None:
            raise EconomyError("Owner acceptance event for the contracted work item is missing.")

        budget_balance = ledger.balances_minor.get(contract["budget_account_id"], 0)
        reserved_minor = self._reserved_funds_by_account.get(contract["budget_account_id"], 0)
        if budget_balance < reserved_minor:
            if work_item_id not in self._development_reward_waiting:
                self.engine.record_domain_event(
                    "economy.development_reward_waiting_for_funds",
                    {
                        "work_item_id": work_item_id,
                        "contract_id": contract["contract_id"],
                        "acceptance_event_id": acceptance_event["event_id"],
                        "required_minor": contract["amount_minor"],
                        "available_budget_minor": max(budget_balance, 0),
                    },
                )
            return {
                "paid": False,
                "status": "ACCEPTED_AWAITING_FUNDS",
                "work_item_id": work_item_id,
                "contract_id": contract["contract_id"],
                "amount_minor": contract["amount_minor"],
                "amount_srt": _format_srt(contract["amount_minor"]),
                "available_budget_minor": max(budget_balance, 0),
            }

        account_index = {account["account_id"]: account for account in accounts}
        recipient = account_index.get(contract["agent_account_id"])
        budget = account_index.get(contract["budget_account_id"])
        if recipient is None or recipient["status"] != "ACTIVE" or recipient["account_type"] != "ASSET":
            raise EconomyError("Development reward recipient account is no longer active.")
        if budget is None or budget["status"] != "ACTIVE" or budget["account_type"] != "ASSET":
            raise EconomyError("Development reward budget account is no longer active.")

        amount_minor = contract["amount_minor"]
        timestamp = _next_transaction_timestamp(self.engine.simulation_time, transactions)
        transaction_id = f"TXN-{len(transactions) + 1:08d}"
        entry_number = len(entries) + 1
        transaction = {
            "transaction_id": transaction_id,
            "operation_id": _reward_operation_id(contract["contract_id"]),
            "actor_id": "OWNER",
            "timestamp": timestamp,
            "transaction_type": "DEVELOPMENT_REWARD",
            "status": "POSTED",
            "reference": work_item_id,
            "description": f"Development reward {contract['contract_id']} for {work_item_id}",
            "reverses_transaction_id": "",
        }
        posted_entries = [
            {
                "entry_id": f"ENT-{entry_number:08d}",
                "transaction_id": transaction_id,
                "account_id": contract["agent_account_id"],
                "side": "DEBIT",
                "amount_minor": str(amount_minor),
            },
            {
                "entry_id": f"ENT-{entry_number + 1:08d}",
                "transaction_id": transaction_id,
                "account_id": contract["budget_account_id"],
                "side": "CREDIT",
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

        payout_payload = {
            "work_item_id": work_item_id,
            "contract_id": contract["contract_id"],
            "contract_event_id": contract["event_id"],
            "acceptance_event_id": acceptance_event["event_id"],
            "paid_by": "OWNER",
            "transaction": transaction,
            "entries": posted_entries,
        }
        payout_payload["owner_signature"] = self._sign_owner_payload(
            "economy.development_reward_paid",
            payout_payload,
            owner_secret,
        )
        event = self.engine.record_domain_event(
            "economy.development_reward_paid",
            payout_payload,
            occurred_at=timestamp,
        )
        return {
            "paid": True,
            "idempotent_replay": False,
            "status": "PAID",
            "work_item_id": work_item_id,
            "contract_id": contract["contract_id"],
            "transaction_id": transaction_id,
            "amount_minor": amount_minor,
            "amount_srt": _format_srt(amount_minor),
            "budget_account_id": contract["budget_account_id"],
            "agent_account_id": contract["agent_account_id"],
            "event_id": event.event_id,
        }


    def cancel_development_reward_contract(
        self,
        work_item_id: str,
        owner_secret: str,
        reason: str,
    ) -> dict[str, Any]:
        self._verify_owner_secret(owner_secret)
        work_item_id = _require_identifier(work_item_id, "work_item_id")
        reason = _require_text(reason, "reason")
        if len(reason) > 1000:
            raise EconomyError("Reward contract cancellation reason cannot exceed 1000 characters.")
        self._load_snapshot()
        contract = self._development_reward_contracts.get(work_item_id)
        if contract is None:
            raise EconomyError(f"No development reward contract exists for {work_item_id}.")
        if contract["status"] == "PAID":
            raise EconomyError("A paid development reward contract cannot be cancelled.")
        if contract["status"] == "CANCELLED":
            return {
                "cancelled": True,
                "idempotent_replay": True,
                "status": "CANCELLED",
                "work_item_id": work_item_id,
                "contract_id": contract["contract_id"],
            }
        if contract["status"] == "ACCEPTED_AWAITING_FUNDS":
            raise EconomyError("An owner-accepted reward is owed and cannot be cancelled.")
        from .companies import CompanySimulator

        company = CompanySimulator(self.engine)
        item = next(
            (work for work in company.list_work_items() if work["work_item_id"] == work_item_id),
            None,
        )
        if item is None:
            raise EconomyError("The contracted work item no longer exists.")
        if item["status"] == "ACCEPTED":
            raise EconomyError("An owner-accepted reward is owed and cannot be cancelled.")
        cancellation_payload = {
            "work_item_id": work_item_id,
            "contract_id": contract["contract_id"],
            "contract_event_id": contract["event_id"],
            "cancelled_by": "OWNER",
            "reason": reason,
        }
        cancellation_payload["owner_signature"] = self._sign_owner_payload(
            "economy.development_reward_contract_cancelled",
            cancellation_payload,
            owner_secret,
        )
        event = self.engine.record_domain_event(
            "economy.development_reward_contract_cancelled",
            cancellation_payload,
        )
        return {
            "cancelled": True,
            "idempotent_replay": False,
            "status": "CANCELLED",
            "work_item_id": work_item_id,
            "contract_id": contract["contract_id"],
            "event_id": event.event_id,
            "reserved_funds_released": contract["amount_minor"],
        }


    def set_product_price(
        self,
        product_id: str,
        seller_account_id: str,
        unit_price_minor: int,
        approval_reference: str,
        owner_secret: str,
    ) -> dict[str, Any]:
        self._verify_owner_secret(owner_secret)
        product_id = _require_identifier(product_id, "product_id")
        seller_account_id = _require_identifier(seller_account_id, "seller_account_id")
        unit_price_minor = _require_amount(unit_price_minor)
        approval_reference = _require_text(approval_reference, "approval_reference")

        from .companies import CompanySimulator

        company = CompanySimulator(self.engine)
        product = company._get_product(product_id)
        if product["status"] != "AVAILABLE":
            raise EconomyError("Only AVAILABLE products can be listed for SRT sale.")
        organization_id = _require_identifier(product["organization_id"], "organization_id")

        accounts, _, _, _ = self._load_snapshot()
        seller = next(
            (item for item in accounts if item["account_id"] == seller_account_id),
            None,
        )
        if seller is None or (
            seller["owner_type"] != "ORGANIZATION"
            or seller["owner_id"] != organization_id
            or seller["account_type"] != "ASSET"
            or seller["status"] != "ACTIVE"
        ):
            raise EconomyError("Seller account must be an ACTIVE SRT asset account owned by the product organization.")

        revenue_account = self.ensure_financial_account(
            "ORGANIZATION", organization_id, "REVENUE",
        )
        price = {
            "product_id": product_id,
            "organization_id": organization_id,
            "product_name": str(product["name"]),
            "seller_account_id": seller_account_id,
            "seller_revenue_account_id": revenue_account["account_id"],
            "unit_price_minor": unit_price_minor,
            "currency": "SRT",
            "approval_reference": approval_reference,
            "set_by": "OWNER",
        }
        payload = {"price": price}
        payload["owner_signature"] = self._sign_owner_payload(
            "economy.product_price_set",
            payload,
            owner_secret,
        )
        event = self.engine.record_domain_event(
            "economy.product_price_set",
            payload,
        )
        return {
            "set": True,
            "product_id": product_id,
            "product_name": product["name"],
            "organization_id": organization_id,
            "seller_account_id": seller_account_id,
            "seller_revenue_account_id": revenue_account["account_id"],
            "unit_price_minor": unit_price_minor,
            "unit_price_srt": _format_srt(unit_price_minor),
            "currency": "SRT",
            "approval_reference": approval_reference,
            "event_id": event.event_id,
            "owner_approved": True,
        }

    def get_product_price(self, product_id: str) -> dict[str, Any] | None:
        product_id = _require_identifier(product_id, "product_id")
        self._load_snapshot()
        price = self._product_prices.get(product_id)
        if price is None:
            return None
        return {
            **price,
            "unit_price_srt": _format_srt(price["unit_price_minor"]),
        }

    def settle_customer_order(
        self,
        order_id: str,
        owner_secret: str,
        *,
        actor_id: str = "OWNER",
        delivery_note: str = "",
        intercompany_delivery: dict[str, Any] | None = None,
        intercompany_event_type: str = "company.intercompany.shipment_delivered",
    ) -> dict[str, Any]:
        self._verify_owner_secret(owner_secret)
        order_id = _require_identifier(order_id, "order_id")
        if actor_id != "OWNER":
            raise EconomyError("Only OWNER may authorize an SRT customer sale settlement.")
        if not isinstance(delivery_note, str):
            raise EconomyError("delivery_note must be text.")

        from .companies import CompanySimulator

        company = CompanySimulator(self.engine)
        order = company._get_customer_order(order_id)
        if order["status"] != "ACCEPTED":
            raise EconomyError("Only an ACCEPTED customer order can be settled.")
        if "buyer_account_id" not in order:
            raise EconomyError("This customer order has no SRT payment terms.")
        if order_id in self._settled_customer_orders:
            raise EconomyError(f"Customer order was already settled: {order_id}")

        quantity = order.get("quantity")
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 1:
            raise EconomyError("Customer order quantity must be a positive whole number.")
        unit_price_minor = _require_amount(order.get("unit_price_minor"))
        total_price_minor = _require_amount(order.get("total_price_minor"))
        if unit_price_minor * quantity != total_price_minor:
            raise EconomyError("Customer order total does not match the frozen unit price and quantity.")

        buyer_account_id = _require_identifier(order.get("buyer_account_id"), "buyer_account_id")
        seller_account_id = _require_identifier(order.get("seller_account_id"), "seller_account_id")
        accounts, transactions, entries, ledger = self._load_snapshot()
        account_index = {item["account_id"]: item for item in accounts}
        buyer = account_index.get(buyer_account_id)
        seller = account_index.get(seller_account_id)
        if buyer is None or (
            buyer["status"] != "ACTIVE"
            or buyer["account_type"] != "ASSET"
            or buyer["owner_type"] != order.get("buyer_owner_type")
            or buyer["owner_id"] != order.get("buyer_owner_id")
        ):
            raise EconomyError("Customer buyer account is not an active account owned by the quoted buyer.")
        if seller is None or (
            seller["status"] != "ACTIVE"
            or seller["account_type"] != "ASSET"
            or seller["owner_type"] != "ORGANIZATION"
            or seller["owner_id"] != order["organization_id"]
        ):
            raise EconomyError("Customer seller account is not an active asset account owned by the seller organization.")

        reserved_minor = self._reserved_funds_by_account.get(buyer_account_id, 0)
        buyer_balance = ledger.balances_minor.get(buyer_account_id, 0)
        available_minor = buyer_balance - reserved_minor
        if total_price_minor > available_minor:
            raise EconomyError(
                f"Customer lacks available SRT funds: required {total_price_minor}, available {max(available_minor, 0)}."
            )

        buyer_expense_account_id = order.get("buyer_expense_account_id")
        seller_revenue_account_id = order.get("seller_revenue_account_id")
        if bool(buyer_expense_account_id) != bool(seller_revenue_account_id):
            raise EconomyError("Customer order has incomplete financial recognition accounts.")
        if buyer_expense_account_id:
            buyer_expense = account_index.get(buyer_expense_account_id)
            seller_revenue = account_index.get(seller_revenue_account_id)
            if buyer_expense is None or (
                buyer_expense["owner_type"] != buyer["owner_type"]
                or buyer_expense["owner_id"] != buyer["owner_id"]
                or buyer_expense["account_type"] != "EXPENSE"
                or buyer_expense["currency"] != "SRT"
                or buyer_expense["status"] != "ACTIVE"
            ):
                raise EconomyError("Customer purchase expense account is not an active SRT expense account owned by the buyer.")
            if seller_revenue is None or (
                seller_revenue["owner_type"] != "ORGANIZATION"
                or seller_revenue["owner_id"] != order["organization_id"]
                or seller_revenue["account_type"] != "REVENUE"
                or seller_revenue["currency"] != "SRT"
                or seller_revenue["status"] != "ACTIVE"
            ):
                raise EconomyError("Customer sale revenue account is not an active SRT revenue account owned by the seller organization.")

        timestamp = _next_transaction_timestamp(self.engine.simulation_time, transactions)
        transaction_id = f"TXN-{len(transactions) + 1:08d}"
        entry_number = len(entries) + 1
        transaction = {
            "transaction_id": transaction_id,
            "operation_id": _sale_operation_id(order_id),
            "actor_id": "OWNER",
            "timestamp": timestamp,
            "transaction_type": "INTERNAL_TRANSFER",
            "status": "POSTED",
            "reference": order_id,
            "description": f"Customer sale settlement for {order_id}",
            "reverses_transaction_id": "",
        }
        entry_specs = [
            (buyer_account_id, "CREDIT"),
            (seller_account_id, "DEBIT"),
        ]
        if buyer_expense_account_id:
            entry_specs.extend([
                (buyer_expense_account_id, "DEBIT"),
                (seller_revenue_account_id, "CREDIT"),
            ])
        posted_entries = [
            {
                "entry_id": f"ENT-{entry_number + index:08d}",
                "transaction_id": transaction_id,
                "account_id": account_id,
                "side": side,
                "amount_minor": str(total_price_minor),
            }
            for index, (account_id, side) in enumerate(entry_specs)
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

        settlement = {
            "order_id": order_id,
            "product_id": order["product_id"],
            "organization_id": order["organization_id"],
            "buyer_account_id": buyer_account_id,
            "buyer_owner_type": buyer["owner_type"],
            "buyer_owner_id": buyer["owner_id"],
            "seller_account_id": seller_account_id,
            "quantity": quantity,
            "unit_price_minor": unit_price_minor,
            "total_price_minor": total_price_minor,
            "currency": "SRT",
        }
        if buyer_expense_account_id:
            settlement["buyer_expense_account_id"] = buyer_expense_account_id
            settlement["seller_revenue_account_id"] = seller_revenue_account_id
        event_type = "company.customer_order_settled"
        payload = {
            "settlement": settlement,
            "transaction": transaction,
            "entries": posted_entries,
            "delivery_note": delivery_note.strip(),
            "actor_id": "OWNER",
        }
        if intercompany_delivery is not None:
            if not isinstance(intercompany_delivery, dict):
                raise EconomyError("Inter-company delivery metadata must be an object.")
            buyer_organization_id = _require_identifier(
                intercompany_delivery.get("organization_id"), "buyer_organization_id"
            )
            if (
                buyer["owner_type"] != "ORGANIZATION"
                or buyer["owner_id"] != buyer_organization_id
                or order.get("buyer") != buyer_organization_id
            ):
                raise EconomyError("Inter-company buyer account must belong to the buying organization.")
            settlement.update({
                "sale_channel": "INTERCOMPANY",
                "buyer_organization_id": buyer_organization_id,
            })
            required_delivery_fields = (
                "shipment_id", "order_id", "trade_order_id", "organization_id",
                "product_id", "product_name", "quantity", "destination_warehouse_id",
            )
            if any(key not in intercompany_delivery for key in required_delivery_fields):
                raise EconomyError("Inter-company shipment delivery metadata is incomplete.")
            if (
                intercompany_delivery.get("order_id") != order_id
                or intercompany_delivery.get("product_id") != order["product_id"]
                or intercompany_delivery.get("quantity") != quantity
                or intercompany_delivery.get("actor_id") != "OWNER"
            ):
                raise EconomyError("Inter-company shipment metadata does not match its accepted supplier order.")
            payload.update(intercompany_delivery)
            payload["settlement"] = settlement
            if intercompany_event_type not in {
                "company.intercompany.shipment_delivered",
                "company.transport.intercompany_shipment_arrived",
            }:
                raise EconomyError("Unsupported inter-company settlement event type.")
            event_type = intercompany_event_type
        payload["owner_signature"] = self._sign_owner_payload(
            event_type,
            payload,
            owner_secret,
        )
        event = self.engine.record_domain_event(
            event_type,
            payload,
            occurred_at=timestamp,
        )
        return {
            "settled": True,
            "delivered": True,
            "order_id": order_id,
            "product_id": order["product_id"],
            "quantity": quantity,
            "unit_price_minor": unit_price_minor,
            "unit_price_srt": _format_srt(unit_price_minor),
            "total_price_minor": total_price_minor,
            "total_price_srt": _format_srt(total_price_minor),
            "currency": "SRT",
            "buyer_account_id": buyer_account_id,
            "seller_account_id": seller_account_id,
            "buyer_expense_account_id": buyer_expense_account_id or "",
            "seller_revenue_account_id": seller_revenue_account_id or "",
            "transaction_id": transaction_id,
            "event_id": event.event_id,
            "owner_authorized": True,
        }


    def _require_active_legal_law(
        self,
        legal_basis_law_id: str,
        required_category: str,
        at: str,
        event_sequence: int | None = None,
    ) -> dict[str, Any]:
        legal_basis_law_id = _require_identifier(
            legal_basis_law_id, "legal_basis_law_id"
        )
        required_category = _require_text(
            required_category, "required legal category"
        ).upper()
        from .legislation import LegislationError, LegislationSimulator

        try:
            law = LegislationSimulator(self.engine).get_law(
                legal_basis_law_id,
                at=at,
                event_sequence=event_sequence,
            )
        except LegislationError as exc:
            raise EconomyError(
                f"An active promulgated {required_category} law is required: {exc}"
            ) from exc
        if law["category"] != required_category or law["status"] != "ACTIVE":
            raise EconomyError(
                f"An ACTIVE legal act in category {required_category} is required at the relevant time."
            )
        return law

    def _require_active_tax_law(
        self,
        legal_basis_law_id: str,
        at: str,
        event_sequence: int | None = None,
    ) -> dict[str, Any]:
        try:
            return self._require_active_legal_law(
                legal_basis_law_id,
                "TAXATION",
                at,
                event_sequence,
            )
        except EconomyError as exc:
            raise EconomyError(f"Sales tax requires an active promulgated TAXATION law: {exc}") from exc

    def _require_active_public_finance_law(
        self,
        legal_basis_law_id: str,
        at: str,
        event_sequence: int | None = None,
    ) -> dict[str, Any]:
        try:
            return self._require_active_legal_law(
                legal_basis_law_id,
                "PUBLIC_FINANCE",
                at,
                event_sequence,
            )
        except EconomyError as exc:
            raise EconomyError(f"Public expenditure requires an active promulgated PUBLIC_FINANCE law: {exc}") from exc

    def set_sales_tax_policy(
        self,
        policy_id: str,
        rate_bps: int,
        government_account_id: str,
        legal_basis_law_id: str,
        approval_reference: str,
        owner_secret: str,
    ) -> dict[str, Any]:
        self._verify_owner_secret(owner_secret)
        policy_id = _require_identifier(policy_id, "policy_id")
        if type(rate_bps) is not int or not 0 <= rate_bps <= 10000:
            raise EconomyError("Sales tax rate must be an integer from 0 to 10000 basis points.")
        government_account_id = _require_identifier(
            government_account_id, "government_account_id"
        )
        legal_basis_law_id = _require_identifier(
            legal_basis_law_id, "legal_basis_law_id"
        )
        approval_reference = _require_text(approval_reference, "approval_reference")

        accounts, _, _, _ = self._load_snapshot()
        legal_basis = self._require_active_tax_law(
            legal_basis_law_id,
            utc_iso(self.engine.simulation_time),
            self.engine.state["sequence"] + 1,
        )
        if policy_id in self._sales_tax_policies:
            raise EconomyError(f"Sales tax policy already exists: {policy_id}")
        tax_account = next(
            (item for item in accounts if item["account_id"] == government_account_id),
            None,
        )
        if tax_account is None or (
            tax_account["owner_type"] != "GOVERNMENT"
            or tax_account["account_type"] != "ASSET"
            or tax_account["currency"] != "SRT"
            or tax_account["status"] != "ACTIVE"
        ):
            raise EconomyError(
                "Sales tax requires an ACTIVE GOVERNMENT SRT asset account."
            )

        policy = {
            "policy_id": policy_id,
            "tax_type": "SALES_TAX",
            "rate_bps": rate_bps,
            "government_account_id": government_account_id,
            "approval_reference": approval_reference,
            "legal_basis_law_id": legal_basis_law_id,
            "legal_basis_publication_reference": legal_basis["publication_reference"],
            "currency": "SRT",
            "approved_by": "OWNER",
        }
        payload = {"policy": policy}
        payload["owner_signature"] = self._sign_owner_payload(
            "economy.sales_tax_policy_set",
            payload,
            owner_secret,
        )
        event = self.engine.record_domain_event(
            "economy.sales_tax_policy_set",
            payload,
        )
        return {
            "created": True,
            "policy_id": policy_id,
            "tax_type": "SALES_TAX",
            "rate_bps": rate_bps,
            "rate_percent": rate_bps / 100,
            "government_account_id": government_account_id,
            "legal_basis_law_id": legal_basis_law_id,
            "legal_basis_publication_reference": legal_basis["publication_reference"],
            "approval_reference": approval_reference,
            "effective_after_event_id": event.event_id,
            "event_id": event.event_id,
            "owner_approved": True,
            "retroactive": False,
        }

    def collect_sales_tax(
        self,
        sale_event_id: str,
        owner_secret: str,
    ) -> dict[str, Any]:
        self._verify_owner_secret(owner_secret)
        sale_event_id = _require_identifier(sale_event_id, "sale_event_id")
        accounts, transactions, entries, ledger = self._load_snapshot()
        assessment = next(
            (
                item for item in self._sales_tax_assessments
                if item["sale_event_id"] == sale_event_id
            ),
            None,
        )
        if assessment is None:
            raise EconomyError(
                "No positive sales tax assessment exists for this sale under the effective policy."
            )
        if assessment["status"] == "PAID":
            return {
                "paid": True,
                "idempotent_replay": True,
                "status": "PAID",
                "sale_event_id": sale_event_id,
                "transaction_id": assessment["transaction_id"],
                "amount_minor": assessment["amount_minor"],
                "amount_srt": _format_srt(assessment["amount_minor"]),
            }

        account_index = {item["account_id"]: item for item in accounts}
        seller = account_index.get(assessment["seller_account_id"])
        government = account_index.get(assessment["government_account_id"])
        if seller is None or (
            seller["owner_type"] != "ORGANIZATION"
            or seller["account_type"] != "ASSET"
            or seller["status"] != "ACTIVE"
        ):
            raise EconomyError("Sales tax payer must be an ACTIVE ORGANIZATION SRT asset account.")
        if government is None or (
            government["owner_type"] != "GOVERNMENT"
            or government["account_type"] != "ASSET"
            or government["status"] != "ACTIVE"
        ):
            raise EconomyError("Sales tax destination must be an ACTIVE GOVERNMENT SRT asset account.")

        amount_minor = assessment["amount_minor"]
        reserved_minor = self._reserved_funds_by_account.get(
            assessment["seller_account_id"], 0
        )
        seller_balance = ledger.balances_minor.get(assessment["seller_account_id"], 0)
        available_minor = seller_balance - reserved_minor
        if amount_minor > available_minor:
            raise EconomyError(
                f"Insufficient unreserved SRT funds for sales tax: required {amount_minor}, available {max(available_minor, 0)}."
            )

        timestamp = _next_transaction_timestamp(self.engine.simulation_time, transactions)
        transaction_id = f"TXN-{len(transactions) + 1:08d}"
        entry_number = len(entries) + 1
        transaction = {
            "transaction_id": transaction_id,
            "operation_id": _tax_operation_id(
                assessment["policy_id"],
                sale_event_id,
            ),
            "actor_id": "OWNER",
            "timestamp": timestamp,
            "transaction_type": "TAX",
            "status": "POSTED",
            "reference": sale_event_id,
            "description": (
                f"Sales tax {assessment['policy_id']} for sale {sale_event_id}"
            ),
            "reverses_transaction_id": "",
        }
        posted_entries = [
            {
                "entry_id": f"ENT-{entry_number:08d}",
                "transaction_id": transaction_id,
                "account_id": assessment["seller_account_id"],
                "side": "CREDIT",
                "amount_minor": str(amount_minor),
            },
            {
                "entry_id": f"ENT-{entry_number + 1:08d}",
                "transaction_id": transaction_id,
                "account_id": assessment["government_account_id"],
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

        tax_payload = {
            "sale_event_id": sale_event_id,
            "policy_id": assessment["policy_id"],
            "tax_base_minor": assessment["tax_base_minor"],
            "rate_bps": assessment["rate_bps"],
            "amount_minor": amount_minor,
            "seller_account_id": assessment["seller_account_id"],
            "government_account_id": assessment["government_account_id"],
            "collected_by": "OWNER",
            "transaction": transaction,
            "entries": posted_entries,
        }
        tax_payload["owner_signature"] = self._sign_owner_payload(
            "economy.sales_tax_collected",
            tax_payload,
            owner_secret,
        )
        event = self.engine.record_domain_event(
            "economy.sales_tax_collected",
            tax_payload,
            occurred_at=timestamp,
        )
        return {
            "paid": True,
            "idempotent_replay": False,
            "status": "PAID",
            "sale_event_id": sale_event_id,
            "policy_id": assessment["policy_id"],
            "tax_base_minor": assessment["tax_base_minor"],
            "rate_bps": assessment["rate_bps"],
            "amount_minor": amount_minor,
            "amount_srt": _format_srt(amount_minor),
            "seller_account_id": assessment["seller_account_id"],
            "government_account_id": assessment["government_account_id"],
            "transaction_id": transaction_id,
            "event_id": event.event_id,
        }


    def create_public_expenditure_contract(
        self,
        contract_id: str,
        budget_account_id: str,
        payee_account_id: str,
        amount_minor: int,
        category: str,
        purpose: str,
        deliverable: str,
        legal_basis_law_id: str,
        approval_reference: str,
        owner_secret: str,
    ) -> dict[str, Any]:
        self._verify_owner_secret(owner_secret)
        contract_id = _require_identifier(contract_id, "contract_id")
        budget_account_id = _require_identifier(budget_account_id, "budget_account_id")
        payee_account_id = _require_identifier(payee_account_id, "payee_account_id")
        amount_minor = _require_amount(amount_minor)
        category = _require_text(category, "category").upper()
        if category not in _PUBLIC_EXPENDITURE_CATEGORIES:
            raise EconomyError(
                "Unsupported public expenditure category. Use PROCUREMENT, INFRASTRUCTURE, EDUCATION, HEALTH, TRANSPORT, ADMINISTRATION, WELFARE, MAINTENANCE or OTHER."
            )
        purpose = _require_text(purpose, "purpose")
        deliverable = _require_text(deliverable, "deliverable")
        if not 12 <= len(deliverable) <= 2000:
            raise EconomyError("Public expenditure deliverable must contain 12–2000 characters.")
        legal_basis_law_id = _require_identifier(
            legal_basis_law_id, "legal_basis_law_id"
        )
        approval_reference = _require_text(approval_reference, "approval_reference")

        accounts, _, _, ledger = self._load_snapshot()
        legal_basis = self._require_active_public_finance_law(
            legal_basis_law_id,
            utc_iso(self.engine.simulation_time),
            self.engine.state["sequence"] + 1,
        )
        if contract_id in self._public_expenditure_contracts:
            raise EconomyError(f"Public expenditure contract already exists: {contract_id}")
        account_index = {item["account_id"]: item for item in accounts}
        budget = account_index.get(budget_account_id)
        payee = account_index.get(payee_account_id)
        if budget is None or (
            budget["owner_type"] != "GOVERNMENT"
            or budget["account_type"] != "ASSET"
            or budget["currency"] != "SRT"
            or budget["status"] != "ACTIVE"
        ):
            raise EconomyError("Public expenditure budget must be an ACTIVE GOVERNMENT SRT asset account.")
        if payee is None or (
            payee["owner_type"] not in {"AGENT", "ORGANIZATION"}
            or payee["account_type"] != "ASSET"
            or payee["currency"] != "SRT"
            or payee["status"] != "ACTIVE"
        ):
            raise EconomyError("Public expenditure payee must be an ACTIVE AGENT or ORGANIZATION SRT asset account.")
        if budget_account_id == payee_account_id:
            raise EconomyError("Public expenditure budget and payee accounts must be different.")

        reserved_minor = self._reserved_funds_by_account.get(budget_account_id, 0)
        balance_minor = ledger.balances_minor.get(budget_account_id, 0)
        available_minor = balance_minor - reserved_minor
        if amount_minor > available_minor:
            raise EconomyError(
                f"Insufficient unreserved public budget: requested {amount_minor}, available {max(available_minor, 0)}."
            )

        contract = {
            "contract_id": contract_id,
            "budget_account_id": budget_account_id,
            "payee_account_id": payee_account_id,
            "amount_minor": amount_minor,
            "category": category,
            "purpose": purpose,
            "deliverable": deliverable,
            "legal_basis_law_id": legal_basis_law_id,
            "legal_basis_publication_reference": legal_basis["publication_reference"],
            "approval_reference": approval_reference,
            "approved_by": "OWNER",
        }
        payload = {"contract": contract}
        payload["owner_signature"] = self._sign_owner_payload(
            "economy.public_expenditure_contract_approved",
            payload,
            owner_secret,
        )
        event = self.engine.record_domain_event(
            "economy.public_expenditure_contract_approved",
            payload,
        )
        return {
            "created": True,
            "status": "APPROVED",
            **contract,
            "amount_srt": _format_srt(amount_minor),
            "approval_event_id": event.event_id,
            "legal_basis_law_id": legal_basis_law_id,
            "legal_basis_publication_reference": legal_basis["publication_reference"],
            "funds_reserved": True,
            "payment_is_separate": True,
            "official_world_modified": False,
        }

    def cancel_public_expenditure_contract(
        self,
        contract_id: str,
        owner_secret: str,
        reason: str,
    ) -> dict[str, Any]:
        self._verify_owner_secret(owner_secret)
        contract_id = _require_identifier(contract_id, "contract_id")
        reason = _require_text(reason, "reason")
        if len(reason) > 1000:
            raise EconomyError("Public expenditure cancellation reason cannot exceed 1000 characters.")
        self._load_snapshot()
        contract = self._public_expenditure_contracts.get(contract_id)
        if contract is None:
            raise EconomyError(f"Unknown public expenditure contract: {contract_id}")
        if contract["status"] == "PAID":
            raise EconomyError("A paid public expenditure contract cannot be cancelled.")
        if contract["status"] == "CANCELLED":
            return {
                "cancelled": True,
                "idempotent_replay": True,
                "status": "CANCELLED",
                "contract_id": contract_id,
                "released_minor": contract["amount_minor"],
            }
        payload = {
            "contract_id": contract_id,
            "approval_event_id": contract["approval_event_id"],
            "cancelled_by": "OWNER",
            "reason": reason,
        }
        payload["owner_signature"] = self._sign_owner_payload(
            "economy.public_expenditure_contract_cancelled",
            payload,
            owner_secret,
        )
        event = self.engine.record_domain_event(
            "economy.public_expenditure_contract_cancelled",
            payload,
        )
        return {
            "cancelled": True,
            "idempotent_replay": False,
            "status": "CANCELLED",
            "contract_id": contract_id,
            "released_minor": contract["amount_minor"],
            "released_srt": _format_srt(contract["amount_minor"]),
            "event_id": event.event_id,
        }

    def pay_public_expenditure_contract(
        self,
        contract_id: str,
        owner_secret: str,
        acceptance_reference: str,
    ) -> dict[str, Any]:
        self._verify_owner_secret(owner_secret)
        contract_id = _require_identifier(contract_id, "contract_id")
        acceptance_reference = _require_text(
            acceptance_reference, "acceptance_reference"
        )
        if len(acceptance_reference) > 500:
            raise EconomyError("Public expenditure acceptance reference cannot exceed 500 characters.")

        accounts, transactions, entries, ledger = self._load_snapshot()
        contract = self._public_expenditure_contracts.get(contract_id)
        if contract is None:
            raise EconomyError(f"Unknown public expenditure contract: {contract_id}")
        if contract["status"] == "PAID":
            return {
                "paid": True,
                "idempotent_replay": True,
                "status": "PAID",
                "contract_id": contract_id,
                "transaction_id": contract["transaction_id"],
                "amount_minor": contract["amount_minor"],
                "amount_srt": _format_srt(contract["amount_minor"]),
                "acceptance_reference": contract["acceptance_reference"],
            }
        if contract["status"] != "APPROVED":
            raise EconomyError("Only an approved unpaid public expenditure contract can be paid.")

        account_index = {item["account_id"]: item for item in accounts}
        budget = account_index.get(contract["budget_account_id"])
        payee = account_index.get(contract["payee_account_id"])
        if budget is None or (
            budget["owner_type"] != "GOVERNMENT"
            or budget["account_type"] != "ASSET"
            or budget["status"] != "ACTIVE"
        ):
            raise EconomyError("Public expenditure budget account is no longer active.")
        if payee is None or (
            payee["owner_type"] not in {"AGENT", "ORGANIZATION"}
            or payee["account_type"] != "ASSET"
            or payee["status"] != "ACTIVE"
        ):
            raise EconomyError("Public expenditure payee account is no longer active.")

        amount_minor = contract["amount_minor"]
        budget_balance = ledger.balances_minor.get(contract["budget_account_id"], 0)
        all_reserved_minor = self._reserved_funds_by_account.get(
            contract["budget_account_id"], 0
        )
        if budget_balance < all_reserved_minor:
            raise EconomyError(
                "Public budget balance is below its total outstanding commitments."
            )
        if budget_balance < amount_minor:
            raise EconomyError("Public budget does not have enough SRT for this approved contract.")

        timestamp = _next_transaction_timestamp(self.engine.simulation_time, transactions)
        transaction_id = f"TXN-{len(transactions) + 1:08d}"
        entry_number = len(entries) + 1
        transaction = {
            "transaction_id": transaction_id,
            "operation_id": _public_expenditure_operation_id(contract_id),
            "actor_id": "OWNER",
            "timestamp": timestamp,
            "transaction_type": "PUBLIC_EXPENDITURE",
            "status": "POSTED",
            "reference": contract_id,
            "description": f"Public expenditure {contract_id}: {contract['purpose']}",
            "reverses_transaction_id": "",
        }
        posted_entries = [
            {
                "entry_id": f"ENT-{entry_number:08d}",
                "transaction_id": transaction_id,
                "account_id": contract["payee_account_id"],
                "side": "DEBIT",
                "amount_minor": str(amount_minor),
            },
            {
                "entry_id": f"ENT-{entry_number + 1:08d}",
                "transaction_id": transaction_id,
                "account_id": contract["budget_account_id"],
                "side": "CREDIT",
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

        payload = {
            "contract_id": contract_id,
            "approval_event_id": contract["approval_event_id"],
            "acceptance_reference": acceptance_reference,
            "paid_by": "OWNER",
            "transaction": transaction,
            "entries": posted_entries,
        }
        payload["owner_signature"] = self._sign_owner_payload(
            "economy.public_expenditure_paid",
            payload,
            owner_secret,
        )
        event = self.engine.record_domain_event(
            "economy.public_expenditure_paid",
            payload,
            occurred_at=timestamp,
        )
        return {
            "paid": True,
            "idempotent_replay": False,
            "status": "PAID",
            "contract_id": contract_id,
            "amount_minor": amount_minor,
            "amount_srt": _format_srt(amount_minor),
            "budget_account_id": contract["budget_account_id"],
            "payee_account_id": contract["payee_account_id"],
            "category": contract["category"],
            "acceptance_reference": acceptance_reference,
            "transaction_id": transaction_id,
            "event_id": event.event_id,
        }


    def public_budget_report(self) -> dict[str, Any]:
        report = self.report()
        government_accounts = [
            account for account in report["accounts"]
            if account["owner_type"] == "GOVERNMENT"
            and account["account_type"] == "ASSET"
            and account["currency"] == "SRT"
        ]
        reservations = {
            item["budget_account_id"]: item
            for item in report["reserved_funds_by_budget"]
        }
        public_contracts = report["public_expenditure_contracts"]
        tax_assessments = report["sales_tax_assessments"]
        from .payroll import PayrollSimulator

        payroll_withholding = PayrollSimulator(self.engine).withholding_receipts()
        payroll_receipts = payroll_withholding["receipts"]

        budget_rows = []
        for account in government_accounts:
            account_id = account["account_id"]
            reservation = reservations.get(account_id, {})
            contracts = [
                item for item in public_contracts
                if item["budget_account_id"] == account_id
            ]
            tax = [
                item for item in tax_assessments
                if item["government_account_id"] == account_id
            ]
            payroll_tax = [
                item for item in payroll_receipts
                if item["government_account_id"] == account_id
            ]
            tax_due = sum(
                item["amount_minor"] for item in tax if item["status"] == "DUE"
            )
            tax_collected = sum(
                item["amount_minor"] for item in tax if item["status"] == "PAID"
            )
            payroll_withholding_gross = sum(
                item["withheld_minor"] for item in payroll_tax
            )
            payroll_withholding_reversed = sum(
                item["reversed_minor"] for item in payroll_tax
            )
            payroll_withholding_collected = sum(
                item["net_collected_minor"] for item in payroll_tax
            )
            payroll_withholding_count = sum(
                item["status"] == "COLLECTED" for item in payroll_tax
            )
            payroll_withholding_reversal_count = sum(
                item["status"] == "REVERSED" for item in payroll_tax
            )
            expenditure_committed = sum(
                item["amount_minor"] for item in contracts if item["status"] == "APPROVED"
            )
            expenditure_paid = sum(
                item["amount_minor"] for item in contracts if item["status"] == "PAID"
            )
            reserved_minor = reservation.get("reserved_minor", 0)
            balance_minor = account["balance_minor"]
            budget_rows.append({
                "account_id": account_id,
                "ministry_or_owner": account["owner_id"],
                "balance_minor": balance_minor,
                "balance_srt": _format_srt(balance_minor),
                "development_reward_reserved_minor": reservation.get(
                    "development_reward_reserved_minor", 0
                ),
                "public_expenditure_reserved_minor": reservation.get(
                    "public_expenditure_reserved_minor", 0
                ),
                "total_reserved_minor": reserved_minor,
                "total_reserved_srt": _format_srt(reserved_minor),
                "available_minor": balance_minor - reserved_minor,
                "available_srt": _format_srt(balance_minor - reserved_minor),
                "sales_tax_due_minor": tax_due,
                "sales_tax_due_srt": _format_srt(tax_due),
                "sales_tax_collected_minor": tax_collected,
                "sales_tax_collected_srt": _format_srt(tax_collected),
                "payroll_withholding_gross_minor": payroll_withholding_gross,
                "payroll_withholding_reversed_minor": payroll_withholding_reversed,
                "payroll_withholding_collected_minor": payroll_withholding_collected,
                "payroll_withholding_collected_srt": _format_srt(payroll_withholding_collected),
                "payroll_withholding_transaction_count": payroll_withholding_count,
                "payroll_withholding_reversal_count": payroll_withholding_reversal_count,
                "public_expenditure_committed_minor": expenditure_committed,
                "public_expenditure_paid_minor": expenditure_paid,
                "public_expenditure_contract_count": len(contracts),
            })

        by_category: dict[str, dict[str, int]] = {}
        for contract in public_contracts:
            summary = by_category.setdefault(
                contract["category"],
                {"committed_minor": 0, "paid_minor": 0, "contract_count": 0},
            )
            summary["contract_count"] += 1
            if contract["status"] == "APPROVED":
                summary["committed_minor"] += contract["amount_minor"]
            elif contract["status"] == "PAID":
                summary["paid_minor"] += contract["amount_minor"]

        return {
            "mode": "SANDBOX",
            "currency": "SRT",
            "official_world_modified": False,
            "government_budget_account_count": len(government_accounts),
            "government_budget_accounts": budget_rows,
            "totals": {
                "balance_minor": sum(item["balance_minor"] for item in budget_rows),
                "reserved_minor": sum(item["total_reserved_minor"] for item in budget_rows),
                "available_minor": sum(item["available_minor"] for item in budget_rows),
                "sales_tax_due_minor": sum(item["sales_tax_due_minor"] for item in budget_rows),
                "sales_tax_collected_minor": sum(item["sales_tax_collected_minor"] for item in budget_rows),
                "payroll_withholding_gross_minor": sum(
                    item["payroll_withholding_gross_minor"] for item in budget_rows
                ),
                "payroll_withholding_reversed_minor": sum(
                    item["payroll_withholding_reversed_minor"] for item in budget_rows
                ),
                "payroll_withholding_collected_minor": sum(
                    item["payroll_withholding_collected_minor"] for item in budget_rows
                ),
                "payroll_withholding_transaction_count": sum(
                    item["payroll_withholding_transaction_count"] for item in budget_rows
                ),
                "payroll_withholding_reversal_count": sum(
                    item["payroll_withholding_reversal_count"] for item in budget_rows
                ),
                "public_expenditure_committed_minor": sum(
                    item["public_expenditure_committed_minor"] for item in budget_rows
                ),
                "public_expenditure_paid_minor": sum(
                    item["public_expenditure_paid_minor"] for item in budget_rows
                ),
            },
            "totals_srt": {
                "balance": _format_srt(sum(item["balance_minor"] for item in budget_rows)),
                "reserved": _format_srt(sum(item["total_reserved_minor"] for item in budget_rows)),
                "available": _format_srt(sum(item["available_minor"] for item in budget_rows)),
                "sales_tax_due": _format_srt(sum(item["sales_tax_due_minor"] for item in budget_rows)),
                "sales_tax_collected": _format_srt(sum(item["sales_tax_collected_minor"] for item in budget_rows)),
                "payroll_withholding_gross": _format_srt(sum(
                    item["payroll_withholding_gross_minor"] for item in budget_rows
                )),
                "payroll_withholding_reversed": _format_srt(sum(
                    item["payroll_withholding_reversed_minor"] for item in budget_rows
                )),
                "payroll_withholding_collected": _format_srt(sum(
                    item["payroll_withholding_collected_minor"] for item in budget_rows
                )),
                "public_expenditure_committed": _format_srt(sum(
                    item["public_expenditure_committed_minor"] for item in budget_rows
                )),
                "public_expenditure_paid": _format_srt(sum(
                    item["public_expenditure_paid_minor"] for item in budget_rows
                )),
            },
            "expenditure_by_category": [
                {
                    "category": category,
                    **values,
                    "committed_srt": _format_srt(values["committed_minor"]),
                    "paid_srt": _format_srt(values["paid_minor"]),
                }
                for category, values in sorted(by_category.items())
            ],
            "public_expenditure_contracts": public_contracts,
            "payroll_withholding": payroll_withholding,
        }


    def create_bank_loan_contract(
        self,
        loan_id: str,
        bank_id: str,
        bank_cash_account_id: str,
        bank_loan_asset_account_id: str,
        bank_interest_revenue_account_id: str,
        borrower_owner_type: str,
        borrower_owner_id: str,
        borrower_cash_account_id: str,
        borrower_loan_liability_account_id: str,
        borrower_interest_expense_account_id: str,
        principal_minor: int,
        annual_interest_bps: int,
        term_days: int,
        approval_reference: str,
        owner_secret: str,
    ) -> dict[str, Any]:
        self._verify_owner_secret(owner_secret)
        loan_id = _require_identifier(loan_id, "loan_id")
        bank_id = _require_identifier(bank_id, "bank_id")
        borrower_owner_type = str(borrower_owner_type).strip().upper()
        if borrower_owner_type not in {"AGENT", "ORGANIZATION"}:
            raise EconomyError("Bank loans may be issued only to agents or organizations.")
        borrower_owner_id = _require_identifier(borrower_owner_id, "borrower_owner_id")
        bank_cash_account_id = _require_identifier(bank_cash_account_id, "bank_cash_account_id")
        bank_loan_asset_account_id = _require_identifier(
            bank_loan_asset_account_id, "bank_loan_asset_account_id"
        )
        bank_interest_revenue_account_id = _require_identifier(
            bank_interest_revenue_account_id, "bank_interest_revenue_account_id"
        )
        borrower_cash_account_id = _require_identifier(
            borrower_cash_account_id, "borrower_cash_account_id"
        )
        borrower_loan_liability_account_id = _require_identifier(
            borrower_loan_liability_account_id, "borrower_loan_liability_account_id"
        )
        borrower_interest_expense_account_id = _require_identifier(
            borrower_interest_expense_account_id, "borrower_interest_expense_account_id"
        )
        principal_minor = _require_amount(principal_minor)
        if type(annual_interest_bps) is not int or not 0 <= annual_interest_bps <= 10000:
            raise EconomyError("Annual loan rate must be an integer from 0 to 10000 basis points.")
        if type(term_days) is not int or not 1 <= term_days <= 3650:
            raise EconomyError("Loan term must be between 1 and 3650 days.")
        approval_reference = _require_text(approval_reference, "approval_reference")

        accounts, _, _, ledger = self._load_snapshot()
        if loan_id in self._bank_loans:
            raise EconomyError(f"Bank loan contract already exists: {loan_id}")
        account_index = {item["account_id"]: item for item in accounts}
        expected_accounts = (
            (bank_cash_account_id, "BANK", bank_id, "ASSET", "bank cash"),
            (bank_loan_asset_account_id, "BANK", bank_id, "ASSET", "bank loan portfolio"),
            (bank_interest_revenue_account_id, "BANK", bank_id, "REVENUE", "bank interest revenue"),
            (borrower_cash_account_id, borrower_owner_type, borrower_owner_id, "ASSET", "borrower cash"),
            (borrower_loan_liability_account_id, borrower_owner_type, borrower_owner_id, "LIABILITY", "borrower loan liability"),
            (borrower_interest_expense_account_id, borrower_owner_type, borrower_owner_id, "EXPENSE", "borrower interest expense"),
        )
        if len({item[0] for item in expected_accounts}) != len(expected_accounts):
            raise EconomyError("A bank loan must use six distinct ledger accounts.")
        for account_id, owner_type, owner_id, account_type, label in expected_accounts:
            account = account_index.get(account_id)
            if account is None or (
                account["owner_type"] != owner_type
                or account["owner_id"] != owner_id
                or account["account_type"] != account_type
                or account["currency"] != "SRT"
                or account["status"] != "ACTIVE"
            ):
                raise EconomyError(
                    f"Bank loan requires an ACTIVE SRT {account_type} account for {label} owned by {owner_type} {owner_id}."
                )

        reserved_minor = self._reserved_funds_by_account.get(bank_cash_account_id, 0)
        bank_cash_balance = ledger.balances_minor.get(bank_cash_account_id, 0)
        available_minor = bank_cash_balance - reserved_minor
        if principal_minor > available_minor:
            raise EconomyError(
                f"Insufficient unreserved bank cash: requested {principal_minor}, available {max(available_minor, 0)}."
            )

        loan = {
            "loan_id": loan_id,
            "bank_id": bank_id,
            "bank_cash_account_id": bank_cash_account_id,
            "bank_loan_asset_account_id": bank_loan_asset_account_id,
            "bank_interest_revenue_account_id": bank_interest_revenue_account_id,
            "borrower_owner_type": borrower_owner_type,
            "borrower_owner_id": borrower_owner_id,
            "borrower_cash_account_id": borrower_cash_account_id,
            "borrower_loan_liability_account_id": borrower_loan_liability_account_id,
            "borrower_interest_expense_account_id": borrower_interest_expense_account_id,
            "principal_minor": principal_minor,
            "annual_interest_bps": annual_interest_bps,
            "term_days": term_days,
            "approval_reference": approval_reference,
            "approved_by": "OWNER",
        }
        payload = {"loan": loan}
        payload["owner_signature"] = self._sign_owner_payload(
            "economy.bank_loan_contract_approved",
            payload,
            owner_secret,
        )
        event = self.engine.record_domain_event(
            "economy.bank_loan_contract_approved",
            payload,
        )
        return {
            "created": True,
            "status": "APPROVED",
            **loan,
            "principal_srt": _format_srt(principal_minor),
            "annual_interest_percent": annual_interest_bps / 100,
            "approval_event_id": event.event_id,
            "funds_reserved": True,
            "disbursement_is_separate": True,
            "official_world_modified": False,
        }

    def cancel_bank_loan_contract(
        self,
        loan_id: str,
        owner_secret: str,
        reason: str,
    ) -> dict[str, Any]:
        self._verify_owner_secret(owner_secret)
        loan_id = _require_identifier(loan_id, "loan_id")
        reason = _require_text(reason, "reason")
        if len(reason) > 1000:
            raise EconomyError("Bank loan cancellation reason cannot exceed 1000 characters.")
        self._load_snapshot()
        loan = self._bank_loans.get(loan_id)
        if loan is None:
            raise EconomyError(f"Unknown bank loan contract: {loan_id}")
        if loan["status"] == "CANCELLED":
            return {
                "cancelled": True,
                "idempotent_replay": True,
                "loan_id": loan_id,
                "status": "CANCELLED",
                "released_minor": loan["principal_minor"],
            }
        if loan["status"] != "APPROVED":
            raise EconomyError("Only an approved, undistributed bank loan contract can be cancelled.")
        payload = {
            "loan_id": loan_id,
            "approval_event_id": loan["approval_event_id"],
            "cancelled_by": "OWNER",
            "reason": reason,
        }
        payload["owner_signature"] = self._sign_owner_payload(
            "economy.bank_loan_contract_cancelled",
            payload,
            owner_secret,
        )
        event = self.engine.record_domain_event(
            "economy.bank_loan_contract_cancelled",
            payload,
        )
        return {
            "cancelled": True,
            "idempotent_replay": False,
            "loan_id": loan_id,
            "status": "CANCELLED",
            "released_minor": loan["principal_minor"],
            "event_id": event.event_id,
        }

    def disburse_bank_loan(
        self,
        loan_id: str,
        owner_secret: str,
    ) -> dict[str, Any]:
        self._verify_owner_secret(owner_secret)
        loan_id = _require_identifier(loan_id, "loan_id")
        accounts, transactions, entries, ledger = self._load_snapshot()
        loan = self._bank_loans.get(loan_id)
        if loan is None:
            raise EconomyError(f"Unknown bank loan contract: {loan_id}")
        if loan["status"] in {"ACTIVE", "PAID"}:
            return {
                "disbursed": True,
                "idempotent_replay": True,
                "loan_id": loan_id,
                "status": loan["status"],
                "transaction_id": loan["transaction_id"],
                "principal_minor": loan["principal_minor"],
                "principal_srt": _format_srt(loan["principal_minor"]),
            }
        if loan["status"] != "APPROVED":
            raise EconomyError("Only an approved bank loan contract can be disbursed.")

        bank_cash_balance = ledger.balances_minor.get(loan["bank_cash_account_id"], 0)
        total_reserved_minor = self._reserved_funds_by_account.get(
            loan["bank_cash_account_id"], 0
        )
        if bank_cash_balance < total_reserved_minor:
            raise EconomyError("Bank cash balance is below its total outstanding loan and transfer commitments.")
        principal_minor = loan["principal_minor"]
        if bank_cash_balance < principal_minor:
            raise EconomyError("Bank does not have enough SRT cash to disburse this loan.")

        timestamp = _next_transaction_timestamp(self.engine.simulation_time, transactions)
        due_at = utc_iso(
            _parse_utc_timestamp(timestamp) + timedelta(days=loan["term_days"])
        )
        transaction_id = f"TXN-{len(transactions) + 1:08d}"
        entry_number = len(entries) + 1
        transaction = {
            "transaction_id": transaction_id,
            "operation_id": _loan_operation_id(loan_id, "DISBURSE"),
            "actor_id": "OWNER",
            "timestamp": timestamp,
            "transaction_type": "LOAN_DISBURSEMENT",
            "status": "POSTED",
            "reference": loan_id,
            "description": f"Loan disbursement {loan_id}",
            "reverses_transaction_id": "",
        }
        posted_entries = [
            {
                "entry_id": f"ENT-{entry_number:08d}",
                "transaction_id": transaction_id,
                "account_id": loan["borrower_cash_account_id"],
                "side": "DEBIT",
                "amount_minor": str(principal_minor),
            },
            {
                "entry_id": f"ENT-{entry_number + 1:08d}",
                "transaction_id": transaction_id,
                "account_id": loan["bank_loan_asset_account_id"],
                "side": "DEBIT",
                "amount_minor": str(principal_minor),
            },
            {
                "entry_id": f"ENT-{entry_number + 2:08d}",
                "transaction_id": transaction_id,
                "account_id": loan["bank_cash_account_id"],
                "side": "CREDIT",
                "amount_minor": str(principal_minor),
            },
            {
                "entry_id": f"ENT-{entry_number + 3:08d}",
                "transaction_id": transaction_id,
                "account_id": loan["borrower_loan_liability_account_id"],
                "side": "CREDIT",
                "amount_minor": str(principal_minor),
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

        payload = {
            "loan_id": loan_id,
            "approval_event_id": loan["approval_event_id"],
            "disbursed_by": "OWNER",
            "due_at": due_at,
            "transaction": transaction,
            "entries": posted_entries,
        }
        payload["owner_signature"] = self._sign_owner_payload(
            "economy.bank_loan_disbursed",
            payload,
            owner_secret,
        )
        event = self.engine.record_domain_event(
            "economy.bank_loan_disbursed",
            payload,
            occurred_at=timestamp,
        )
        return {
            "disbursed": True,
            "idempotent_replay": False,
            "loan_id": loan_id,
            "status": "ACTIVE",
            "principal_minor": principal_minor,
            "principal_srt": _format_srt(principal_minor),
            "due_at": due_at,
            "transaction_id": transaction_id,
            "event_id": event.event_id,
        }

    def repay_bank_loan(
        self,
        loan_id: str,
        payment_minor: int,
        payment_reference: str,
        owner_secret: str,
    ) -> dict[str, Any]:
        self._verify_owner_secret(owner_secret)
        loan_id = _require_identifier(loan_id, "loan_id")
        payment_minor = _require_amount(payment_minor)
        payment_reference = _require_identifier(payment_reference, "payment_reference")
        accounts, transactions, entries, ledger = self._load_snapshot()
        loan = self._bank_loans.get(loan_id)
        if loan is None:
            raise EconomyError(f"Unknown bank loan: {loan_id}")
        existing_payment = next(
            (
                item for item in loan["payments"]
                if item["payment_reference"] == payment_reference
            ),
            None,
        )
        if existing_payment is not None:
            if existing_payment["payment_minor"] != payment_minor:
                raise EconomyError("Payment reference was already used for a different loan repayment.")
            return {
                "paid": True,
                "idempotent_replay": True,
                "loan_id": loan_id,
                "payment_reference": payment_reference,
                "transaction_id": existing_payment["transaction_id"],
                "payment_minor": payment_minor,
                "payment_srt": _format_srt(payment_minor),
                "principal_paid_minor": existing_payment["principal_paid_minor"],
                "interest_paid_minor": existing_payment["interest_paid_minor"],
            }
        if loan["status"] != "ACTIVE":
            raise EconomyError("Only an active bank loan can receive a new repayment.")

        timestamp = _next_transaction_timestamp(self.engine.simulation_time, transactions)
        calculated_interest = _loan_interest_minor(
            loan["principal_outstanding_minor"],
            loan["annual_interest_bps"],
            loan["last_interest_at"],
            timestamp,
        )
        interest_due = loan["accrued_interest_minor"] + calculated_interest
        interest_paid = min(payment_minor, interest_due)
        principal_paid = payment_minor - interest_paid
        if principal_paid > loan["principal_outstanding_minor"]:
            raise EconomyError("Loan repayment exceeds the outstanding principal and accrued interest.")

        transaction_id = f"TXN-{len(transactions) + 1:08d}"
        entry_number = len(entries) + 1
        transaction = {
            "transaction_id": transaction_id,
            "operation_id": _loan_payment_operation_id(loan_id, payment_reference),
            "actor_id": "OWNER",
            "timestamp": timestamp,
            "transaction_type": "LOAN_REPAYMENT",
            "status": "POSTED",
            "reference": loan_id,
            "description": f"Loan repayment {loan_id}: {payment_reference}",
            "reverses_transaction_id": "",
        }
        entries_to_post = [
            (loan["bank_cash_account_id"], "DEBIT", payment_minor),
            (loan["borrower_cash_account_id"], "CREDIT", payment_minor),
        ]
        if principal_paid:
            entries_to_post.extend([
                (loan["bank_loan_asset_account_id"], "CREDIT", principal_paid),
                (loan["borrower_loan_liability_account_id"], "DEBIT", principal_paid),
            ])
        if interest_paid:
            entries_to_post.extend([
                (loan["borrower_interest_expense_account_id"], "DEBIT", interest_paid),
                (loan["bank_interest_revenue_account_id"], "CREDIT", interest_paid),
            ])
        posted_entries = [
            {
                "entry_id": f"ENT-{entry_number + index:08d}",
                "transaction_id": transaction_id,
                "account_id": account_id,
                "side": side,
                "amount_minor": str(amount),
            }
            for index, (account_id, side, amount) in enumerate(entries_to_post)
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

        payload = {
            "loan_id": loan_id,
            "payment_reference": payment_reference,
            "payment_number": loan["payment_count"] + 1,
            "payment_minor": payment_minor,
            "calculated_interest_minor": calculated_interest,
            "interest_due_minor": interest_due,
            "interest_paid_minor": interest_paid,
            "principal_paid_minor": principal_paid,
            "paid_by": "OWNER",
            "transaction": transaction,
            "entries": posted_entries,
        }
        payload["owner_signature"] = self._sign_owner_payload(
            "economy.bank_loan_repaid",
            payload,
            owner_secret,
        )
        event = self.engine.record_domain_event(
            "economy.bank_loan_repaid",
            payload,
            occurred_at=timestamp,
        )
        return {
            "paid": True,
            "idempotent_replay": False,
            "loan_id": loan_id,
            "payment_reference": payment_reference,
            "payment_minor": payment_minor,
            "payment_srt": _format_srt(payment_minor),
            "principal_paid_minor": principal_paid,
            "principal_paid_srt": _format_srt(principal_paid),
            "interest_paid_minor": interest_paid,
            "interest_paid_srt": _format_srt(interest_paid),
            "remaining_principal_minor": loan["principal_outstanding_minor"] - principal_paid,
            "transaction_id": transaction_id,
            "event_id": event.event_id,
        }

    def banking_report(self) -> dict[str, Any]:
        report = self.report()
        bank_ids = sorted({
            account["owner_id"]
            for account in report["accounts"]
            if account["owner_type"] == "BANK"
        } | {
            loan["bank_id"] for loan in report["bank_loans"]
        })
        banks = []
        for bank_id in bank_ids:
            accounts = [
                account for account in report["accounts"]
                if account["owner_type"] == "BANK" and account["owner_id"] == bank_id
            ]
            loans = [
                loan for loan in report["bank_loans"]
                if loan["bank_id"] == bank_id
            ]
            deposit_accounts = [
                deposit for deposit in report["bank_deposit_accounts"]
                if deposit["bank_id"] == bank_id
            ]
            capital_accounts = [
                capital for capital in report["bank_capital_accounts"]
                if capital["bank_id"] == bank_id
            ]
            bank_cash_account_ids = {
                deposit["bank_cash_account_id"] for deposit in deposit_accounts
            } | {
                loan["bank_cash_account_id"] for loan in loans
            }
            bank_loan_asset_account_ids = {
                loan["bank_loan_asset_account_id"] for loan in loans
            }
            bank_deposit_liability_account_ids = {
                deposit["bank_deposit_liability_account_id"]
                for deposit in deposit_accounts
            }
            cash_balance_minor = sum(
                item["balance_minor"] for item in accounts
                if item["account_id"] in bank_cash_account_ids
            )
            deposit_liability_minor = sum(
                item["balance_minor"] for item in accounts
                if item["account_id"] in bank_deposit_liability_account_ids
            )
            loan_portfolio_minor = sum(
                item["balance_minor"] for item in accounts
                if item["account_id"] in bank_loan_asset_account_ids
            )
            outstanding_loan_minor = sum(
                loan["principal_outstanding_minor"] for loan in loans
                if loan["status"] == "ACTIVE"
            )
            cash_to_deposits_bps = (
                cash_balance_minor * 10000 // deposit_liability_minor
                if deposit_liability_minor
                else None
            )
            loan_to_deposits_bps = (
                outstanding_loan_minor * 10000 // deposit_liability_minor
                if deposit_liability_minor
                else None
            )
            liquidity_status = (
                "NO_DEPOSIT_LIABILITIES"
                if deposit_liability_minor == 0
                else "COVERED"
                if cash_balance_minor >= deposit_liability_minor
                else "SHORTFALL"
            )
            banks.append({
                "bank_id": bank_id,
                "account_count": len(accounts),
                "accounts": accounts,
                "asset_balance_minor": sum(
                    item["balance_minor"] for item in accounts
                    if item["account_type"] == "ASSET"
                ),
                "deposit_liability_minor": deposit_liability_minor,
                "cash_balance_minor": cash_balance_minor,
                "cash_account_ids": sorted(bank_cash_account_ids),
                "loan_portfolio_asset_minor": loan_portfolio_minor,
                "loan_portfolio_account_ids": sorted(bank_loan_asset_account_ids),
                "deposit_liquidity_status": liquidity_status,
                "deposit_liquidity_shortfall_minor": max(
                    0, deposit_liability_minor - cash_balance_minor
                ),
                "cash_to_deposits_coverage_bps": cash_to_deposits_bps,
                "loan_to_deposits_ratio_bps": loan_to_deposits_bps,
                "deposit_account_count": len(deposit_accounts),
                "customer_deposit_claims_minor": sum(
                    item["balance_minor"] for item in deposit_accounts
                ),
                "deposit_accounts": deposit_accounts,
                "equity_minor": sum(
                    item["balance_minor"] for item in accounts
                    if item["account_type"] == "EQUITY"
                ),
                "capital_contributed_minor": sum(
                    item["capital_contributed_minor"] for item in capital_accounts
                ),
                "investor_capital_assets_minor": sum(
                    item["investor_investment_balance_minor"] for item in capital_accounts
                ),
                "capital_account_count": len(capital_accounts),
                "interest_revenue_minor": sum(
                    item["balance_minor"] for item in accounts
                    if item["account_type"] == "REVENUE"
                ),
                "approved_loan_commitments_minor": sum(
                    item["principal_minor"] for item in loans
                    if item["status"] == "APPROVED"
                ),
                "outstanding_loan_principal_minor": sum(
                    item["principal_outstanding_minor"] for item in loans
                    if item["status"] == "ACTIVE"
                ),
                "estimated_interest_due_minor": sum(
                    item["estimated_interest_due_minor"] for item in loans
                    if item["status"] == "ACTIVE"
                ),
                "loan_count": len(loans),
                "loans": loans,
            })
        return {
            "mode": "SANDBOX",
            "currency": "SRT",
            "official_world_modified": False,
            "bank_count": len(banks),
            "banks": banks,
            "deposit_account_count": len(report["bank_deposit_accounts"]),
            "deposit_balance_total_minor": report["bank_deposit_balance_total_minor"],
            "loan_count": len(report["bank_loans"]),
            "loan_committed_minor": report["bank_loan_committed_minor"],
            "loan_outstanding_principal_minor": report["bank_loan_outstanding_principal_minor"],
            "loan_accrued_interest_minor": report["bank_loan_accrued_interest_minor"],
        }


    def create_bank_deposit_account(
        self,
        deposit_account_id: str,
        bank_id: str,
        bank_cash_account_id: str,
        bank_deposit_liability_account_id: str,
        customer_owner_type: str,
        customer_owner_id: str,
        customer_cash_account_id: str,
        customer_deposit_asset_account_id: str,
        approval_reference: str,
        owner_secret: str,
    ) -> dict[str, Any]:
        self._verify_owner_secret(owner_secret)
        deposit_account_id = _require_identifier(
            deposit_account_id, "deposit_account_id"
        )
        bank_id = _require_identifier(bank_id, "bank_id")
        customer_owner_type = str(customer_owner_type).strip().upper()
        if customer_owner_type not in {"AGENT", "ORGANIZATION"}:
            raise EconomyError("Bank deposit accounts may belong only to agents or organizations.")
        customer_owner_id = _require_identifier(customer_owner_id, "customer_owner_id")
        approval_reference = _require_text(approval_reference, "approval_reference")
        account_fields = {
            "bank_cash_account_id": _require_identifier(
                bank_cash_account_id, "bank_cash_account_id"
            ),
            "bank_deposit_liability_account_id": _require_identifier(
                bank_deposit_liability_account_id, "bank_deposit_liability_account_id"
            ),
            "customer_cash_account_id": _require_identifier(
                customer_cash_account_id, "customer_cash_account_id"
            ),
            "customer_deposit_asset_account_id": _require_identifier(
                customer_deposit_asset_account_id, "customer_deposit_asset_account_id"
            ),
        }
        if len(set(account_fields.values())) != 4:
            raise EconomyError("Bank deposit relationship requires four distinct ledger accounts.")

        accounts, _, _, _ = self._load_snapshot()
        if deposit_account_id in self._bank_deposit_accounts:
            raise EconomyError(f"Bank deposit account already exists: {deposit_account_id}")
        account_index = {item["account_id"]: item for item in accounts}
        expected_accounts = (
            ("bank_cash_account_id", "BANK", bank_id, "ASSET", "bank cash"),
            ("bank_deposit_liability_account_id", "BANK", bank_id, "LIABILITY", "bank deposit liability"),
            ("customer_cash_account_id", customer_owner_type, customer_owner_id, "ASSET", "customer cash"),
            ("customer_deposit_asset_account_id", customer_owner_type, customer_owner_id, "ASSET", "customer deposit claim"),
        )
        for field, owner_type, owner_id, account_type, label in expected_accounts:
            account = account_index.get(account_fields[field])
            if account is None or (
                account["owner_type"] != owner_type
                or account["owner_id"] != owner_id
                or account["account_type"] != account_type
                or account["currency"] != "SRT"
                or account["status"] != "ACTIVE"
            ):
                raise EconomyError(
                    f"Bank deposit requires an ACTIVE SRT {account_type} account for {label} owned by {owner_type} {owner_id}."
                )
        if any(
            item["customer_deposit_asset_account_id"]
            == account_fields["customer_deposit_asset_account_id"]
            for item in self._bank_deposit_accounts.values()
        ):
            raise EconomyError("Customer deposit asset account is already linked to another deposit account.")

        deposit = {
            "deposit_account_id": deposit_account_id,
            "bank_id": bank_id,
            **account_fields,
            "customer_owner_type": customer_owner_type,
            "customer_owner_id": customer_owner_id,
            "approval_reference": approval_reference,
            "opened_by": "OWNER",
        }
        payload = {"deposit_account": deposit}
        payload["owner_signature"] = self._sign_owner_payload(
            "economy.bank_deposit_account_opened",
            payload,
            owner_secret,
        )
        event = self.engine.record_domain_event(
            "economy.bank_deposit_account_opened",
            payload,
        )
        return {
            "created": True,
            "deposit_account_id": deposit_account_id,
            "bank_id": bank_id,
            "customer_owner_type": customer_owner_type,
            "customer_owner_id": customer_owner_id,
            "customer_deposit_asset_account_id": account_fields[
                "customer_deposit_asset_account_id"
            ],
            "bank_deposit_liability_account_id": account_fields[
                "bank_deposit_liability_account_id"
            ],
            "balance_minor": 0,
            "balance_srt": "0.00",
            "approval_reference": approval_reference,
            "event_id": event.event_id,
            "owner_approved": True,
        }

    def _bank_deposit_operation(
        self,
        deposit_account_id: str,
        amount_minor: int,
        payment_reference: str,
        owner_secret: str,
        *,
        action: str,
    ) -> dict[str, Any]:
        self._verify_owner_secret(owner_secret)
        deposit_account_id = _require_identifier(
            deposit_account_id, "deposit_account_id"
        )
        amount_minor = _require_amount(amount_minor)
        payment_reference = _require_identifier(
            payment_reference, "payment_reference"
        )
        action = action.upper()
        if action not in {"DEPOSIT", "WITHDRAWAL"}:
            raise EconomyError("Unsupported bank deposit action.")

        accounts, transactions, entries, ledger = self._load_snapshot()
        deposit = self._bank_deposit_accounts.get(deposit_account_id)
        if deposit is None or deposit["status"] != "ACTIVE":
            raise EconomyError("Bank deposit operation requires an active deposit account.")

        existing_payment = next(
            (
                item for item in deposit["payments"]
                if item["payment_reference"] == payment_reference
            ),
            None,
        )
        if existing_payment is not None:
            if (
                existing_payment["action"] != action
                or existing_payment["amount_minor"] != amount_minor
            ):
                raise EconomyError(
                    "Payment reference was already used for a different bank deposit operation."
                )
            return {
                "created": False,
                "paid": True,
                "idempotent_replay": True,
                "action": action,
                "deposit_account_id": deposit_account_id,
                "payment_reference": payment_reference,
                "amount_minor": amount_minor,
                "amount_srt": _format_srt(amount_minor),
                "transaction_id": existing_payment["transaction_id"],
                "balance_minor": ledger.balances_minor.get(
                    deposit["customer_deposit_asset_account_id"], 0
                ),
            }

        account_index = {item["account_id"]: item for item in accounts}
        bank_cash = account_index[deposit["bank_cash_account_id"]]
        bank_liability = account_index[deposit["bank_deposit_liability_account_id"]]
        customer_cash = account_index[deposit["customer_cash_account_id"]]
        customer_deposit = account_index[deposit["customer_deposit_asset_account_id"]]

        if action == "DEPOSIT":
            if ledger.balances_minor.get(deposit["customer_cash_account_id"], 0) < amount_minor:
                raise EconomyError("Customer does not have enough SRT cash to make this deposit.")
            transaction_type = "BANK_DEPOSIT"
            event_type = "economy.bank_deposit_posted"
            expected_entries = [
                (deposit["bank_cash_account_id"], "DEBIT", amount_minor),
                (deposit["customer_cash_account_id"], "CREDIT", amount_minor),
                (deposit["customer_deposit_asset_account_id"], "DEBIT", amount_minor),
                (deposit["bank_deposit_liability_account_id"], "CREDIT", amount_minor),
            ]
        else:
            customer_claim_balance = ledger.balances_minor.get(
                deposit["customer_deposit_asset_account_id"], 0
            )
            bank_liability_balance = ledger.balances_minor.get(
                deposit["bank_deposit_liability_account_id"], 0
            )
            bank_cash_balance = ledger.balances_minor.get(
                deposit["bank_cash_account_id"], 0
            )
            if amount_minor > customer_claim_balance:
                raise EconomyError("Withdrawal exceeds the customer's deposit balance.")
            if amount_minor > bank_liability_balance:
                raise EconomyError("Withdrawal exceeds the bank's deposit liability balance.")
            if amount_minor > bank_cash_balance:
                raise EconomyError("Bank does not have enough SRT cash to fulfil the withdrawal.")
            transaction_type = "BANK_WITHDRAWAL"
            event_type = "economy.bank_withdrawal_posted"
            expected_entries = [
                (deposit["customer_cash_account_id"], "DEBIT", amount_minor),
                (deposit["bank_cash_account_id"], "CREDIT", amount_minor),
                (deposit["bank_deposit_liability_account_id"], "DEBIT", amount_minor),
                (deposit["customer_deposit_asset_account_id"], "CREDIT", amount_minor),
            ]

        operation_id = _bank_deposit_operation_id(
            deposit_account_id, action, payment_reference
        )
        existing_transaction = next(
            (item for item in transactions if item["operation_id"] == operation_id),
            None,
        )
        if existing_transaction is not None:
            raise EconomyError(
                "Bank deposit operation_id already exists without its matching deposit event."
            )

        timestamp = _next_transaction_timestamp(self.engine.simulation_time, transactions)
        transaction_id = f"TXN-{len(transactions) + 1:08d}"
        entry_number = len(entries) + 1
        transaction = {
            "transaction_id": transaction_id,
            "operation_id": operation_id,
            "actor_id": "OWNER",
            "timestamp": timestamp,
            "transaction_type": transaction_type,
            "status": "POSTED",
            "reference": deposit_account_id,
            "description": f"Bank {action.lower()} {deposit_account_id}: {payment_reference}",
            "reverses_transaction_id": "",
        }
        posted_entries = [
            {
                "entry_id": f"ENT-{entry_number + index:08d}",
                "transaction_id": transaction_id,
                "account_id": account_id,
                "side": side,
                "amount_minor": str(amount),
            }
            for index, (account_id, side, amount) in enumerate(expected_entries)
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

        payload = {
            "deposit_account_id": deposit_account_id,
            "payment_reference": payment_reference,
            "amount_minor": amount_minor,
            "processed_by": "OWNER",
            "transaction": transaction,
            "entries": posted_entries,
        }
        payload["owner_signature"] = self._sign_owner_payload(
            event_type,
            payload,
            owner_secret,
        )
        event = self.engine.record_domain_event(
            event_type,
            payload,
            occurred_at=timestamp,
        )
        resulting_balance = (
            ledger.balances_minor[deposit["customer_deposit_asset_account_id"]]
            + amount_minor
            if action == "DEPOSIT"
            else ledger.balances_minor[deposit["customer_deposit_asset_account_id"]]
            - amount_minor
        )
        return {
            "created": True,
            "paid": True,
            "idempotent_replay": False,
            "action": action,
            "deposit_account_id": deposit_account_id,
            "payment_reference": payment_reference,
            "amount_minor": amount_minor,
            "amount_srt": _format_srt(amount_minor),
            "transaction_id": transaction_id,
            "event_id": event.event_id,
            "balance_minor": resulting_balance,
            "balance_srt": _format_srt(resulting_balance),
        }

    def deposit_to_bank(
        self,
        deposit_account_id: str,
        amount_minor: int,
        payment_reference: str,
        owner_secret: str,
    ) -> dict[str, Any]:
        return self._bank_deposit_operation(
            deposit_account_id,
            amount_minor,
            payment_reference,
            owner_secret,
            action="DEPOSIT",
        )

    def withdraw_from_bank(
        self,
        deposit_account_id: str,
        amount_minor: int,
        payment_reference: str,
        owner_secret: str,
    ) -> dict[str, Any]:
        return self._bank_deposit_operation(
            deposit_account_id,
            amount_minor,
            payment_reference,
            owner_secret,
            action="WITHDRAWAL",
        )


    def create_bank_capital_account(
        self,
        capital_account_id: str,
        bank_id: str,
        bank_cash_account_id: str,
        bank_equity_account_id: str,
        investor_owner_type: str,
        investor_owner_id: str,
        investor_cash_account_id: str,
        investor_investment_asset_account_id: str,
        approval_reference: str,
        owner_secret: str,
    ) -> dict[str, Any]:
        self._verify_owner_secret(owner_secret)
        capital_account_id = _require_identifier(
            capital_account_id, "capital_account_id"
        )
        bank_id = _require_identifier(bank_id, "bank_id")
        investor_owner_type = str(investor_owner_type).strip().upper()
        if investor_owner_type not in {"AGENT", "ORGANIZATION", "GOVERNMENT"}:
            raise EconomyError("Bank capital investors must be agents, organizations or government.")
        investor_owner_id = _require_identifier(investor_owner_id, "investor_owner_id")
        approval_reference = _require_text(approval_reference, "approval_reference")
        account_fields = {
            "bank_cash_account_id": _require_identifier(
                bank_cash_account_id, "bank_cash_account_id"
            ),
            "bank_equity_account_id": _require_identifier(
                bank_equity_account_id, "bank_equity_account_id"
            ),
            "investor_cash_account_id": _require_identifier(
                investor_cash_account_id, "investor_cash_account_id"
            ),
            "investor_investment_asset_account_id": _require_identifier(
                investor_investment_asset_account_id, "investor_investment_asset_account_id"
            ),
        }
        if len(set(account_fields.values())) != 4:
            raise EconomyError("Bank capital relationship requires four distinct ledger accounts.")

        accounts, _, _, _ = self._load_snapshot()
        if capital_account_id in self._bank_capital_accounts:
            raise EconomyError(f"Bank capital relationship already exists: {capital_account_id}")
        if any(
            capital["investor_investment_asset_account_id"]
            == investor_investment_asset_account_id
            for capital in self._bank_capital_accounts.values()
        ):
            raise EconomyError("Investor bank investment asset account is already linked to another capital relationship.")
        account_index = {item["account_id"]: item for item in accounts}
        expected_accounts = (
            ("bank_cash_account_id", "BANK", bank_id, "ASSET", "bank cash"),
            ("bank_equity_account_id", "BANK", bank_id, "EQUITY", "bank equity"),
            ("investor_cash_account_id", investor_owner_type, investor_owner_id, "ASSET", "investor cash"),
            ("investor_investment_asset_account_id", investor_owner_type, investor_owner_id, "ASSET", "investor bank investment"),
        )
        for field, owner_type, owner_id, account_type, label in expected_accounts:
            account = account_index.get(account_fields[field])
            if account is None or (
                account["owner_type"] != owner_type
                or account["owner_id"] != owner_id
                or account["account_type"] != account_type
                or account["currency"] != "SRT"
                or account["status"] != "ACTIVE"
            ):
                raise EconomyError(
                    f"Bank capital relationship requires an ACTIVE SRT {account_type} account for {label} owned by {owner_type} {owner_id}."
                )

        capital = {
            "capital_account_id": capital_account_id,
            "bank_id": bank_id,
            **account_fields,
            "investor_owner_type": investor_owner_type,
            "investor_owner_id": investor_owner_id,
            "approval_reference": approval_reference,
            "opened_by": "OWNER",
        }
        payload = {"capital_account": capital}
        payload["owner_signature"] = self._sign_owner_payload(
            "economy.bank_capital_account_opened",
            payload,
            owner_secret,
        )
        event = self.engine.record_domain_event(
            "economy.bank_capital_account_opened",
            payload,
        )
        return {
            "created": True,
            "capital_account_id": capital_account_id,
            "bank_id": bank_id,
            "investor_owner_type": investor_owner_type,
            "investor_owner_id": investor_owner_id,
            "approval_reference": approval_reference,
            "approval_event_id": event.event_id,
            "capital_contributed_minor": 0,
            "owner_approved": True,
        }

    def contribute_bank_capital(
        self,
        capital_account_id: str,
        amount_minor: int,
        contribution_reference: str,
        owner_secret: str,
    ) -> dict[str, Any]:
        self._verify_owner_secret(owner_secret)
        capital_account_id = _require_identifier(
            capital_account_id, "capital_account_id"
        )
        amount_minor = _require_amount(amount_minor)
        contribution_reference = _require_identifier(
            contribution_reference, "contribution_reference"
        )
        accounts, transactions, entries, ledger = self._load_snapshot()
        capital = self._bank_capital_accounts.get(capital_account_id)
        if capital is None or capital["status"] != "ACTIVE":
            raise EconomyError("Bank capital contribution requires an active capital relationship.")
        existing = next(
            (
                item for item in capital["contributions"]
                if item["contribution_reference"] == contribution_reference
            ),
            None,
        )
        if existing is not None:
            if existing["amount_minor"] != amount_minor:
                raise EconomyError("Contribution reference was already used for a different amount.")
            return {
                "created": False,
                "paid": True,
                "idempotent_replay": True,
                "capital_account_id": capital_account_id,
                "contribution_reference": contribution_reference,
                "amount_minor": amount_minor,
                "amount_srt": _format_srt(amount_minor),
                "transaction_id": existing["transaction_id"],
                "capital_contributed_minor": sum(
                    item["amount_minor"] for item in capital["contributions"]
                ),
            }

        investor_cash_balance = ledger.balances_minor.get(
            capital["investor_cash_account_id"], 0
        )
        if investor_cash_balance < amount_minor:
            raise EconomyError("Investor does not have enough SRT cash for the bank capital contribution.")

        operation_id = _bank_capital_operation_id(
            capital_account_id, contribution_reference
        )
        if any(item["operation_id"] == operation_id for item in transactions):
            raise EconomyError("Bank capital contribution operation_id already exists without its event.")

        timestamp = _next_transaction_timestamp(self.engine.simulation_time, transactions)
        transaction_id = f"TXN-{len(transactions) + 1:08d}"
        entry_number = len(entries) + 1
        transaction = {
            "transaction_id": transaction_id,
            "operation_id": operation_id,
            "actor_id": "OWNER",
            "timestamp": timestamp,
            "transaction_type": "BANK_CAPITAL_CONTRIBUTION",
            "status": "POSTED",
            "reference": capital_account_id,
            "description": (
                f"Bank capital contribution {capital_account_id}: {contribution_reference}"
            ),
            "reverses_transaction_id": "",
        }
        posting = [
            (capital["bank_cash_account_id"], "DEBIT"),
            (capital["investor_cash_account_id"], "CREDIT"),
            (capital["investor_investment_asset_account_id"], "DEBIT"),
            (capital["bank_equity_account_id"], "CREDIT"),
        ]
        posted_entries = [
            {
                "entry_id": f"ENT-{entry_number + index:08d}",
                "transaction_id": transaction_id,
                "account_id": account_id,
                "side": side,
                "amount_minor": str(amount_minor),
            }
            for index, (account_id, side) in enumerate(posting)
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

        payload = {
            "capital_account_id": capital_account_id,
            "contribution_reference": contribution_reference,
            "amount_minor": amount_minor,
            "contributed_by": "OWNER",
            "transaction": transaction,
            "entries": posted_entries,
        }
        payload["owner_signature"] = self._sign_owner_payload(
            "economy.bank_capital_contribution_posted",
            payload,
            owner_secret,
        )
        event = self.engine.record_domain_event(
            "economy.bank_capital_contribution_posted",
            payload,
            occurred_at=timestamp,
        )
        total_contributed = (
            sum(item["amount_minor"] for item in capital["contributions"])
            + amount_minor
        )
        return {
            "created": True,
            "paid": True,
            "idempotent_replay": False,
            "capital_account_id": capital_account_id,
            "contribution_reference": contribution_reference,
            "amount_minor": amount_minor,
            "amount_srt": _format_srt(amount_minor),
            "capital_contributed_minor": total_contributed,
            "transaction_id": transaction_id,
            "event_id": event.event_id,
        }
