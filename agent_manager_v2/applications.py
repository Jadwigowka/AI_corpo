from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

from .directory import SocietyDirectory
from .recruitment import RecruitmentDirectory, validate_submission


APPLICATION_STATUSES = {
    "DRAFT", "SUBMITTED", "UNDER_REVIEW", "OFFERED",
    "ACCEPTED_PENDING_HR", "HIRED", "DECLINED", "WITHDRAWN",
    "EXPIRED", "CANCELLED",
}

ALLOWED_TRANSITIONS = {
    "DRAFT": {"SUBMITTED"},
    "SUBMITTED": {"UNDER_REVIEW", "DECLINED", "WITHDRAWN", "EXPIRED", "CANCELLED"},
    "UNDER_REVIEW": {"OFFERED", "DECLINED", "WITHDRAWN", "EXPIRED", "CANCELLED"},
    "OFFERED": {"ACCEPTED_PENDING_HR", "DECLINED", "WITHDRAWN", "EXPIRED", "CANCELLED"},
    "ACCEPTED_PENDING_HR": {"HIRED", "WITHDRAWN", "EXPIRED", "CANCELLED"},
    "HIRED": set(),
    "DECLINED": set(),
    "WITHDRAWN": set(),
    "EXPIRED": set(),
    "CANCELLED": set(),
}

REQUIRED_COLUMNS = {
    "application_id", "agent_id", "organization_id", "opening_id", "position_id",
    "position_title_snapshot", "submitted_at", "status",
    "status_updated_at", "applicant_note", "decision_by",
    "decision_note", "offer_reference", "expires_at", "source_reference",
}


@dataclass(frozen=True, slots=True)
class JobApplication:
    application_id: str
    agent_id: str
    organization_id: str
    opening_id: str
    position_id: str
    position_title_snapshot: str
    submitted_at: str
    status: str
    status_updated_at: str
    applicant_note: str = ""
    decision_by: str = ""
    decision_note: str = ""
    offer_reference: str = ""
    expires_at: str = ""
    source_reference: str = ""

    @classmethod
    def from_row(cls, row: dict[str, str]) -> "JobApplication":
        return cls(**{name: row.get(name, "").strip() for name in cls.__dataclass_fields__})


class ApplicationDirectory:
    """Read-only application view. It never writes applications, Society or HR."""

    def __init__(self, root: Path, society: SocietyDirectory | None = None):
        self.root = Path(root).resolve()
        self.society = society or SocietyDirectory(self.root)
        self.recruitment = RecruitmentDirectory(self.root, self.society)
        path = self.root / "society/applications/APPLICATIONS.csv"
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            columns = set(reader.fieldnames or ())
            missing = sorted(REQUIRED_COLUMNS - columns)
            if missing:
                raise ValueError("Applications CSV is missing columns: " + ", ".join(missing))
            rows = list(reader)

        applications: dict[str, JobApplication] = {}
        active_pairs: set[tuple[str, str, str]] = set()
        for row in rows:
            item = JobApplication.from_row(row)
            if not item.application_id or item.application_id in applications:
                raise ValueError(f"Empty or duplicate application_id: {item.application_id!r}")
            if item.status not in APPLICATION_STATUSES:
                raise ValueError(f"{item.application_id}: unsupported status {item.status!r}")
            if not self.society.get_agent(item.agent_id):
                raise ValueError(f"{item.application_id}: unknown agent {item.agent_id}")
            if not self.society.get_organization(item.organization_id):
                raise ValueError(f"{item.application_id}: unknown organization {item.organization_id}")
            opening = self.recruitment.get(item.opening_id)
            if opening is None:
                raise ValueError(f"{item.application_id}: unknown recruitment opening {item.opening_id}")
            if (opening.organization_id, opening.position_id) != (item.organization_id, item.position_id):
                raise ValueError(f"{item.application_id}: opening does not match organization and position")
            if item.status in {"SUBMITTED", "UNDER_REVIEW", "OFFERED", "ACCEPTED_PENDING_HR"}:
                agent = self.society.get_agent(item.agent_id)
                if agent is None or not agent.is_unemployed:
                    raise ValueError(f"{item.application_id}: applicant must remain unemployed until HR hire")
                if item.status == "SUBMITTED":
                    validate_submission(agent.employment_status, opening)
            if item.status not in {"HIRED", "DECLINED", "WITHDRAWN", "EXPIRED", "CANCELLED"}:
                pair = (item.agent_id, item.organization_id, item.position_id)
                if pair in active_pairs:
                    raise ValueError(f"Duplicate active application for {pair}")
                active_pairs.add(pair)
            applications[item.application_id] = item
        self._applications = applications

    def get(self, application_id: str) -> JobApplication | None:
        return self._applications.get(application_id)

    def list(self, agent_id: str | None = None, organization_id: str | None = None) -> tuple[JobApplication, ...]:
        items = self._applications.values()
        if agent_id is not None:
            items = (item for item in items if item.agent_id == agent_id)
        if organization_id is not None:
            items = (item for item in items if item.organization_id == organization_id)
        return tuple(sorted(items, key=lambda item: item.application_id))


def validate_transition(current_status: str, next_status: str) -> None:
    if current_status not in APPLICATION_STATUSES:
        raise ValueError(f"Unknown current application status: {current_status}")
    if next_status not in APPLICATION_STATUSES:
        raise ValueError(f"Unknown next application status: {next_status}")
    if next_status not in ALLOWED_TRANSITIONS[current_status]:
        raise ValueError(f"Transition {current_status} -> {next_status} is not allowed")
