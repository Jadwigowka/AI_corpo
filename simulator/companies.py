from __future__ import annotations

import uuid
from collections import Counter, defaultdict
from copy import deepcopy
from typing import Any

from .engine import SimulationEngine, SimulationError, parse_datetime
from .store import utc_iso


WORK_ITEM_PRIORITIES = {"LOW", "NORMAL", "HIGH", "URGENT"}


class CompanySimulator:
    """Sandbox-only business operations layered over the deterministic event engine."""

    def __init__(self, engine: SimulationEngine):
        if not engine.sandbox:
            raise SimulationError("Company operations are restricted to the isolated sandbox.")
        self.engine = engine

    def _organization(self, organization_id: str) -> dict[str, Any]:
        entity = self.engine.state["entities"].get(f"org-{organization_id}")
        if entity is None or entity.get("entity_type") != "organization":
            raise SimulationError(f"Unknown organization: {organization_id}")
        return entity

    def _project_work_state(self) -> dict[str, Any]:
        state: dict[str, Any] = {
            "projects": {},
            "milestones": {},
            "work_items": {},
            "daily_cycles": [],
        }
        for event in self.engine.state["domain_events"]:
            event_type = event["event_type"]
            payload = event["payload"]
            if event_type == "company.project_created":
                project = deepcopy(payload["project"])
                state["projects"][project["project_id"]] = project
            elif event_type == "company.project_status_changed":
                project = state["projects"].get(payload["project_id"])
                if project is not None:
                    project["status"] = payload["status"]
                    project["updated_at"] = event["occurred_at"]
                    project.setdefault("history", []).append({
                        "status": payload["status"],
                        "at": event["occurred_at"],
                        "actor_id": payload.get("actor_id", "OWNER"),
                        "reason": payload.get("reason", ""),
                    })
            elif event_type == "company.milestone_created":
                milestone = deepcopy(payload["milestone"])
                state["milestones"][milestone["milestone_id"]] = milestone
            elif event_type == "company.milestone_status_changed":
                milestone = state["milestones"].get(payload["milestone_id"])
                if milestone is not None:
                    milestone["status"] = payload["status"]
                    milestone["updated_at"] = event["occurred_at"]
                    milestone.setdefault("history", []).append({
                        "status": payload["status"],
                        "at": event["occurred_at"],
                        "actor_id": payload.get("actor_id", "OWNER"),
                        "reason": payload.get("reason", ""),
                    })
            elif event_type == "company.work_item_created":
                item = deepcopy(payload["work_item"])
                state["work_items"][item["work_item_id"]] = item
            elif event_type == "company.work_item_assigned":
                item = state["work_items"].get(payload["work_item_id"])
                if item is not None:
                    item["assignee_id"] = payload["assignee_id"]
                    item["status"] = "ASSIGNED"
                    item["updated_at"] = event["occurred_at"]
                    item.setdefault("history", []).append({
                        "status": "ASSIGNED",
                        "at": event["occurred_at"],
                        "actor_id": payload.get("actor_id", "SYSTEM"),
                    })
            elif event_type == "company.work_item_started":
                item = state["work_items"].get(payload["work_item_id"])
                if item is not None:
                    item["status"] = "IN_PROGRESS"
                    item["started_at"] = event["occurred_at"]
                    item["updated_at"] = event["occurred_at"]
                    item.setdefault("history", []).append({
                        "status": "IN_PROGRESS",
                        "at": event["occurred_at"],
                        "actor_id": payload["assignee_id"],
                    })
            elif event_type == "company.work_item_submitted":
                item = state["work_items"].get(payload["work_item_id"])
                if item is not None:
                    item["status"] = "SUBMITTED_FOR_REVIEW"
                    item["result"] = payload["result"]
                    item["submitted_at"] = event["occurred_at"]
                    item["updated_at"] = event["occurred_at"]
                    item.setdefault("history", []).append({
                        "status": "SUBMITTED_FOR_REVIEW",
                        "at": event["occurred_at"],
                        "actor_id": payload["actor_id"],
                    })
            elif event_type == "company.work_item_reviewed":
                item = state["work_items"].get(payload["work_item_id"])
                if item is not None:
                    item["status"] = payload["decision"]
                    item["reviewer_id"] = payload["reviewer_id"]
                    item["review_feedback"] = payload.get("feedback", "")
                    item["updated_at"] = event["occurred_at"]
                    if payload["decision"] == "ACCEPTED":
                        item["accepted_at"] = event["occurred_at"]
                    item.setdefault("history", []).append({
                        "status": payload["decision"],
                        "at": event["occurred_at"],
                        "actor_id": payload["reviewer_id"],
                    })
            elif event_type == "company.work_item_failed":
                item = state["work_items"].get(payload["work_item_id"])
                if item is not None:
                    item["status"] = "FAILED"
                    item["execution_error"] = payload["error"]
                    item["updated_at"] = event["occurred_at"]
                    item.setdefault("history", []).append({
                        "status": "FAILED",
                        "at": event["occurred_at"],
                        "actor_id": payload["actor_id"],
                    })
            elif event_type == "company.work_item_completed":
                item = state["work_items"].get(payload["work_item_id"])
                if item is not None:
                    item["status"] = "ACCEPTED"
                    item["result"] = payload["result"]
                    item["accepted_at"] = event["occurred_at"]
                    item["updated_at"] = event["occurred_at"]
                    item.setdefault("history", []).append({
                        "status": "ACCEPTED",
                        "at": event["occurred_at"],
                        "actor_id": payload["actor_id"],
                    })
            elif event_type == "company.work_item_cancelled":
                item = state["work_items"].get(payload["work_item_id"])
                if item is not None:
                    item["status"] = "CANCELLED"
                    item["cancel_reason"] = payload.get("reason", "")
                    item["updated_at"] = event["occurred_at"]
                    item.setdefault("history", []).append({
                        "status": "CANCELLED",
                        "at": event["occurred_at"],
                        "actor_id": payload.get("actor_id", "SYSTEM"),
                    })
            elif event_type == "company.daily_cycle_recorded":
                state["daily_cycles"].append(deepcopy(payload))
        return state

    PROJECT_STATUSES = {
        "IDEA", "PLANNING", "ACTIVE", "BLOCKED", "PAUSED", "COMPLETED", "ABANDONED"
    }
    PROJECT_TRANSITIONS = {
        "IDEA": {"PLANNING", "ABANDONED"},
        "PLANNING": {"ACTIVE", "PAUSED", "ABANDONED"},
        "ACTIVE": {"BLOCKED", "PAUSED", "COMPLETED"},
        "BLOCKED": {"ACTIVE", "PAUSED", "ABANDONED"},
        "PAUSED": {"PLANNING", "ACTIVE", "ABANDONED"},
        "COMPLETED": set(),
        "ABANDONED": set(),
    }
    MILESTONE_STATUSES = {"OPEN", "IN_PROGRESS", "BLOCKED", "COMPLETED", "CANCELLED"}
    MILESTONE_TRANSITIONS = {
        "OPEN": {"IN_PROGRESS", "BLOCKED", "CANCELLED"},
        "IN_PROGRESS": {"BLOCKED", "COMPLETED", "CANCELLED"},
        "BLOCKED": {"IN_PROGRESS", "CANCELLED"},
        "COMPLETED": set(),
        "CANCELLED": set(),
    }

    def list_projects(self, organization_id: str | None = None) -> list[dict[str, Any]]:
        projects = self._project_work_state()["projects"].values()
        results = []
        for project in projects:
            if organization_id and project["organization_id"] != organization_id:
                continue
            results.append(deepcopy(project))
        return sorted(
            results,
            key=lambda project: (project["created_at"], project["project_id"]),
        )

    def _get_project(self, project_id: str) -> dict[str, Any]:
        project = self._project_work_state()["projects"].get(project_id)
        if project is None:
            raise SimulationError(f"Unknown project: {project_id}")
        return project

    def create_project(
        self,
        organization_id: str,
        title: str,
        description: str,
        *,
        owner_id: str = "OWNER",
        target_at: str | None = None,
    ) -> dict[str, Any]:
        self._organization(organization_id)
        if not isinstance(title, str) or not 4 <= len(title.strip()) <= 120:
            raise SimulationError("Project title must contain 4–120 characters.")
        if not isinstance(description, str) or not 12 <= len(description.strip()) <= 4000:
            raise SimulationError("Project description must contain 12–4000 characters.")
        if not isinstance(owner_id, str) or not owner_id.strip():
            raise SimulationError("Project owner ID is required.")
        target = None
        if target_at is not None:
            target_datetime = parse_datetime(target_at)
            if target_datetime < self.engine.simulation_time:
                raise SimulationError("Project target date cannot be in the past.")
            target = utc_iso(target_datetime)
        now = utc_iso(self.engine.simulation_time)
        project_id = f"project-{uuid.uuid4().hex[:16]}"
        project = {
            "project_id": project_id,
            "organization_id": organization_id,
            "title": title.strip(),
            "description": description.strip(),
            "owner_id": owner_id.strip(),
            "status": "IDEA",
            "target_at": target,
            "created_at": now,
            "updated_at": now,
            "history": [{"status": "IDEA", "at": now, "actor_id": owner_id.strip()}],
        }
        self.engine.record_domain_event("company.project_created", {"project": project})
        return deepcopy(self._get_project(project_id))

    def change_project_status(
        self,
        project_id: str,
        status: str,
        *,
        actor_id: str = "OWNER",
        reason: str = "",
    ) -> dict[str, Any]:
        project = self._get_project(project_id)
        target_status = str(status).upper()
        if target_status not in self.PROJECT_STATUSES:
            raise SimulationError(f"Unsupported project status: {target_status}")
        if target_status not in self.PROJECT_TRANSITIONS[project["status"]]:
            raise SimulationError(
                f"Invalid project status transition: {project['status']} -> {target_status}."
            )
        if target_status == "COMPLETED":
            milestones = [
                milestone for milestone in self._project_work_state()["milestones"].values()
                if milestone["project_id"] == project_id
            ]
            incomplete = [
                milestone["milestone_id"] for milestone in milestones
                if milestone["status"] not in {"COMPLETED", "CANCELLED"}
            ]
            if incomplete:
                raise SimulationError(
                    "Project cannot be completed while milestones remain open: "
                    + ", ".join(incomplete)
                )
        self.engine.record_domain_event(
            "company.project_status_changed",
            {
                "project_id": project_id,
                "status": target_status,
                "actor_id": actor_id,
                "reason": reason.strip(),
            },
        )
        return deepcopy(self._get_project(project_id))

    def create_milestone(
        self,
        project_id: str,
        title: str,
        description: str,
        *,
        due_at: str | None = None,
        created_by: str = "OWNER",
    ) -> dict[str, Any]:
        project = self._get_project(project_id)
        if project["status"] not in {"PLANNING", "ACTIVE"}:
            raise SimulationError("Milestones can be added only to planning or active projects.")
        if not isinstance(title, str) or not 3 <= len(title.strip()) <= 120:
            raise SimulationError("Milestone title must contain 3–120 characters.")
        if not isinstance(description, str) or not 8 <= len(description.strip()) <= 2000:
            raise SimulationError("Milestone description must contain 8–2000 characters.")
        target = None
        if due_at is not None:
            due_datetime = parse_datetime(due_at)
            if due_datetime < self.engine.simulation_time:
                raise SimulationError("Milestone due date cannot be in the past.")
            target = utc_iso(due_datetime)
        now = utc_iso(self.engine.simulation_time)
        milestone_id = f"milestone-{uuid.uuid4().hex[:16]}"
        milestone = {
            "milestone_id": milestone_id,
            "project_id": project_id,
            "organization_id": project["organization_id"],
            "title": title.strip(),
            "description": description.strip(),
            "status": "OPEN",
            "due_at": target,
            "created_at": now,
            "updated_at": now,
            "created_by": created_by,
            "history": [{"status": "OPEN", "at": now, "actor_id": created_by}],
        }
        self.engine.record_domain_event(
            "company.milestone_created",
            {"milestone": milestone},
        )
        return deepcopy(self._project_work_state()["milestones"][milestone_id])

    def list_milestones(self, project_id: str) -> list[dict[str, Any]]:
        self._get_project(project_id)
        milestones = self._project_work_state()["milestones"].values()
        results = [
            deepcopy(milestone)
            for milestone in milestones
            if milestone["project_id"] == project_id
        ]
        return sorted(
            results,
            key=lambda milestone: (
                milestone.get("due_at") or "9999",
                milestone["created_at"],
                milestone["milestone_id"],
            ),
        )

    def change_milestone_status(
        self,
        milestone_id: str,
        status: str,
        *,
        actor_id: str = "OWNER",
        reason: str = "",
    ) -> dict[str, Any]:
        milestone = self._project_work_state()["milestones"].get(milestone_id)
        if milestone is None:
            raise SimulationError(f"Unknown milestone: {milestone_id}")
        target_status = str(status).upper()
        if target_status not in self.MILESTONE_STATUSES:
            raise SimulationError(f"Unsupported milestone status: {target_status}")
        if target_status not in self.MILESTONE_TRANSITIONS[milestone["status"]]:
            raise SimulationError(
                f"Invalid milestone status transition: {milestone['status']} -> {target_status}."
            )
        self.engine.record_domain_event(
            "company.milestone_status_changed",
            {
                "milestone_id": milestone_id,
                "status": target_status,
                "actor_id": actor_id,
                "reason": reason.strip(),
            },
        )
        return deepcopy(self._project_work_state()["milestones"][milestone_id])

    def _get_work_item(self, work_item_id: str) -> dict[str, Any]:
        item = self._project_work_state()["work_items"].get(work_item_id)
        if item is None:
            raise SimulationError(f"Unknown work item: {work_item_id}")
        return item

    def list_work_items(
        self,
        organization_id: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        work_items = self._project_work_state()["work_items"].values()
        results = []
        for item in work_items:
            if organization_id and item["organization_id"] != organization_id:
                continue
            if status and item["status"] != status:
                continue
            results.append(deepcopy(item))
        return sorted(
            results,
            key=lambda item: (
                item.get("due_at") or "9999",
                item["created_at"],
                item["work_item_id"],
            ),
        )

    def create_work_item(
        self,
        organization_id: str,
        title: str,
        description: str,
        department: str,
        *,
        priority: str = "NORMAL",
        due_at: str | None = None,
        created_by: str = "SYSTEM",
        project_id: str | None = None,
        milestone_id: str | None = None,
    ) -> dict[str, Any]:
        self._organization(organization_id)
        if not isinstance(title, str) or not 4 <= len(title.strip()) <= 120:
            raise SimulationError("Work-item title must contain 4–120 characters.")
        if not isinstance(description, str) or not 12 <= len(description.strip()) <= 4000:
            raise SimulationError("Work-item description must contain 12–4000 characters.")
        if not isinstance(department, str) or not department.strip():
            raise SimulationError("A department is required.")
        priority = str(priority).upper()
        if priority not in WORK_ITEM_PRIORITIES:
            raise SimulationError(f"Unsupported priority: {priority}")
        if not isinstance(created_by, str) or not created_by.strip():
            raise SimulationError("created_by must be a non-empty actor ID.")

        due = None
        if due_at is not None:
            due_datetime = parse_datetime(due_at)
            if due_datetime < self.engine.simulation_time:
                raise SimulationError("Work-item due date cannot be in the past.")
            due = utc_iso(due_datetime)

        project = None
        if milestone_id and not project_id:
            raise SimulationError("A milestone link also requires a project_id.")
        if project_id:
            project = self._get_project(project_id)
            if project["organization_id"] != organization_id:
                raise SimulationError("A work item and its project must belong to the same organization.")
            if project["status"] not in {"PLANNING", "ACTIVE"}:
                raise SimulationError("Work items can be linked only to planning or active projects.")
        if milestone_id:
            milestone = self._project_work_state()["milestones"].get(milestone_id)
            if milestone is None or milestone["project_id"] != project_id:
                raise SimulationError("The selected milestone does not belong to this project.")
            if milestone["status"] in {"COMPLETED", "CANCELLED"}:
                raise SimulationError("Cannot create work for a completed or cancelled milestone.")

        now = utc_iso(self.engine.simulation_time)
        work_item_id = f"work-{uuid.uuid4().hex[:16]}"
        item = {
            "work_item_id": work_item_id,
            "organization_id": organization_id,
            "title": title.strip(),
            "description": description.strip(),
            "department": department.strip(),
            "priority": priority,
            "project_id": project_id,
            "milestone_id": milestone_id,
            "status": "OPEN",
            "assignee_id": None,
            "due_at": due,
            "created_by": created_by.strip(),
            "created_at": now,
            "updated_at": now,
            "history": [{"status": "OPEN", "at": now, "actor_id": created_by.strip()}],
        }
        self.engine.record_domain_event("company.work_item_created", {"work_item": item})
        return deepcopy(self._get_work_item(work_item_id))

    def assign_work_item(
        self,
        work_item_id: str,
        assignee_id: str,
        *,
        actor_id: str = "SYSTEM",
    ) -> dict[str, Any]:
        item = self._get_work_item(work_item_id)
        if item["status"] not in {"OPEN", "ASSIGNED", "FAILED", "CHANGES_REQUESTED"}:
            raise SimulationError("Only open, failed or revision-requested work items can be assigned.")
        if not isinstance(assignee_id, str) or not assignee_id.strip():
            raise SimulationError("A valid employee ID is required.")
        organization_id = item["organization_id"]
        employment = self.engine.state["entities"].get(
            f"employment-{organization_id}-{assignee_id}"
        )
        if employment is None:
            raise SimulationError(
                f"{assignee_id} is not registered as an employee of {organization_id}."
            )
        if employment["attributes"].get("employment_status") != "active_working_assignment":
            raise SimulationError(
                f"{assignee_id} cannot receive company work: employment is not active."
            )
        person = self.engine.state["entities"].get(f"agent-{assignee_id}")
        if person is None or person.get("entity_type") != "person":
            raise SimulationError(f"No Society identity exists for employee {assignee_id}.")
        self.engine.record_domain_event(
            "company.work_item_assigned",
            {"work_item_id": work_item_id, "assignee_id": assignee_id, "actor_id": actor_id},
        )
        return deepcopy(self._get_work_item(work_item_id))

    def start_work_item(
        self,
        work_item_id: str,
        *,
        actor_id: str | None = None,
    ) -> dict[str, Any]:
        item = self._get_work_item(work_item_id)
        if item["status"] not in {"ASSIGNED", "CHANGES_REQUESTED"}:
            raise SimulationError("A work item must be assigned or returned for revision before it can start.")
        assignee_id = item["assignee_id"]
        if actor_id is not None and actor_id != assignee_id:
            raise SimulationError("Only the assigned agent may start this work item.")
        organization = self._organization(item["organization_id"])
        if str(organization["attributes"].get("agents_enabled", "")).lower() != "true":
            raise SimulationError("The organization has agents_enabled=false.")
        person = self.engine.state["entities"].get(f"agent-{assignee_id}")
        if person is None:
            raise SimulationError("Assigned Society identity no longer exists.")
        runtime_status = person["attributes"].get("runtime_status", "")
        if runtime_status != "verified":
            raise SimulationError(
                f"Agent {assignee_id} cannot start work: runtime_status={runtime_status or '(empty)'}, required verified."
            )
        milestone_id = item.get("milestone_id")
        if milestone_id:
            milestone = self._project_work_state()["milestones"].get(milestone_id)
            if milestone is None:
                raise SimulationError("Linked project milestone no longer exists.")
            if milestone["status"] in {"BLOCKED", "COMPLETED", "CANCELLED"}:
                raise SimulationError(
                    f"Cannot start work while milestone is {milestone['status']}."
                )
        self.engine.record_domain_event(
            "company.work_item_started",
            {"work_item_id": work_item_id, "assignee_id": assignee_id},
        )
        if milestone_id:
            milestone = self._project_work_state()["milestones"][milestone_id]
            if milestone["status"] == "OPEN":
                self.change_milestone_status(
                    milestone_id,
                    "IN_PROGRESS",
                    actor_id=assignee_id,
                    reason="A linked work item was started.",
                )
        return deepcopy(self._get_work_item(work_item_id))

    def submit_work_item(
        self,
        work_item_id: str,
        actor_id: str,
        result: str,
    ) -> dict[str, Any]:
        item = self._get_work_item(work_item_id)
        if item["status"] != "IN_PROGRESS":
            raise SimulationError("Only an in-progress work item can be submitted.")
        if actor_id != item["assignee_id"]:
            raise SimulationError("Only the assigned agent may submit this work item.")
        if not isinstance(result, str) or not 12 <= len(result.strip()) <= 4000:
            raise SimulationError("Submission result must contain 12–4000 characters.")
        person = self.engine.state["entities"].get(f"agent-{actor_id}")
        if person is None or person["attributes"].get("runtime_status") != "verified":
            raise SimulationError("Agent identity must remain verified through submission.")
        self.engine.record_domain_event(
            "company.work_item_submitted",
            {"work_item_id": work_item_id, "actor_id": actor_id, "result": result.strip()},
        )
        return deepcopy(self._get_work_item(work_item_id))

    def complete_work_item(
        self,
        work_item_id: str,
        actor_id: str,
        result: str,
    ) -> dict[str, Any]:
        return self.submit_work_item(work_item_id, actor_id, result)

    def review_work_item(
        self,
        work_item_id: str,
        decision: str,
        feedback: str = "",
        *,
        reviewer_id: str = "OWNER",
    ) -> dict[str, Any]:
        item = self._get_work_item(work_item_id)
        if item["status"] != "SUBMITTED_FOR_REVIEW":
            raise SimulationError("Only submitted work items can be reviewed.")
        if decision not in {"ACCEPTED", "CHANGES_REQUESTED"}:
            raise SimulationError("Review decision must be ACCEPTED or CHANGES_REQUESTED.")
        if decision == "CHANGES_REQUESTED" and not isinstance(feedback, str):
            raise SimulationError("Review feedback must be text.")
        if decision == "CHANGES_REQUESTED" and len(feedback.strip()) < 4:
            raise SimulationError("Provide a reason when requesting changes.")
        self.engine.record_domain_event(
            "company.work_item_reviewed",
            {
                "work_item_id": work_item_id,
                "decision": decision,
                "feedback": feedback.strip(),
                "reviewer_id": reviewer_id,
            },
        )
        reviewed = self._get_work_item(work_item_id)
        milestone_id = reviewed.get("milestone_id")
        if decision == "ACCEPTED" and milestone_id:
            linked_items = [
                task for task in self._project_work_state()["work_items"].values()
                if task.get("milestone_id") == milestone_id
            ]
            if linked_items and all(
                task["status"] in {"ACCEPTED", "CANCELLED"} for task in linked_items
            ):
                milestone = self._project_work_state()["milestones"][milestone_id]
                if milestone["status"] in {"OPEN", "IN_PROGRESS", "BLOCKED"}:
                    self.change_milestone_status(
                        milestone_id,
                        "COMPLETED",
                        actor_id=reviewer_id,
                        reason="All linked work items were accepted or cancelled.",
                    )
        return deepcopy(self._get_work_item(work_item_id))

    def fail_work_item(
        self,
        work_item_id: str,
        actor_id: str,
        error: str,
    ) -> dict[str, Any]:
        item = self._get_work_item(work_item_id)
        if item["status"] != "IN_PROGRESS":
            raise SimulationError("Only an in-progress work item can be marked as failed.")
        if actor_id != item["assignee_id"]:
            raise SimulationError("Only the assigned agent may fail this work item.")
        self.engine.record_domain_event(
            "company.work_item_failed",
            {
                "work_item_id": work_item_id,
                "actor_id": actor_id,
                "error": str(error)[:2000],
            },
        )
        return deepcopy(self._get_work_item(work_item_id))

    def cancel_work_item(
        self,
        work_item_id: str,
        reason: str,
        *,
        actor_id: str = "SYSTEM",
    ) -> dict[str, Any]:
        item = self._get_work_item(work_item_id)
        if item["status"] in {"ACCEPTED", "CANCELLED"}:
            raise SimulationError("An accepted or cancelled work item cannot be cancelled.")
        if not isinstance(reason, str) or not 4 <= len(reason.strip()) <= 1000:
            raise SimulationError("Cancellation reason must contain 4–1000 characters.")
        self.engine.record_domain_event(
            "company.work_item_cancelled",
            {"work_item_id": work_item_id, "reason": reason.strip(), "actor_id": actor_id},
        )
        return deepcopy(self._get_work_item(work_item_id))

    def report(self) -> dict[str, Any]:
        organizations = [
            entity for entity in self.engine.state["entities"].values()
            if entity.get("entity_type") == "organization"
        ]
        company_state = self._project_work_state()
        work_items = company_state["work_items"]
        projects = company_state["projects"]
        milestones = company_state["milestones"]
        results = []
        for organization in sorted(organizations, key=lambda item: item["entity_id"]):
            org_id = organization["attributes"].get("organization_id", "")
            if not org_id:
                continue
            employees = [
                entity for entity in self.engine.state["entities"].values()
                if entity.get("entity_type") == "employment"
                and entity["attributes"].get("employee_id")
                and entity["entity_id"].startswith(f"employment-{org_id}-")
            ]
            positions = [
                entity for entity in self.engine.state["entities"].values()
                if entity.get("entity_type") == "position"
                and entity["entity_id"].startswith(f"position-{org_id}-")
            ]
            by_employment = Counter(
                entity["attributes"].get("employment_status", "(empty)")
                for entity in employees
            )
            department_counts: dict[str, dict[str, int]] = defaultdict(
                lambda: {"employees": 0, "active": 0, "positions": 0, "vacancies": 0}
            )
            active_employees = 0
            runtime_ready = 0
            for employee in employees:
                attrs = employee["attributes"]
                department = attrs.get("department") or "Unassigned"
                department_counts[department]["employees"] += 1
                if attrs.get("employment_status") == "active_working_assignment":
                    active_employees += 1
                    department_counts[department]["active"] += 1
                    agent = self.engine.state["entities"].get(
                        f"agent-{attrs.get('employee_id', '')}"
                    )
                    if agent and agent["attributes"].get("runtime_status") == "verified":
                        runtime_ready += 1
            vacant_positions = 0
            for position in positions:
                attrs = position["attributes"]
                department = attrs.get("department") or "Unassigned"
                department_counts[department]["positions"] += 1
                occupancy = (attrs.get("occupancy_status") or "").lower()
                try:
                    quantity = max(1, int(attrs.get("quantity") or 1))
                except (TypeError, ValueError):
                    quantity = 1
                occupied = occupancy.startswith(("filled", "occupied", "obsadzone"))
                vacancies = 0 if occupied else quantity
                vacant_positions += vacancies
                department_counts[department]["vacancies"] += vacancies

            org_work = [item for item in work_items.values() if item["organization_id"] == org_id]
            org_projects = [
                project for project in projects.values()
                if project["organization_id"] == org_id
            ]
            org_milestones = [
                milestone for milestone in milestones.values()
                if milestone["organization_id"] == org_id
            ]
            project_counts = Counter(project["status"] for project in org_projects)
            task_counts = Counter(item["status"] for item in org_work)
            overdue = sum(
                1 for item in org_work
                if item.get("due_at")
                and parse_datetime(item["due_at"]) < self.engine.simulation_time
                and item["status"] not in {"COMPLETED", "CANCELLED"}
            )
            attrs = organization["attributes"]
            results.append({
                "organization_id": org_id,
                "name": attrs.get("name", org_id),
                "type": attrs.get("type", ""),
                "organization_status": attrs.get("status", organization["status"]),
                "agents_enabled": str(attrs.get("agents_enabled", "")).lower() == "true",
                "financial_operations_enabled": str(attrs.get("financial_operations_enabled", "")).lower() == "true",
                "employees_total": len(employees),
                "employees_active": active_employees,
                "employees_runtime_ready": runtime_ready,
                "employment_statuses": dict(sorted(by_employment.items())),
                "positions_total": len(positions),
                "positions_vacant": vacant_positions,
                "departments": {key: dict(value) for key, value in sorted(department_counts.items())},
                "projects_total": len(org_projects),
                "projects_by_status": dict(sorted(project_counts.items())),
                "milestones_total": len(org_milestones),
                "milestones_completed": sum(
                    milestone["status"] == "COMPLETED" for milestone in org_milestones
                ),
                "work_items_total": len(org_work),
                "work_items_by_status": dict(sorted(task_counts.items())),
                "work_items_overdue": overdue,
            })
        return {
            "world_id": self.engine.world_id,
            "mode": "SANDBOX",
            "simulation_time": utc_iso(self.engine.simulation_time),
            "organizations": results,
            "totals": {
                "organizations": len(results),
                "employees": sum(item["employees_total"] for item in results),
                "active_employees": sum(item["employees_active"] for item in results),
                "runtime_ready_employees": sum(item["employees_runtime_ready"] for item in results),
                "positions": sum(item["positions_total"] for item in results),
                "vacancies": sum(item["positions_vacant"] for item in results),
                "projects": sum(item["projects_total"] for item in results),
                "milestones": sum(item["milestones_total"] for item in results),
                "milestones_completed": sum(item["milestones_completed"] for item in results),
                "work_items": sum(item["work_items_total"] for item in results),
            },
            "financial_operations_performed": False,
        }

    def run_days(self, days: int = 1) -> dict[str, Any]:
        if not isinstance(days, int) or not 1 <= days <= 365:
            raise SimulationError("Sandbox company cycle must advance between 1 and 365 days.")
        results = []
        for _ in range(days):
            self.engine.advance_time(days=1)
            daily_report = self.report()
            day = self.engine.simulation_time.date().isoformat()
            already_recorded = any(
                event["event_type"] == "company.daily_cycle_recorded"
                and event["payload"].get("date") == day
                for event in self.engine.state["domain_events"]
            )
            if already_recorded:
                raise SimulationError(f"Company daily cycle already recorded for {day}.")
            payload = {
                "date": day,
                "simulation_time": daily_report["simulation_time"],
                "summary": daily_report["totals"],
                "organization_count": len(daily_report["organizations"]),
            }
            self.engine.record_domain_event("company.daily_cycle_recorded", payload)
            results.append(payload)
        return {"days_run": len(results), "daily_cycles": results, "report": self.report()}
