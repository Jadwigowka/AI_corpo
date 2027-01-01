import csv
import io
import unittest

from agent_manager_v2.domain_commands import (
    OPENING_STATUS_TRANSITIONS,
    OpeningInput,
    create_recruitment_opening,
)
from agent_manager_v2.recruitment_history import (
    RECRUITMENT_HISTORY_FIELDS,
    RecruitmentHistoryError,
    append_recruitment_status_event,
    build_recruitment_opening_creation,
    build_recruitment_status_update,
    validate_new_opening_history,
    validate_recruitment_status_history,
)


EMPTY_OPENINGS = "opening_id,organization_id,position_id,position_title_snapshot,status,opened_at,closes_at,approved_by,approval_reference,max_applications,source_reference\n"
EMPTY_HISTORY = ",".join(RECRUITMENT_HISTORY_FIELDS) + "\n"


class RecruitmentHistoryTests(unittest.TestCase):
    def test_builds_initial_opening_history_atomically(self):
        item = OpeningInput(
            "OPEN-001", "AI-CORPO-000", "POS-001", "Engineer",
            status="OPEN", opened_at="2027-01-01",
            approved_by="HR-001", approval_reference="APPROVAL-001",
        )
        proposed = build_recruitment_opening_creation(
            EMPTY_OPENINGS, EMPTY_HISTORY, item, event_id="EVT-001",
        )
        self.assertEqual(set(proposed), {
            "society/applications/RECRUITMENT_OPENINGS.csv",
            "society/applications/RECRUITMENT_STATUS_HISTORY.csv",
        })
        event = next(csv.DictReader(io.StringIO(proposed["society/applications/RECRUITMENT_STATUS_HISTORY.csv"])))
        self.assertEqual((event["previous_status"], event["next_status"]), ("DRAFT", "OPEN"))
        validate_recruitment_status_history(
            proposed["society/applications/RECRUITMENT_STATUS_HISTORY.csv"],
            openings_csv=proposed["society/applications/RECRUITMENT_OPENINGS.csv"],
        )
        validate_new_opening_history(
            proposed["society/applications/RECRUITMENT_STATUS_HISTORY.csv"],
            openings_csv=proposed["society/applications/RECRUITMENT_OPENINGS.csv"],
            previous_openings_csv=EMPTY_OPENINGS,
        )

    def test_rejects_creation_that_modifies_an_existing_opening(self):
        existing = self.draft_opening()
        changed = existing.replace("Engineer", "Changed title")
        added = changed + "OPEN-002,AI-CORPO-000,POS-002,Designer,DRAFT,,,,,5,\\n"
        with self.assertRaisesRegex(RecruitmentHistoryError, "cannot modify or remove existing"):
            validate_new_opening_history(
                EMPTY_HISTORY, openings_csv=added, previous_openings_csv=existing,
            )

    def test_rejects_creation_of_multiple_openings_in_one_command(self):
        added = (
            self.draft_opening()
            + "OPEN-002,AI-CORPO-000,POS-002,Designer,DRAFT,,,,,5,\\n"
        )
        with self.assertRaisesRegex(RecruitmentHistoryError, "exactly one new opening"):
            validate_new_opening_history(
                EMPTY_HISTORY, openings_csv=added, previous_openings_csv=EMPTY_OPENINGS,
            )

    def test_rejects_new_opening_without_initial_history(self):
        openings = create_recruitment_opening(
            EMPTY_OPENINGS,
            OpeningInput(
                "OPEN-001", "AI-CORPO-000", "POS-001", "Engineer",
                status="OPEN", opened_at="2027-01-01",
                approved_by="HR-001", approval_reference="APPROVAL-001",
            ),
        )
        with self.assertRaisesRegex(RecruitmentHistoryError, "requires an initial status history"):
            validate_new_opening_history(
                EMPTY_HISTORY, openings_csv=openings, previous_openings_csv=EMPTY_OPENINGS,
            )

    def test_draft_opening_creation_does_not_require_history(self):
        item = OpeningInput("OPEN-001", "AI-CORPO-000", "POS-001", "Engineer")
        proposed = build_recruitment_opening_creation(
            EMPTY_OPENINGS, EMPTY_HISTORY, item, event_id="EVT-001",
        )
        self.assertEqual(set(proposed), {"society/applications/RECRUITMENT_OPENINGS.csv"})

    def test_history_uses_domain_command_transition_policy(self):
        from agent_manager_v2 import recruitment_history

        self.assertIs(recruitment_history._ALLOWED_TRANSITIONS, OPENING_STATUS_TRANSITIONS)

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
            previous_status="DRAFT", next_status="OPEN", approval_reference="APPROVAL-001",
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
            previous_status="DRAFT", next_status="OPEN", approval_reference="APPROVAL-001",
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


    def test_rejects_non_iso_timestamp_suffix(self):
        with self.assertRaisesRegex(RecruitmentHistoryError, "valid ISO date or datetime"):
            append_recruitment_status_event(
                EMPTY_HISTORY, event_id="EVT-001", opening_id="OPEN-001",
                previous_status="DRAFT", next_status="CANCELLED",
                changed_at="2027-01-01-not-a-date", changed_by="HR-001",
            )

    def test_compares_timezone_aware_timestamps_in_utc(self):
        first = append_recruitment_status_event(
            EMPTY_HISTORY, event_id="EVT-001", opening_id="OPEN-001",
            previous_status="DRAFT", next_status="OPEN",
            changed_at="2027-01-01T10:00:00+02:00", changed_by="HR-001",
            approval_reference="APPROVAL-001",
        )
        with self.assertRaisesRegex(RecruitmentHistoryError, "must not move backwards"):
            append_recruitment_status_event(
                first, event_id="EVT-002", opening_id="OPEN-001",
                previous_status="OPEN", next_status="PAUSED",
                changed_at="2027-01-01T07:59:59Z", changed_by="HR-001",
            )

    def test_requires_approval_reference_when_opening(self):
        with self.assertRaisesRegex(RecruitmentHistoryError, "approval_reference is required"):
            append_recruitment_status_event(
                EMPTY_HISTORY, event_id="EVT-001", opening_id="OPEN-001",
                previous_status="DRAFT", next_status="OPEN",
                changed_at="2027-01-01", changed_by="HR-001",
            )

    def test_rejects_approval_metadata_mismatch(self):
        openings = create_recruitment_opening(
            EMPTY_OPENINGS,
            OpeningInput(
                "OPEN-001", "AI-CORPO-000", "POS-001", "Engineer",
                status="OPEN", opened_at="2027-01-01",
                approved_by="HR-OTHER", approval_reference="APPROVAL-OTHER",
            ),
        )
        history = append_recruitment_status_event(
            EMPTY_HISTORY, event_id="EVT-001", opening_id="OPEN-001",
            previous_status="DRAFT", next_status="OPEN",
            changed_at="2027-01-01", changed_by="HR-001",
            approval_reference="APPROVAL-001",
        )
        with self.assertRaisesRegex(RecruitmentHistoryError, "approval history"):
            validate_recruitment_status_history(history, openings_csv=openings)

    def test_rejects_history_for_missing_opening(self):
        history = append_recruitment_status_event(
            EMPTY_HISTORY, event_id="EVT-001", opening_id="OPEN-001",
            previous_status="DRAFT", next_status="CANCELLED",
            changed_at="2027-01-01", changed_by="HR-001",
        )
        with self.assertRaisesRegex(RecruitmentHistoryError, "missing from RECRUITMENT_OPENINGS.csv"):
            validate_recruitment_status_history(history, openings_csv=EMPTY_OPENINGS)



class RecruitmentStatusChoicesTests(unittest.TestCase):
    def test_draft_prefers_open_before_cancelled(self):
        from agent_manager_v2.domain_commands import allowed_recruitment_statuses
        self.assertEqual(allowed_recruitment_statuses("DRAFT"), ("OPEN", "CANCELLED"))

    def test_open_prefers_pause_then_close_then_cancel(self):
        from agent_manager_v2.domain_commands import allowed_recruitment_statuses
        self.assertEqual(
            allowed_recruitment_statuses("OPEN"),
            ("PAUSED", "CLOSED", "CANCELLED"),
        )

    def test_paused_prefers_reopen(self):
        from agent_manager_v2.domain_commands import allowed_recruitment_statuses
        self.assertEqual(
            allowed_recruitment_statuses("PAUSED"),
            ("OPEN", "CLOSED", "CANCELLED"),
        )

    def test_terminal_status_has_no_next_choices(self):
        from agent_manager_v2.domain_commands import allowed_recruitment_statuses
        self.assertEqual(allowed_recruitment_statuses("CLOSED"), ())
        self.assertEqual(allowed_recruitment_statuses("CANCELLED"), ())
        self.assertEqual(allowed_recruitment_statuses("UNKNOWN"), ())


if __name__ == "__main__":
    unittest.main()
