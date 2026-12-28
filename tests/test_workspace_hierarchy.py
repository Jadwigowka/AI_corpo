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


class FakeTree:
    def __init__(self):
        self.nodes = {}
        self.roots = []

    def get_children(self, parent=""):
        if not parent:
            return list(self.roots)
        return [iid for iid, node in self.nodes.items() if node["parent"] == parent]

    def delete(self, iid):
        self.nodes.pop(iid, None)
        if iid in self.roots:
            self.roots.remove(iid)

    def insert(self, parent, index, iid, text, values, open=False):
        self.nodes[iid] = {"parent": parent, "text": text, "values": values, "open": open}
        if not parent:
            self.roots.append(iid)

    def exists(self, iid):
        return iid in self.nodes

    def move(self, iid, parent, index):
        self.nodes[iid]["parent"] = parent
        if iid in self.roots:
            self.roots.remove(iid)

    def item(self, iid, **kwargs):
        self.nodes[iid].update(kwargs)



    def test_ceo_team_and_direct_reports_are_visible_and_nested(self):
        from types import SimpleNamespace

        workspace = AgentManagerWorkspace.__new__(AgentManagerWorkspace)
        workspace.report = SimpleNamespace(
            agents=[
                {
                    "agent_id": "GPT-6-CEO-001",
                    "hr_employee_id": "CEO-001",
                    "pending_organization_id": "AI-CORPO-000",
                    "employment_status": "role_recorded_launch_unverified",
                },
                {
                    "agent_id": "GPT-6-CAND-006",
                    "hr_employee_id": "CAND-006",
                    "pending_organization_id": "AI-CORPO-000",
                    "employment_status": "accepted_pending_start",
                },
                {
                    "agent_id": "GPT-6-CAND-003",
                    "hr_employee_id": "CAND-003",
                    "pending_organization_id": "AI-CORPO-000",
                    "employment_status": "accepted_pending_start",
                },
                {
                    "agent_id": "GPT-6-CAND-004",
                    "hr_employee_id": "CAND-004",
                    "pending_organization_id": "AI-CORPO-000",
                    "employment_status": "accepted_pending_start",
                },
            ],
            hr_records={
                "CEO-001": {
                    "role": "Chief Executive Officer (AI role)",
                    "department": "Executive",
                    "manager_id": "Board",
                    "_organization_id": "AI-CORPO-000",
                },
                "CAND-006": {
                    "role": "Technical Team Manager (temporary)",
                    "department": "Technical",
                    "manager_id": "CEO-001",
                    "_organization_id": "AI-CORPO-000",
                },
                "CAND-003": {
                    "role": "Programmer",
                    "department": "Technical",
                    "manager_id": "CAND-006",
                    "_organization_id": "AI-CORPO-000",
                },
                "CAND-004": {
                    "role": "Programmer",
                    "department": "Technical",
                    "manager_id": "CAND-006",
                    "_organization_id": "AI-CORPO-000",
                },
            },
            organizations={"AI-CORPO-000": {"name": "AI_corpo"}},
        )
        workspace.tree = FakeTree()
        workspace.activity = {}
        workspace.assignments = SimpleNamespace(
            resolve=lambda _agent_id, _department: {
                "provider": "openrouter",
                "model": "test-model",
            }
        )

        workspace._refresh()

        ceo_role = "org::AI-CORPO-000::team::Executive::role::Chief Executive Officer (AI role)"
        technical_team = "org::AI-CORPO-000::team::Technical"
        manager_role = "org::AI-CORPO-000::team::Technical::role::Technical Team Manager (temporary)"
        programmer_role = "org::AI-CORPO-000::team::Technical::role::Programmer"

        self.assertTrue(workspace.tree.nodes[ceo_role]["open"])
        self.assertEqual(workspace.tree.nodes[technical_team]["parent"], "GPT-6-CEO-001")
        self.assertEqual(workspace.tree.nodes[manager_role]["parent"], technical_team)
        self.assertEqual(workspace.tree.nodes["GPT-6-CAND-006"]["parent"], manager_role)
        self.assertEqual(workspace.tree.nodes[programmer_role]["parent"], "GPT-6-CAND-006")
        self.assertEqual(workspace.tree.nodes["GPT-6-CAND-003"]["parent"], programmer_role)
        self.assertEqual(workspace.tree.nodes["GPT-6-CAND-004"]["parent"], programmer_role)
        self.assertTrue(workspace.tree.nodes[programmer_role]["open"])

class UnemployedPlacementTests(unittest.TestCase):
    def test_unemployed_people_are_individual_rows_at_the_bottom(self):
        from types import SimpleNamespace

        workspace = AgentManagerWorkspace.__new__(AgentManagerWorkspace)
        workspace.report = SimpleNamespace(
            agents=[
                {
                    "agent_id": "EMPLOYED-001",
                    "hr_employee_id": "HR-001",
                    "current_organization_id": "CORP-001",
                    "employment_status": "active",
                    "runtime_status": "stopped",
                },
                {
                    "agent_id": "UNEMPLOYED-001",
                    "hr_employee_id": "",
                    "employment_status": "unemployed",
                    "runtime_status": "stopped",
                    "career_interest_department": "Engineering",
                    "career_interest_role": "Programmer",
                },
            ],
            hr_records={
                "HR-001": {
                    "_organization_id": "CORP-001",
                    "department": "Engineering",
                    "role": "Programmer",
                }
            },
            organizations={"CORP-001": {"name": "Example Corp"}},
        )
        workspace.tree = FakeTree()
        workspace.activity = {}
        workspace.assignments = SimpleNamespace(
            resolve=lambda _agent_id, _department: {
                "provider": "openrouter",
                "model": "test-model",
            }
        )

        workspace._refresh()

        unemployed_group = "unit::unemployed"
        self.assertEqual(
            workspace.tree.roots,
            ["unit::corporations", unemployed_group, "unit::government"],
        )
        self.assertEqual(
            workspace.tree.nodes["UNEMPLOYED-001"]["parent"],
            unemployed_group,
        )
        self.assertEqual(
            workspace.tree.get_children(unemployed_group),
            ["UNEMPLOYED-001"],
        )
        self.assertEqual(workspace.tree.nodes[unemployed_group]["text"], "Bezrobotni")
        self.assertEqual(
            workspace.tree.nodes["unit::government"]["text"],
            "Rząd",
        )
        self.assertEqual(
            workspace.tree.nodes["unit::government::executive::prime-minister"]["text"],
            "Premier — stanowisko nieobsadzone",
        )
        self.assertEqual(
            workspace.tree.nodes["unit::government::executive::prime-minister::cabinet"]["text"],
            "Rada Ministrów",
        )


if __name__ == "__main__":
    unittest.main()
