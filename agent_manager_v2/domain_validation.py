from __future__ import annotations

import csv
import io
from datetime import date
from typing import Mapping


APPLICATIONS_PATH = "society/applications/APPLICATIONS.csv"
OPENINGS_PATH = "society/applications/RECRUITMENT_OPENINGS.csv"
SOCIETY_REGISTRY_PATH = "society/registry/agents.csv"
ORGANIZATIONS_REGISTRY_PATH = "organizations/REGISTRY.csv"

APPLICATION_STATUSES = {
    "DRAFT", "SUBMITTED", "UNDER_REVIEW", "OFFERED",
    "ACCEPTED_PENDING_HR", "HIRED", "DECLINED", "WITHDRAWN",
    "EXPIRED", "CANCELLED",
}
OPENING_STATUSES = {"DRAFT", "OPEN", "PAUSED", "CLOSED", "CANCELLED"}

APPLICATION_FIELDS = (
    "application_id", "agent_id", "organization_id", "opening_id",
    "position_id", "position_title_snapshot", "submitted_at", "status",
    "status_updated_at", "applicant_note", "decision_by", "decision_note",
    "offer_reference", "expires_at", "source_reference",
)
OPENING_FIELDS = (
    "opening_id", "organization_id", "position_id", "position_title_snapshot",
    "status", "opened_at", "closes_at", "approved_by", "approval_reference",
    "max_applications", "source_reference",
)


class DomainValidationError(ValueError):
    pass


def _read_csv(path: str, content: str, expected_fields: tuple[str, ...]) -> list[dict[str, str]]:
    try:
        reader = csv.DictReader(io.StringIO(content, newline=""))
        if tuple(reader.fieldnames or ()) != expected_fields:
            raise DomainValidationError(f"{path}: CSV header does not match the canonical schema.")
        rows = []
        for line_number, row in enumerate(reader, start=2):
            if None in row:
                raise DomainValidationError(f"{path}:{line_number}: unexpected extra CSV fields.")
            rows.append({key: value or "" for key, value in row.items()})
        return rows
    except csv.Error as exc:
        raise DomainValidationError(f"{path}: malformed CSV.") from exc


def _unique(rows: list[dict[str, str]], field: str, path: str) -> None:
    seen = set()
    for row in rows:
        value = row[field].strip()
        if not value:
            raise DomainValidationError(f"{path}: {field} cannot be empty.")
        if value in seen:
            raise DomainValidationError(f"{path}: duplicate {field} {value!r}.")
        seen.add(value)


def _valid_date(value: str, label: str, *, optional: bool = True) -> None:
    if not value and optional:
        return
    try:
        date.fromisoformat(value[:10])
    except (TypeError, ValueError) as exc:
        raise DomainValidationError(f"{label} must use ISO date format.") from exc


def validate_application_registries(files: Mapping[str, str], *, allow_hired: bool = False) -> None:
    """Validate the complete applications/recruitment snapshot before any write."""
    if APPLICATIONS_PATH not in files or OPENINGS_PATH not in files:
        raise DomainValidationError("Both canonical application registries must be present in the snapshot.")

    applications = _read_csv(APPLICATIONS_PATH, files[APPLICATIONS_PATH], APPLICATION_FIELDS)
    openings = _read_csv(OPENINGS_PATH, files[OPENINGS_PATH], OPENING_FIELDS)
    _unique(applications, "application_id", APPLICATIONS_PATH)
    _unique(openings, "opening_id", OPENINGS_PATH)

    opening_by_id = {row["opening_id"]: row for row in openings}
    open_positions = set()
    for row in openings:
        if row["status"] not in OPENING_STATUSES:
            raise DomainValidationError(f"Opening {row['opening_id']}: unsupported status.")
        for field in ("organization_id", "position_id", "position_title_snapshot"):
            if not row[field].strip():
                raise DomainValidationError(f"Opening {row['opening_id']}: {field} is required.")
        if row["status"] == "OPEN":
            if not row["opened_at"].strip() or not row["approved_by"].strip() or not row["approval_reference"].strip():
                raise DomainValidationError(f"Opening {row['opening_id']}: OPEN requires opened_at, approved_by and approval_reference.")
            key = (row["organization_id"], row["position_id"])
            if key in open_positions:
                raise DomainValidationError("A position cannot have two OPEN recruitment records.")
            open_positions.add(key)
        _valid_date(row["opened_at"], f"Opening {row['opening_id']} opened_at")
        _valid_date(row["closes_at"], f"Opening {row['opening_id']} closes_at")
        if row["max_applications"]:
            try:
                if int(row["max_applications"]) < 1:
                    raise ValueError
            except ValueError as exc:
                raise DomainValidationError(f"Opening {row['opening_id']}: max_applications must be a positive integer.") from exc

    for row in applications:
        app_id = row["application_id"]
        for field in ("agent_id", "organization_id", "position_id", "status"):
            if not row[field].strip():
                raise DomainValidationError(f"Application {app_id}: {field} is required.")
        if row["status"] not in APPLICATION_STATUSES:
            raise DomainValidationError(f"Application {app_id}: unsupported status.")
        if row["status"] == "HIRED" and not allow_hired:
            raise DomainValidationError(
                "HIRED requires the atomic employment workflow; direct status changes are blocked."
            )
        opening_id = row["opening_id"].strip()
        if row["status"] != "DRAFT" and not opening_id:
            raise DomainValidationError(f"Application {app_id}: a submitted application must reference an opening.")
        if opening_id and opening_id not in opening_by_id:
            raise DomainValidationError(f"Application {app_id}: referenced opening does not exist.")
        if opening_id:
            opening = opening_by_id[opening_id]
            if (row["organization_id"], row["position_id"]) != (opening["organization_id"], opening["position_id"]):
                raise DomainValidationError(f"Application {app_id}: organization/position does not match its opening.")
        _valid_date(row["submitted_at"], f"Application {app_id} submitted_at")
        _valid_date(row["status_updated_at"], f"Application {app_id} status_updated_at")
        _valid_date(row["expires_at"], f"Application {app_id} expires_at")
