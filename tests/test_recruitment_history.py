import csv
import io
import unittest

from agent_manager_v2.domain_commands import OpeningInput, create_recruitment_opening
from agent_manager_v2.recruitment_history import (
    RECRUITMENT_HISTORY_FIELDS,
    RecruitmentHistoryError,
    append_recruitment_status_event,
    build_recruitment_status_update,
    validate_recruitment_status_history,
)


EMPTY_OPENINGS = "opening_id,organization_id,position_id,position_title_snapshot,status,opened_at,closes_at,approved_by,approval_reference,max_applications,source_reference\n"
EMPTY_HISTORY = ",".join(RECRUITMENT_HISTORY_FIELDS) + "\n"


class RecruitmentHistoryTests(unittest.TestCase):
    def draft_opening(self):
        return create_recruitment_opening(
            EMPTY_OPENINGS,
            OpeningInput("OPEN-001", "AI-CORPO-000", "POS-001", "Engineer"),
        )

    def test_appends_transition_event(self):
        result = append_recruitment_status_event(
            EMPTY_HISTORY, event_id="EVT-001", opening_id="OPEN-001",
            previous_status="DRAFT", next_status="CANCELLED",
            changed_at="2027-01-01", changed_by="HR-001",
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
        )
        with self.assertRaisesRegex(RecruitmentHistoryError, "does not match"):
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
        )
        with self.assertRaisesRegex(RecruitmentHistoryError, "must not move backwards"):
            append_recruitment_status_event(
                first, event_id="EVT-002", opening_id="OPEN-001",
                previous_status="OPEN", next_status="PAUSED",
                changed_at="2027-01-01", changed_by="HR-001",
            )

    def test_rejects_history_that_does_not_match_openings_register(self):
        opening = self.draft_opening()
        history = append_recruitment_status_event(
            EMPTY_HISTORY, event_id="EVT-001", opening_id="OPEN-001",
            previous_status="DRAFT", next_status="CANCELLED",
            changed_at="2027-01-01", changed_by="HR-001",
        )
        with self.assertRaisesRegex(RecruitmentHistoryError, "does not match"):
            validate_recruitment_status_history(history, openings_csv=opening)

    def test_builds_opening_and_history_updates_together(self):
        proposed = build_recruitment_status_update(
            self.draft_opening(), EMPTY_HISTORY,
            event_id="EVT-001", opening_id="OPEN-001",
            next_status="CANCELLED", updated_at="2027-01-01",
            changed_by="HR-001",
        )
        self.assertEqual(set(proposed), {
            "society/applications/RECRUITMENT_OPENINGS.csv",
            "society/applications/RECRUITMENT_STATUS_HISTORY.csv",
        })
        updated = next(csv.DictReader(io.StringIO(proposed["society/applications/RECRUITMENT_OPENINGS.csv"])))
        event = next(csv.DictReader(io.StringIO(proposed["society/applications/RECRUITMENT_STATUS_HISTORY.csv"])))
        self.assertEqual(updated["status"], "CANCELLED")
        self.assertEqual(event["previous_status"], "DRAFT")
        self.assertEqual(event["next_status"], "CANCELLED")
        validate_recruitment_status_history(
            proposed["society/applications/RECRUITMENT_STATUS_HISTORY.csv"],
            openings_csv=proposed["society/applications/RECRUITMENT_OPENINGS.csv"],
        )


    def test_rejects_invalid_status_transition(self):
        with self.assertRaisesRegex(RecruitmentHistoryError, "not allowed"):
            append_recruitment_status_event(
                EMPTY_HISTORY, event_id="EVT-001", opening_id="OPEN-001",
                previous_status="DRAFT", next_status="CLOSED",
                changed_at="2027-01-01", changed_by="HR-001",
            )

    def test_rejects_history_for_missing_opening(self):
        history = append_recruitment_status_event(
            EMPTY_HISTORY, event_id="EVT-001", opening_id="OPEN-001",
            previous_status="DRAFT", next_status="CANCELLED",
            changed_at="2027-01-01", changed_by="HR-001",
        )
        with self.assertRaisesRegex(RecruitmentHistoryError, "missing from RECRUITMENT_OPENINGS.csv"):
            validate_recruitment_status_history(history, openings_csv=EMPTY_OPENINGS)


if __name__ == "__main__":
    unittest.main()
