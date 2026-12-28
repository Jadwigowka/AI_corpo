import unittest

from agent_manager_v2.workspace import AgentManagerWorkspace


class PositionOrderingTests(unittest.TestCase):
    def test_positions_are_sorted_from_senior_to_junior(self):
        roles = [
            "Worker",
            "Assistant",
            "Mid Level Executive",
            "Chief Executive Officer (AI role)",
            "High Level Executive",
            "Chair of the Board of Directors",
            "Low Level Executive",
        ]
        ordered = sorted(roles, key=AgentManagerWorkspace._position_sort_key)
        self.assertEqual(
            ordered,
            [
                "Chief Executive Officer (AI role)",
                "Chair of the Board of Directors",
                "High Level Executive",
                "Mid Level Executive",
                "Assistant",
                "Low Level Executive",
                "Worker",
            ],
        )



class ReportingHierarchyTests(unittest.TestCase):
    def test_technical_team_is_nested_under_ceo_from_existing_hr_chain(self):
        hr_records = {
            "CEO-001": {
                "role": "Chief Executive Officer (AI role)",
                "department": "Executive",
                "_organization_id": "AI-CORPO-000",
            },
            "CAND-006": {
                "role": "Technical Team Manager (temporary)",
                "department": "Technical",
                "manager_id": "CEO-001",
                "_organization_id": "AI-CORPO-000",
            },
        }
        agents = [
            {"agent_id": "GPT-6-CEO-001", "hr_employee_id": "CEO-001"},
            {"agent_id": "GPT-6-CAND-006", "hr_employee_id": "CAND-006"},
        ]

        parent = AgentManagerWorkspace._team_reporting_parent(
            "AI-CORPO-000", "Technical", hr_records, agents
        )

        self.assertEqual(parent, "GPT-6-CEO-001")

    def test_unrelated_team_is_not_moved_under_ceo(self):
        hr_records = {
            "CEO-001": {
                "role": "Chief Executive Officer (AI role)",
                "department": "Executive",
                "_organization_id": "AI-CORPO-000",
            },
        }
        parent = AgentManagerWorkspace._team_reporting_parent(
            "AI-CORPO-000", "Marketing", hr_records, []
        )
        self.assertIsNone(parent)

if __name__ == "__main__":
    unittest.main()
