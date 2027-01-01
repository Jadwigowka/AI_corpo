import csv
import io
import unittest

from agent_manager_v2.application_history import (
    ApplicationHistoryError,
    STATUS_HISTORY_FIELDS,
    append_application_status_event,
    build_application_status_update,
    validate_application_status_history,
)
from agent_manager_v2.domain_validation import APPLICATION_FIELDS


EMPTY_HISTORY = ",".join(STATUS_HISTORY_FIELDS) + "\n"


class ApplicationHistoryTests(unittest.TestCase):
    def test_appends_transition_event(self):
        result = append_application_status_event(
            EMPTY_HISTORY,
            event_id="EVT-001",
            application_id="APP-001",
            previous_status="SUBMITTED",
            next_status="UNDER_REVIEW",
            changed_at="2027-01-01",
            changed_by="HR-001",
            decision_note="Review started",
        )
        rows = list(csv.DictReader(io.StringIO(result)))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["previous_status"], "SUBMITTED")
        self.assertEqual(rows[0]["next_status"], "UNDER_REVIEW")

    def test_rejects_duplicate_event_id(self):
        first = append_application_status_event(
            EMPTY_HISTORY,
            event_id="EVT-001",
            application_id="APP-001",
            previous_status="SUBMITTED",
            next_status="UNDER_REVIEW",
            changed_at="2027-01-01",
            changed_by="HR-001",
        )
        with self.assertRaisesRegex(ApplicationHistoryError, "event_id already exists"):
            append_application_status_event(
                first,
                event_id="EVT-001",
                application_id="APP-001",
                previous_status="UNDER_REVIEW",
                next_status="OFFERED",
                changed_at="2027-01-02",
                changed_by="HR-001",
                offer_reference="OFFER-001",
                expires_at="2027-01-10",
            )

    def test_rejects_broken_status_chain(self):
        first = append_application_status_event(
            EMPTY_HISTORY,
            event_id="EVT-001",
            application_id="APP-001",
            previous_status="SUBMITTED",
            next_status="UNDER_REVIEW",
            changed_at="2027-01-01",
            changed_by="HR-001",
        )
        with self.assertRaisesRegex(ApplicationHistoryError, "does not match"):
            append_application_status_event(
                first,
                event_id="EVT-002",
                application_id="APP-001",
                previous_status="SUBMITTED",
                next_status="DECLINED",
                changed_at="2027-01-02",
                changed_by="HR-001",
            )

    def test_rejects_timestamp_regression(self):
        first = append_application_status_event(
            EMPTY_HISTORY,
            event_id="EVT-001",
            application_id="APP-001",
            previous_status="SUBMITTED",
            next_status="UNDER_REVIEW",
            changed_at="2027-01-02",
            changed_by="HR-001",
        )
        with self.assertRaisesRegex(ApplicationHistoryError, "must not move backwards"):
            append_application_status_event(
                first,
                event_id="EVT-002",
                application_id="APP-001",
                previous_status="UNDER_REVIEW",
                next_status="DECLINED",
                changed_at="2027-01-01",
                changed_by="HR-001",
            )

    def test_offer_requires_reference_and_expiry(self):
        with self.assertRaisesRegex(ApplicationHistoryError, "requires offer_reference"):
            append_application_status_event(
                EMPTY_HISTORY,
                event_id="EVT-001",
                application_id="APP-001",
                previous_status="UNDER_REVIEW",
                next_status="OFFERED",
                changed_at="2027-01-01",
                changed_by="HR-001",
            )

    def test_rejects_invalid_transition(self):
        with self.assertRaises(ApplicationHistoryError):
            append_application_status_event(
                EMPTY_HISTORY,
                event_id="EVT-001",
                application_id="APP-001",
                previous_status="SUBMITTED",
                next_status="HIRED",
                changed_at="2027-01-01",
                changed_by="HR-001",
            )

    def test_builds_application_and_history_updates_together(self):
        row = {field: "" for field in APPLICATION_FIELDS}
        row.update({
            "application_id": "APP-001",
            "agent_id": "AGENT-001",
            "organization_id": "AI-CORPO-000",
            "opening_id": "OPEN-001",
            "position_id": "POS-001",
            "position_title_snapshot": "Engineer",
            "status": "SUBMITTED",
            "status_updated_at": "2027-01-01",
        })
        stream = io.StringIO(newline="")
        writer = csv.DictWriter(stream, fieldnames=APPLICATION_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerow(row)

        proposed = build_application_status_update(
            stream.getvalue(),
            EMPTY_HISTORY,
            event_id="EVT-001",
            application_id="APP-001",
            next_status="UNDER_REVIEW",
            updated_at="2027-01-02",
            changed_by="HR-001",
            decision_note="Review started",
        )
        self.assertEqual(
            set(proposed),
            {
                "society/applications/APPLICATIONS.csv",
                "society/applications/APPLICATION_STATUS_HISTORY.csv",
            },
        )
        updated = next(csv.DictReader(io.StringIO(proposed["society/applications/APPLICATIONS.csv"])))
        event = next(csv.DictReader(io.StringIO(proposed["society/applications/APPLICATION_STATUS_HISTORY.csv"])))
        self.assertEqual(updated["status"], "UNDER_REVIEW")
        self.assertEqual(event["previous_status"], "SUBMITTED")
        self.assertEqual(event["next_status"], "UNDER_REVIEW")


    def test_rejects_history_that_does_not_match_application_register(self):
        applications = (
            "application_id,agent_id,organization_id,opening_id,position_id,"
            "position_title_snapshot,submitted_at,status,status_updated_at,"
            "applicant_note,decision_by,decision_note,offer_reference,expires_at,source_reference\n"
            "APP-001,AGENT-001,AI-CORPO-000,OPEN-001,POS-001,Engineer,"
            "2027-01-01,SUBMITTED,2027-01-01,,,,,,\n"
        )
        history = append_application_status_event(
            EMPTY_HISTORY,
            event_id="EVT-001",
            application_id="APP-001",
            previous_status="SUBMITTED",
            next_status="UNDER_REVIEW",
            changed_at="2027-01-02",
            changed_by="HR-001",
        )
        with self.assertRaisesRegex(ApplicationHistoryError, "does not match APPLICATIONS.csv"):
            validate_application_status_history(history, applications_csv=applications)

    def test_rejects_history_for_missing_application(self):
        applications = (
            "application_id,agent_id,organization_id,opening_id,position_id,"
            "position_title_snapshot,submitted_at,status,status_updated_at,"
            "applicant_note,decision_by,decision_note,offer_reference,expires_at,source_reference\n"
        )
        history = append_application_status_event(
            EMPTY_HISTORY,
            event_id="EVT-001",
            application_id="APP-001",
            previous_status="SUBMITTED",
            next_status="UNDER_REVIEW",
            changed_at="2027-01-02",
            changed_by="HR-001",
        )
        with self.assertRaisesRegex(ApplicationHistoryError, "missing from APPLICATIONS.csv"):
            validate_application_status_history(history, applications_csv=applications)


    def test_accepts_history_when_latest_status_matches_application_register(self):
        applications = (
            "application_id,agent_id,organization_id,opening_id,position_id,"
            "position_title_snapshot,submitted_at,status,status_updated_at,"
            "applicant_note,decision_by,decision_note,offer_reference,expires_at,source_reference\\n"
            "APP-001,AGENT-001,AI-CORPO-000,OPEN-001,POS-001,Engineer,"
            "2027-01-01,UNDER_REVIEW,2027-01-02,,,,,,\\n"
        )
        history = append_application_status_event(
            EMPTY_HISTORY,
            event_id="EVT-001",
            application_id="APP-001",
            previous_status="SUBMITTED",
            next_status="UNDER_REVIEW",
            changed_at="2027-01-02",
            changed_by="HR-001",
        )
        validate_application_status_history(history, applications_csv=applications)

if __name__ == "__main__":
    unittest.main()
