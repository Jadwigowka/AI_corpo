import unittest
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory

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
    def test_department_is_nested_under_any_verified_manager(self):
        hr_records = {
            "DIRECTOR-001": {
                "role": "Operations Director",
                "department": "Executive",
                "manager_id": "BOARD-001",
                "_organization_id": "CORP-777",
            },
            "LEAD-009": {
                "role": "Engineering Team Lead",
                "department": "Engineering",
                "manager_id": "DIRECTOR-001",
                "_organization_id": "CORP-777",
            },
            "DEV-010": {
                "role": "Developer",
                "department": "Engineering",
                "manager_id": "LEAD-009",
                "_organization_id": "CORP-777",
            },
        }
        agents = [
            {"agent_id": "AGENT-DIRECTOR", "hr_employee_id": "DIRECTOR-001"},
            {"agent_id": "AGENT-LEAD", "hr_employee_id": "LEAD-009"},
        ]

        parent = AgentManagerWorkspace._department_reporting_parent(
            "CORP-777", "Engineering", hr_records, agents
        )

        self.assertEqual(parent, "AGENT-DIRECTOR")

    def test_department_with_ambiguous_heads_is_not_nested(self):
        hr_records = {
            "DIRECTOR-001": {
                "role": "Operations Director",
                "department": "Executive",
                "_organization_id": "CORP-777",
            },
            "DIRECTOR-002": {
                "role": "Finance Director",
                "department": "Executive",
                "_organization_id": "CORP-777",
            },
            "LEAD-009": {
                "role": "Engineering Team Lead",
                "department": "Engineering",
                "manager_id": "DIRECTOR-001",
                "_organization_id": "CORP-777",
            },
            "LEAD-010": {
                "role": "Engineering Operations Lead",
                "department": "Engineering",
                "manager_id": "DIRECTOR-002",
                "_organization_id": "CORP-777",
            },
        }

        parent = AgentManagerWorkspace._department_reporting_parent(
            "CORP-777", "Engineering", hr_records, []
        )

        self.assertIsNone(parent)

    def test_missing_department_does_not_create_reporting_parent(self):
        parent = AgentManagerWorkspace._department_reporting_parent(
            "CORP-777", "Marketing", {}, []
        )
        self.assertIsNone(parent)


class FakeTree:
    def __init__(self):
        self.nodes = {}
        self.roots = []
        self.selected = []

    def selection(self):
        return list(self.selected)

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



class WorkspaceHierarchyIntegrationTests(unittest.TestCase):
    def test_ceo_department_and_direct_reports_are_visible_and_nested(self):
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
                    "agent_id": "GPT-6-HR-001",
                    "hr_employee_id": "GPT-6-HR-001",
                    "current_organization_id": "AI-CORPO-000",
                    "employment_status": "active_working_assignment",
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
                {
                    "agent_id": "GPT-6-CAND-007",
                    "hr_employee_id": "CAND-007",
                    "pending_organization_id": "AI-CORPO-000",
                    "employment_status": "accepted_pending_start",
                },
                {
                    "agent_id": "GPT-6-CAND-005",
                    "hr_employee_id": "CAND-005",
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
                "GPT-6-HR-001": {
                    "role": "HR Manager (working assignment)",
                    "department": "HR",
                    "manager_id": "CEO-001",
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
                "CAND-007": {
                    "role": "Technical Team Manager (temporary)",
                    "department": "Technical",
                    "manager_id": "CEO-001",
                    "_organization_id": "AI-CORPO-000",
                },
                "CAND-005": {
                    "role": "Programmer",
                    "department": "Technical",
                    "manager_id": "CAND-007",
                    "_organization_id": "AI-CORPO-000",
                },
            },
            organizations={"AI-CORPO-000": {"name": "AI_corpo"}},
            launchable_agents=[],
            ok=True,
        )
        workspace.tree = FakeTree()
        workspace.registry_summary = SimpleNamespace(set=lambda _value: None)
        workspace.root_path = Path(".")
        workspace.domain_admin_policy = None
        workspace.domain_admin_actor = SimpleNamespace(organization_id="GLOBAL")
        workspace.activity = {}
        workspace.assignments = SimpleNamespace(
            resolve=lambda _agent_id, _department: {
                "provider": "openrouter",
                "model": "test-model",
            }
        )

        with patch("agent_manager_v2.workspace.authorize_audited_read"):
            workspace._refresh()

        ceo_role = "org::AI-CORPO-000::team::Executive::role::Chief Executive Officer (AI role)::manager::Board"
        hr_department = "org::AI-CORPO-000::team::HR"
        hr_role = "org::AI-CORPO-000::team::HR::role::HR Manager (working assignment)::manager::CEO-001"
        technical_department = "org::AI-CORPO-000::team::Technical"
        technical_team_1 = f"{technical_department}::team::CAND-006"
        technical_team_2 = f"{technical_department}::team::CAND-007"
        programmer_role_1 = f"{technical_department}::role::Programmer::manager::CAND-006"
        programmer_role_2 = f"{technical_department}::role::Programmer::manager::CAND-007"

        self.assertTrue(workspace.tree.nodes[ceo_role]["open"])
        self.assertEqual(workspace.tree.nodes[hr_department]["parent"], "GPT-6-CEO-001")
        self.assertEqual(workspace.tree.nodes[hr_role]["parent"], hr_department)
        self.assertEqual(workspace.tree.nodes["GPT-6-HR-001"]["parent"], hr_role)
        self.assertNotEqual(workspace.tree.nodes[hr_department]["parent"], technical_department)
        self.assertEqual(workspace.tree.nodes[technical_department]["parent"], "GPT-6-CEO-001")
        self.assertEqual(workspace.tree.nodes[technical_team_1]["parent"], technical_department)
        self.assertEqual(workspace.tree.nodes[technical_team_2]["parent"], technical_department)
        self.assertEqual(workspace.tree.nodes["GPT-6-CAND-006"]["parent"], technical_team_1)
        self.assertEqual(workspace.tree.nodes["GPT-6-CAND-007"]["parent"], technical_team_2)
        self.assertEqual(workspace.tree.nodes[programmer_role_1]["parent"], technical_team_1)
        self.assertEqual(workspace.tree.nodes["GPT-6-CAND-003"]["parent"], programmer_role_1)
        self.assertEqual(workspace.tree.nodes["GPT-6-CAND-004"]["parent"], programmer_role_1)
        self.assertEqual(workspace.tree.nodes[programmer_role_2]["parent"], technical_team_2)
        self.assertEqual(workspace.tree.nodes["GPT-6-CAND-005"]["parent"], programmer_role_2)
        self.assertTrue(workspace.tree.nodes[technical_team_1]["open"])


    def test_org_scoped_registry_view_does_not_render_other_organizations(self):
        from types import SimpleNamespace
        from pathlib import Path
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as temporary_directory:
            workspace = AgentManagerWorkspace.__new__(AgentManagerWorkspace)
            workspace.root_path = Path(temporary_directory)
            workspace.domain_admin_actor = SimpleNamespace(organization_id="ORG-A")
            workspace.domain_admin_policy = None
            workspace.registry_summary = SimpleNamespace(value="", set=lambda value: setattr(workspace.registry_summary, "value", value))
            workspace.report = SimpleNamespace(
                agents=[
                    {"agent_id": "AGENT-A", "hr_employee_id": "HR-A", "current_organization_id": "ORG-A"},
                    {"agent_id": "AGENT-A2", "hr_employee_id": "HR-B", "current_organization_id": "ORG-A"},
                    {"agent_id": "AGENT-B", "hr_employee_id": "HR-B", "current_organization_id": "ORG-B"},
                ],
                hr_records={
                    "HR-A": {"_organization_id": "ORG-A", "department": "Engineering", "role": "Developer"},
                    "HR-B": {"_organization_id": "ORG-B", "department": "Finance", "role": "Analyst"},
                },
                organizations={
                    "ORG-A": {"name": "Organization A"},
                    "ORG-B": {"name": "Organization B"},
                },
                launchable_agents=["AGENT-A", "AGENT-B"],
                ok=True,
            )
            workspace.tree = FakeTree()
            workspace.activity = {}
            workspace.assignments = SimpleNamespace(resolve=lambda _agent_id, _department: {
                "provider": "openrouter", "model": "test-model",
            })
            with patch("agent_manager_v2.workspace.authorize_audited_read"):
                workspace._refresh()

            self.assertTrue(workspace.tree.exists("AGENT-A"))
            self.assertFalse(workspace.tree.exists("AGENT-A2"))
            self.assertFalse(workspace.tree.exists("AGENT-B"))
            self.assertTrue(workspace.tree.exists("org::ORG-A"))
            self.assertFalse(workspace.tree.exists("org::ORG-B"))
            self.assertIn("Organizacja: ORG-A", workspace.registry_summary.value)
            self.assertNotIn("Organization B", workspace.registry_summary.value)

class RegistrySourceRefreshTests(unittest.TestCase):
    def test_registry_signature_changes_when_hr_or_society_file_changes(self):
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            society_dir = root / "society/registry"
            organizations_dir = root / "organizations"
            hr_dir = root / "organizations/corporations/CORP-777/HR"
            society_dir.mkdir(parents=True)
            organizations_dir.mkdir(parents=True)
            hr_dir.mkdir(parents=True)

            (society_dir / "agents.csv").write_text("agent_id\nA-001\n", encoding="utf-8")
            (organizations_dir / "REGISTRY.csv").write_text("organization_id\nCORP-777\n", encoding="utf-8")
            hr_file = hr_dir / "pracownicy.csv"
            hr_file.write_text("employee_id\nHR-001\n", encoding="utf-8")

            workspace = AgentManagerWorkspace.__new__(AgentManagerWorkspace)
            workspace.root_path = root
            first_signature = workspace._registry_source_signature()

            hr_file.write_text("employee_id\nHR-001\nHR-002\n", encoding="utf-8")
            second_signature = workspace._registry_source_signature()

            self.assertNotEqual(first_signature, second_signature)

    def test_new_corporation_hr_file_changes_registry_signature(self):
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            society_dir = root / "society/registry"
            organizations_dir = root / "organizations"
            first_hr_dir = root / "organizations/corporations/CORP-001/HR"
            society_dir.mkdir(parents=True)
            organizations_dir.mkdir(parents=True)
            first_hr_dir.mkdir(parents=True)
            (society_dir / "agents.csv").write_text("agent_id\nA-001\n", encoding="utf-8")
            (organizations_dir / "REGISTRY.csv").write_text("organization_id\nCORP-001\n", encoding="utf-8")
            (first_hr_dir / "pracownicy.csv").write_text("employee_id\nHR-001\n", encoding="utf-8")

            workspace = AgentManagerWorkspace.__new__(AgentManagerWorkspace)
            workspace.root_path = root
            first_signature = workspace._registry_source_signature()

            second_hr_dir = root / "organizations/corporations/CORP-002/HR"
            second_hr_dir.mkdir(parents=True)
            (second_hr_dir / "pracownicy.csv").write_text("employee_id\nHR-002\n", encoding="utf-8")
            second_signature = workspace._registry_source_signature()

            self.assertNotEqual(first_signature, second_signature)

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
            launchable_agents=[],
            ok=True,
        )
        workspace.tree = FakeTree()
        workspace.registry_summary = SimpleNamespace(set=lambda _value: None)
        workspace.root_path = Path(".")
        workspace.domain_admin_policy = None
        workspace.domain_admin_actor = SimpleNamespace(organization_id="GLOBAL")
        workspace.activity = {}
        workspace.assignments = SimpleNamespace(
            resolve=lambda _agent_id, _department: {
                "provider": "openrouter",
                "model": "test-model",
            }
        )

        with patch("agent_manager_v2.workspace.authorize_audited_read"):
            workspace._refresh()

        unemployed_group = "unit::unemployed"
        self.assertEqual(
            workspace.tree.roots,
            ["unit::corporations", unemployed_group, "unit::government"],
        )
        department_node = "unit::unemployed::department::Engineering"
        role_node = f"{department_node}::role::Programmer"
        self.assertEqual(
            workspace.tree.nodes[department_node]["parent"],
            unemployed_group,
        )
        self.assertEqual(workspace.tree.nodes[role_node]["parent"], department_node)
        self.assertEqual(workspace.tree.nodes["UNEMPLOYED-001"]["parent"], role_node)
        self.assertEqual(workspace.tree.get_children(unemployed_group), [department_node])
        self.assertEqual(workspace.tree.get_children(department_node), [role_node])
        self.assertEqual(workspace.tree.get_children(role_node), ["UNEMPLOYED-001"])
        workspace.agents = {"UNEMPLOYED-001": {"employment_status": "unemployed"}}
        workspace.tree.selected = [role_node]
        self.assertEqual(workspace._selected_candidates(), ["UNEMPLOYED-001"])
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


class UnemployedRoleGroupingTests(unittest.TestCase):
    def test_legacy_candidate_fields_are_interpreted_as_department_and_role(self):
        self.assertEqual(
            AgentManagerWorkspace._unemployed_interest({
                "manager_id": "Operations-1",
                "career_interest_department": "Assistant",
            }),
            ("Operations-1", "Assistant"),
        )

    def test_preferred_department_and_role_override_career_interest(self):
        self.assertEqual(
            AgentManagerWorkspace._unemployed_interest({
                "career_interest_department": "Technical",
                "career_interest_role": "Programmer",
                "preferred_department": "Finance",
                "preferred_role": "Analyst",
            }),
            ("Finance", "Analyst"),
        )

    def test_missing_preferences_are_placed_in_explicit_unknown_groups(self):
        self.assertEqual(
            AgentManagerWorkspace._unemployed_interest({}),
            ("Dział nieokreślony", "Stanowisko nieokreślone"),
        )


if __name__ == "__main__":
    unittest.main()
