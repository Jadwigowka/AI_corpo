import csv
import io
import unittest

from agent_manager_v2.application_history import (
    ApplicationHistoryError,
    STATUS_HISTORY_FIELDS,
    append_application_status_event,
)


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


if __name__ == "__main__":
    unittest.main()
