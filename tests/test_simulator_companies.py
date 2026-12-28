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


    def test_project_milestone_and_linked_work_item_lifecycle(self):
        project = self.company.create_project(
            "ACME-001",
            "Employee onboarding",
            "Build and validate the onboarding process for new employees.",
        )
        self.assertEqual(project["status"], "IDEA")
        planning = self.company.change_project_status(project["project_id"], "PLANNING")
        self.assertEqual(planning["status"], "PLANNING")
        active = self.company.change_project_status(project["project_id"], "ACTIVE")
        self.assertEqual(active["status"], "ACTIVE")

        milestone = self.company.create_milestone(
            project["project_id"],
            "HR checklist",
            "Prepare and validate the new employee checklist.",
            due_at="2026-01-05T00:00:00Z",
        )
        item = self.company.create_work_item(
            "ACME-001",
            "Prepare onboarding checklist",
            "Write and verify the onboarding checklist for new employees.",
            "HR",
            project_id=project["project_id"],
            milestone_id=milestone["milestone_id"],
        )
        self.assertEqual(item["project_id"], project["project_id"])
        self.assertEqual(item["milestone_id"], milestone["milestone_id"])

        self.company.assign_work_item(item["work_item_id"], "AGENT-001")
        self.company.start_work_item(item["work_item_id"])
        milestone_state = self.company.list_milestones(project["project_id"])[0]
        self.assertEqual(milestone_state["status"], "IN_PROGRESS")
        self.company.submit_work_item(
            item["work_item_id"],
            "AGENT-001",
            "The onboarding checklist was prepared and verified against the requirements.",
        )
        accepted = self.company.review_work_item(item["work_item_id"], "ACCEPTED")
        self.assertEqual(accepted["status"], "ACCEPTED")
        milestone_state = self.company.list_milestones(project["project_id"])[0]
        self.assertEqual(milestone_state["status"], "COMPLETED")
        completed_project = self.company.change_project_status(
            project["project_id"], "COMPLETED"
        )
        self.assertEqual(completed_project["status"], "COMPLETED")

    def test_project_cannot_finish_with_open_milestones(self):
        project = self.company.create_project(
            "ACME-001",
            "Documentation refresh",
            "Update the technical and operational documentation.",
        )
        self.company.change_project_status(project["project_id"], "PLANNING")
        self.company.change_project_status(project["project_id"], "ACTIVE")
        self.company.create_milestone(
            project["project_id"],
            "Technical guide",
            "Update the installation and architecture guide.",
        )
        with self.assertRaisesRegex(SimulationError, "milestones remain open"):
            self.company.change_project_status(project["project_id"], "COMPLETED")

    def test_work_item_project_and_milestone_must_match_organization_and_project(self):
        self.engine.create_entity("org-OTHER-001", "organization", {
            "organization_id": "OTHER-001",
            "name": "Other Company",
            "type": "CORPORATION",
            "status": "EXISTING",
            "agents_enabled": "false",
            "financial_operations_enabled": "false",
        }, status="EXISTING")
        project = self.company.create_project(
            "ACME-001",
            "Internal tool",
            "Design an internal tool for company operations.",
        )
        self.company.change_project_status(project["project_id"], "PLANNING")
        with self.assertRaisesRegex(SimulationError, "same organization"):
            self.company.create_work_item(
                "OTHER-001",
                "Foreign task",
                "This task must not be attached to another company's project.",
                "Operations",
                project_id=project["project_id"],
            )

    def test_blocked_milestone_prevents_linked_work_from_starting(self):
        project = self.company.create_project(
            "ACME-001",
            "Infrastructure",
            "Prepare the internal infrastructure maintenance process.",
        )
        self.company.change_project_status(project["project_id"], "PLANNING")
        milestone = self.company.create_milestone(
            project["project_id"],
            "Security review",
            "Review the infrastructure security checklist.",
        )
        self.company.change_milestone_status(
            milestone["milestone_id"], "BLOCKED", reason="Waiting for review."
        )
        item = self.company.create_work_item(
            "ACME-001",
            "Prepare review checklist",
            "Prepare the checklist needed for the security review.",
            "Technical",
            project_id=project["project_id"],
            milestone_id=milestone["milestone_id"],
        )
        self.company.assign_work_item(item["work_item_id"], "AGENT-001")
        with self.assertRaisesRegex(SimulationError, "milestone is BLOCKED"):
            self.company.start_work_item(item["work_item_id"])



    def test_resource_reservation_consumption_and_release_are_replayable(self):
        resource = self.company.create_resource(
            "ACME-001",
            "Laptop",
            "HARDWARE",
            "pcs",
            quantity=10,
            reorder_level=2,
        )
        self.assertEqual(resource["available"], 10)
        reservation = self.company.reserve_resource(
            resource["resource_id"],
            4,
            reason="Equipment for an internal project.",
        )
        self.assertEqual(reservation["remaining"], 4)
        after_reserve = self.company._get_resource(resource["resource_id"])
        self.assertEqual(after_reserve["available"], 6)
        self.assertEqual(after_reserve["reserved"], 4)

        partial = self.company.consume_resource_reservation(reservation["reservation_id"], 2)
        self.assertEqual(partial["remaining"], 2)
        after_consume = self.company._get_resource(resource["resource_id"])
        self.assertEqual(after_consume["quantity"], 8)
        self.assertEqual(after_consume["reserved"], 2)
        self.assertEqual(after_consume["available"], 6)

        released = self.company.release_resource_reservation(reservation["reservation_id"])
        self.assertEqual(released["remaining"], 0)
        final = self.company._get_resource(resource["resource_id"])
        self.assertEqual(final["quantity"], 8)
        self.assertEqual(final["reserved"], 0)
        self.assertEqual(final["available"], 8)

        replayed = SimulationEngine(
            self.root,
            self.root / "sandbox/company.sqlite3",
            sandbox=True,
        )
        restored = CompanySimulator(replayed)
        self.assertEqual(restored._get_resource(resource["resource_id"])["quantity"], 8)
        self.assertEqual(restored._get_resource(resource["resource_id"])["reserved"], 0)
        self.assertTrue(replayed.audit()["ok"])

    def test_resource_reservations_prevent_overbooking_and_negative_stock(self):
        resource = self.company.create_resource(
            "ACME-001", "License", "SOFTWARE_LICENSE", "seats", quantity=5
        )
        reservation = self.company.reserve_resource(resource["resource_id"], 4)
        with self.assertRaisesRegex(SimulationError, "Insufficient available"):
            self.company.reserve_resource(resource["resource_id"], 2)
        with self.assertRaisesRegex(SimulationError, "below the quantity already reserved"):
            self.company.adjust_resource_stock(resource["resource_id"], -2, "Remove unused stock.")
        self.assertEqual(self.company._get_reservation(reservation["reservation_id"])["remaining"], 4)

    def test_resource_reservation_project_must_belong_to_same_company(self):
        self.engine.create_entity("org-OTHER-001", "organization", {
            "organization_id": "OTHER-001",
            "name": "Other Company",
            "type": "CORPORATION",
            "status": "EXISTING",
            "agents_enabled": "false",
            "financial_operations_enabled": "false",
        }, status="EXISTING")
        project = self.company.create_project(
            "ACME-001", "Infrastructure", "Maintain internal company infrastructure."
        )
        self.company.change_project_status(project["project_id"], "PLANNING")
        resource = self.company.create_resource(
            "OTHER-001", "Server", "HARDWARE", "pcs", quantity=2
        )
        with self.assertRaisesRegex(SimulationError, "same organization"):
            self.company.reserve_resource(
                resource["resource_id"], 1, project_id=project["project_id"]
            )

    def test_resource_report_contains_quantities_but_no_money(self):
        self.company.create_resource(
            "ACME-001", "Storage", "FACILITY", "TB", quantity=12,
            reorder_level=3,
        )
        report = self.company.report()
        company = report["organizations"][0]
        self.assertEqual(company["resources_total"], 1)
        self.assertEqual(company["resource_quantity_available"], 12)
        self.assertFalse(report["financial_operations_performed"])
        self.assertNotIn("resource_value", company)


    def test_product_catalog_requires_completed_project_for_release(self):
        project = self.company.create_project(
            "ACME-001",
            "Internal HR platform",
            "Develop an internal tool for employee onboarding and HR processes.",
        )
        self.company.change_project_status(project["project_id"], "PLANNING")
        self.company.change_project_status(project["project_id"], "ACTIVE")
        product = self.company.create_product(
            "ACME-001",
            "Onboarding Portal",
            "DIGITAL_PRODUCT",
            "Internal portal for onboarding new company employees.",
            project_id=project["project_id"],
        )
        self.company.change_product_status(product["product_id"], "PLANNING")
        self.company.change_product_status(product["product_id"], "DEVELOPMENT")
        self.company.change_product_status(product["product_id"], "PROTOTYPE")
        with self.assertRaisesRegex(SimulationError, "linked project must be completed"):
            self.company.change_product_status(
                product["product_id"],
                "AVAILABLE",
                release_note="Release candidate passed final review.",
            )
        self.company.change_project_status(project["project_id"], "COMPLETED")
        available = self.company.change_product_status(
            product["product_id"],
            "AVAILABLE",
            release_note="Release candidate passed final review and is ready for use.",
        )
        self.assertEqual(available["status"], "AVAILABLE")
        self.assertIn("ready for use", available["release_note"])

    def test_product_catalog_rejects_cross_company_project_link(self):
        self.engine.create_entity("org-OTHER-001", "organization", {
            "organization_id": "OTHER-001",
            "name": "Other Company",
            "type": "CORPORATION",
            "status": "EXISTING",
            "agents_enabled": "false",
            "financial_operations_enabled": "false",
        }, status="EXISTING")
        project = self.company.create_project(
            "ACME-001", "Support service", "Prepare a support service for users."
        )
        with self.assertRaisesRegex(SimulationError, "same organization"):
            self.company.create_product(
                "OTHER-001",
                "Foreign Service",
                "SERVICE",
                "A service incorrectly linked to another company's project.",
                project_id=project["project_id"],
            )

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


    def test_daily_report_detects_overdue_work_stock_alerts_and_blocked_projects(self):
        item = self.company.create_work_item(
            "ACME-001",
            "Urgent release task",
            "Prepare and verify the urgent release checklist.",
            "Technical",
            priority="URGENT",
            due_at="2026-01-01T00:00:00Z",
        )
        self.company.create_resource(
            "ACME-001", "Spare server", "HARDWARE", "pcs", quantity=1, reorder_level=1
        )
        project = self.company.create_project(
            "ACME-001",
            "Blocked integration",
            "Integrate the internal systems and resolve dependencies.",
        )
        self.company.change_project_status(project["project_id"], "PLANNING")
        self.company.change_project_status(project["project_id"], "ACTIVE")
        self.company.change_project_status(
            project["project_id"], "BLOCKED", reason="Waiting for integration access."
        )
        self.company.run_days(1)
        report = self.company.report()
        alert_types = {item["type"] for item in report["alerts"]}
        self.assertIn("TASK_OVERDUE", alert_types)
        self.assertIn("HIGH_PRIORITY_UNASSIGNED", alert_types)
        self.assertIn("RESOURCE_REORDER", alert_types)
        self.assertIn("PROJECT_BLOCKED", alert_types)
        daily_event = next(
            event for event in self.engine.state["domain_events"]
            if event["event_type"] == "company.daily_cycle_recorded"
        )
        self.assertEqual(len(daily_event["payload"]["alerts"]), len(report["alerts"]))
        self.assertEqual(report["totals"]["alerts"], len(report["alerts"]))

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
