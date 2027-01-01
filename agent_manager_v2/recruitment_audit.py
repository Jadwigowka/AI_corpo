from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from typing import Mapping

from .domain_validation import APPLICATIONS_PATH, OPENINGS_PATH


@dataclass(frozen=True, slots=True)
class RecruitmentAuditRow:
    opening_id: str
    organization_id: str
    position_id: str
    position_title: str
    status: str
    application_count: int
    application_limit: int | None
    position_found: bool


@dataclass(frozen=True, slots=True)
class RecruitmentAudit:
    rows: tuple[RecruitmentAuditRow, ...]
    warnings: tuple[str, ...]
    total_applications: int


def _rows(content: str, label: str) -> list[dict[str, str]]:
    try:
        reader = csv.DictReader(io.StringIO(content, newline=""))
        if not reader.fieldnames:
            raise ValueError(f"{label}: missing CSV header.")
        result = []
        for number, row in enumerate(reader, start=2):
            if None in row:
                raise ValueError(f"{label}:{number}: extra CSV columns.")
            result.append({key: value or "" for key, value in row.items()})
        return result
    except csv.Error as exc:
        raise ValueError(f"{label}: malformed CSV.") from exc


def build_recruitment_audit(files: Mapping[str, str]) -> RecruitmentAudit:
    """Build a read-only recruitment overview from one immutable domain snapshot."""
    for path in (APPLICATIONS_PATH, OPENINGS_PATH):
        if path not in files:
            raise ValueError(f"Snapshot is missing {path}.")

    applications = _rows(files[APPLICATIONS_PATH], APPLICATIONS_PATH)
    openings = _rows(files[OPENINGS_PATH], OPENINGS_PATH)
    required_opening = {
        "opening_id", "organization_id", "position_id",
        "position_title_snapshot", "status", "max_applications",
    }
    if openings and not required_opening.issubset(openings[0]):
        raise ValueError("Recruitment openings CSV is missing required columns.")
    if applications and not {"application_id", "organization_id", "opening_id", "status"}.issubset(applications[0]):
        raise ValueError("Applications CSV is missing required columns.")

    position_index: dict[tuple[str, str], str] = {}
    for path, content in files.items():
        if not path.startswith("organizations/corporations/") or not path.endswith("/HR/stanowiska.csv"):
            continue
        parts = path.split("/")
        if len(parts) < 5:
            continue
        organization_id = parts[2]
        position_rows = _rows(content, path)
        if not position_rows:
            continue
        fields = set(position_rows[0])
        id_field = "position_id" if "position_id" in fields else "role_id" if "role_id" in fields else None
        if id_field is None:
            raise ValueError(f"{path}: missing position_id or role_id.")
        title_field = "title" if "title" in fields else "name" if "name" in fields else ""
        for position in position_rows:
            position_id = position.get(id_field, "").strip()
            if not position_id:
                raise ValueError(f"{path}: position without {id_field}.")
            key = (organization_id, position_id)
            if key in position_index:
                raise ValueError(f"Duplicate position {organization_id}/{position_id}.")
            position_index[key] = position.get(title_field, "").strip() if title_field else ""

    counts: dict[str, int] = {}
    for application in applications:
        opening_id = application.get("opening_id", "").strip()
        if opening_id and application.get("status", "").strip() != "DRAFT":
            counts[opening_id] = counts.get(opening_id, 0) + 1

    warnings: list[str] = []
    result: list[RecruitmentAuditRow] = []
    seen: set[str] = set()
    opening_organizations: dict[str, str] = {}
    for opening in openings:
        opening_id = opening["opening_id"].strip()
        if not opening_id or opening_id in seen:
            raise ValueError(f"Empty or duplicate opening_id: {opening_id!r}.")
        seen.add(opening_id)
        organization_id = opening["organization_id"].strip()
        opening_organizations[opening_id] = organization_id
        position_id = opening["position_id"].strip()
        position_title = opening["position_title_snapshot"].strip()
        actual_title = position_index.get((organization_id, position_id))
        found = (organization_id, position_id) in position_index
        if not found:
            warnings.append(f"{opening_id}: position {organization_id}/{position_id} was not found in HR.")
        elif actual_title and actual_title != position_title:
            warnings.append(f"{opening_id}: title snapshot differs from the current HR position title.")
        limit_text = opening.get("max_applications", "").strip()
        limit = int(limit_text) if limit_text else None
        if limit is not None and limit < 1:
            raise ValueError(f"{opening_id}: max_applications must be positive.")
        count = counts.get(opening_id, 0)
        if limit is not None and count >= limit:
            warnings.append(f"{opening_id}: application limit reached ({count}/{limit}).")
        result.append(RecruitmentAuditRow(
            opening_id=opening_id,
            organization_id=organization_id,
            position_id=position_id,
            position_title=position_title,
            status=opening["status"].strip(),
            application_count=count,
            application_limit=limit,
            position_found=found,
        ))

    unknown_openings = sorted(set(counts) - seen)
    for opening_id in unknown_openings:
        warnings.append(f"Applications reference missing opening {opening_id}.")
    for application in applications:
        opening_id = application.get("opening_id", "").strip()
        if opening_id in opening_organizations:
            application_organization = application.get("organization_id", "").strip()
            opening_organization = opening_organizations[opening_id]
            if application_organization != opening_organization:
                application_id = application.get("application_id", "").strip() or "<unknown>"
                warnings.append(
                    f"{application_id}: application organization {application_organization!r} "
                    f"does not match opening {opening_id} organization {opening_organization!r}."
                )
    return RecruitmentAudit(
        rows=tuple(sorted(result, key=lambda row: (row.organization_id, row.opening_id))),
        warnings=tuple(warnings),
        total_applications=len(applications),
    )
