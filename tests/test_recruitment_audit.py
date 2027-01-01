import unittest

from agent_manager_v2.recruitment_audit import build_recruitment_audit


OPENINGS = """opening_id,organization_id,position_id,position_title_snapshot,status,opened_at,closes_at,approved_by,approval_reference,max_applications,source_reference
open-1,ACME,dev,Developer,OPEN,2027-01-01,,,approval-1,2,
"""
APPLICATIONS = """application_id,agent_id,organization_id,opening_id,position_id,position_title_snapshot,submitted_at,status,status_updated_at,applicant_note,decision_by,decision_note,offer_reference,expires_at,source_reference
app-1,agent-1,ACME,open-1,dev,Developer,2027-01-01,SUBMITTED,,,,,,,
app-2,agent-2,ACME,open-1,dev,Developer,2027-01-01,UNDER_REVIEW,,,,,,,
"""


class RecruitmentAuditTests(unittest.TestCase):
    def setUp(self):
        self.files = {
            "society/applications/RECRUITMENT_OPENINGS.csv": OPENINGS,
            "society/applications/APPLICATIONS.csv": APPLICATIONS,
            "organizations/corporations/ACME/HR/stanowiska.csv":
                """position_id,title\ndev,Developer\n""",
        }

    def test_reports_application_count_and_position_match(self):
        report = build_recruitment_audit(self.files)
        self.assertEqual(report.total_applications, 2)
        self.assertEqual(len(report.rows), 1)
        self.assertEqual(report.rows[0].application_count, 2)
        self.assertTrue(report.rows[0].position_found)
        self.assertTrue(any("limit reached" in item for item in report.warnings))

    def test_missing_position_is_reported_without_mutation(self):
        before = dict(self.files)
        del self.files["organizations/corporations/ACME/HR/stanowiska.csv"]
        report = build_recruitment_audit(self.files)
        self.assertFalse(report.rows[0].position_found)
        self.assertTrue(any("not found in HR" in item for item in report.warnings))
        self.assertEqual(self.files, {key: value for key, value in before.items()
                                     if key != "organizations/corporations/ACME/HR/stanowiska.csv"})

    def test_reports_application_from_another_organization(self):
        self.files["society/applications/APPLICATIONS.csv"] += (
            "app-3,agent-3,OTHER,open-1,dev,Developer,2027-01-01,SUBMITTED,,,,,,,\\n"
        )
        report = build_recruitment_audit(self.files)
        self.assertEqual(report.rows[0].application_count, 3)
        self.assertTrue(any(
            "app-3" in warning and "does not match opening" in warning
            for warning in report.warnings
        ))

    def test_rejects_duplicate_opening_ids(self):
        self.files["society/applications/RECRUITMENT_OPENINGS.csv"] += (
            "open-1,ACME,dev,Developer,OPEN,2027-01-01,,,approval-2,3,\n"
        )
        with self.assertRaisesRegex(ValueError, "duplicate opening_id"):
            build_recruitment_audit(self.files)

    def test_rejects_invalid_limit(self):
        self.files["society/applications/RECRUITMENT_OPENINGS.csv"] = OPENINGS.replace(",2,", ",0,")
        with self.assertRaisesRegex(ValueError, "must be positive"):
            build_recruitment_audit(self.files)


if ( __name__ == "__main__"):
    unittest.main()
