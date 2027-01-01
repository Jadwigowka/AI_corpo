from __future__ import annotations

import csv
import io
import re
from datetime import date

from .applications import validate_transition
from .domain_commands import update_application_status


STATUS_HISTORY_PATH = "society/applications/APPLICATION_STATUS_HISTORY.csv"
APPLICATIONS_PATH = "society/applications/APPLICATIONS.csv"
STATUS_HISTORY_FIELDS = (
    "event_id",
    "application_id",
    "previous_status",
    "next_status",
    "changed_at",
    "changed_by",
    "decision_note",
    "offer_reference",
    "expires_at",
)

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{2,95}$")


class ApplicationHistoryError(ValueError):
    pass


def _read_history(content: str) -> list[dict[str, str]]:
    reader = csv.DictReader(io.StringIO(content, newline=""))
    if tuple(reader.fieldnames or ()) != STATUS_HISTORY_FIELDS:
        raise ApplicationHistoryError("Application status history CSV header does not match the canonical schema.")
    rows = []
    for line_number, row in enumerate(reader, start=2):
        if None in row:
            raise ApplicationHistoryError(f"Application status history line {line_number} has extra fields.")
        rows.append({key: value or "" for key, value in row.items()})
    return rows


def _write_history(rows: list[dict[str, str]]) -> str:
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=STATUS_HISTORY_FIELDS, lineterminator="\\n", extrasaction="raise")
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue()


def append_application_status_event(
    history_csv: str,
    *,
    event_id: str,
    application_id: str,
    previous_status: str,
    next_status: str,
    changed_at: str,
    changed_by: str,
    decision_note: str = "",
    offer_reference: str = "",
    expires_at: str = "",
) -> str:
    """Return an append-only history CSV for a validated application status transition."""
    for value, label in ((event_id, "event_id"), (application_id, "application_id")):
        if not isinstance(value, str) or not _ID.fullmatch(value):
            raise ApplicationHistoryError(f"{label} must be a 3–96 character safe identifier.")
    if not isinstance(changed_by, str) or not changed_by.strip():
        raise ApplicationHistoryError("changed_by is required.")
    try:
        changed_date = date.fromisoformat(changed_at[:10])
    except (TypeError, ValueError) as exc:
        raise ApplicationHistoryError("changed_at must use YYYY-MM-DD or an ISO datetime.") from exc

    try:
        validate_transition(previous_status, next_status)
    except ValueError as exc:
        raise ApplicationHistoryError(str(exc)) from exc

    rows = _read_history(history_csv)
    if any(row["event_id"] == event_id for row in rows):
        raise ApplicationHistoryError("event_id already exists.")

    application_events = [row for row in rows if row["application_id"] == application_id]
    if application_events:
        latest = application_events[-1]
        if latest["next_status"] != previous_status:
            raise ApplicationHistoryError("previous_status does not match the last recorded application status.")
        try:
            latest_date = date.fromisoformat(latest["changed_at"][:10])
        except (TypeError, ValueError) as exc:
            raise ApplicationHistoryError("Existing history contains an invalid changed_at value.") from exc
        if changed_date < latest_date:
            raise ApplicationHistoryError("Application status history timestamps must not move backwards.")

    if next_status == "OFFERED":
        if not offer_reference.strip() or not expires_at.strip():
            raise ApplicationHistoryError("OFFERED requires offer_reference and expires_at.")
        try:
            expiry_date = date.fromisoformat(expires_at[:10])
        except (TypeError, ValueError) as exc:
            raise ApplicationHistoryError("expires_at must use YYYY-MM-DD or an ISO datetime.") from exc
        if expiry_date < changed_date:
            raise ApplicationHistoryError("Offer expiry cannot precede the offer date.")

    rows.append({
        "event_id": event_id,
        "application_id": application_id,
        "previous_status": previous_status,
        "next_status": next_status,
        "changed_at": changed_at,
        "changed_by": changed_by.strip(),
        "decision_note": decision_note,
        "offer_reference": offer_reference,
        "expires_at": expires_at,
    })
    return _write_history(rows)


def build_application_status_update(
    applications_csv: str,
    history_csv: str,
    *,
    event_id: str,
    application_id: str,
    next_status: str,
    updated_at: str,
    changed_by: str,
    decision_note: str = "",
    offer_reference: str = "",
    expires_at: str = "",
) -> dict[str, str]:
    """Build both registry replacements so the caller can commit them atomically."""
    reader = csv.DictReader(io.StringIO(applications_csv, newline=""))
    if tuple(reader.fieldnames or ()) != (
        "application_id", "agent_id", "organization_id", "opening_id",
        "position_id", "position_title_snapshot", "submitted_at", "status",
        "status_updated_at", "applicant_note", "decision_by", "decision_note",
        "offer_reference", "expires_at", "source_reference",
    ):
        raise ApplicationHistoryError("APPLICATIONS.csv header does not match the canonical schema.")
    current = next((row for row in reader if row["application_id"] == application_id), None)
    if current is None:
        raise ApplicationHistoryError("Application does not exist.")
    previous_status = current["status"]

    updated_applications = update_application_status(
        applications_csv,
        application_id,
        next_status,
        updated_at=updated_at,
        decision_by=changed_by,
        decision_note=decision_note,
        offer_reference=offer_reference,
        expires_at=expires_at,
    )
    updated_history = append_application_status_event(
        history_csv,
        event_id=event_id,
        application_id=application_id,
        previous_status=previous_status,
        next_status=next_status,
        changed_at=updated_at,
        changed_by=changed_by,
        decision_note=decision_note,
        offer_reference=offer_reference,
        expires_at=expires_at,
    )
    return {
        APPLICATIONS_PATH: updated_applications,
        STATUS_HISTORY_PATH: updated_history,
    }
