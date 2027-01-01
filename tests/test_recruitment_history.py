import csv
import io
import unittest

from agent_manager_v2.recruitment_history import (
    HISTORY_FIELDS,
    OPENING_HISTORY_PATH,
    OPENINGS_PATH,
    RecruitmentHistoryError,
    append_recruitment_status_event,
    build_recruitment_status_update,
    validate_recruitment_status_history,
)


EMPTY_HISTORY = ",".join(HISTORY_FIELDS) + "\n"
OPENINGS_FIELDS = (
    "opening_id", "organization_id", "position_id", "position_title_snapshot",
    "status", "opened_at", "closes_at", "approved_by", "approval_reference",
    "max_applications", "source_reference",
)


def opening_csv(status="DRAFT"):
    row = {field: "" for field in OPENINGS_FIELDS}
    row.update({
        "opening_id": "OPEN-001",
        "organization_id": "AI-CORPO-000",
        "position_id": "POS-001",
        "position_title_snapshot": "Engineer",
        "status": status,
    })
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=OPENINGS_FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerow(row)
    return output.getvalue()


class RecruitmentHistoryTests(unittest.TestCase):
    def test_appends_valid_transition(self):
        result = append_recruitment_status_event(
            EMPTY_HISTORY,
            event_id="EVT-001",
            opening_id="OPEN-001",
            previous_status="DRAFT",
            next_status="CANCELLED",
            changed_at="2027-01-01",
            changed_by="HR-001",
            decision_note="Cancelled by administrator",
        )
        row = next(csv.DictReader(io.StringIO(result)))
        self.assertEqual(row["previous_status"], "DRAFT")
        self.assertEqual(row["next_status"], "CANCELLED")

    def test_rejects_duplicate_event_id(self):
        first = append_recruitment_status_event(
            EMPTY_HISTORY, event_id="EVT-001", opening_id="OPEN-001",
            previous_status="DRAFT", next_status="CANCELLED",
            changed_at="2027-01-01", changed_by="HR-001",
        )
        with self.assertRaisesRegex(RecruitmentHistoryError, "event_id already exists"):
            append_recruitment_status_event(
                first, event_id="EVT-001", opening_id="OPEN-002",
                previous_status="DRAFT", next_status="CANCELLED",
                changed_at="2027-01-01", changed_by="HR-001",
            )

    def test_rejects_broken_status_chain(self):
        first = append_recruitment_status_event(
            EMPTY_HISTORY, event_id="EVT-001", opening_id="OPEN-001",
            previous_status="DRAFT", next_status="OPEN",
            changed_at="2027-01-01", changed_by="HR-001",
            approval_reference="APPROVAL-1",
        )
        with self.assertRaisesRegex(RecruitmentHistoryError, "previous_status"):
            append_recruitment_status_event(
                first, event_id="EVT-002", opening_id="OPEN-001",
                previous_status="DRAFT", next_status="CANCELLED",
                changed_at="2027-01-02", changed_by="HR-001",
            )

    def test_rejects_timestamp_regression(self):
        first = append_recruitment_status_event(
            EMPTY_HISTORY, event_id="EVT-001", opening_id="OPEN-001",
            previous_status="DRAFT", next_status="OPEN",
            changed_at="2027-01-02", changed_by="HR-001",
            approval_reference="APPROVAL-1",
        )
        with self.assertRaisesRegex(RecruitmentHistoryError, "timestamps"):
            append_recruitment_status_event(
                first, event_id="EVT-002", opening_id="OPEN-001",
                previous_status="OPEN", next_status="PAUSED",
                changed_at="2027-01-01", changed_by="HR-001",
            )

    def test_open_transition_requires_approval_reference(self):
        with self.assertRaisesRegex(RecruitmentHistoryError, "requires approval_reference"):
            append_recruitment_status_event(
                EMPTY_HISTORY, event_id="EVT-001", opening_id="OPEN-001",
                previous_status="DRAFT", next_status="OPEN",
                changed_at="2027-01-01", changed_by="HR-001",
            )

    def test_rejects_history_that_does_not_match_openings_register(self):
        history = append_recruitment_status_event(
            EMPTY_HISTORY, event_id="EVT-001", opening_id="OPEN-001",
            previous_status="DRAFT", next_status="CANCELLED",
            changed_at="2027-01-01", changed_by="HR-001",
        )
        with self.assertRaisesRegex(RecruitmentHistoryError, "does not match"):
            validate_recruitment_status_history(history, openings_csv=opening_csv("DRAFT"))

    def test_rejects_history_for_missing_opening(self):
        history = append_recruitment_status_event(
            EMPTY_HISTORY, event_id="EVT-001", opening_id="OPEN-001",
            previous_status="DRAFT", next_status="CANCELLED",
            changed_at="2027-01-01", changed_by="HR-001",
        )
        empty = ",".join(OPENINGS_FIELDS) + "\n"
        with self.assertRaisesRegex(RecruitmentHistoryError, "missing from"):
            validate_recruitment_status_history(history, openings_csv=empty)

    def test_builds_opening_and_history_updates_together(self):
        proposed = build_recruitment_status_update(
            opening_csv(),
            EMPTY_HISTORY,
            event_id="EVT-001",
            opening_id="OPEN-001",
            next_status="CANCELLED",
            updated_at="2027-01-01",
            changed_by="HR-001",
            decision_note="Cancelled",
        )
        self.assertEqual(set(proposed), {OPENINGS_PATH, OPENING_HISTORY_PATH})
        opening = next(csv.DictReader(io.StringIO(proposed[OPENINGS_PATH])))
        event = next(csv.DictReader(io.StringIO(proposed[OPENING_HISTORY_PATH])))
        self.assertEqual(opening["status"], "CANCELLED")
        self.assertEqual(event["next_status"], "CANCELLED")


if __name__ == "__main__":
    unittest.main()
