import unittest

from agent_manager_v2.recruitment import RecruitmentOpening, validate_submission


class RecruitmentSubmissionTests(unittest.TestCase):
    def opening(self, status):
        return RecruitmentOpening(
            opening_id="OPEN-000001",
            organization_id="AI-CORPO-000",
            position_id="POS-001",
            position_title_snapshot="Assistant",
            status=status,
            opened_at="2026-12-28T00:00:00Z" if status == "OPEN" else "",
            approved_by="CEO-001" if status == "OPEN" else "",
            approval_reference="ISSUE-1" if status == "OPEN" else "",
        )

    def test_unemployed_agent_can_apply_to_open_recruitment(self):
        validate_submission("unemployed", self.opening("OPEN"))

    def test_employed_agent_cannot_submit_external_application(self):
        with self.assertRaises(ValueError):
            validate_submission("active_working_assignment", self.opening("OPEN"))

    def test_closed_recruitment_rejects_submission(self):
        for status in ("DRAFT", "PAUSED", "CLOSED", "CANCELLED"):
            with self.subTest(status=status):
                with self.assertRaises(ValueError):
                    validate_submission("unemployed", self.opening(status))


if __name__ == "__main__":
    unittest.main()
