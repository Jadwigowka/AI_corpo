from __future__ import annotations

import csv
import io
import re
from datetime import date, datetime, time, timezone

from .domain_commands import OPENING_STATUS_TRANSITIONS, OpeningInput, create_recruitment_opening, update_recruitment_status
from .domain_validation import OPENING_FIELDS


RECRUITMENT_HISTORY_PATH = "society/applications/RECRUITMENT_STATUS_HISTORY.csv"
OPENINGS_PATH = "society/applications/RECRUITMENT_OPENINGS.csv"
RECRUITMENT_HISTORY_FIELDS = (
    "event_id",
    "opening_id",
    "previous_status",
    "next_status",
    "changed_at",
    "changed_by",
    "approval_reference",
)

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{2,95}$")
_ALLOWED_TRANSITIONS = OPENING_STATUS_TRANSITIONS


class RecruitmentHistoryError(ValueError):
    pass


def _parse_timestamp(value: str, label: str) -> datetime:
    if not isinstance(value, str) or not value or value.strip() != value:
        raise RecruitmentHistoryError(f"{label} must be a valid ISO date or datetime.")
    try:
        if len(value) == 10:
            parsed_date = date.fromisoformat(value)
            return datetime.combine(parsed_date, time.min, tzinfo=timezone.utc)
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise RecruitmentHistoryError(f"{label} must be a valid ISO date or datetime.") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _validate_audit_text(value: str, label: str, *, required: bool, max_length: int) -> str:
    if not isinstance(value, str):
        raise RecruitmentHistoryError(f"{label} must be text.")
    normalized = value.strip()
    if required and not normalized:
        raise RecruitmentHistoryError(f"{label} is required.")
    if len(normalized) > max_length or any(ord(char) < 32 or ord(char) == 127 for char in normalized):
        raise RecruitmentHistoryError(f"{label} contains invalid characters or exceeds {max_length} characters.")
    return normalized


def _read_history(content: str) -> list[dict[str, str]]:
    reader = csv.DictReader(io.StringIO(content, newline=""))
    if tuple(reader.fieldnames or ()) != RECRUITMENT_HISTORY_FIELDS:
        raise RecruitmentHistoryError("Recruitment status history CSV header does not match the canonical schema.")
    rows = []
    for line_number, row in enumerate(reader, start=2):
        if None in row:
            raise RecruitmentHistoryError(f"Recruitment status history line {line_number} has extra fields.")
        rows.append({key: value or "" for key, value in row.items()})
    return rows


def _write_history(rows: list[dict[str, str]]) -> str:
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=RECRUITMENT_HISTORY_FIELDS, lineterminator="\n", extrasaction="raise")
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue()


def append_recruitment_status_event(
    history_csv: str,
    *,
    event_id: str,
    opening_id: str,
    previous_status: str,
    next_status: str,
    changed_at: str,
    changed_by: str,
    approval_reference: str = "",
) -> str:
    for value, label in ((event_id, "event_id"), (opening_id, "opening_id")):
        if not isinstance(value, str) or not _ID.fullmatch(value):
            raise RecruitmentHistoryError(f"{label} must be a 3–96 character safe identifier.")
    changed_by = _validate_audit_text(changed_by, "changed_by", required=True, max_length=128)
    approval_reference = _validate_audit_text(
        approval_reference, "approval_reference",
        required=next_status == "OPEN", max_length=500,
    )
    changed_date = _parse_timestamp(changed_at, "changed_at")

    if next_status not in _ALLOWED_TRANSITIONS.get(previous_status, set()):
        raise RecruitmentHistoryError(f"Recruitment transition {previous_status} -> {next_status} is not allowed.")

    rows = _read_history(history_csv)
    if any(row["event_id"] == event_id for row in rows):
        raise RecruitmentHistoryError("event_id already exists.")
    opening_events = [row for row in rows if row["opening_id"] == opening_id]
    if opening_events:
        latest = opening_events[-1]
        if latest["next_status"] != previous_status:
            raise RecruitmentHistoryError("previous_status does not match the last recorded recruitment status.")
        latest_date = _parse_timestamp(latest["changed_at"], "Existing history changed_at")
        if changed_date < latest_date:
            raise RecruitmentHistoryError("Recruitment status history timestamps must not move backwards.")

    rows.append({
        "event_id": event_id,
        "opening_id": opening_id,
        "previous_status": previous_status,
        "next_status": next_status,
        "changed_at": changed_at,
        "changed_by": changed_by.strip(),
        "approval_reference": approval_reference,
    })
    return _write_history(rows)


def build_recruitment_opening_creation(
    openings_csv: str,
    history_csv: str,
    item: OpeningInput,
    *,
    event_id: str,
) -> dict[str, str]:
    updated_openings = create_recruitment_opening(openings_csv, item)
    if item.status != "OPEN":
        return {OPENINGS_PATH: updated_openings}
    updated_history = append_recruitment_status_event(
        history_csv,
        event_id=event_id,
        opening_id=item.opening_id,
        previous_status="DRAFT",
        next_status="OPEN",
        changed_at=item.opened_at,
        changed_by=item.approved_by,
        approval_reference=item.approval_reference,
    )
    validate_recruitment_status_history(updated_history, openings_csv=updated_openings)
    return {OPENINGS_PATH: updated_openings, RECRUITMENT_HISTORY_PATH: updated_history}


def validate_new_opening_history(
    history_csv: str,
    *,
    openings_csv: str,
    previous_openings_csv: str,
    previous_history_csv: str | None = None,
) -> None:
    history_rows = _read_history(history_csv)
    previous_history_rows = _read_history(previous_history_csv) if previous_history_csv is not None else None
    previous_reader = csv.DictReader(io.StringIO(previous_openings_csv, newline=""))
    current_reader = csv.DictReader(io.StringIO(openings_csv, newline=""))
    if tuple(previous_reader.fieldnames or ()) != OPENING_FIELDS:
        raise RecruitmentHistoryError("Previous RECRUITMENT_OPENINGS.csv header does not match the canonical schema.")
    if tuple(current_reader.fieldnames or ()) != OPENING_FIELDS:
        raise RecruitmentHistoryError("RECRUITMENT_OPENINGS.csv header does not match the canonical schema.")
    previous_rows = list(previous_reader)
    current_rows = list(current_reader)
    previous_by_id = {row["opening_id"]: row for row in previous_rows}
    current_by_id = {row["opening_id"]: row for row in current_rows}
    if len(previous_by_id) != len(previous_rows) or len(current_by_id) != len(current_rows):
        raise RecruitmentHistoryError("Recruitment opening creation contains duplicate opening IDs.")
    if any(current_by_id.get(opening_id) != row for opening_id, row in previous_by_id.items()):
        raise RecruitmentHistoryError("Recruitment opening creation cannot modify or remove existing openings.")
    new_rows = [row for row in current_rows if row["opening_id"] not in previous_by_id]
    if len(new_rows) != 1:
        raise RecruitmentHistoryError("Recruitment opening creation must add exactly one new opening.")
    opening = new_rows[0]
    if previous_history_rows is not None:
        if history_rows[:len(previous_history_rows)] != previous_history_rows:
            raise RecruitmentHistoryError("Recruitment opening creation cannot alter existing history events.")
        new_events = history_rows[len(previous_history_rows):]
        if opening["status"] == "OPEN":
            if len(new_events) != 1 or new_events[0]["opening_id"] != opening["opening_id"]:
                raise RecruitmentHistoryError("Creating an OPEN recruitment opening must append exactly one initial history event.")
        elif new_events:
            raise RecruitmentHistoryError("Creating a DRAFT recruitment opening cannot append status history events.")
    if opening["status"] != "OPEN":
        return
    events = [row for row in history_rows if row["opening_id"] == opening["opening_id"]]
    if not events:
        raise RecruitmentHistoryError(
            f"New OPEN recruitment opening {opening['opening_id']} requires an initial status history event."
        )
    first = events[0]
    if first["previous_status"] != "DRAFT" or first["next_status"] != "OPEN":
        raise RecruitmentHistoryError(
            f"New OPEN recruitment opening {opening['opening_id']} must begin with a DRAFT -> OPEN history event."
        )
    if (
        _parse_timestamp(first["changed_at"], "Initial opening history changed_at")
        != _parse_timestamp(opening["opened_at"], "Opening opened_at")
        or first["changed_by"] != opening["approved_by"]
        or first["approval_reference"] != opening["approval_reference"]
    ):
        raise RecruitmentHistoryError(
            f"Initial OPEN history metadata for {opening['opening_id']} must match the opening approval."
        )

def build_recruitment_status_update(
    openings_csv: str,
    history_csv: str,
    *,
    event_id: str,
    opening_id: str,
    next_status: str,
    updated_at: str,
    changed_by: str,
    approval_reference: str = "",
) -> dict[str, str]:
    validate_recruitment_status_history(history_csv, openings_csv=openings_csv)
    reader = csv.DictReader(io.StringIO(openings_csv, newline=""))
    if tuple(reader.fieldnames or ()) != OPENING_FIELDS:
        raise RecruitmentHistoryError("RECRUITMENT_OPENINGS.csv header does not match the canonical schema.")
    current = next((row for row in reader if row["opening_id"] == opening_id), None)
    if current is None:
        raise RecruitmentHistoryError("Recruitment opening does not exist.")
    previous_status = current["status"]
    updated_openings = update_recruitment_status(
        openings_csv,
        opening_id,
        next_status,
        updated_at=updated_at,
        approved_by=changed_by,
        approval_reference=approval_reference,
    )
    updated_history = append_recruitment_status_event(
        history_csv,
        event_id=event_id,
        opening_id=opening_id,
        previous_status=previous_status,
        next_status=next_status,
        changed_at=updated_at,
        changed_by=changed_by,
        approval_reference=approval_reference,
    )
    validate_recruitment_status_history(updated_history, openings_csv=updated_openings)
    return {
        OPENINGS_PATH: updated_openings,
        RECRUITMENT_HISTORY_PATH: updated_history,
    }


def validate_recruitment_status_history(
    history_csv: str,
    *,
    openings_csv: str | None = None,
) -> None:
    rows = _read_history(history_csv)
    event_ids: set[str] = set()
    latest_by_opening: dict[str, tuple[str, datetime]] = {}
    latest_open_approval: dict[str, tuple[str, str]] = {}
    for row in rows:
        event_id = row["event_id"]
        opening_id = row["opening_id"]
        if not _ID.fullmatch(event_id) or not _ID.fullmatch(opening_id):
            raise RecruitmentHistoryError("History event and opening IDs must be safe identifiers.")
        if event_id in event_ids:
            raise RecruitmentHistoryError("Recruitment status history contains a duplicate event_id.")
        event_ids.add(event_id)
        changed_by = _validate_audit_text(
            row["changed_by"], "changed_by", required=True, max_length=128,
        )
        approval_reference = _validate_audit_text(
            row["approval_reference"], "approval_reference",
            required=row["next_status"] == "OPEN", max_length=500,
        )
        changed_date = _parse_timestamp(row["changed_at"], "Recruitment status history changed_at")
        if row["next_status"] not in _ALLOWED_TRANSITIONS.get(row["previous_status"], set()):
            raise RecruitmentHistoryError("Recruitment status history contains an invalid transition.")
        previous = latest_by_opening.get(opening_id)
        if previous is not None:
            previous_status, previous_date = previous
            if row["previous_status"] != previous_status:
                raise RecruitmentHistoryError("Recruitment status history contains a broken status chain.")
            if changed_date < previous_date:
                raise RecruitmentHistoryError("Recruitment status history timestamps must not move backwards.")
        latest_by_opening[opening_id] = (row["next_status"], changed_date)
        if row["next_status"] == "OPEN":
            latest_open_approval[opening_id] = (changed_by, approval_reference)

    if openings_csv is not None:
        reader = csv.DictReader(io.StringIO(openings_csv, newline=""))
        if tuple(reader.fieldnames or ()) != OPENING_FIELDS:
            raise RecruitmentHistoryError("RECRUITMENT_OPENINGS.csv header does not match the canonical schema.")
        opening_rows_by_id: dict[str, dict[str, str]] = {}
        for line_number, opening in enumerate(reader, start=2):
            opening_id = opening.get("opening_id") or ""
            if not _ID.fullmatch(opening_id):
                raise RecruitmentHistoryError(f"RECRUITMENT_OPENINGS.csv line {line_number} has an invalid opening_id.")
            if opening_id in opening_rows_by_id:
                raise RecruitmentHistoryError("RECRUITMENT_OPENINGS.csv contains a duplicate opening_id.")
            opening_rows_by_id[opening_id] = opening
        for opening_id, (latest_status, _changed_date) in latest_by_opening.items():
            opening_row = opening_rows_by_id.get(opening_id)
            current_status = opening_row.get("status") if opening_row is not None else None
            if current_status is None:
                raise RecruitmentHistoryError(
                    f"History references opening {opening_id}, which is missing from RECRUITMENT_OPENINGS.csv."
                )
            if current_status != latest_status:
                raise RecruitmentHistoryError(
                    f"Latest history status for {opening_id} does not match RECRUITMENT_OPENINGS.csv."
                )
            approval = latest_open_approval.get(opening_id)
            if approval is not None:
                if (opening_row.get("approved_by", ""), opening_row.get("approval_reference", "")) != approval:
                    raise RecruitmentHistoryError(
                        f"Latest OPEN approval history for {opening_id} does not match RECRUITMENT_OPENINGS.csv."
                    )
