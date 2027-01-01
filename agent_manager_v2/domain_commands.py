from __future__ import annotations

import csv
import io
import re
from datetime import date
from dataclasses import dataclass

from .applications import ALLOWED_TRANSITIONS, validate_transition
from .domain_validation import (
    APPLICATION_FIELDS,
    OPENING_FIELDS,
    validate_application_registries,
)


class DomainCommandError(ValueError):
    pass


_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{2,95}$")
OPENING_STATUS_TRANSITIONS = {
    "DRAFT": {"OPEN", "CANCELLED"},
    "OPEN": {"PAUSED", "CLOSED", "CANCELLED"},
    "PAUSED": {"OPEN", "CLOSED", "CANCELLED"},
    "CLOSED": set(),
    "CANCELLED": set(),
}

def allowed_recruitment_statuses(current_status: str) -> tuple[str, ...]:
    """Return legal next statuses in a stable, operator-friendly order."""
    preferred_order = ("OPEN", "PAUSED", "CLOSED", "CANCELLED")
    allowed = OPENING_STATUS_TRANSITIONS.get(current_status, set())
    return tuple(status for status in preferred_order if status in allowed)



@dataclass(frozen=True, slots=True)
class ApplicationInput:
    application_id: str
    agent_id: str
    organization_id: str
    opening_id: str
    position_id: str
    position_title_snapshot: str
    status: str
    submitted_at: str = ""
    applicant_note: str = ""
    source_reference: str = ""


@dataclass(frozen=True, slots=True)
class OpeningInput:
    opening_id: str
    organization_id: str
    position_id: str
    position_title_snapshot: str
    status: str = "DRAFT"
    opened_at: str = ""
    closes_at: str = ""
    approved_by: str = ""
    approval_reference: str = ""
    max_applications: str = ""
    source_reference: str = ""


def _read_rows(content: str, expected_fields: tuple[str, ...], label: str) -> list[dict[str, str]]:
    reader = csv.DictReader(io.StringIO(content, newline=""))
    if tuple(reader.fieldnames or ()) != expected_fields:
        raise DomainCommandError(f"{label}: CSV header does not match canonical schema.")
    rows = []
    for line_number, row in enumerate(reader, start=2):
        if None in row:
            raise DomainCommandError(f"{label}:{line_number}: unexpected extra fields.")
        rows.append({key: value or "" for key, value in row.items()})
    return rows


def _write_rows(rows: list[dict[str, str]], fields: tuple[str, ...]) -> str:
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=fields, lineterminator="\n", extrasaction="raise")
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue()


def _validate_id(value: str, label: str) -> None:
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise DomainCommandError(f"{label} must be a 3–96 character safe identifier.")


def _parse_date(value: str, label: str, *, required: bool = True) -> date | None:
    if not value and not required:
        return None
    try:
        return date.fromisoformat(value[:10])
    except (TypeError, ValueError) as exc:
        raise DomainCommandError(f"{label} must use YYYY-MM-DD or an ISO datetime.") from exc


def create_application(
    applications_csv: str,
    openings_csv: str,
    item: ApplicationInput,
    *,
    applicant_employment_status: str,
) -> str:
    """Return a proposed CSV; caller must pass it through DomainWriteService.prepare."""
    _validate_id(item.application_id, "application_id")
    for value, label in (
        (item.agent_id, "agent_id"),
        (item.organization_id, "organization_id"),
        (item.position_id, "position_id"),
    ):
        _validate_id(value, label)
    if item.opening_id:
        _validate_id(item.opening_id, "opening_id")
    if item.status == "SUBMITTED" and not item.opening_id:
        raise DomainCommandError("SUBMITTED requires an opening_id.")
    if item.status not in {"DRAFT", "SUBMITTED"}:
        raise DomainCommandError("New applications may only be created as DRAFT or SUBMITTED.")
    if not item.position_title_snapshot.strip():
        raise DomainCommandError("position_title_snapshot is required.")
    applications = _read_rows(applications_csv, APPLICATION_FIELDS, "APPLICATIONS.csv")
    openings = _read_rows(openings_csv, OPENING_FIELDS, "RECRUITMENT_OPENINGS.csv")
    if any(row["application_id"] == item.application_id for row in applications):
        raise DomainCommandError("application_id already exists.")
    if item.status == "SUBMITTED":
        if applicant_employment_status != "unemployed":
            raise DomainCommandError("Only an unemployed agent may submit an application.")
        opening = next((row for row in openings if row["opening_id"] == item.opening_id), None)
        if opening is None or opening["status"] != "OPEN":
            raise DomainCommandError("SUBMITTED requires an existing OPEN recruitment opening.")
        if (opening["organization_id"], opening["position_id"]) != (item.organization_id, item.position_id):
            raise DomainCommandError("Application organization and position must match the opening.")
        submitted_on = _parse_date(item.submitted_at, "submitted_at")
        opened_on = _parse_date(opening["opened_at"], "opening opened_at")
        closes_on = _parse_date(opening["closes_at"], "opening closes_at", required=False)
        if submitted_on < opened_on or (closes_on is not None and submitted_on > closes_on):
            raise DomainCommandError("Application submission must fall within the recruitment opening dates.")
        if opening["max_applications"]:
            try:
                maximum = int(opening["max_applications"])
            except ValueError as exc:
                raise DomainCommandError("max_applications must be a positive integer.") from exc
            if maximum < 1:
                raise DomainCommandError("max_applications must be a positive integer.")
            received = sum(
                row["opening_id"] == item.opening_id and row["status"] != "DRAFT"
                for row in applications
            )
            if received >= maximum:
                raise DomainCommandError("This recruitment opening has reached its application limit.")
        duplicate = any(
            row["agent_id"] == item.agent_id
            and row["organization_id"] == item.organization_id
            and row["position_id"] == item.position_id
            and row["status"] not in {"HIRED", "DECLINED", "WITHDRAWN", "EXPIRED", "CANCELLED"}
            for row in applications
        )
        if duplicate:
            raise DomainCommandError("An active application already exists for this agent and position.")
    elif item.opening_id:
        opening = next((row for row in openings if row["opening_id"] == item.opening_id), None)
        if opening is None:
            raise DomainCommandError("Referenced opening does not exist.")
        if (opening["organization_id"], opening["position_id"]) != (item.organization_id, item.position_id):
            raise DomainCommandError("Application organization and position must match the opening.")

    rows = {field: "" for field in APPLICATION_FIELDS}
    rows.update({
        "application_id": item.application_id,
        "agent_id": item.agent_id,
        "organization_id": item.organization_id,
        "opening_id": item.opening_id,
        "position_id": item.position_id,
        "position_title_snapshot": item.position_title_snapshot,
        "submitted_at": item.submitted_at if item.status == "SUBMITTED" else "",
        "status": item.status,
        "status_updated_at": item.submitted_at,
        "applicant_note": item.applicant_note,
        "source_reference": item.source_reference,
    })
    applications.append(rows)
    return _write_rows(applications, APPLICATION_FIELDS)


def create_recruitment_opening(openings_csv: str, item: OpeningInput) -> str:
    _validate_id(item.opening_id, "opening_id")
    _validate_id(item.organization_id, "organization_id")
    _validate_id(item.position_id, "position_id")
    if not item.position_title_snapshot.strip():
        raise DomainCommandError("position_title_snapshot is required.")
    if item.status not in {"DRAFT", "OPEN"}:
        raise DomainCommandError("A new recruitment opening must start as DRAFT or OPEN.")
    if item.status == "OPEN" and not (item.opened_at and item.approved_by and item.approval_reference):
        raise DomainCommandError("OPEN requires opened_at, approved_by and approval_reference.")
    opened_on = _parse_date(item.opened_at, "opened_at", required=item.status == "OPEN")
    closes_on = _parse_date(item.closes_at, "closes_at", required=False)
    if opened_on is not None and closes_on is not None and closes_on < opened_on:
        raise DomainCommandError("closes_at cannot precede opened_at.")
    if item.max_applications:
        try:
            if int(item.max_applications) < 1:
                raise ValueError
        except ValueError as exc:
            raise DomainCommandError("max_applications must be a positive integer.") from exc
    openings = _read_rows(openings_csv, OPENING_FIELDS, "RECRUITMENT_OPENINGS.csv")
    if any(row["opening_id"] == item.opening_id for row in openings):
        raise DomainCommandError("opening_id already exists.")
    if item.status == "OPEN" and any(
        row["organization_id"] == item.organization_id
        and row["position_id"] == item.position_id
        and row["status"] == "OPEN"
        for row in openings
    ):
        raise DomainCommandError("This position already has an OPEN recruitment.")
    row = {field: "" for field in OPENING_FIELDS}
    row.update({field: getattr(item, field) for field in OPENING_FIELDS})
    openings.append(row)
    return _write_rows(openings, OPENING_FIELDS)


def update_application_status(
    applications_csv: str,
    application_id: str,
    next_status: str,
    *,
    updated_at: str,
    decision_by: str = "",
    decision_note: str = "",
    offer_reference: str = "",
    expires_at: str = "",
) -> str:
    _validate_id(application_id, "application_id")
    rows = _read_rows(applications_csv, APPLICATION_FIELDS, "APPLICATIONS.csv")
    item = next((row for row in rows if row["application_id"] == application_id), None)
    if item is None:
        raise DomainCommandError("Application does not exist.")
    try:
        validate_transition(item["status"], next_status)
    except ValueError as exc:
        raise DomainCommandError(str(exc)) from exc
    if next_status == "HIRED":
        raise DomainCommandError("HIRED requires the separate atomic HR + Society employment workflow.")
    if next_status in {"UNDER_REVIEW", "OFFERED", "DECLINED", "CANCELLED"} and not decision_by.strip():
        raise DomainCommandError(f"{next_status} requires decision_by.")
    _parse_date(updated_at, "updated_at")
    if next_status == "OFFERED":
        expiry = _parse_date(expires_at, "expires_at")
        if not offer_reference.strip():
            raise DomainCommandError("OFFERED requires offer_reference and expires_at.")
        if expiry < _parse_date(updated_at, "updated_at"):
            raise DomainCommandError("Offer expiry cannot precede the offer date.")
    item["status"] = next_status
    item["status_updated_at"] = updated_at
    item["decision_by"] = decision_by
    item["decision_note"] = decision_note
    item["offer_reference"] = offer_reference
    item["expires_at"] = expires_at
    return _write_rows(rows, APPLICATION_FIELDS)


def update_recruitment_status(
    openings_csv: str,
    opening_id: str,
    next_status: str,
    *,
    updated_at: str,
    approved_by: str = "",
    approval_reference: str = "",
) -> str:
    _validate_id(opening_id, "opening_id")
    rows = _read_rows(openings_csv, OPENING_FIELDS, "RECRUITMENT_OPENINGS.csv")
    item = next((row for row in rows if row["opening_id"] == opening_id), None)
    if item is None:
        raise DomainCommandError("Recruitment opening does not exist.")
    allowed = OPENING_STATUS_TRANSITIONS.get(item["status"])
    if allowed is None or next_status not in allowed:
        raise DomainCommandError(f"Recruitment transition {item['status']} -> {next_status} is not allowed.")
    _parse_date(updated_at, "updated_at")
    if next_status == "OPEN":
        if not (updated_at and approved_by.strip() and approval_reference.strip()):
            raise DomainCommandError("Opening to OPEN requires date, approver and approval reference.")
        duplicate = any(
            row is not item
            and row["organization_id"] == item["organization_id"]
            and row["position_id"] == item["position_id"]
            and row["status"] == "OPEN"
            for row in rows
        )
        if duplicate:
            raise DomainCommandError("This position already has another OPEN recruitment.")
        opened_on = _parse_date(updated_at, "updated_at")
        closes_on = _parse_date(item["closes_at"], "closes_at", required=False)
        if closes_on is not None and closes_on < opened_on:
            raise DomainCommandError("closes_at cannot precede opened_at.")
        item["opened_at"] = updated_at
        item["approved_by"] = approved_by
        item["approval_reference"] = approval_reference
    item["status"] = next_status
    return _write_rows(rows, OPENING_FIELDS)


def validate_proposed_registries(applications_csv: str, openings_csv: str) -> None:
    validate_application_registries({
        "society/applications/APPLICATIONS.csv": applications_csv,
        "society/applications/RECRUITMENT_OPENINGS.csv": openings_csv,
    })
