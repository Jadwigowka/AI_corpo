from __future__ import annotations

import csv
import io
import unittest

from agent_manager_v2.domain_commands import (
    ApplicationInput,
    DomainCommandError,
    OpeningInput,
    create_application,
    create_recruitment_opening,
    update_application_status,
    update_recruitment_status,
    validate_proposed_registries,
)
from agent_manager_v2.domain_validation import APPLICATION_FIELDS, OPENING_FIELDS


def csv_header(fields):
    return ",".join(fields) + "\n"


APP_EMPTY = csv_header(APPLICATION_FIELDS)
OPEN_EMPTY = csv_header(OPENING_FIELDS)


class DomainCommandTests(unittest.TestCase):
    def test_create_draft_opening_without_opening_a_real_recruitment(self):
        result = create_recruitment_opening(
            OPEN_EMPTY,
            OpeningInput("OPEN-001", "AI-CORPO-000", "POS-001", "Engineer"),
        )
        rows = list(csv.DictReader(io.StringIO(result)))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["status"], "DRAFT")
        self.assertEqual(rows[0]["approved_by"], "")

    def test_create_draft_application_without_selected_opening(self):
        item = ApplicationInput(
            "APP-001", "AGENT-001", "AI-CORPO-000", "",
            "POS-001", "Engineer", "DRAFT",
        )
        result = create_application(
            APP_EMPTY, OPEN_EMPTY, item, applicant_employment_status="unemployed",
        )
        row = next(csv.DictReader(io.StringIO(result)))
        self.assertEqual(row["status"], "DRAFT")
        self.assertEqual(row["opening_id"], "")

    def test_opening_cannot_start_open_without_approval(self):
        with self.assertRaises(DomainCommandError):
            create_recruitment_opening(
                OPEN_EMPTY,
                OpeningInput("OPEN-001", "AI-CORPO-000", "POS-001", "Engineer", status="OPEN"),
            )

    def test_opening_requires_approval_to_transition_to_open(self):
        draft = create_recruitment_opening(
            OPEN_EMPTY,
            OpeningInput("OPEN-001", "AI-CORPO-000", "POS-001", "Engineer"),
        )
        opened = update_recruitment_status(
            draft, "OPEN-001", "OPEN", updated_at="2026-12-28",
            approved_by="HR-001", approval_reference="DEC-001",
        )
        row = next(csv.DictReader(io.StringIO(opened)))
        self.assertEqual(row["status"], "OPEN")
        self.assertEqual(row["approval_reference"], "DEC-001")

    def test_recruitment_status_transition_rejects_invalid_date(self):
        draft = create_recruitment_opening(
            OPEN_EMPTY,
            OpeningInput("OPEN-001", "AI-CORPO-000", "POS-001", "Engineer"),
        )
        with self.assertRaisesRegex(DomainCommandError, "updated_at must use"):
            update_recruitment_status(
                draft, "OPEN-001", "CANCELLED", updated_at="not-a-date",
            )

    def test_submitted_application_requires_unemployed_applicant_and_opening(self):
        opened = create_recruitment_opening(
            OPEN_EMPTY,
            OpeningInput(
                "OPEN-001", "AI-CORPO-000", "POS-001", "Engineer",
                status="OPEN", opened_at="2026-12-28",
                approved_by="HR-001", approval_reference="DEC-001",
            ),
        )
        item = ApplicationInput(
            "APP-001", "AGENT-001", "AI-CORPO-000", "OPEN-001",
            "POS-001", "Engineer", "SUBMITTED", submitted_at="2026-12-28",
        )
        with self.assertRaises(DomainCommandError):
            create_application(APP_EMPTY, opened, item, applicant_employment_status="active")
        result = create_application(APP_EMPTY, opened, item, applicant_employment_status="unemployed")
        validate_proposed_registries(result, opened)
        row = next(csv.DictReader(io.StringIO(result)))
        self.assertEqual(row["status"], "SUBMITTED")

    def test_application_limit_is_enforced(self):
        opened = create_recruitment_opening(
            OPEN_EMPTY,
            OpeningInput(
                "OPEN-001", "AI-CORPO-000", "POS-001", "Engineer",
                status="OPEN", opened_at="2026-12-28",
                approved_by="HR-001", approval_reference="DEC-001",
                max_applications="1",
            ),
        )
        first = ApplicationInput(
            "APP-001", "AGENT-001", "AI-CORPO-000", "OPEN-001",
            "POS-001", "Engineer", "SUBMITTED", submitted_at="2026-12-28",
        )
        result = create_application(APP_EMPTY, opened, first, applicant_employment_status="unemployed")
        second = ApplicationInput(
            "APP-002", "AGENT-002", "AI-CORPO-000", "OPEN-001",
            "POS-001", "Engineer", "SUBMITTED", submitted_at="2026-12-28",
        )
        with self.assertRaisesRegex(DomainCommandError, "application limit"):
            create_application(result, opened, second, applicant_employment_status="unemployed")

    def test_application_must_be_within_opening_dates(self):
        opened = create_recruitment_opening(
            OPEN_EMPTY,
            OpeningInput(
                "OPEN-001", "AI-CORPO-000", "POS-001", "Engineer",
                status="OPEN", opened_at="2026-12-28", closes_at="2026-12-30",
                approved_by="HR-001", approval_reference="DEC-001",
            ),
        )
        item = ApplicationInput(
            "APP-001", "AGENT-001", "AI-CORPO-000", "OPEN-001",
            "POS-001", "Engineer", "SUBMITTED", submitted_at="2026-12-31",
        )
        with self.assertRaisesRegex(DomainCommandError, "within the recruitment opening dates"):
            create_application(APP_EMPTY, opened, item, applicant_employment_status="unemployed")

    def test_closing_date_cannot_precede_opening_date(self):
        with self.assertRaisesRegex(DomainCommandError, "cannot precede"):
            create_recruitment_opening(
                OPEN_EMPTY,
                OpeningInput(
                    "OPEN-001", "AI-CORPO-000", "POS-001", "Engineer",
                    status="OPEN", opened_at="2026-12-30", closes_at="2026-12-29",
                    approved_by="HR-001", approval_reference="DEC-001",
                ),
            )

    def test_blocks_hired_until_atomic_hr_workflow(self):
        row = {
            field: "" for field in APPLICATION_FIELDS
        }
        row.update({
            "application_id": "APP-001", "agent_id": "AGENT-001",
            "organization_id": "AI-CORPO-000", "opening_id": "OPEN-001",
            "position_id": "POS-001", "position_title_snapshot": "Engineer",
            "status": "ACCEPTED_PENDING_HR",
        })
        stream = io.StringIO(newline="")
        writer = csv.DictWriter(stream, fieldnames=APPLICATION_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerow(row)
        with self.assertRaises(DomainCommandError):
            update_application_status(
                stream.getvalue(), "APP-001", "HIRED", updated_at="2026-12-28",
            )

    def test_offer_requires_reference_and_expiration(self):
        row = {field: "" for field in APPLICATION_FIELDS}
        row.update({
            "application_id": "APP-001", "agent_id": "AGENT-001",
            "organization_id": "AI-CORPO-000", "opening_id": "OPEN-001",
            "position_id": "POS-001", "position_title_snapshot": "Engineer",
            "status": "UNDER_REVIEW",
        })
        stream = io.StringIO(newline="")
        writer = csv.DictWriter(stream, fieldnames=APPLICATION_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerow(row)
        with self.assertRaises(DomainCommandError):
            update_application_status(
                stream.getvalue(), "APP-001", "OFFERED", updated_at="2026-12-28",
                decision_by="HR-001",
            )

    def test_duplicate_openings_for_same_position_are_rejected(self):
        first = create_recruitment_opening(
            OPEN_EMPTY,
            OpeningInput(
                "OPEN-001", "AI-CORPO-000", "POS-001", "Engineer",
                status="OPEN", opened_at="2026-12-28",
                approved_by="HR-001", approval_reference="DEC-001",
            ),
        )
        with self.assertRaises(DomainCommandError):
            create_recruitment_opening(
                first,
                OpeningInput(
                    "OPEN-002", "AI-CORPO-000", "POS-001", "Engineer",
                    status="OPEN", opened_at="2026-12-28",
                    approved_by="HR-001", approval_reference="DEC-002",
                ),
            )


if __name__ == "__main__":
    unittest.main()
