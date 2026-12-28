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
            "owner_identity_confirmed_appointment_pending",
        )
        self.assertEqual(agent["runtime_status"], "verified")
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
            "verified",
        )

    def test_registry_audit_no_longer_reports_missing_ceo_hr_link(self):
        report = RegistryLoader(self.root).load()
        ceo_errors = [
            error for error in report.errors
            if "GPT-6-CEO-001" in error or "CEO-001" in error
        ]
        self.assertEqual(ceo_errors, [])

    def test_owner_attestation_confirms_ids_but_preserves_employment_gates(self):
        ceo = self.agents["GPT-6-CEO-001"]
        hr_manager = self.agents["GPT-6-HR-001"]

        self.assertEqual(ceo["runtime_status"], "verified")
        self.assertEqual(hr_manager["runtime_status"], "verified")
        report = RegistryLoader(self.root).load()
        self.assertNotIn("GPT-6-CEO-001", report.launchable_agents)
        self.assertIn("GPT-6-HR-001", report.launchable_agents)
        self.assertTrue(any(
            "active_working_assignment" in reason
            for reason in report.launchability_reasons["GPT-6-CEO-001"]
        ))
        self.assertTrue(any(
            "brak current_organization_id" in reason
            for reason in report.launchability_reasons["GPT-6-CEO-001"]
        ))


if __name__ == "__main__":
    unittest.main()
