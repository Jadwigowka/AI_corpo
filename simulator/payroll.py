from __future__ import annotations

import hashlib
import re
from typing import Any

from .economy import EconomyError, EconomySimulator, _format_srt
from .engine import SimulationEngine, SimulationError


_MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


class PayrollSimulator:
    """Owner-approved payroll for active employees in an isolated sandbox.

    Salary policies and completed payroll batches are stored in the event log.
    Payments use the existing SRT double-entry ledger and deterministic operation
    IDs, so retrying an interrupted batch cannot pay an employee twice.
    """

    def __init__(self, engine: SimulationEngine):
        if not engine.sandbox:
            raise SimulationError("Payroll operations are restricted to the isolated sandbox.")
        self.engine = engine
        self.economy = EconomySimulator(engine)

    @staticmethod
    def _month(value: str, label: str = "payroll month") -> str:
        if not isinstance(value, str) or not _MONTH.fullmatch(value):
            raise SimulationError(f"{label} must use YYYY-MM format.")
        return value

    @staticmethod
    def _payee_account_id(organization_id: str, employee_id: str) -> str:
        digest = hashlib.sha256(
            f"{organization_id}:{employee_id}".encode("utf-8")
        ).hexdigest()[:24].upper()
        return f"PAY-{digest}"

    @staticmethod
    def _operation_id(organization_id: str, employee_id: str, period: str) -> str:
        digest = hashlib.sha256(
            f"{organization_id}:{employee_id}:{period}".encode("utf-8")
        ).hexdigest().upper()
        return f"PAYROLL-{digest}"

    @staticmethod
    def _batch_id(organization_id: str, period: str) -> str:
        digest = hashlib.sha256(
            f"{organization_id}:{period}".encode("utf-8")
        ).hexdigest()[:24].upper()
        return f"PAYBATCH-{digest}"

    @staticmethod
    def _tax_operation_id(organization_id: str, employee_id: str, period: str) -> str:
        digest = hashlib.sha256(
            f"{organization_id}:{employee_id}:{period}:WITHHOLDING".encode("utf-8")
        ).hexdigest().upper()
        return f"PAYROLLTAX-{digest}"

    def _organization(self, organization_id: str) -> dict[str, Any]:
        entity = self.engine.state["entities"].get(f"org-{organization_id}")
        if entity is None or entity.get("entity_type") != "organization":
            raise SimulationError(f"Unknown organization: {organization_id}")
        return entity

    def _active_employees(self, organization_id: str) -> list[dict[str, Any]]:
        prefix = f"employment-{organization_id}-"
        employees = []
        seen_employee_ids: set[str] = set()
        for entity in self.engine.state["entities"].values():
            attrs = entity.get("attributes", {})
            if (
                entity.get("entity_type") == "employment"
                and entity["entity_id"].startswith(prefix)
                and attrs.get("employment_status") == "active_working_assignment"
                and isinstance(attrs.get("employee_id"), str)
                and attrs["employee_id"].strip()
            ):
                employee_id = attrs["employee_id"]
                if employee_id in seen_employee_ids:
                    raise SimulationError(
                        f"Duplicate active employment records for {organization_id}/{employee_id}."
                    )
                seen_employee_ids.add(employee_id)
                employees.append(entity)
        return sorted(employees, key=lambda item: item["attributes"]["employee_id"])

    def _load_state(self) -> dict[str, Any]:
        salaries: dict[tuple[str, str, str], dict[str, Any]] = {}
        tax_policies: dict[str, dict[str, Any]] = {}
        tax_policy_months: set[tuple[str, str]] = set()
        batches: dict[tuple[str, str], dict[str, Any]] = {}
        for event_sequence, event in enumerate(self.engine.state["domain_events"], start=1):
            event_type = event["event_type"]
            payload = event["payload"]
            if event_type == "economy.payroll_salary_set":
                self.economy._verify_owner_payload_signature(event_type, payload)
                organization_id = payload.get("organization_id")
                employee_id = payload.get("employee_id")
                effective_month = payload.get("effective_month")
                amount = payload.get("monthly_salary_minor")
                if (
                    payload.get("approved_by") != "OWNER"
                    or not isinstance(organization_id, str)
                    or not organization_id
                    or not isinstance(employee_id, str)
                    or not employee_id
                    or not isinstance(effective_month, str)
                    or not _MONTH.fullmatch(effective_month)
                    or type(amount) is not int
                    or amount <= 0
                    or not isinstance(payload.get("approval_reference"), str)
                    or not payload["approval_reference"].strip()
                ):
                    raise SimulationError("Stored payroll salary policy is invalid.")
                key = (organization_id, employee_id, effective_month)
                if key in salaries:
                    raise SimulationError("Duplicate payroll salary policy in event history.")
                salaries[key] = {
                    "organization_id": organization_id,
                    "employee_id": employee_id,
                    "effective_month": effective_month,
                    "monthly_salary_minor": amount,
                    "approval_reference": payload["approval_reference"],
                    "approved_at": event["occurred_at"],
                    "event_id": event["event_id"],
                }
            elif event_type == "economy.payroll_tax_policy_set":
                self.economy._verify_owner_payload_signature(event_type, payload)
                policy = payload.get("policy")
                if not isinstance(policy, dict):
                    raise SimulationError("Stored payroll tax policy is invalid.")
                policy_id = policy.get("policy_id")
                organization_id = policy.get("organization_id")
                effective_month = policy.get("effective_month")
                rate_bps = policy.get("rate_bps")
                government_account_id = policy.get("government_account_id")
                legal_basis_law_id = policy.get("legal_basis_law_id")
                if (
                    not isinstance(policy_id, str)
                    or not policy_id.strip()
                    or policy_id in tax_policies
                    or not isinstance(organization_id, str)
                    or not organization_id.strip()
                    or not isinstance(effective_month, str)
                    or not _MONTH.fullmatch(effective_month)
                    or type(rate_bps) is not int
                    or not 0 <= rate_bps < 10000
                    or not isinstance(government_account_id, str)
                    or not government_account_id.strip()
                    or not isinstance(legal_basis_law_id, str)
                    or not legal_basis_law_id.strip()
                    or not isinstance(policy.get("approval_reference"), str)
                    or not policy["approval_reference"].strip()
                    or policy.get("tax_type") != "PAYROLL_WITHHOLDING"
                    or policy.get("currency") != "SRT"
                    or policy.get("approved_by") != "OWNER"
                    or effective_month < event["occurred_at"][:7]
                ):
                    raise SimulationError("Stored payroll tax policy fields are invalid.")
                month_key = (organization_id, effective_month)
                if month_key in tax_policy_months:
                    raise SimulationError("Duplicate payroll tax policy for organization and effective month.")
                try:
                    legal_basis = self.economy._require_active_tax_law(
                        legal_basis_law_id,
                        event["occurred_at"],
                        event_sequence,
                    )
                except EconomyError as exc:
                    raise SimulationError(f"Payroll tax policy has no active TAXATION law: {exc}") from exc
                if policy.get("legal_basis_publication_reference") != legal_basis["publication_reference"]:
                    raise SimulationError("Payroll tax policy legal publication reference does not match the promulgated act.")
                tax_policies[policy_id] = {
                    "policy_id": policy_id,
                    "organization_id": organization_id,
                    "tax_type": "PAYROLL_WITHHOLDING",
                    "rate_bps": rate_bps,
                    "effective_month": effective_month,
                    "government_account_id": government_account_id,
                    "legal_basis_law_id": legal_basis_law_id,
                    "legal_basis_publication_reference": legal_basis["publication_reference"],
                    "approval_reference": policy["approval_reference"].strip(),
                    "currency": "SRT",
                    "approved_by": "OWNER",
                    "event_id": event["event_id"],
                    "event_sequence": event_sequence,
                    "effective_at": event["occurred_at"],
                }
                tax_policy_months.add(month_key)
            elif event_type == "economy.payroll_batch_paid":
                self.economy._verify_owner_payload_signature(event_type, payload)
                organization_id = payload.get("organization_id")
                period = payload.get("period")
                batch_id = payload.get("batch_id")
                payments = payload.get("payments")
                total = payload.get("total_paid_minor")
                if (
                    payload.get("approved_by") != "OWNER"
                    or not isinstance(organization_id, str)
                    or not organization_id
                    or not isinstance(period, str)
                    or not _MONTH.fullmatch(period)
                    or not isinstance(batch_id, str)
                    or batch_id != self._batch_id(organization_id, period)
                    or payload.get("currency") != "SRT"
                    or not isinstance(payload.get("source_account_id"), str)
                    or not payload["source_account_id"].strip()
                    or not isinstance(payments, list)
                    or not payments
                    or type(total) is not int
                    or total <= 0
                ):
                    raise SimulationError("Stored payroll batch is invalid.")
                payment_ids = set()
                payment_total = 0
                net_total = 0
                withheld_total = 0
                for payment in payments:
                    if not isinstance(payment, dict):
                        raise SimulationError("Stored payroll batch contains an invalid payment.")
                    employee_id = payment.get("employee_id")
                    amount = payment.get("amount_minor")
                    net_amount = payment.get("net_amount_minor", amount)
                    withheld_amount = payment.get("withheld_amount_minor", 0)
                    tax_transaction_id = payment.get("tax_transaction_id", "")
                    tax_account_id = payment.get("tax_account_id", "")
                    if (
                        not isinstance(employee_id, str)
                        or not employee_id.strip()
                        or employee_id in payment_ids
                        or type(amount) is not int
                        or amount <= 0
                        or type(net_amount) is not int
                        or net_amount <= 0
                        or type(withheld_amount) is not int
                        or withheld_amount < 0
                        or net_amount + withheld_amount != amount
                        or not isinstance(payment.get("payee_account_id"), str)
                        or not payment["payee_account_id"].strip()
                        or not isinstance(payment.get("transaction_id"), str)
                        or not payment["transaction_id"].strip()
                        or not isinstance(tax_transaction_id, str)
                        or not isinstance(tax_account_id, str)
                        or (withheld_amount > 0 and (not tax_transaction_id.strip() or not tax_account_id.strip()))
                        or (withheld_amount == 0 and tax_transaction_id.strip())
                    ):
                        raise SimulationError("Stored payroll batch contains an invalid payment.")
                    payment_ids.add(employee_id)
                    payment_total += amount
                    net_total += net_amount
                    withheld_total += withheld_amount
                recorded_net = payload.get("total_net_paid_minor", total)
                recorded_withheld = payload.get("total_withheld_minor", 0)
                if (
                    payment_total != total
                    or type(recorded_net) is not int
                    or type(recorded_withheld) is not int
                    or recorded_net != net_total
                    or recorded_withheld != withheld_total
                    or (withheld_total > 0 and not payload.get("tax_policy_id"))
                ):
                    raise SimulationError("Stored payroll batch totals do not match its payments.")
                key = (organization_id, period)
                if key in batches:
                    raise SimulationError("Duplicate payroll batch in event history.")
                batches[key] = {
                    **payload,
                    "recorded_at": event["occurred_at"],
                    "event_id": event["event_id"],
                }
        return {
            "salary_policies": salaries,
            "tax_policies": tax_policies,
            "batches": batches,
        }

    def set_salary(
        self,
        organization_id: str,
        employee_id: str,
        monthly_salary_minor: int,
        effective_month: str,
        approval_reference: str,
        owner_secret: str,
    ) -> dict[str, Any]:
        self.economy._verify_owner_secret(owner_secret)
        self._organization(organization_id)
        effective_month = self._month(effective_month, "effective month")
        if not isinstance(employee_id, str) or not employee_id.strip():
            raise SimulationError("employee_id must be a non-empty string.")
        if type(monthly_salary_minor) is not int or monthly_salary_minor <= 0:
            raise SimulationError("monthly_salary_minor must be a positive integer of SRT minor units.")
        if not isinstance(approval_reference, str) or not approval_reference.strip():
            raise SimulationError("A non-empty owner approval reference is required.")
        if not any(
            item["attributes"].get("employee_id") == employee_id
            for item in self._active_employees(organization_id)
        ):
            raise SimulationError(
                f"{employee_id} is not an active employee of {organization_id}."
            )

        state = self._load_state()
        if (organization_id, effective_month) in state["batches"]:
            raise SimulationError("Salary policies cannot be changed after payroll for this organization and month is completed.")
        _, transactions, _, _ = self.economy._load_snapshot()
        payroll_reference = f"PAYROLL-{organization_id}-{effective_month}"
        tax_reference = f"PAYROLL-TAX-{organization_id}-{effective_month}"
        if any(
            item.get("reference") in {payroll_reference, tax_reference}
            for item in transactions
        ):
            raise SimulationError(
                "Salary policies cannot be changed after payroll payments for this organization and month have started."
            )
        key = (organization_id, employee_id, effective_month)
        if key in state["salary_policies"]:
            raise SimulationError(
                "A salary policy already exists for this employee and effective month."
            )
        payload = {
            "organization_id": organization_id,
            "employee_id": employee_id,
            "monthly_salary_minor": monthly_salary_minor,
            "effective_month": effective_month,
            "approval_reference": approval_reference.strip(),
            "approved_by": "OWNER",
        }
        payload["owner_signature"] = self.economy._sign_owner_payload(
            "economy.payroll_salary_set", payload, owner_secret,
        )
        self.engine.record_domain_event("economy.payroll_salary_set", payload)
        return {
            "created": True,
            "salary_policy": {
                key: value for key, value in payload.items()
                if key != "owner_signature"
            },
            "monthly_salary_srt": _format_srt(monthly_salary_minor),
        }

    def set_withholding_policy(
        self,
        policy_id: str,
        organization_id: str,
        rate_bps: int,
        effective_month: str,
        government_account_id: str,
        legal_basis_law_id: str,
        approval_reference: str,
        owner_secret: str,
    ) -> dict[str, Any]:
        self.economy._verify_owner_secret(owner_secret)
        self._organization(organization_id)
        if not isinstance(policy_id, str) or not policy_id.strip() or len(policy_id) > 128:
            raise SimulationError("policy_id must be a non-empty identifier of at most 128 characters.")
        if type(rate_bps) is not int or not 0 <= rate_bps < 10000:
            raise SimulationError("Payroll withholding rate must be an integer from 0 to 9999 basis points.")
        effective_month = self._month(effective_month, "effective month")
        if effective_month < self.engine.simulation_time.strftime("%Y-%m"):
            raise SimulationError("Payroll tax policies cannot take effect retroactively.")
        if not isinstance(government_account_id, str) or not government_account_id.strip():
            raise SimulationError("government_account_id must be a non-empty string.")
        if not isinstance(legal_basis_law_id, str) or not legal_basis_law_id.strip():
            raise SimulationError("legal_basis_law_id must be a non-empty string.")
        if not isinstance(approval_reference, str) or not approval_reference.strip():
            raise SimulationError("A non-empty owner approval reference is required.")

        accounts, _, _, _ = self.economy._load_snapshot()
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
            raise SimulationError(
                "Payroll withholding requires an ACTIVE GOVERNMENT SRT asset account."
            )
        try:
            legal_basis = self.economy._require_active_tax_law(
                legal_basis_law_id,
                self.engine.simulation_time.isoformat(),
                self.engine.state["sequence"] + 1,
            )
        except EconomyError as exc:
            raise SimulationError(f"Payroll withholding requires an active TAXATION law: {exc}") from exc

        state = self._load_state()
        if (organization_id, effective_month) in state["batches"]:
            raise SimulationError("Payroll tax policies cannot be changed after payroll for this organization and month is completed.")
        _, transactions, _, _ = self.economy._load_snapshot()
        payroll_reference = f"PAYROLL-{organization_id}-{effective_month}"
        tax_reference = f"PAYROLL-TAX-{organization_id}-{effective_month}"
        if any(
            item.get("reference") in {payroll_reference, tax_reference}
            for item in transactions
        ):
            raise SimulationError("Payroll tax policies cannot be changed after payments for this organization and month have started.")
        if policy_id in state["tax_policies"]:
            raise SimulationError(f"Payroll tax policy already exists: {policy_id}")
        if any(
            item["organization_id"] == organization_id
            and item["effective_month"] == effective_month
            for item in state["tax_policies"].values()
        ):
            raise SimulationError(
                "A payroll tax policy already exists for this organization and effective month."
            )
        policy = {
            "policy_id": policy_id.strip(),
            "organization_id": organization_id,
            "tax_type": "PAYROLL_WITHHOLDING",
            "rate_bps": rate_bps,
            "effective_month": effective_month,
            "government_account_id": government_account_id,
            "legal_basis_law_id": legal_basis_law_id,
            "legal_basis_publication_reference": legal_basis["publication_reference"],
            "approval_reference": approval_reference.strip(),
            "currency": "SRT",
            "approved_by": "OWNER",
        }
        payload = {"policy": policy}
        payload["owner_signature"] = self.economy._sign_owner_payload(
            "economy.payroll_tax_policy_set", payload, owner_secret,
        )
        event = self.engine.record_domain_event("economy.payroll_tax_policy_set", payload)
        return {
            "created": True,
            **policy,
            "rate_percent": rate_bps / 100,
            "effective_after_event_id": event.event_id,
            "event_id": event.event_id,
            "owner_approved": True,
            "official_world_modified": False,
        }

    def _salary_for(
        self,
        state: dict[str, Any],
        organization_id: str,
        employee_id: str,
        period: str,
    ) -> dict[str, Any] | None:
        candidates = [
            item for (org_id, emp_id, effective), item
            in state["salary_policies"].items()
            if org_id == organization_id
            and emp_id == employee_id
            and effective <= period
        ]
        return max(candidates, key=lambda item: item["effective_month"]) if candidates else None

    def _tax_policy_for(
        self,
        state: dict[str, Any],
        organization_id: str,
        period: str,
    ) -> dict[str, Any] | None:
        candidates = [
            item for item in state["tax_policies"].values()
            if item["organization_id"] == organization_id
            and item["effective_month"] <= period
        ]
        return max(candidates, key=lambda item: item["effective_month"]) if candidates else None

    def withholding_receipts(self) -> dict[str, Any]:
        """Reconcile payroll withholding receipts against signed SRT ledger entries."""
        state = self._load_state()
        transaction_event_sequences = {
            event["payload"]["transaction"]["transaction_id"]: sequence
            for sequence, event in enumerate(
                self.engine.state["domain_events"], start=1,
            )
            if event["event_type"] == "economy.transaction_posted"
            and isinstance(event.get("payload"), dict)
            and isinstance(event["payload"].get("transaction"), dict)
            and isinstance(
                event["payload"]["transaction"].get("transaction_id"),
                str,
            )
        }
        accounts, transactions, entries, _ = self.economy._load_snapshot()
        account_index = {item["account_id"]: item for item in accounts}
        transactions_by_operation = {
            item["operation_id"]: item for item in transactions
        }
        reversals_by_transaction = {
            item["reverses_transaction_id"]: item
            for item in transactions
            if item["transaction_type"] == "REVERSAL"
        }
        entries_by_transaction: dict[str, list[dict[str, str]]] = {}
        for entry in entries:
            entries_by_transaction.setdefault(entry["transaction_id"], []).append(entry)

        organization_ids = sorted({
            item["organization_id"] for item in state["tax_policies"].values()
        })
        salary_employee_ids: dict[str, set[str]] = {}
        for organization_id, employee_id, _ in state["salary_policies"]:
            salary_employee_ids.setdefault(organization_id, set()).add(employee_id)

        receipts = []
        for tax_transaction in transactions:
            operation_id = tax_transaction["operation_id"]
            if not operation_id.startswith("PAYROLLTAX-"):
                continue

            matched = False
            reference = tax_transaction["reference"]
            for organization_id in organization_ids:
                prefix = f"PAYROLL-TAX-{organization_id}-"
                if not reference.startswith(prefix):
                    continue
                period = reference[len(prefix):]
                if not _MONTH.fullmatch(period):
                    continue
                policy = self._tax_policy_for(state, organization_id, period)
                if policy is None:
                    continue
                try:
                    tax_event_sequence = transaction_event_sequences.get(
                        tax_transaction["transaction_id"],
                    )
                    if tax_event_sequence is None:
                        raise SimulationError(
                            f"Payroll tax transaction {tax_transaction['transaction_id']} has no source event."
                        )
                    legal_basis = self.economy._require_active_tax_law(
                        policy["legal_basis_law_id"],
                        tax_transaction["timestamp"],
                        tax_event_sequence,
                    )
                except EconomyError as exc:
                    raise SimulationError(
                        f"Payroll tax receipt has no active TAXATION law for {period}: {exc}"
                    ) from exc
                if legal_basis["publication_reference"] != policy["legal_basis_publication_reference"]:
                    raise SimulationError(
                        f"Payroll tax receipt legal publication reference does not match policy {policy['policy_id']}."
                    )

                for employee_id in sorted(salary_employee_ids.get(organization_id, set())):
                    if operation_id != self._tax_operation_id(
                        organization_id, employee_id, period,
                    ):
                        continue
                    matched = True
                    salary = self._salary_for(
                        state, organization_id, employee_id, period,
                    )
                    if salary is None:
                        raise SimulationError(
                            f"Payroll withholding transaction has no effective salary for {employee_id}."
                        )
                    gross = salary["monthly_salary_minor"]
                    withheld = gross * policy["rate_bps"] // 10000
                    net = gross - withheld
                    if withheld <= 0 or net <= 0:
                        raise SimulationError(
                            f"Payroll withholding transaction has an invalid calculated amount for {employee_id}."
                        )

                    expected_tax_description = (
                        f"Payroll withholding for {employee_id}, period {period}, "
                        f"policy {policy['policy_id']}."
                    )
                    if (
                        tax_transaction.get("actor_id") != "OWNER"
                        or tax_transaction.get("status") != "POSTED"
                        or tax_transaction.get("transaction_type") != "INTERNAL_TRANSFER"
                        or reference != f"PAYROLL-TAX-{organization_id}-{period}"
                        or tax_transaction.get("description") != expected_tax_description
                        or tax_transaction.get("reverses_transaction_id")
                    ):
                        raise SimulationError(
                            f"Payroll withholding transaction metadata is inconsistent for {employee_id}/{period}."
                        )

                    tax_entries = entries_by_transaction.get(
                        tax_transaction["transaction_id"], [],
                    )
                    tax_asset_entries = [
                        item for item in tax_entries
                        if account_index.get(item["account_id"], {}).get("account_type") == "ASSET"
                    ]
                    tax_credits = [item for item in tax_asset_entries if item["side"] == "CREDIT"]
                    tax_debits = [item for item in tax_asset_entries if item["side"] == "DEBIT"]
                    if (
                        len(tax_entries) not in {2, 4}
                        or len(tax_asset_entries) != 2
                        or len(tax_credits) != 1
                        or len(tax_debits) != 1
                        or tax_credits[0]["amount_minor"] != str(withheld)
                        or tax_debits[0]["amount_minor"] != str(withheld)
                        or tax_debits[0]["account_id"] != policy["government_account_id"]
                    ):
                        raise SimulationError(
                            f"Payroll withholding ledger entries do not match policy for {employee_id}/{period}."
                        )
                    source_account_id = tax_credits[0]["account_id"]
                    source_account = account_index.get(source_account_id)
                    tax_account = account_index.get(policy["government_account_id"])
                    if (
                        source_account is None
                        or source_account["owner_type"] != "ORGANIZATION"
                        or source_account["owner_id"] != organization_id
                        or source_account["account_type"] != "ASSET"
                        or source_account["currency"] != "SRT"
                        or tax_account is None
                        or tax_account["owner_type"] != "GOVERNMENT"
                        or tax_account["account_type"] != "ASSET"
                        or tax_account["currency"] != "SRT"
                    ):
                        raise SimulationError(
                            f"Payroll withholding accounts are inconsistent for {employee_id}/{period}."
                        )
                    if len(tax_entries) == 4:
                        accounting_entries = [
                            item for item in tax_entries
                            if account_index.get(item["account_id"], {}).get("account_type") != "ASSET"
                        ]
                        payable_debits = [
                            item for item in accounting_entries
                            if item["side"] == "DEBIT"
                            and account_index[item["account_id"]]["account_type"] == "LIABILITY"
                        ]
                        revenue_credits = [
                            item for item in accounting_entries
                            if item["side"] == "CREDIT"
                            and account_index[item["account_id"]]["account_type"] == "REVENUE"
                        ]
                        if len(payable_debits) != 1 or len(revenue_credits) != 1:
                            raise SimulationError("Payroll tax remittance must clear one employer liability and recognize one government revenue.")
                        payable = account_index[payable_debits[0]["account_id"]]
                        revenue = account_index[revenue_credits[0]["account_id"]]
                        if (
                            payable["owner_type"] != "ORGANIZATION"
                            or payable["owner_id"] != organization_id
                            or revenue["owner_type"] != "GOVERNMENT"
                            or revenue["owner_id"] != tax_account["owner_id"]
                            or payable_debits[0]["amount_minor"] != str(withheld)
                            or revenue_credits[0]["amount_minor"] != str(withheld)
                        ):
                            raise SimulationError("Payroll tax remittance accounting entries do not match their owners or assessed amount.")

                    net_transaction = transactions_by_operation.get(
                        self._operation_id(organization_id, employee_id, period),
                    )
                    expected_payee = self._payee_account_id(
                        organization_id, employee_id,
                    )
                    if (
                        net_transaction is None
                        or net_transaction.get("actor_id") != "OWNER"
                        or net_transaction.get("status") != "POSTED"
                        or net_transaction.get("transaction_type") != "PAYROLL"
                        or net_transaction.get("reference") != f"PAYROLL-{organization_id}-{period}"
                        or net_transaction.get("description")
                        != f"Monthly salary for {employee_id}, period {period}."
                        or net_transaction.get("reverses_transaction_id")
                    ):
                        raise SimulationError(
                            f"Payroll withholding has no matching net salary payment for {employee_id}/{period}."
                        )
                    net_entries = entries_by_transaction.get(
                        net_transaction["transaction_id"], [],
                    )
                    net_asset_entries = [
                        item for item in net_entries
                        if account_index.get(item["account_id"], {}).get("account_type") == "ASSET"
                    ]
                    net_credits = [item for item in net_asset_entries if item["side"] == "CREDIT"]
                    net_debits = [item for item in net_asset_entries if item["side"] == "DEBIT"]
                    payee_account = account_index.get(expected_payee)
                    if (
                        len(net_entries) not in {2, 6}
                        or len(net_asset_entries) != 2
                        or len(net_credits) != 1
                        or len(net_debits) != 1
                        or net_credits[0]["account_id"] != source_account_id
                        or net_credits[0]["amount_minor"] != str(net)
                        or net_debits[0]["account_id"] != expected_payee
                        or net_debits[0]["amount_minor"] != str(net)
                        or payee_account is None
                        or payee_account["owner_type"] != "AGENT"
                        or payee_account["owner_id"] != employee_id
                        or payee_account["account_type"] != "ASSET"
                        or payee_account["currency"] != "SRT"
                    ):
                        raise SimulationError(
                            f"Payroll net and withholding transactions do not reconcile for {employee_id}/{period}."
                        )

                    reversal = reversals_by_transaction.get(
                        tax_transaction["transaction_id"],
                    )
                    receipts.append({
                        "organization_id": organization_id,
                        "employee_id": employee_id,
                        "period": period,
                        "policy_id": policy["policy_id"],
                        "source_account_id": source_account_id,
                        "government_account_id": policy["government_account_id"],
                        "gross_salary_minor": gross,
                        "net_paid_minor": net,
                        "withheld_minor": withheld,
                        "net_collected_minor": 0 if reversal else withheld,
                        "reversed_minor": withheld if reversal else 0,
                        "transaction_id": tax_transaction["transaction_id"],
                        "timestamp": tax_transaction["timestamp"],
                        "status": "REVERSED" if reversal else "COLLECTED",
                        "reversal_transaction_id": reversal["transaction_id"] if reversal else None,
                        "reversed_at": reversal["timestamp"] if reversal else None,
                    })
                    break

            if not matched:
                raise SimulationError(
                    f"Unrecognized payroll withholding transaction: {tax_transaction['operation_id']}."
                )

        receipts.sort(
            key=lambda item: (
                item["period"], item["organization_id"],
                item["employee_id"], item["transaction_id"],
            )
        )
        by_account: dict[str, dict[str, int]] = {}
        for receipt in receipts:
            account_id = receipt["government_account_id"]
            summary = by_account.setdefault(
                account_id,
                {"collected_minor": 0, "reversed_minor": 0, "receipt_count": 0, "reversal_count": 0},
            )
            summary["collected_minor"] += receipt["withheld_minor"]
            summary["reversed_minor"] += receipt["reversed_minor"]
            if receipt["status"] == "REVERSED":
                summary["reversal_count"] += 1
            else:
                summary["receipt_count"] += 1

        total_collected = sum(item["withheld_minor"] for item in receipts)
        total_reversed = sum(item["reversed_minor"] for item in receipts)
        return {
            "mode": "SANDBOX",
            "receipt_count": sum(item["status"] == "COLLECTED" for item in receipts),
            "reversal_count": sum(item["status"] == "REVERSED" for item in receipts),
            "total_collected_minor": total_collected,
            "total_reversed_minor": total_reversed,
            "total_net_collected_minor": total_collected - total_reversed,
            "by_government_account": [
                {
                    "government_account_id": account_id,
                    **values,
                    "net_collected_minor": values["collected_minor"] - values["reversed_minor"],
                }
                for account_id, values in sorted(by_account.items())
            ],
            "receipts": receipts,
            "official_world_modified": False,
        }

    def preview(
        self,
        organization_id: str,
        period: str,
        source_account_id: str,
    ) -> dict[str, Any]:
        self._organization(organization_id)
        period = self._month(period)
        if not isinstance(source_account_id, str) or not source_account_id.strip():
            raise SimulationError("source_account_id must be a non-empty string.")
        state = self._load_state()
        accounts, transactions, entries, ledger = self.economy._load_snapshot()
        account_index = {item["account_id"]: item for item in accounts}
        source = account_index.get(source_account_id)
        if source is None or source.get("status") != "ACTIVE":
            raise SimulationError("Payroll source must be an existing ACTIVE SRT account.")
        if (
            source.get("owner_type") != "ORGANIZATION"
            or source.get("owner_id") != organization_id
            or source.get("account_type") != "ASSET"
        ):
            raise SimulationError(
                "Payroll source account must be an ACTIVE ORGANIZATION asset account owned by the employer."
            )

        tax_policy = self._tax_policy_for(state, organization_id, period)
        tax_account_id = None
        if tax_policy is not None:
            try:
                self.economy._require_active_tax_law(
                    tax_policy["legal_basis_law_id"],
                    self.engine.simulation_time.isoformat(),
                    self.engine.state["sequence"] + 1,
                )
            except EconomyError as exc:
                raise SimulationError(
                    f"Payroll withholding policy is no longer backed by an active TAXATION law: {exc}"
                ) from exc
            tax_account_id = tax_policy["government_account_id"]
            tax_account = account_index.get(tax_account_id)
            if tax_account is None or (
                tax_account.get("owner_type") != "GOVERNMENT"
                or tax_account.get("account_type") != "ASSET"
                or tax_account.get("currency") != "SRT"
                or tax_account.get("status") != "ACTIVE"
            ):
                raise SimulationError(
                    "Payroll withholding requires an ACTIVE GOVERNMENT SRT asset account."
                )

        transaction_by_operation = {item["operation_id"]: item for item in transactions}
        rows = []
        missing = []
        total_due = 0
        already_paid = 0
        total_net = 0
        total_withheld = 0
        for employment in self._active_employees(organization_id):
            attrs = employment["attributes"]
            employee_id = attrs["employee_id"]
            salary = self._salary_for(state, organization_id, employee_id, period)
            if salary is None:
                missing.append(employee_id)
                continue

            gross = salary["monthly_salary_minor"]
            withheld = (
                gross * tax_policy["rate_bps"] // 10000
                if tax_policy is not None else 0
            )
            net = gross - withheld
            if net <= 0:
                raise SimulationError(
                    f"Payroll withholding leaves no positive salary payment for {employee_id}."
                )
            net_operation_id = self._operation_id(organization_id, employee_id, period)
            tax_operation_id = self._tax_operation_id(organization_id, employee_id, period)
            prior_net = transaction_by_operation.get(net_operation_id)
            prior_tax = transaction_by_operation.get(tax_operation_id)
            expected_net_entries = sorted([
                (source_account_id, "CREDIT", str(net)),
                (self._payee_account_id(organization_id, employee_id), "DEBIT", str(net)),
            ])
            net_paid = 0
            if prior_net is not None:
                prior_entries = sorted(
                    (item["account_id"], item["side"], item["amount_minor"])
                    for item in entries
                    if item["transaction_id"] == prior_net["transaction_id"]
                    and account_index.get(item["account_id"], {}).get("account_type") == "ASSET"
                )
                if (
                    prior_net.get("actor_id") != "OWNER"
                    or prior_net.get("reference") != f"PAYROLL-{organization_id}-{period}"
                    or prior_net.get("description")
                    != f"Monthly salary for {employee_id}, period {period}."
                    or prior_net.get("transaction_type") != "PAYROLL"
                    or prior_entries != expected_net_entries
                ):
                    raise SimulationError(
                        f"Payroll operation ID collision or inconsistent net payment for {employee_id}."
                    )
                net_paid = net

            tax_paid = 0
            if withheld > 0:
                expected_tax_entries = sorted([
                    (source_account_id, "CREDIT", str(withheld)),
                    (tax_account_id, "DEBIT", str(withheld)),
                ])
                if prior_tax is not None:
                    prior_tax_entries = sorted(
                        (item["account_id"], item["side"], item["amount_minor"])
                        for item in entries
                        if item["transaction_id"] == prior_tax["transaction_id"]
                        and account_index.get(item["account_id"], {}).get("account_type") == "ASSET"
                    )
                    expected_description = (
                        f"Payroll withholding for {employee_id}, period {period}, "
                        f"policy {tax_policy['policy_id']}."
                    )
                    if (
                        prior_net is None
                        or prior_tax.get("actor_id") != "OWNER"
                        or prior_tax.get("reference") != f"PAYROLL-TAX-{organization_id}-{period}"
                        or prior_tax.get("description") != expected_description
                        or prior_tax.get("transaction_type") != "INTERNAL_TRANSFER"
                        or prior_tax_entries != expected_tax_entries
                    ):
                        raise SimulationError(
                            f"Payroll tax operation ID collision or inconsistent withholding for {employee_id}."
                        )
                    tax_paid = withheld
            elif prior_tax is not None:
                raise SimulationError(
                    f"Unexpected payroll tax transaction exists for {employee_id} without an effective withholding."
                )

            paid_for_employee = net_paid + tax_paid
            if paid_for_employee > gross:
                raise SimulationError(f"Recorded payroll payments exceed gross salary for {employee_id}.")
            total_due += gross
            already_paid += paid_for_employee
            total_net += net
            total_withheld += withheld
            rows.append({
                "employee_id": employee_id,
                "role": attrs.get("role", ""),
                "department": attrs.get("department", ""),
                "monthly_salary_minor": gross,
                "monthly_salary_srt": _format_srt(gross),
                "net_payable_minor": net,
                "net_payable_srt": _format_srt(net),
                "withheld_minor": withheld,
                "withheld_srt": _format_srt(withheld),
                "tax_rate_bps": tax_policy["rate_bps"] if tax_policy else 0,
                "tax_policy_id": tax_policy["policy_id"] if tax_policy else None,
                "tax_account_id": tax_account_id if withheld > 0 else None,
                "payee_account_id": self._payee_account_id(organization_id, employee_id),
                "operation_id": net_operation_id,
                "tax_operation_id": tax_operation_id if withheld > 0 else None,
                "already_paid": paid_for_employee == gross,
                "already_paid_minor": paid_for_employee,
                "transaction_id": prior_net.get("transaction_id") if prior_net else None,
                "tax_transaction_id": prior_tax.get("transaction_id") if prior_tax else None,
            })

        remaining = total_due - already_paid
        balance = ledger.balances_minor.get(source_account_id, 0)
        reserved = self.economy._reserved_funds_by_account.get(source_account_id, 0)
        available = max(0, balance - reserved)
        sufficient = available >= remaining
        active_count = len(self._active_employees(organization_id))
        withholding = (
            {"status": "NOT_CONFIGURED"}
            if tax_policy is None
            else {
                "status": "CONFIGURED",
                "policy_id": tax_policy["policy_id"],
                "rate_bps": tax_policy["rate_bps"],
                "rate_percent": tax_policy["rate_bps"] / 100,
                "government_account_id": tax_policy["government_account_id"],
                "legal_basis_law_id": tax_policy["legal_basis_law_id"],
            }
        )
        return {
            "mode": "SANDBOX",
            "read_only": True,
            "organization_id": organization_id,
            "period": period,
            "currency": "SRT",
            "source_account_id": source_account_id,
            "active_employee_count": active_count,
            "employees_with_salary": len(rows),
            "employees_missing_salary": missing,
            "payments": rows,
            "total_due_minor": total_due,
            "total_due_srt": _format_srt(total_due),
            "total_net_payable_minor": total_net,
            "total_net_payable_srt": _format_srt(total_net),
            "total_withheld_minor": total_withheld,
            "total_withheld_srt": _format_srt(total_withheld),
            "already_paid_minor": already_paid,
            "remaining_payable_minor": remaining,
            "remaining_payable_srt": _format_srt(remaining),
            "source_balance_minor": balance,
            "reserved_balance_minor": reserved,
            "available_balance_minor": available,
            "funds_sufficient": sufficient,
            "batch_already_completed": (organization_id, period) in state["batches"],
            "ready": (
                active_count > 0
                and not missing
                and sufficient
                and (organization_id, period) not in state["batches"]
            ),
            "payroll_tax_withholding": withholding,
        }

    def run(
        self,
        organization_id: str,
        period: str,
        source_account_id: str,
        owner_secret: str,
    ) -> dict[str, Any]:
        self.economy._verify_owner_secret(owner_secret)
        period = self._month(period)
        if period > self.engine.simulation_time.strftime("%Y-%m"):
            raise SimulationError("Payroll cannot be executed before its period begins.")
        preview = self.preview(organization_id, period, source_account_id)
        if preview["batch_already_completed"]:
            raise SimulationError(f"Payroll batch for {organization_id} {period} is already completed.")
        if preview["active_employee_count"] == 0:
            raise SimulationError("The organization has no active employees to pay.")
        if preview["employees_missing_salary"]:
            raise SimulationError(
                "Payroll is blocked because active employees have no approved salary: "
                + ", ".join(preview["employees_missing_salary"])
            )
        if not preview["funds_sufficient"]:
            raise SimulationError(
                "Insufficient available funds for payroll: "
                f"need {preview['remaining_payable_minor']} minor units, "
                f"have {preview['available_balance_minor']}."
            )

        accounts, _, _, _ = self.economy._load_snapshot()
        account_index = {item["account_id"]: item for item in accounts}
        results = []
        for payment in preview["payments"]:
            employee_id = payment["employee_id"]
            payee_account_id = payment["payee_account_id"]
            payee = account_index.get(payee_account_id)
            if payee is None:
                self.economy.open_account(
                    payee_account_id, "AGENT", employee_id, "OWNER",
                )
            elif (
                payee.get("owner_type") != "AGENT"
                or payee.get("owner_id") != employee_id
                or payee.get("account_type") != "ASSET"
                or payee.get("status") != "ACTIVE"
            ):
                raise SimulationError(
                    f"Payroll destination account collision for employee {employee_id}."
                )

            employer_expense_account_id = self.economy.ensure_financial_account(
                "ORGANIZATION", organization_id, "EXPENSE",
            )["account_id"]
            employee_income_account_id = self.economy.ensure_financial_account(
                "AGENT", employee_id, "REVENUE",
            )["account_id"]
            employer_tax_payable_account_id = ""
            employee_tax_expense_account_id = ""
            government_tax_revenue_account_id = ""
            government_id = ""
            if payment["withheld_minor"] > 0:
                employer_tax_payable_account_id = self.economy.ensure_financial_account(
                    "ORGANIZATION", organization_id, "LIABILITY",
                )["account_id"]
                employee_tax_expense_account_id = self.economy.ensure_financial_account(
                    "AGENT", employee_id, "EXPENSE",
                )["account_id"]
                tax_account = next(
                    (item for item in self.economy._load_snapshot()[0]
                     if item["account_id"] == payment["tax_account_id"]),
                    None,
                )
                if tax_account is None or tax_account.get("owner_type") != "GOVERNMENT":
                    raise SimulationError("Payroll tax destination must be an existing government asset account.")
                government_id = tax_account["owner_id"]
                government_tax_revenue_account_id = self.economy.ensure_financial_account(
                    "GOVERNMENT", government_id, "REVENUE",
                )["account_id"]

            net_transfer = self.economy.transfer(
                source_account_id,
                payee_account_id,
                payment["net_payable_minor"],
                "OWNER",
                payment["operation_id"],
                f"PAYROLL-{organization_id}-{period}",
                f"Monthly salary for {employee_id}, period {period}.",
                owner_secret=owner_secret,
                transaction_type="PAYROLL",
                accounting={
                    "kind": "PAYROLL_WAGE",
                    "organization_id": organization_id,
                    "employee_id": employee_id,
                    "gross_amount_minor": payment["monthly_salary_minor"],
                    "withheld_amount_minor": payment["withheld_minor"],
                    "employer_expense_account_id": employer_expense_account_id,
                    "employee_income_account_id": employee_income_account_id,
                    "employer_tax_payable_account_id": employer_tax_payable_account_id,
                    "employee_tax_expense_account_id": employee_tax_expense_account_id,
                },
            )
            tax_transfer = None
            if payment["withheld_minor"] > 0:
                tax_transfer = self.economy.transfer(
                    source_account_id,
                    payment["tax_account_id"],
                    payment["withheld_minor"],
                    "OWNER",
                    payment["tax_operation_id"],
                    f"PAYROLL-TAX-{organization_id}-{period}",
                    (
                        f"Payroll withholding for {employee_id}, period {period}, "
                        f"policy {payment['tax_policy_id']}."
                    ),
                    owner_secret=owner_secret,
                    transaction_type="INTERNAL_TRANSFER",
                    accounting={
                        "kind": "PAYROLL_TAX_REMITTANCE",
                        "organization_id": organization_id,
                        "government_id": government_id,
                        "employer_tax_payable_account_id": employer_tax_payable_account_id,
                        "government_tax_revenue_account_id": government_tax_revenue_account_id,
                    },
                )
            results.append({
                "employee_id": employee_id,
                "payee_account_id": payee_account_id,
                "amount_minor": payment["monthly_salary_minor"],
                "net_amount_minor": payment["net_payable_minor"],
                "withheld_amount_minor": payment["withheld_minor"],
                "tax_account_id": payment["tax_account_id"] or "",
                "transaction_id": net_transfer["transaction_id"],
                "tax_transaction_id": tax_transfer["transaction_id"] if tax_transfer else "",
                "idempotent_replay": net_transfer.get("idempotent_replay", False),
                "tax_idempotent_replay": (
                    tax_transfer.get("idempotent_replay", False) if tax_transfer else False
                ),
            })

        total = sum(item["amount_minor"] for item in results)
        total_net = sum(item["net_amount_minor"] for item in results)
        total_withheld = sum(item["withheld_amount_minor"] for item in results)
        payload = {
            "batch_id": self._batch_id(organization_id, period),
            "organization_id": organization_id,
            "period": period,
            "source_account_id": source_account_id,
            "currency": "SRT",
            "total_paid_minor": total,
            "total_net_paid_minor": total_net,
            "total_withheld_minor": total_withheld,
            "tax_policy_id": (
                preview["payroll_tax_withholding"].get("policy_id")
                if preview["payroll_tax_withholding"]["status"] == "CONFIGURED"
                else None
            ),
            "payments": results,
            "approved_by": "OWNER",
        }
        payload["owner_signature"] = self.economy._sign_owner_payload(
            "economy.payroll_batch_paid", payload, owner_secret,
        )
        self.engine.record_domain_event("economy.payroll_batch_paid", payload)
        return {
            "paid": True,
            "mode": "SANDBOX",
            "batch_id": payload["batch_id"],
            "organization_id": organization_id,
            "period": period,
            "employee_count": len(results),
            "total_paid_minor": total,
            "total_paid_srt": _format_srt(total),
            "total_net_paid_minor": total_net,
            "total_net_paid_srt": _format_srt(total_net),
            "total_withheld_minor": total_withheld,
            "total_withheld_srt": _format_srt(total_withheld),
            "tax_policy_id": payload["tax_policy_id"],
            "payments": results,
            "official_world_modified": False,
        }

    def report(self) -> dict[str, Any]:
        state = self._load_state()
        policies = sorted(
            state["salary_policies"].values(),
            key=lambda item: (
                item["organization_id"], item["employee_id"], item["effective_month"],
            ),
        )
        tax_policies = sorted(
            state["tax_policies"].values(),
            key=lambda item: (item["organization_id"], item["effective_month"], item["policy_id"]),
        )
        batches = sorted(
            state["batches"].values(),
            key=lambda item: (item["period"], item["organization_id"]),
        )
        total_gross = sum(item["total_paid_minor"] for item in batches)
        total_withheld = sum(item.get("total_withheld_minor", 0) for item in batches)
        withholding_receipts = self.withholding_receipts()
        withholding_report = (
            {"status": "NOT_CONFIGURED", "policies": []}
            if not tax_policies
            else {
                "status": "CONFIGURED",
                "policies": tax_policies,
            }
        )
        withholding_report.update({
            "receipt_count": withholding_receipts["receipt_count"],
            "reversal_count": withholding_receipts["reversal_count"],
            "total_collected_minor": withholding_receipts["total_collected_minor"],
            "total_reversed_minor": withholding_receipts["total_reversed_minor"],
            "total_net_collected_minor": withholding_receipts["total_net_collected_minor"],
        })
        return {
            "mode": "SANDBOX",
            "salary_policy_count": len(policies),
            "salary_policies": policies,
            "payroll_tax_policy_count": len(tax_policies),
            "payroll_tax_policies": tax_policies,
            "completed_batch_count": len(batches),
            "completed_batches": batches,
            "total_payroll_paid_minor": total_gross,
            "total_payroll_paid_srt": _format_srt(total_gross),
            "total_payroll_withheld_minor": total_withheld,
            "total_payroll_withheld_srt": _format_srt(total_withheld),
            "total_payroll_withholding_gross_minor": withholding_receipts["total_collected_minor"],
            "total_payroll_withholding_reversed_minor": withholding_receipts["total_reversed_minor"],
            "total_payroll_withholding_net_collected_minor": withholding_receipts["total_net_collected_minor"],
            "payroll_tax_withholding": withholding_report,
            "payroll_tax_receipts": withholding_receipts["receipts"],
            "official_world_modified": False,
        }
