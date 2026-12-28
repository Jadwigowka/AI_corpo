from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from simulator.companies import CompanySimulator
from simulator.engine import SimulationEngine, SimulationError


class CompanySimulatorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "core").mkdir()
        (self.root / "core/WORLD_CONFIG.json").write_text(json.dumps({
            "world_id": "AI-SOCIETY-COMPANY-TEST",
            "name": "Company Test World",
            "runtime_status": "STOPPED",
            "simulation_time": "2026-01-01T00:00:00Z",
        }), encoding="utf-8")
        self.engine = SimulationEngine(
            self.root,
            self.root / "sandbox/company.sqlite3",
            sandbox=True,
        )
        self.engine.create_entity("org-ACME-001", "organization", {
            "organization_id": "ACME-001",
            "name": "Acme Test Company",
            "type": "CORPORATION",
            "status": "EXISTING",
            "agents_enabled": "true",
            "financial_operations_enabled": "false",
        }, status="EXISTING")
        self.engine.create_entity("agent-AGENT-001", "person", {
            "agent_id": "AGENT-001",
            "runtime_status": "verified",
        }, status="REGISTERED")
        self.engine.create_entity("employment-ACME-001-AGENT-001", "employment", {
            "employee_id": "AGENT-001",
            "employment_status": "active_working_assignment",
            "department": "Technical",
            "role": "Programmer",
        }, status="active_working_assignment")
        self.engine.create_entity("agent-AGENT-002", "person", {
            "agent_id": "AGENT-002",
            "runtime_status": "not_verified",
        }, status="REGISTERED")
        self.engine.create_entity("employment-ACME-001-AGENT-002", "employment", {
            "employee_id": "AGENT-002",
            "employment_status": "active_working_assignment",
            "department": "HR",
            "role": "HR Manager",
        }, status="active_working_assignment")
        self.company = CompanySimulator(self.engine)

    def tearDown(self):
        self.temp.cleanup()

    def create_item(self):
        return self.company.create_work_item(
            "ACME-001",
            "Prepare company onboarding",
            "Prepare a checklist for new employees and review its steps.",
            "HR",
            priority="HIGH",
            due_at="2026-01-03T00:00:00Z",
        )

    def test_company_work_item_full_lifecycle_is_replayable(self):
        item = self.create_item()
        self.assertEqual(item["status"], "OPEN")
        self.company.assign_work_item(item["work_item_id"], "AGENT-001")
        self.assertEqual(
            self.company.start_work_item(item["work_item_id"], actor_id="AGENT-001")["status"],
            "IN_PROGRESS",
        )
        submitted = self.company.submit_work_item(
            item["work_item_id"],
            "AGENT-001",
            "The onboarding checklist was prepared and reviewed.",
        )
        self.assertEqual(submitted["status"], "SUBMITTED_FOR_REVIEW")
        accepted = self.company.review_work_item(item["work_item_id"], "ACCEPTED")
        self.assertEqual(accepted["status"], "ACCEPTED")
        replayed = SimulationEngine(
            self.root,
            self.root / "sandbox/company.sqlite3",
            sandbox=True,
        )
        reloaded = CompanySimulator(replayed).list_work_items()[0]
        self.assertEqual(reloaded["status"], "ACCEPTED")
        self.assertEqual(reloaded["assignee_id"], "AGENT-001")
        self.assertEqual(len(reloaded["history"]), 5)

    def test_unverified_agent_can_be_assigned_but_cannot_start(self):
        item = self.create_item()
        self.company.assign_work_item(item["work_item_id"], "AGENT-002")
        with self.assertRaisesRegex(SimulationError, "runtime_status=not_verified"):
            self.company.start_work_item(item["work_item_id"])
        self.assertEqual(self.company.list_work_items()[0]["status"], "ASSIGNED")

    def test_pending_employee_cannot_be_assigned(self):
        self.engine.create_entity("agent-AGENT-003", "person", {
            "agent_id": "AGENT-003",
            "runtime_status": "verified",
        }, status="REGISTERED")
        self.engine.create_entity("employment-ACME-001-AGENT-003", "employment", {
            "employee_id": "AGENT-003",
            "employment_status": "accepted_pending_start",
            "department": "Technical",
        }, status="accepted_pending_start")
        item = self.create_item()
        with self.assertRaisesRegex(SimulationError, "employment is not active"):
            self.company.assign_work_item(item["work_item_id"], "AGENT-003")

    def test_assignee_cannot_be_replaced_after_work_starts(self):
        item = self.create_item()
        self.company.assign_work_item(item["work_item_id"], "AGENT-001")
        self.company.start_work_item(item["work_item_id"])
        with self.assertRaisesRegex(SimulationError, "Only open, failed or revision-requested"):
            self.company.assign_work_item(item["work_item_id"], "AGENT-002")

    def test_another_agent_cannot_complete_assigned_work(self):
        item = self.create_item()
        self.company.assign_work_item(item["work_item_id"], "AGENT-001")
        self.company.start_work_item(item["work_item_id"])
        with self.assertRaisesRegex(SimulationError, "Only the assigned agent"):
            self.company.complete_work_item(
                item["work_item_id"],
                "AGENT-002",
                "This should not be accepted as completion.",
            )

    def test_changes_requested_can_be_reworked_and_resubmitted(self):
        item = self.create_item()
        self.company.assign_work_item(item["work_item_id"], "AGENT-001")
        self.company.start_work_item(item["work_item_id"])
        self.company.submit_work_item(
            item["work_item_id"],
            "AGENT-001",
            "Initial draft is ready for owner review.",
        )
        revised = self.company.review_work_item(
            item["work_item_id"],
            "CHANGES_REQUESTED",
            "Add a section about account security.",
        )
        self.assertEqual(revised["status"], "CHANGES_REQUESTED")
        self.company.start_work_item(item["work_item_id"])
        self.company.submit_work_item(
            item["work_item_id"],
            "AGENT-001",
            "Revised result includes the requested account security section.",
        )
        accepted = self.company.review_work_item(item["work_item_id"], "ACCEPTED")
        self.assertEqual(accepted["status"], "ACCEPTED")

    def test_failed_execution_can_be_reassigned_and_retried(self):
        item = self.create_item()
        self.company.assign_work_item(item["work_item_id"], "AGENT-001")
        self.company.start_work_item(item["work_item_id"])
        failed = self.company.fail_work_item(
            item["work_item_id"],
            "AGENT-001",
            "Provider request failed.",
        )
        self.assertEqual(failed["status"], "FAILED")
        self.company.assign_work_item(item["work_item_id"], "AGENT-001")
        self.assertEqual(self.company.start_work_item(item["work_item_id"])["status"], "IN_PROGRESS")

    def test_company_report_summarizes_workforce_and_work_items(self):
        item = self.create_item()
        self.company.assign_work_item(item["work_item_id"], "AGENT-001")
        report = self.company.report()
        company = report["organizations"][0]
        self.assertEqual(company["organization_id"], "ACME-001")
        self.assertEqual(company["employees_total"], 2)
        self.assertEqual(company["employees_active"], 2)
        self.assertEqual(company["employees_runtime_ready"], 1)
        self.assertEqual(company["work_items_by_status"], {"ASSIGNED": 1})
        self.assertFalse(company["financial_operations_enabled"])

    def test_daily_cycle_advances_time_and_records_one_report_per_day(self):
        first = self.company.run_days(1)
        self.assertEqual(first["days_run"], 1)
        self.assertEqual(
            self.engine.simulation_time,
            datetime(2026, 1, 2, 0, 0, tzinfo=timezone.utc),
        )
        self.assertEqual(len(self.company._project_work_state()["daily_cycles"]), 1)
        second = self.company.run_days(2)
        self.assertEqual(second["days_run"], 2)
        self.assertEqual(len(self.company._project_work_state()["daily_cycles"]), 3)
        self.assertEqual(second["daily_cycles"][-1]["date"], "2026-01-04")

    def test_company_module_rejects_live_world_engine(self):
        live = SimulationEngine(self.root, self.root / "live.sqlite3", sandbox=False)
        with self.assertRaisesRegex(SimulationError, "isolated sandbox"):
            CompanySimulator(live)

    def test_world_configuration_stays_stopped_after_sandbox_cycles(self):
        self.company.run_days(1)
        config = json.loads((self.root / "core/WORLD_CONFIG.json").read_text(encoding="utf-8"))
        self.assertEqual(config["runtime_status"], "STOPPED")
        self.assertFalse(config.get("financial_operations_enabled", False))


if __name__ == "__main__":
    unittest.main()
