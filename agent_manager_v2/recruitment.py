from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

from .directory import SocietyDirectory


OPENING_STATUSES = {"DRAFT", "OPEN", "PAUSED", "CLOSED", "CANCELLED"}
REQUIRED_OPENING_COLUMNS = {
    "opening_id", "organization_id", "position_id", "position_title_snapshot",
    "status", "opened_at", "closes_at", "approved_by", "approval_reference",
    "max_applications", "source_reference",
}


@dataclass(frozen=True, slots=True)
class RecruitmentOpening:
    opening_id: str
    organization_id: str
    position_id: str
    position_title_snapshot: str
    status: str
    opened_at: str = ""
    closes_at: str = ""
    approved_by: str = ""
    approval_reference: str = ""
    max_applications: str = ""
    source_reference: str = ""

    @classmethod
    def from_row(cls, row: dict[str, str]) -> "RecruitmentOpening":
        return cls(**{name: row.get(name, "").strip() for name in cls.__dataclass_fields__})

    @property
    def is_open(self) -> bool:
        return self.status == "OPEN"


class RecruitmentDirectory:
    """Read-only view of explicitly approved recruitment openings."""

    def __init__(self, root: Path, society: SocietyDirectory | None = None):
        self.root = Path(root).resolve()
        self.society = society or SocietyDirectory(self.root)
        path = self.root / "society/applications/RECRUITMENT_OPENINGS.csv"
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            columns = set(reader.fieldnames or ())
            missing = sorted(REQUIRED_OPENING_COLUMNS - columns)
            if missing:
                raise ValueError("Recruitment openings CSV is missing columns: " + ", ".join(missing))
            rows = list(reader)

        openings: dict[str, RecruitmentOpening] = {}
        active_positions: set[tuple[str, str]] = set()
        for row in rows:
            opening = RecruitmentOpening.from_row(row)
            if not opening.opening_id or opening.opening_id in openings:
                raise ValueError(f"Empty or duplicate opening_id: {opening.opening_id!r}")
            if opening.status not in OPENING_STATUSES:
                raise ValueError(f"{opening.opening_id}: unsupported status {opening.status!r}")
            organization = self.society.get_organization(opening.organization_id)
            if organization is None:
                raise ValueError(f"{opening.opening_id}: unknown organization {opening.organization_id}")
            positions = self.society.list_positions(opening.organization_id)
            position = next((item for item in positions if item.position_id == opening.position_id), None)
            if position is None:
                raise ValueError(f"{opening.opening_id}: unknown position {opening.position_id}")
            if opening.position_title_snapshot and opening.position_title_snapshot != position.title:
                raise ValueError(f"{opening.opening_id}: position title snapshot does not match HR position")
            if opening.status == "OPEN":
                if not opening.opened_at or not opening.approved_by or not opening.approval_reference:
                    raise ValueError(f"{opening.opening_id}: OPEN requires date and approval reference")
                pair = (opening.organization_id, opening.position_id)
                if pair in active_positions:
                    raise ValueError(f"Multiple open recruitment records for {pair}")
                active_positions.add(pair)
            openings[opening.opening_id] = opening
        self._openings = openings

    def get(self, opening_id: str) -> RecruitmentOpening | None:
        return self._openings.get(opening_id)

    def list(self, organization_id: str | None = None, status: str | None = None) -> tuple[RecruitmentOpening, ...]:
        items = self._openings.values()
        if organization_id is not None:
            items = (item for item in items if item.organization_id == organization_id)
        if status is not None:
            items = (item for item in items if item.status == status)
        return tuple(sorted(items, key=lambda item: item.opening_id))


def validate_submission(agent_employment_status: str, opening: RecruitmentOpening) -> None:
    if agent_employment_status != "unemployed":
        raise ValueError("Only an unemployed resident may submit an external job application")
    if not opening.is_open:
        raise ValueError("Applications are accepted only for explicitly OPEN recruitment")
