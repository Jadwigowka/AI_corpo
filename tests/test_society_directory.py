import unittest
from pathlib import Path

from agent_manager_v2.directory import SocietyDirectory


class SocietyDirectoryIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(__file__).resolve().parents[1]
        cls.directory = SocietyDirectory(cls.root)

    def test_module_inventory_lists_all_major_systems(self):
        import json
        registry = json.loads((self.root / "shared/MODULE_REGISTRY.json").read_text(encoding="utf-8"))
        module_ids = {item["id"] for item in registry["modules"]}
        self.assertTrue({
            "CORE", "GOVERNMENT", "ORGANIZATIONS", "ECONOMY", "BANKING",
            "SOCIETY", "POLITICS", "COMMUNICATION", "PROJECTS", "EVENTS",
            "AUDIT", "AGENT_MANAGER", "PERSONAL_MEMORY", "SHARED_MEMORY"
        }.issubset(module_ids))
        self.assertEqual(registry["runtime_status"], "STOPPED")

    def test_loads_global_agent_and_organization_registers(self):
        self.assertEqual(len(self.directory.list_agents()), 239)
        self.assertEqual(len(self.directory.list_organizations()), 3)

    def test_lists_unemployed_residents(self):
        unemployed = self.directory.list_unemployed()
        self.assertEqual(len(unemployed), 231)
        self.assertTrue(all(agent.is_unemployed for agent in unemployed))

    def test_reads_existing_ai_corpo_hr_records(self):
        employees = self.directory.list_employees("AI-CORPO-000")
        self.assertEqual(len(employees), 8)
        self.assertEqual(len(self.directory.list_positions("AI-CORPO-000")), 124)

    def test_resolves_agent_and_employment_separately(self):
        agent = self.directory.get_agent("GPT-6-HR-001")
        employment = self.directory.get_employment("GPT-6-HR-001")
        self.assertIsNotNone(agent)
        self.assertIsNotNone(employment)
        self.assertEqual(agent.hr_employee_id, employment.employee_id)
        self.assertEqual(employment.organization_id, "AI-CORPO-000")

    def test_resolves_manager_chain(self):
        chain = self.directory.get_manager_chain("CAND-003")
        self.assertEqual([item.employee_id for item in chain], ["CAND-006", "GPT-6-CEO-001"])

    def test_hr_lookup_returns_linked_agent_and_keeps_unemployed_out(self):
        agent = self.directory.get_agent_for_employee("GPT-6-HR-001")
        self.assertIsNotNone(agent)
        self.assertEqual(agent.agent_id, "GPT-6-HR-001")
        self.assertIsNone(self.directory.get_agent_for_employee("CAND-014"))

    def test_inactive_organizations_remain_non_operational(self):
        northstar = self.directory.get_organization("CORP-001")
        self.assertIsNotNone(northstar)
        self.assertFalse(northstar.agents_enabled)
        self.assertFalse(northstar.financial_operations_enabled)

    def test_returns_immutable_domain_records(self):
        agent = self.directory.get_agent("GPT-6-HR-001")
        with self.assertRaises((AttributeError, TypeError)):
            agent.employment_status = "unemployed"

    def test_unknown_entities_return_none_or_empty(self):
        self.assertIsNone(self.directory.get_agent("UNKNOWN"))
        self.assertIsNone(self.directory.get_organization("UNKNOWN"))
        self.assertEqual(self.directory.list_employees("UNKNOWN"), ())
        self.assertEqual(self.directory.list_positions("UNKNOWN"), ())


if __name__ == "__main__":
    unittest.main()
