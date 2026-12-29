from __future__ import annotations

import hashlib
from collections import Counter
from typing import Any

from .companies import CompanySimulator
from .economy import EconomyError, EconomySimulator
from .engine import SimulationEngine, SimulationError, parse_datetime
from .government import GovernmentError, GovernmentSimulator
from .store import utc_iso


class GovernmentExecutionError(RuntimeError):
    pass


class GovernmentExecutionSimulator:
    """Connect owner-approved ministry directives to the existing company work queue.

    This module creates and assigns work only. It never launches agents, calls an
    LLM, approves spending, or modifies the official world.
    """

    TERMINAL_WORK_STATUSES = {"ACCEPTED", "CANCELLED"}
    EXECUTION_STATUS = {
        "OPEN": "AWAITING_ASSIGNMENT",
        "ASSIGNED": "ASSIGNED",
        "IN_PROGRESS": "IN_PROGRESS",
        "SUBMITTED_FOR_REVIEW": "SUBMITTED_FOR_REVIEW",
        "ACCEPTED": "COMPLETED",
        "CHANGES_REQUESTED": "CHANGES_REQUESTED",
        "FAILED": "FAILED",
        "CANCELLED": "CANCELLED",
    }

    def __init__(self, engine: SimulationEngine):
        if not isinstance(engine, SimulationEngine) or not engine.sandbox:
            raise GovernmentExecutionError(
                "Government execution is restricted to the isolated sandbox."
            )
        self.engine = engine
        self.government = GovernmentSimulator(engine)
        self.companies = CompanySimulator(engine)
        self.economy = EconomySimulator(engine, eager_load=False)

    def _verify_owner(self, owner_secret: str) -> None:
        try:
            self.economy._verify_owner_secret(owner_secret)
        except EconomyError as exc:
            raise GovernmentExecutionError(str(exc)) from exc

    @staticmethod
    def _work_item_id(directive_id: str) -> str:
        digest = hashlib.sha256(directive_id.encode("utf-8")).hexdigest()[:24]
        return f"gov-work-{digest}"

    def _linked_items(self, directive_id: str) -> list[dict[str, Any]]:
        linked = []
        for item in self.companies.list_work_items():
            source = item.get("source_reference")
            if (
                isinstance(source, dict)
                and source.get("source_type") == "GOVERNMENT_DIRECTIVE"
                and source.get("source_id") == directive_id
            ):
                linked.append(item)
        return linked

    def _require_executable_directive(self, directive_id: str) -> dict[str, Any]:
        try:
            directive = self.government.get_ministry_directive(directive_id)
        except GovernmentError as exc:
            raise GovernmentExecutionError(str(exc)) from exc
        if directive["status"] != "APPROVED_AWAITING_AGENT_ASSIGNMENT":
            raise GovernmentExecutionError(
                "Only an owner-approved directive awaiting execution can be dispatched."
            )
        try:
            government = self.government.get_government(directive["government_id"])
        except GovernmentError as exc:
            raise GovernmentExecutionError(str(exc)) from exc
        if government["status"] != "ACTIVE":
            raise GovernmentExecutionError(
                "A directive cannot be executed after its government leaves office or its parliamentary term expires."
            )
        try:
            law = self.government._require_active_law(
                directive["legal_basis_law_id"],
                self.engine.simulation_time.isoformat(),
                len(self.engine.state["domain_events"]) + 1,
            )
        except GovernmentError as exc:
            raise GovernmentExecutionError(
                f"Directive legal basis is no longer active: {exc}"
            ) from exc
        if law["event_id"] != directive["legal_basis_event_id"]:
            raise GovernmentExecutionError(
                "Directive legal basis no longer matches its original promulgation event."
            )
        if not directive.get("approval_event_id") or not directive.get("approval_reference"):
            raise GovernmentExecutionError("Directive is missing its owner-approval evidence.")
        return directive

    def execute_directive(
        self,
        directive_id: str,
        organization_id: str,
        department: str,
        owner_secret: str,
        *,
        priority: str = "NORMAL",
        due_at: str | None = None,
    ) -> dict[str, Any]:
        self._verify_owner(owner_secret)
        if not isinstance(organization_id, str) or not organization_id.strip():
            raise GovernmentExecutionError("A target corporation organization_id is required.")
        if not isinstance(department, str) or not department.strip():
            raise GovernmentExecutionError("A target department is required.")
        directive = self._require_executable_directive(directive_id)

        source_reference = {
            "source_type": "GOVERNMENT_DIRECTIVE",
            "source_id": directive["directive_id"],
            "source_event_id": directive["approval_event_id"],
            "legal_basis_id": directive["legal_basis_law_id"],
        }
        work_item_id = self._work_item_id(directive_id)
        existing = self._linked_items(directive_id)
        if existing:
            if len(existing) != 1 or existing[0]["work_item_id"] != work_item_id:
                raise GovernmentExecutionError(
                    "Directive has conflicting or duplicate execution work items."
                )
            item = existing[0]
            if (
                item["organization_id"] != organization_id
                or item["department"] != department.strip()
                or item["priority"] != str(priority).upper()
                or item["due_at"] != (
                    utc_iso(parse_datetime(due_at))
                    if due_at is not None else None
                )
                or item.get("source_reference") != source_reference
            ):
                raise GovernmentExecutionError(
                    "Directive was already dispatched with different execution parameters."
                )
            return self._execution_result(directive, item, created=False)

        description = (
            f"Government directive: {directive['directive_id']}\n"
            f"Government: {directive['government_id']}\n"
            f"Ministry: {directive['portfolio']} ({directive['ministry_id']})\n"
            f"Title: {directive['title']}\n"
            f"Target: {directive['target']}\n"
            f"Instruction: {directive['instruction']}\n"
            f"Legal basis: {directive['legal_basis_law_id']}\n"
            f"Owner approval: {directive['approval_reference']}\n"
            f"Ministerial request: {directive['request_reference']}"
        )
        if len(description) > 4000:
            raise GovernmentExecutionError(
                "Directive is too long to fit the company work-item description (maximum 4000 characters)."
            )
        title = f"[{directive['portfolio']}] {directive['title']}"
        if len(title) > 120:
            title = title[:120]

        try:
            item = self.companies.create_work_item(
                organization_id,
                title,
                description,
                department,
                priority=priority,
                due_at=due_at,
                created_by="OWNER",
                work_item_id=work_item_id,
                source_reference=source_reference,
                owner_secret=owner_secret,
            )
        except SimulationError as exc:
            raise GovernmentExecutionError(str(exc)) from exc
        return self._execution_result(directive, item, created=True)

    def assign_directive(
        self,
        directive_id: str,
        employee_id: str,
        owner_secret: str,
    ) -> dict[str, Any]:
        self._verify_owner(owner_secret)
        directive = self._require_executable_directive(directive_id)
        linked = self._linked_items(directive_id)
        if len(linked) != 1:
            raise GovernmentExecutionError(
                "Directive must have exactly one execution work item before assignment."
            )
        item = linked[0]
        if item.get("source_reference", {}).get("source_event_id") != directive["approval_event_id"]:
            raise GovernmentExecutionError(
                "Execution work item does not match the approved directive event."
            )
        try:
            assigned = self.companies.assign_work_item(
                item["work_item_id"],
                employee_id,
                actor_id="OWNER",
                owner_secret=owner_secret,
            )
        except SimulationError as exc:
            raise GovernmentExecutionError(str(exc)) from exc
        return self._execution_result(directive, assigned, created=False)

    def _execution_result(
        self,
        directive: dict[str, Any],
        item: dict[str, Any] | None,
        *,
        created: bool,
    ) -> dict[str, Any]:
        work_status = item.get("status") if item else None
        if directive["status"] == "SUSPENDED_GOVERNMENT_DISMISSED":
            execution_status = "SUSPENDED"
        elif directive["status"] == "PROPOSED":
            execution_status = "AWAITING_APPROVAL"
        elif directive["status"] in {"REJECTED"}:
            execution_status = "NOT_EXECUTABLE"
        elif item is None:
            execution_status = "AWAITING_WORK_ITEM"
        else:
            execution_status = self.EXECUTION_STATUS.get(work_status, "UNKNOWN")
        return {
            "directive_id": directive["directive_id"],
            "directive_status": directive["status"],
            "execution_status": execution_status,
            "work_item_created": created,
            "work_item_id": item["work_item_id"] if item else None,
            "organization_id": item["organization_id"] if item else None,
            "department": item["department"] if item else None,
            "assignee_id": item.get("assignee_id") if item else None,
            "agent_assignment_created": bool(item and item.get("assignee_id")),
            "financial_operation_created": False,
            "work_item_status": work_status,
            "legal_basis_law_id": directive["legal_basis_law_id"],
            "approval_event_id": directive["approval_event_id"],
            "official_world_modified": False,
        }

    def get_directive_execution(self, directive_id: str) -> dict[str, Any]:
        try:
            directive = self.government.get_ministry_directive(directive_id)
        except GovernmentError as exc:
            raise GovernmentExecutionError(str(exc)) from exc
        linked = self._linked_items(directive_id)
        if len(linked) > 1:
            raise GovernmentExecutionError(
                "Directive has conflicting or duplicate execution work items."
            )
        return self._execution_result(
            directive, linked[0] if linked else None, created=False,
        )

    def report(self) -> dict[str, Any]:
        government_report = self.government.report()
        directives = []
        counts: Counter[str] = Counter()
        overdue = 0
        now = self.engine.simulation_time
        for directive in sorted(
            self.government._load_state()["directives"].values(),
            key=lambda item: (item["proposed_at"], item["directive_id"]),
        ):
            linked = self._linked_items(directive["directive_id"])
            if len(linked) > 1:
                raise GovernmentExecutionError(
                    f"Directive {directive['directive_id']} has duplicate work items."
                )
            item = linked[0] if linked else None
            result = self._execution_result(directive, item, created=False)
            counts[result["execution_status"]] += 1
            if (
                item is not None
                and item.get("due_at")
                and item["status"] not in self.TERMINAL_WORK_STATUSES
                and result["execution_status"] != "SUSPENDED"
                and now >= parse_datetime(item["due_at"])
            ):
                overdue += 1
            directives.append({
                **directive,
                **result,
                "work_item": item,
            })
        return {
            "mode": "SANDBOX",
            "official_world_modified": False,
            "government_count": government_report["government_count"],
            "ministry_directive_count": len(directives),
            "execution_work_item_count": sum(
                item["work_item_id"] is not None for item in directives
            ),
            "overdue_execution_count": overdue,
            "execution_status_counts": dict(sorted(counts.items())),
            "directives": directives,
            "agents_launched": False,
            "llm_calls": 0,
            "financial_operations_created": False,
        }
