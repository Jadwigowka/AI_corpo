from __future__ import annotations

import csv
import unittest
from pathlib import Path

from agent_manager_v2.registry import RegistryLoader


class CeoIdentityMappingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(__file__).resolve().parents[1]
        with (cls.root / "society/registry/agents.csv").open(
            "r", encoding="utf-8-sig", newline=""
        ) as stream:
            cls.agents = {
                row["agent_id"]: row
                for row in csv.DictReader(stream)
            }
        with (
            cls.root
            / "organizations/corporations/AI-CORPO-000/HR/pracownicy.csv"
        ).open("r", encoding="utf-8-sig", newline="") as stream:
            cls.employees = {
                row["employee_id"]: row
                for row in csv.DictReader(stream)
            }

    def test_ceo_canonical_identity_maps_to_one_hr_record(self):
        agent = self.agents["GPT-6-CEO-001"]
        employee = self.employees["GPT-6-CEO-001"]

        self.assertEqual(agent["hr_employee_id"], "GPT-6-CEO-001")
        self.assertEqual(
            agent["employment_status"],
            employee["employment_status"],
        )
        self.assertEqual(agent["pending_organization_id"], "AI-CORPO-000")
        self.assertEqual(
            employee["verification_status"],
            "identity_reference_mapped_runtime_unverified",
        )
        self.assertEqual(agent["runtime_status"], "not_verified")
        self.assertEqual(employee["employment_status"], "role_recorded_launch_unverified")

    def test_live_reporting_lines_use_the_canonical_ceo_id(self):
        self.assertEqual(
            self.agents["GPT-6-HR-001"]["manager_id"],
            "GPT-6-CEO-001",
        )
        self.assertEqual(
            self.employees["GPT-6-HR-001"]["manager_id"],
            "GPT-6-CEO-001",
        )
        self.assertEqual(
            self.employees["CAND-006"]["manager_id"],
            "GPT-6-CEO-001",
        )
        self.assertEqual(
            self.employees["GPT-6-HR-001"]["employment_status"],
            "active_working_assignment",
        )
        self.assertEqual(
            self.agents["GPT-6-HR-001"]["runtime_status"],
            "not_verified",
        )

    def test_registry_audit_no_longer_reports_missing_ceo_hr_link(self):
        report = RegistryLoader(self.root).load()
        ceo_errors = [
            error for error in report.errors
            if "GPT-6-CEO-001" in error or "CEO-001" in error
        ]
        self.assertEqual(ceo_errors, [])

    def test_runtime_gate_is_not_falsely_promoted_by_id_mapping(self):
        ceo = self.agents["GPT-6-CEO-001"]
        hr_manager = self.agents["GPT-6-HR-001"]

        self.assertNotEqual(ceo["runtime_status"], "verified")
        self.assertNotEqual(hr_manager["runtime_status"], "verified")
        self.assertNotIn("GPT-6-CEO-001", RegistryLoader(self.root).load().launchable_agents)
        self.assertNotIn("GPT-6-HR-001", RegistryLoader(self.root).load().launchable_agents)


if __name__ == "__main__":
    unittest.main()
