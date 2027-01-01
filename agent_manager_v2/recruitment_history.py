from __future__ import annotations

import csv
import io
import re
from datetime import date

from .domain_commands import update_recruitment_status


OPENINGS_PATH = "society/applications/RECRUITMENT_OPENINGS.csv"
OPENING_HISTORY_PATH = "society/applications/RECRUITMENT_STATUS_HISTORY.csv"
HISTORY_FIELDS = (
    "event_id",
    "opening_id",
    "previous_status",
    "next_status",
    "changed_at",
    "changed_by",
    "approval_reference",
    "decision_note",
)
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{2,95}$")
_TRANSITIONS = {
    "DRAFT": {"OPEN", "CANCELLED"},
    "OPEN": {"PAUSED", "CLOSED", "CANCELLED"},
    "PAUSED": {"OPEN", "CLOSED", "CANCELLED"},
}


class RecruitmentHistoryError(ValueError):
    pass


def _read_csv(content: str, fields: tuple[str, ...], label: str) -> list[dict[str, str]]:
    reader = csv.DictReader(io.StringIO(content, newline=""))
    if tuple(reader.fieldnames or ()) != fields:
        raise RecruitmentHistoryError(f"{label} header does not match the canonical schema.")
    rows = []
    for line_number, row in enumerate(reader, start=2):
        if None in row:
            raise RecruitmentHistoryError(f"{label} line {line_number} has extra fields.")
        rows.append({key: value or "" for key, value in row.items()})
    return rows


def _write_history(rows: list[dict[str, str]]) -> str:
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=HISTORY_FIELDS, lineterminator="\\n", extrasaction="raise")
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
    decision_note: str = "",
) -> str:
    for value, label in ((event_id, "event_id"), (opening_id, "opening_id")):
        if not isinstance(value, str) or not _ID.fullmatch(value):
            raise RecruitmentHistoryError(f"{label} must be a 3–96 character safe identifier.")
    if not isinstance(changed_by, str) or not changed_by.strip():
        raise RecruitmentHistoryError("changed_by is required.")
    try:
        changed_date = date.fromisoformat(changed_at[:10])
    except (TypeError, ValueError) as exc:
        raise RecruitmentHistoryError("changed_at must use YYYY-MM-DD or an ISO datetime.") from exc
    if next_status not in _TRANSITIONS.get(previous_status, set()):
        raise RecruitmentHistoryError(f"Recruitment transition {previous_status} -> {next_status} is not allowed.")

    rows = _read_csv(history_csv, HISTORY_FIELDS, "Recruitment status history")
    if any(row["event_id"] == event_id for row in rows):
        raise RecruitmentHistoryError("event_id already exists.")
    opening_events = [row for row in rows if row["opening_id"] == opening_id]
    if opening_events:
        latest = opening_events[-1]
        if latest["next_status"] != previous_status:
            raise RecruitmentHistoryError("previous_status does not match the last recorded recruitment status.")
        try:
            latest_date = date.fromisoformat(latest["changed_at"][:10])
        except (TypeError, ValueError) as exc:
            raise RecruitmentHistoryError("Existing history contains an invalid changed_at value.") from exc
        if changed_date < latest_date:
            raise RecruitmentHistoryError("Recruitment status history timestamps must not move backwards.")

    if next_status == "OPEN" and not approval_reference.strip():
        raise RecruitmentHistoryError("OPEN history requires approval_reference.")
    rows.append({
        "event_id": event_id,
        "opening_id": opening_id,
        "previous_status": previous_status,
        "next_status": next_status,
        "changed_at": changed_at,
        "changed_by": changed_by.strip(),
        "approval_reference": approval_reference,
        "decision_note": decision_note,
    })
    return _write_history(rows)


def build_recruitment_status_update(
    openings_csv: str,
    history_csv: str,
    *,
    event_id: str,
    opening_id: str,
    next_status: str,
    updated_at: str,
    changed_by: str,
    approved_by: str = "",
    approval_reference: str = "",
    decision_note: str = "",
) -> dict[str, str]:
    validate_recruitment_status_history(history_csv, openings_csv=openings_csv)
    opening_rows = _read_csv(
        openings_csv,
        (
            "opening_id", "organization_id", "position_id", "position_title_snapshot",
            "status", "opened_at", "closes_at", "approved_by", "approval_reference",
            "max_applications", "source_reference",
        ),
        "RECRUITMENT_OPENINGS.csv",
    )
    current = next((row for row in opening_rows if row["opening_id"] == opening_id), None)
    if current is None:
        raise RecruitmentHistoryError("Recruitment opening does not exist.")
    previous_status = current["status"]
    updated_openings = update_recruitment_status(
        openings_csv,
        opening_id,
        next_status,
        updated_at=updated_at,
        approved_by=approved_by,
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
        decision_note=decision_note,
    )
    return {OPENINGS_PATH: updated_openings, OPENING_HISTORY_PATH: updated_history}


def validate_recruitment_status_history(
    history_csv: str,
    *,
    openings_csv: str | None = None,
) -> None:
    rows = _read_csv(history_csv, HISTORY_FIELDS, "Recruitment status history")
    event_ids: set[str] = set()
    latest_by_opening: dict[str, tuple[str, date]] = {}
    for row in rows:
        event_id, opening_id = row["event_id"], row["opening_id"]
        if not _ID.fullmatch(event_id) or not _ID.fullmatch(opening_id):
            raise RecruitmentHistoryError("History event and opening IDs must be safe identifiers.")
        if event_id in event_ids:
            raise RecruitmentHistoryError("Recruitment status history contains a duplicate event_id.")
        event_ids.add(event_id)
        if not row["changed_by"].strip():
            raise RecruitmentHistoryError("Recruitment status history changed_by cannot be empty.")
        try:
            changed_date = date.fromisoformat(row["changed_at"][:10])
        except (TypeError, ValueError) as exc:
            raise RecruitmentHistoryError("Recruitment status history contains an invalid date.") from exc
        if row["next_status"] not in _TRANSITIONS.get(row["previous_status"], set()):
            raise RecruitmentHistoryError("Recruitment status history contains an invalid transition.")
        previous = latest_by_opening.get(opening_id)
        if previous is not None:
            if row["previous_status"] != previous[0]:
                raise RecruitmentHistoryError("Recruitment status history contains a broken status chain.")
            if changed_date < previous[1]:
                raise RecruitmentHistoryError("Recruitment status history timestamps must not move backwards.")
        if row["next_status"] == "OPEN" and not row["approval_reference"].strip():
            raise RecruitmentHistoryError("OPEN history requires approval_reference.")
        latest_by_opening[opening_id] = (row["next_status"], changed_date)

    if openings_csv is not None:
        opening_fields = (
            "opening_id", "organization_id", "position_id", "position_title_snapshot",
            "status", "opened_at", "closes_at", "approved_by", "approval_reference",
            "max_applications", "source_reference",
        )
        openings = _read_csv(openings_csv, opening_fields, "RECRUITMENT_OPENINGS.csv")
        current_by_id: dict[str, str] = {}
        for row in openings:
            opening_id = row["opening_id"]
            if not _ID.fullmatch(opening_id) or opening_id in current_by_id:
                raise RecruitmentHistoryError("RECRUITMENT_OPENINGS.csv contains an invalid or duplicate opening_id.")
            current_by_id[opening_id] = row["status"]
        for opening_id, (latest_status, _changed_date) in latest_by_opening.items():
            current_status = current_by_id.get(opening_id)
            if current_status is None:
                raise RecruitmentHistoryError(
                    f"History references opening {opening_id}, which is missing from RECRUITMENT_OPENINGS.csv."
                )
            if current_status != latest_status:
                raise RecruitmentHistoryError(
                    f"Latest history status for {opening_id} does not match RECRUITMENT_OPENINGS.csv."
                )
