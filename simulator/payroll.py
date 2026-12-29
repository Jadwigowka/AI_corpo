from __future__ import annotations

import hashlib
import re
from typing import Any

from .economy import EconomySimulator, _format_srt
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
        batches: dict[tuple[str, str], dict[str, Any]] = {}
        for event in self.engine.state["domain_events"]:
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
                for payment in payments:
                    if not isinstance(payment, dict):
                        raise SimulationError("Stored payroll batch contains an invalid payment.")
                    employee_id = payment.get("employee_id")
                    amount = payment.get("amount_minor")
                    if (
                        not isinstance(employee_id, str)
                        or not employee_id.strip()
                        or employee_id in payment_ids
                        or type(amount) is not int
                        or amount <= 0
                        or not isinstance(payment.get("payee_account_id"), str)
                        or not payment["payee_account_id"].strip()
                        or not isinstance(payment.get("transaction_id"), str)
                        or not payment["transaction_id"].strip()
                    ):
                        raise SimulationError("Stored payroll batch contains an invalid payment.")
                    payment_ids.add(employee_id)
                    payment_total += amount
                if payment_total != total:
                    raise SimulationError("Stored payroll batch total does not match its payments.")
                key = (organization_id, period)
                if key in batches:
                    raise SimulationError("Duplicate payroll batch in event history.")
                batches[key] = {
                    **payload,
                    "recorded_at": event["occurred_at"],
                    "event_id": event["event_id"],
                }
        return {"salary_policies": salaries, "batches": batches}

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

        transaction_by_operation = {
            item["operation_id"]: item for item in transactions
        }
        rows = []
        missing = []
        total_due = 0
        already_paid = 0
        for employment in self._active_employees(organization_id):
            attrs = employment["attributes"]
            employee_id = attrs["employee_id"]
            salary = self._salary_for(state, organization_id, employee_id, period)
            if salary is None:
                missing.append(employee_id)
                continue
            amount = salary["monthly_salary_minor"]
            operation_id = self._operation_id(organization_id, employee_id, period)
            prior = transaction_by_operation.get(operation_id)
            total_due += amount
            if prior is not None:
                expected_entries = sorted([
                    (source_account_id, "CREDIT", str(amount)),
                    (
                        self._payee_account_id(organization_id, employee_id),
                        "DEBIT",
                        str(amount),
                    ),
                ])
                prior_entries = sorted(
                    (item["account_id"], item["side"], item["amount_minor"])
                    for item in entries
                    if item["transaction_id"] == prior["transaction_id"]
                )
                if (
                    prior.get("actor_id") != "OWNER"
                    or prior.get("reference") != f"PAYROLL-{organization_id}-{period}"
                    or prior.get("description")
                    != f"Monthly salary for {employee_id}, period {period}."
                    or prior.get("transaction_type") != "PAYROLL"
                    or prior_entries != expected_entries
                ):
                    raise SimulationError(
                        f"Payroll operation ID collision or inconsistent payment for {employee_id}."
                    )
                already_paid += amount
            rows.append({
                "employee_id": employee_id,
                "role": attrs.get("role", ""),
                "department": attrs.get("department", ""),
                "monthly_salary_minor": amount,
                "monthly_salary_srt": _format_srt(amount),
                "effective_month": salary["effective_month"],
                "payee_account_id": self._payee_account_id(organization_id, employee_id),
                "operation_id": operation_id,
                "already_paid": prior is not None,
                "transaction_id": prior.get("transaction_id") if prior else None,
            })

        remaining = total_due - already_paid
        balance = ledger.balances_minor.get(source_account_id, 0)
        reserved = self.economy._reserved_funds_by_account.get(source_account_id, 0)
        available = max(0, balance - reserved)
        sufficient = available >= remaining
        active_count = len(self._active_employees(organization_id))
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
            "payroll_tax_withholding": "NOT_CONFIGURED",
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
            transfer = self.economy.transfer(
                source_account_id,
                payee_account_id,
                payment["monthly_salary_minor"],
                "OWNER",
                payment["operation_id"],
                f"PAYROLL-{organization_id}-{period}",
                f"Monthly salary for {employee_id}, period {period}.",
                owner_secret=owner_secret,
                transaction_type="PAYROLL",
            )
            results.append({
                "employee_id": employee_id,
                "payee_account_id": payee_account_id,
                "amount_minor": payment["monthly_salary_minor"],
                "amount_srt": payment["monthly_salary_srt"],
                "transaction_id": transfer["transaction_id"],
                "idempotent_replay": transfer.get("idempotent_replay", False),
            })

        total = sum(item["amount_minor"] for item in results)
        payload = {
            "batch_id": self._batch_id(organization_id, period),
            "organization_id": organization_id,
            "period": period,
            "source_account_id": source_account_id,
            "currency": "SRT",
            "total_paid_minor": total,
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
        batches = sorted(
            state["batches"].values(),
            key=lambda item: (item["period"], item["organization_id"]),
        )
        return {
            "mode": "SANDBOX",
            "salary_policy_count": len(policies),
            "salary_policies": policies,
            "completed_batch_count": len(batches),
            "completed_batches": batches,
            "total_payroll_paid_minor": sum(
                item["total_paid_minor"] for item in batches
            ),
            "total_payroll_paid_srt": _format_srt(sum(
                item["total_paid_minor"] for item in batches
            )),
            "payroll_tax_withholding": "NOT_CONFIGURED",
            "official_world_modified": False,
        }
