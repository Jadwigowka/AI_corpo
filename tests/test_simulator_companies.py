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


    def _create_physical_product(self):
        stock = self.company.create_resource(
            "ACME-001",
            "Aluminium sheet",
            "MATERIAL",
            "sheets",
            quantity=50,
            reorder_level=5,
        )
        screws = self.company.create_resource(
            "ACME-001",
            "Screws",
            "MATERIAL",
            "pcs",
            quantity=500,
        )
        product = self.company.create_product(
            "ACME-001",
            "Desktop enclosure",
            "PHYSICAL_PRODUCT",
            "A compact enclosure for a small desktop computer.",
        )
        self.company.change_product_status(product["product_id"], "PLANNING")
        self.company.change_product_status(product["product_id"], "DEVELOPMENT")
        self.company.change_product_status(product["product_id"], "PROTOTYPE")
        recipe = self.company.set_product_recipe(
            product["product_id"],
            [
                {"resource_id": stock["resource_id"], "quantity_per_unit": 2},
                {"resource_id": screws["resource_id"], "quantity_per_unit": 8},
            ],
        )
        return product, stock, screws, recipe

    def test_production_order_reserves_materials_and_increases_finished_stock(self):
        product, sheet, screws, recipe = self._create_physical_product()
        order = self.company.create_production_order(product["product_id"], 3)
        self.assertEqual(order["status"], "RESERVED")
        self.assertEqual(order["recipe_version"], recipe["version"])
        self.assertEqual(len(order["allocations"]), 2)

        self.assertEqual(self.company._get_resource(sheet["resource_id"])["available"], 44)
        self.assertEqual(self.company._get_resource(screws["resource_id"])["available"], 476)
        self.company.start_production_order(order["production_order_id"])
        self.assertEqual(
            self.company._get_production_order(order["production_order_id"])["status"],
            "IN_PROGRESS",
        )
        self.assertEqual(self.company._get_resource(sheet["resource_id"])["reserved"], 6)
        self.assertEqual(self.company._get_resource(sheet["resource_id"])["quantity"], 50)
        self.assertEqual(self.company._get_resource(screws["resource_id"])["reserved"], 24)
        self.assertEqual(self.company._get_resource(screws["resource_id"])["quantity"], 500)

        completed = self.company.complete_production_order(
            order["production_order_id"],
            result_note="Batch inspected and accepted by the production supervisor.",
        )
        self.assertEqual(completed["status"], "COMPLETED")
        self.assertEqual(self.company._get_product(product["product_id"])["stock_quantity"], 3)
        self.assertEqual(self.company._get_resource(sheet["resource_id"])["quantity"], 44)
        self.assertEqual(self.company._get_resource(sheet["resource_id"])["reserved"], 0)
        self.assertEqual(self.company._get_resource(screws["resource_id"])["quantity"], 476)
        self.assertEqual(self.company._get_resource(screws["resource_id"])["reserved"], 0)

        replayed = SimulationEngine(
            self.root,
            self.root / "sandbox/company.sqlite3",
            sandbox=True,
        )
        restored = CompanySimulator(replayed)
        self.assertEqual(restored._get_product(product["product_id"])["stock_quantity"], 3)
        self.assertEqual(
            restored._get_production_order(order["production_order_id"])["status"],
            "COMPLETED",
        )
        self.assertEqual(restored._get_resource(sheet["resource_id"])["quantity"], 44)
        report = restored.report()
        company_report = next(
            row for row in report["organizations"]
            if row["organization_id"] == "ACME-001"
        )
        self.assertEqual(company_report["production_orders_total"], 1)
        self.assertEqual(company_report["production_orders_by_status"], {"COMPLETED": 1})
        self.assertEqual(company_report["production_units_ordered"], 3)
        self.assertEqual(company_report["production_units_completed"], 3)
        self.assertEqual(report["totals"]["production_orders"], 1)
        self.assertTrue(replayed.audit()["ok"])

    def test_production_order_is_atomic_when_one_component_is_insufficient(self):
        product, sheet, screws, _recipe = self._create_physical_product()
        self.company.adjust_resource_stock(
            screws["resource_id"],
            -490,
            "Reserve existing stock outside this production test.",
        )
        before_count = self.engine.store.count()
        with self.assertRaisesRegex(SimulationError, "Insufficient Screws"):
            self.company.create_production_order(product["product_id"], 2)
        self.assertEqual(self.engine.store.count(), before_count)
        self.assertEqual(self.company._get_resource(sheet["resource_id"])["reserved"], 0)
        self.assertEqual(self.company._get_resource(screws["resource_id"])["reserved"], 0)

    def test_active_production_prevents_recipe_changes(self):
        product, sheet, screws, _recipe = self._create_physical_product()
        order = self.company.create_production_order(product["product_id"], 1)
        with self.assertRaisesRegex(SimulationError, "production orders are active"):
            self.company.set_product_recipe(
                product["product_id"],
                [{"resource_id": sheet["resource_id"], "quantity_per_unit": 3}],
            )
        self.company.cancel_production_order(
            order["production_order_id"],
            "Product specification changed before production started.",
        )
        updated_recipe = self.company.set_product_recipe(
            product["product_id"],
            [{"resource_id": sheet["resource_id"], "quantity_per_unit": 3}],
        )
        self.assertEqual(updated_recipe["version"], 2)

    def test_cancelling_production_releases_materials_without_consuming_them(self):
        product, sheet, screws, _recipe = self._create_physical_product()
        order = self.company.create_production_order(product["product_id"], 2)
        self.company.start_production_order(order["production_order_id"])
        cancelled = self.company.cancel_production_order(
            order["production_order_id"],
            "Production cancelled due to a revised design.",
        )
        self.assertEqual(cancelled["status"], "CANCELLED")
        self.assertEqual(self.company._get_resource(sheet["resource_id"])["quantity"], 50)
        self.assertEqual(self.company._get_resource(sheet["resource_id"])["reserved"], 0)
        self.assertEqual(self.company._get_resource(screws["resource_id"])["quantity"], 500)
        self.assertEqual(self.company._get_resource(screws["resource_id"])["reserved"], 0)
        self.assertEqual(self.company._get_product(product["product_id"])["stock_quantity"], 0)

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


    def test_customer_orders_reserve_finished_stock_and_deliver_replayably(self):
        product = self.company.create_product(
            "ACME-001", "Widget", "PHYSICAL_PRODUCT",
            "A physical widget available for customer delivery.",
        )
        self.company.change_product_status(product["product_id"], "PLANNING")
        self.company.change_product_status(product["product_id"], "DEVELOPMENT")
        self.company.change_product_status(product["product_id"], "PROTOTYPE")
        resource = self.company.create_resource("ACME-001", "Widget material", "MATERIAL", "pcs", quantity=6)
        self.company.set_product_recipe(product["product_id"], [
            {"resource_id": resource["resource_id"], "quantity_per_unit": 1},
        ])
        production = self.company.create_production_order(product["product_id"], 6)
        self.company.start_production_order(production["production_order_id"])
        self.company.complete_production_order(production["production_order_id"])
        self.company.change_product_status(
            product["product_id"], "AVAILABLE",
            release_note="Widget is ready for customer orders and delivery.",
        )
        first = self.company.create_customer_order("ACME-001", product["product_id"], 4, "Buyer One")
        second = self.company.create_customer_order("ACME-001", product["product_id"], 3, "Buyer Two")
        self.company.accept_customer_order(first["order_id"])
        with self.assertRaises(SimulationError):
            self.company.accept_customer_order(second["order_id"])
        current = self.company._get_product(product["product_id"])
        self.assertEqual(current["stock_quantity"], 6)
        self.assertEqual(current["stock_reserved"], 4)
        self.company.deliver_customer_order(first["order_id"])
        current = self.company._get_product(product["product_id"])
        self.assertEqual(current["stock_quantity"], 2)
        self.assertEqual(current["stock_reserved"], 0)
        self.assertEqual(self.company._get_customer_order(first["order_id"])["status"], "DELIVERED")
        self.engine.store.verify()
        replayed = SimulationEngine(self.root, self.root / "sandbox/company.sqlite3", sandbox=True)
        replay_company = CompanySimulator(replayed)
        self.assertEqual(replay_company._get_product(product["product_id"])["stock_quantity"], 2)
        self.assertEqual(replay_company._get_customer_order(first["order_id"])["status"], "DELIVERED")

    def test_cancelling_accepted_customer_order_releases_finished_stock(self):
        product = self.company.create_product(
            "ACME-001", "Widget", "PHYSICAL_PRODUCT",
            "A physical widget available for customer delivery.",
        )
        product_id = product["product_id"]
        self.company.change_product_status(product_id, "PLANNING")
        self.company.change_product_status(product_id, "DEVELOPMENT")
        self.company.change_product_status(product_id, "PROTOTYPE")
        resource = self.company.create_resource("ACME-001", "Material", "MATERIAL", "pcs", quantity=5)
        self.company.set_product_recipe(product_id, [
            {"resource_id": resource["resource_id"], "quantity_per_unit": 1},
        ])
        production = self.company.create_production_order(product_id, 5)
        self.company.start_production_order(production["production_order_id"])
        self.company.complete_production_order(production["production_order_id"])
        self.company.change_product_status(
            product_id, "AVAILABLE", release_note="Ready for customer orders as a stock item.",
        )
        order = self.company.create_customer_order("ACME-001", product_id, 3, "Buyer")
        self.company.accept_customer_order(order["order_id"])
        self.company.cancel_customer_order(order["order_id"], "Buyer cancelled the request.")
        current = self.company._get_product(product_id)
        self.assertEqual(current["stock_quantity"], 5)
        self.assertEqual(current["stock_reserved"], 0)
        self.assertEqual(self.company._get_customer_order(order["order_id"])["status"], "CANCELLED")

    def test_skill_gap_report_compares_open_task_requirements_with_verified_profiles_read_only(self):
        item = self.create_item()
        self.engine.state["entities"]["employment-ACME-001-AGENT-001"]["attributes"]["department"] = "HR"
        self.company.set_work_item_required_skills(item["work_item_id"], [
            {"name": "Python", "min_level": 3},
            {"name": "SQL", "min_level": 2},
        ])
        self.company.set_employee_skill_profile("ACME-001", "AGENT-001", [
            {"name": "Python", "level": 4, "verified": True, "evidence": "Reviewed Python project"},
            {"name": "SQL", "level": 1, "verified": True, "evidence": "Reviewed SQL exercise"},
        ])
        self.company.set_employee_skill_profile("ACME-001", "AGENT-002", [
            {"name": "Python", "level": 5, "verified": False, "evidence": ""},
        ])
        sequence_before = self.engine.state["sequence"]
        report = self.company.get_skill_gap_report("ACME-001")
        self.assertEqual(self.engine.state["sequence"], sequence_before)
        self.assertTrue(report["read_only"])
        self.assertEqual(report["open_task_count"], 1)
        skills = {row["skill"]: row for row in report["by_skill"]}
        self.assertEqual(skills["Python"]["qualified_employee_ids"], ["AGENT-001"])
        self.assertEqual(skills["Python"]["unverified_employee_ids"], ["AGENT-002"])
        self.assertEqual(skills["SQL"]["insufficient_level_employees"], [
            {"employee_id": "AGENT-001", "current_level": 1, "required_level": 2},
        ])
        employees = {row["employee_id"]: row for row in report["by_employee"]}
        self.assertEqual(employees["AGENT-001"]["gap_count"], 1)
        self.assertEqual(employees["AGENT-002"]["skill_gaps"][0]["status"], "UNVERIFIED")


    def test_skill_training_recommendations_are_read_only_and_separate_verification_from_training(self):
        item = self.create_item()
        self.engine.state["entities"]["employment-ACME-001-AGENT-001"]["attributes"]["department"] = "HR"
        self.company.set_work_item_required_skills(item["work_item_id"], [
            {"name": "Python", "min_level": 3},
            {"name": "SQL", "min_level": 2},
        ])
        self.company.set_employee_skill_profile("ACME-001", "AGENT-001", [
            {"name": "Python", "level": 4, "verified": True, "evidence": "Reviewed Python project"},
            {"name": "SQL", "level": 1, "verified": True, "evidence": "Reviewed SQL exercise"},
        ])
        self.company.set_employee_skill_profile("ACME-001", "AGENT-002", [
            {"name": "Python", "level": 2, "verified": False, "evidence": ""},
        ])
        sequence_before = self.engine.state["sequence"]
        report = self.company.get_skill_training_recommendations("ACME-001")
        self.assertEqual(self.engine.state["sequence"], sequence_before)
        self.assertTrue(report["read_only"])
        self.assertEqual(report["training_proposals"], 2)
        self.assertEqual(report["verification_proposals"], 1)
        actions = {
            (row["employee_id"], row["skill"]): row["action"]
            for row in report["recommendations"]
        }
        self.assertEqual(actions[("AGENT-001", "SQL")], "PROPOSE_TRAINING")
        self.assertEqual(actions[("AGENT-002", "Python")], "VERIFY_EXISTING_SKILL")
        verification = next(
            row for row in report["recommendations"]
            if row["employee_id"] == "AGENT-002" and row["skill"] == "Python"
        )
        self.assertEqual(verification["suggested_target_level"], 2)
        self.assertTrue(verification["requires_operator_approval"])


    def test_training_evidence_assessment_is_read_only_and_does_not_claim_semantic_validation(self):
        training = self.company.create_employee_training(
            "ACME-001", "AGENT-001", "Python", 2, "Python evidence assessment",
        )
        initial_sequence = self.engine.state["sequence"]
        initial = self.company.get_employee_training_assessment(training["training_id"])
        self.assertEqual(initial["readiness"], "MODULES_INCOMPLETE")
        self.assertEqual(initial["module_progress_percent"], 0)
        self.assertFalse(initial["semantic_quality_assessed"])
        self.assertTrue(initial["review_required"])
        self.assertEqual(self.engine.state["sequence"], initial_sequence)

        self.company.start_employee_training(training["training_id"])
        for module_id in ("python-basics", "python-tests"):
            self.company.complete_employee_training_module(
                training["training_id"], "AGENT-001", module_id,
                f"Detailed evidence for the practical work in {module_id}.",
            )
        progress = self.company.get_employee_training_assessment(training["training_id"])
        self.assertEqual(progress["module_progress_percent"], 100)
        self.assertEqual(progress["readiness"], "FINAL_SUBMISSION_REQUIRED")
        self.assertFalse(progress["final_evidence_present"])

        self.company.submit_employee_training(
            training["training_id"], "AGENT-001",
            "Summary of completed work with references to both exercises.",
        )
        submitted = self.company.get_employee_training_assessment(training["training_id"])
        self.assertEqual(submitted["readiness"], "READY_FOR_HUMAN_REVIEW")
        self.assertTrue(submitted["final_evidence_present"])
        self.assertTrue(all(item["evidence_present"] for item in submitted["modules"]))
        self.assertFalse(submitted["semantic_quality_assessed"])
        self.assertTrue(submitted["assessment_note"])
        
    def test_training_program_catalog_is_read_only_and_returns_curriculum(self):
        sequence_before = self.engine.state["sequence"]
        catalogue = self.company.get_training_program_catalog()
        self.assertTrue(catalogue["read_only"])
        self.assertGreaterEqual(catalogue["program_count"], 4)
        python_program = self.company.get_training_program_catalog("Python")["programs"][0]
        self.assertEqual(python_program["program_id"], "python-foundations")
        self.assertTrue(python_program["modules"])
        self.assertTrue(python_program["modules"][0]["exercise"])
        self.assertTrue(python_program["modules"][0]["acceptance_criteria"])
        python_program["modules"][0]["title"] = "mutated"
        fresh = self.company.get_training_program_catalog("Python")["programs"][0]
        self.assertNotEqual(fresh["modules"][0]["title"], "mutated")
        self.assertEqual(self.engine.state["sequence"], sequence_before)

    def test_skill_training_recommendations_include_matching_program_template(self):
        item = self.create_item()
        self.engine.state["entities"]["employment-ACME-001-AGENT-001"]["attributes"]["department"] = "HR"
        self.company.set_work_item_required_skills(item["work_item_id"], [
            {"name": "Python", "min_level": 2},
        ])
        report = self.company.get_skill_training_recommendations("ACME-001")
        row = next(
            item for item in report["recommendations"]
            if item["employee_id"] == "AGENT-001" and item["skill"] == "Python"
        )
        self.assertEqual(row["training_program"]["program_id"], "python-foundations")
        self.assertEqual(row["training_program"]["modules"][0]["module_id"], "python-basics")

    def test_skill_training_recommendations_do_not_duplicate_active_training(self):
        item = self.create_item()
        self.engine.state["entities"]["employment-ACME-001-AGENT-001"]["attributes"]["department"] = "HR"
        self.company.set_work_item_required_skills(item["work_item_id"], [
            {"name": "SQL", "min_level": 2},
        ])
        self.company.set_employee_skill_profile("ACME-001", "AGENT-001", [
            {"name": "SQL", "level": 1, "verified": True, "evidence": "Reviewed SQL exercise"},
        ])
        training = self.company.create_employee_training(
            "ACME-001", "AGENT-001", "SQL", 2, "SQL fundamentals",
        )
        report = self.company.get_skill_training_recommendations("ACME-001")
        row = next(
            item for item in report["recommendations"]
            if item["employee_id"] == "AGENT-001" and item["skill"] == "SQL"
        )
        self.assertEqual(row["action"], "TRAINING_ALREADY_ACTIVE")
        self.assertEqual(row["active_training_id"], training["training_id"])
        self.assertEqual(row["active_training_status"], "PLANNED")
        self.assertFalse(row["requires_operator_approval"])
        self.assertEqual(report["already_training"], 1)

    def test_finished_stock_recommendations_respect_pipeline_and_material_availability(self):
        product = self.company.create_product(
            "ACME-001", "Precision pump", "PHYSICAL_PRODUCT",
            "A precision pump used to test replenishment planning.",
        )
        for status in ("PLANNING", "DEVELOPMENT", "PROTOTYPE"):
            self.company.change_product_status(product["product_id"], status)
        self.company.change_product_status(
            product["product_id"], "AVAILABLE",
            release_note="Released for finished stock replenishment planning.",
        )
        material = self.company.create_resource(
            "ACME-001", "Pump alloy", "MATERIAL", "kg", quantity=10,
        )
        self.company.set_product_recipe(product["product_id"], [{
            "resource_id": material["resource_id"],
            "quantity_per_unit": 2,
        }])
        with self.assertRaisesRegex(SimulationError, "greater than the reorder point"):
            self.company.set_product_reorder_policy(product["product_id"], 5, 5)

        policy_product = self.company.set_product_reorder_policy(
            product["product_id"], reorder_point=2, target_stock=8,
        )
        self.assertEqual(
            (policy_product["reorder_point"], policy_product["target_stock"]),
            (2, 8),
        )

        recommendation = self.company.production_recommendations("ACME-001")[0]
        self.assertEqual(recommendation["available_stock"], 0)
        self.assertEqual(recommendation["recommended_quantity"], 8)
        self.assertEqual(recommendation["max_producible_quantity"], 5)
        self.assertEqual(recommendation["actionable_quantity"], 5)
        self.assertEqual(recommendation["status"], "PARTIAL_MATERIALS")
        self.assertEqual(recommendation["material_requirements"][0]["shortage_quantity"], 6)
        self.assertTrue(any(
            alert["type"] == "FINISHED_STOCK_REORDER"
            and alert["reference_id"] == product["product_id"]
            for alert in self.company.report()["alerts"]
        ))

        first_order = self.company.create_recommended_production_order(product["product_id"])
        self.assertEqual(first_order["quantity"], 5)
        self.assertEqual(first_order["status"], "RESERVED")
        with self.assertRaisesRegex(SimulationError, "not currently actionable"):
            self.company.create_recommended_production_order(product["product_id"])

        blocked_recommendation = self.company.production_recommendations("ACME-001")[0]
        self.assertEqual(blocked_recommendation["active_production_quantity"], 5)
        self.assertEqual(blocked_recommendation["projected_stock"], 5)
        self.assertEqual(blocked_recommendation["recommended_quantity"], 3)
        self.assertEqual(blocked_recommendation["max_producible_quantity"], 0)
        self.assertEqual(blocked_recommendation["status"], "MATERIAL_SHORTAGE")

        self.company.start_production_order(first_order["production_order_id"])
        self.company.complete_production_order(first_order["production_order_id"])
        self.company.adjust_resource_stock(
            material["resource_id"], 6, "Restock material for the remaining target quantity.",
        )

        ready_recommendation = self.company.production_recommendations("ACME-001")[0]
        self.assertEqual(ready_recommendation["recommended_quantity"], 3)
        self.assertEqual(ready_recommendation["max_producible_quantity"], 3)
        self.assertEqual(ready_recommendation["actionable_quantity"], 3)
        self.assertEqual(ready_recommendation["status"], "READY")

        second_order = self.company.create_recommended_production_order(product["product_id"])
        self.assertEqual(second_order["quantity"], 3)
        self.company.start_production_order(second_order["production_order_id"])
        self.company.complete_production_order(second_order["production_order_id"])

        final_product = self.company._get_product(product["product_id"])
        self.assertEqual(final_product["stock_quantity"], 8)
        final_recommendation = self.company.production_recommendations("ACME-001")[0]
        self.assertEqual(final_recommendation["projected_stock"], 8)
        self.assertEqual(final_recommendation["recommended_quantity"], 0)
        self.assertEqual(final_recommendation["status"], "STOCK_SUFFICIENT")
        self.assertFalse(any(
            alert["type"] == "FINISHED_STOCK_REORDER"
            and alert["reference_id"] == product["product_id"]
            for alert in self.company.report()["alerts"]
        ))

        replay = SimulationEngine(
            self.root, self.root / "sandbox/company.sqlite3", sandbox=True,
        )
        replay_company = CompanySimulator(replay)
        replay_product = replay_company._get_product(product["product_id"])
        self.assertEqual(
            (replay_product["reorder_point"], replay_product["target_stock"], replay_product["stock_quantity"]),
            (2, 8, 8),
        )
        self.assertEqual(
            replay_company.production_recommendations("ACME-001")[0]["status"],
            "STOCK_SUFFICIENT",
        )


    def test_employee_and_department_performance_metrics_are_replayable(self):
        first = self.create_item()
        self.company.assign_work_item(first["work_item_id"], "AGENT-001")
        self.company.start_work_item(first["work_item_id"], actor_id="AGENT-001")
        self.engine.advance_time(hours=2)
        self.company.submit_work_item(
            first["work_item_id"], "AGENT-001",
            "Initial onboarding workflow is submitted for review.",
        )
        self.company.review_work_item(
            first["work_item_id"], "CHANGES_REQUESTED",
            "Add a section describing the escalation process.",
        )
        self.company.start_work_item(first["work_item_id"], actor_id="AGENT-001")
        self.company.submit_work_item(
            first["work_item_id"], "AGENT-001",
            "Revised onboarding workflow includes escalation guidance.",
        )
        self.company.review_work_item(first["work_item_id"], "ACCEPTED")

        second = self.company.create_work_item(
            "ACME-001", "Run regression suite",
            "Run the integration suite and record the results.",
            "Technical", priority="NORMAL",
            due_at="2026-01-03T00:00:00Z",
        )
        self.company.assign_work_item(second["work_item_id"], "AGENT-001")
        self.company.start_work_item(second["work_item_id"], actor_id="AGENT-001")
        self.company.fail_work_item(
            second["work_item_id"], "AGENT-001", "Test environment became unavailable.",
        )

        report = self.company.report()["organizations"][0]
        employee = next(
            item for item in report["employee_performance"]
            if item["employee_id"] == "AGENT-001"
        )
        self.assertEqual(employee["tasks_assigned"], 2)
        self.assertEqual(employee["tasks_accepted"], 1)
        self.assertEqual(employee["tasks_failed"], 1)
        self.assertEqual(employee["failed_attempts"], 1)
        self.assertEqual(employee["rework_requests"], 1)
        self.assertEqual(employee["completed_on_time"], 1)
        self.assertEqual(employee["completed_late"], 0)
        self.assertEqual(employee["average_cycle_hours"], 2.0)

        departments = {
            item["department"]: item for item in report["department_performance"]
        }
        self.assertEqual(departments["HR"]["tasks_accepted"], 1)
        self.assertEqual(departments["HR"]["rework_requests"], 1)
        self.assertEqual(departments["Technical"]["tasks_failed"], 1)
        self.assertEqual(departments["Technical"]["failed_attempts"], 1)

        replay = SimulationEngine(
            self.root, self.root / "sandbox/company.sqlite3", sandbox=True,
        )
        replay_report = CompanySimulator(replay).report()["organizations"][0]
        replay_employee = next(
            item for item in replay_report["employee_performance"]
            if item["employee_id"] == "AGENT-001"
        )
        self.assertEqual(replay_employee["tasks_accepted"], 1)
        self.assertEqual(replay_employee["failed_attempts"], 1)
        self.assertEqual(replay_employee["average_cycle_hours"], 2.0)



    def test_assignee_suggestions_rank_department_and_workload_without_writing(self):
        for employee_id, department in (
            ("AGENT-003", "HR"),
            ("AGENT-004", "HR"),
        ):
            self.engine.create_entity(f"agent-{employee_id}", "person", {
                "agent_id": employee_id,
                "runtime_status": "verified",
                "display_name": employee_id,
            }, status="REGISTERED")
            self.engine.create_entity(f"employment-ACME-001-{employee_id}", "employment", {
                "employee_id": employee_id,
                "employment_status": "active_working_assignment",
                "department": department,
                "role": "HR Specialist",
            }, status="active_working_assignment")

        target = self.create_item()
        workload_item = self.company.create_work_item(
            "ACME-001",
            "Review HR documentation",
            "Review the updated documentation and report any required changes.",
            "HR",
            due_at="2026-01-01T01:00:00Z",
        )
        self.company.assign_work_item(workload_item["work_item_id"], "AGENT-004")
        self.engine.advance_time(hours=2)

        sequence_before = self.engine.state["sequence"]
        suggestions = self.company.suggest_work_item_assignees(target["work_item_id"])
        self.assertEqual(self.engine.state["sequence"], sequence_before)
        self.assertEqual(self.company._get_work_item(target["work_item_id"])["status"], "OPEN")
        self.assertEqual(
            [item["employee_id"] for item in suggestions],
            ["AGENT-003", "AGENT-004", "AGENT-001"],
        )
        self.assertEqual(suggestions[0]["rank"], 1)
        self.assertTrue(suggestions[0]["department_match"])
        self.assertEqual(suggestions[0]["active_workload"], 0)
        self.assertEqual(suggestions[1]["active_workload"], 1)
        self.assertEqual(suggestions[1]["overdue_workload"], 1)
        self.assertFalse(suggestions[2]["department_match"])
        self.assertNotIn("AGENT-002", [item["employee_id"] for item in suggestions])

    def test_assignee_suggestions_require_enabled_company_and_verified_identity(self):
        target = self.create_item()
        self.engine.update_entity("agent-AGENT-001", {
            "runtime_status": "not_verified",
        })
        suggestions = self.company.suggest_work_item_assignees(target["work_item_id"])
        self.assertEqual(suggestions, [])

        self.engine.update_entity("org-ACME-001", {"agents_enabled": "false"})
        self.assertEqual(
            self.company.suggest_work_item_assignees(target["work_item_id"]), [],
        )




    def test_skill_aware_assignee_recommendations_require_verified_competencies(self):
        self.engine.create_entity("agent-AGENT-003", "person", {
            "agent_id": "AGENT-003",
            "runtime_status": "verified",
            "display_name": "HR Specialist",
        }, status="REGISTERED")
        self.engine.create_entity("employment-ACME-001-AGENT-003", "employment", {
            "employee_id": "AGENT-003",
            "employment_status": "active_working_assignment",
            "department": "HR",
            "role": "HR Specialist",
        }, status="active_working_assignment")

        target = self.create_item()
        with self.assertRaisesRegex(SimulationError, "evidence note"):
            self.company.set_employee_skill_profile("ACME-001", "AGENT-001", [{
                "name": "Python", "level": 5, "verified": True,
            }])

        programmer_profile = self.company.set_employee_skill_profile(
            "ACME-001", "AGENT-001", [
                {
                    "name": "Python", "level": 5, "verified": True,
                    "evidence": "Reviewed production Python code and test suite.",
                },
                {
                    "name": "SQL", "level": 3, "verified": True,
                    "evidence": "Validated database schema and query optimization.",
                },
            ],
        )
        self.assertEqual(len(programmer_profile["skills"]), 2)

        hr_profile = self.company.set_employee_skill_profile(
            "ACME-001", "AGENT-003", [
                {
                    "name": "python", "level": 5, "verified": False,
                    "evidence": "",
                },
            ],
        )
        self.assertFalse(hr_profile["skills"][0]["verified"])

        task = self.company.set_work_item_required_skills(
            target["work_item_id"], [
                {"name": "python", "min_level": 4},
                {"name": "SQL", "min_level": 2},
            ],
        )
        self.assertEqual(len(task["required_skills"]), 2)

        sequence_before = self.engine.state["sequence"]
        suggestions = self.company.suggest_work_item_assignees(target["work_item_id"])
        self.assertEqual(self.engine.state["sequence"], sequence_before)
        self.assertEqual(
            [item["employee_id"] for item in suggestions],
            ["AGENT-001", "AGENT-003"],
        )
        programmer = suggestions[0]
        self.assertTrue(programmer["skills_qualified"])
        self.assertEqual(programmer["matched_skill_count"], 2)
        self.assertEqual(programmer["skill_coverage"], 1.0)
        self.assertEqual(programmer["missing_skills"], [])
        self.assertFalse(programmer["department_match"])

        hr_specialist = suggestions[1]
        self.assertFalse(hr_specialist["skills_qualified"])
        self.assertEqual(hr_specialist["matched_skill_count"], 0)
        self.assertEqual(hr_specialist["unverified_skills"], ["python"])
        self.assertEqual(hr_specialist["missing_skills"], ["SQL"])
        self.assertTrue(hr_specialist["department_match"])
        self.assertNotIn("AGENT-002", [item["employee_id"] for item in suggestions])

        replay = SimulationEngine(
            self.root, self.root / "sandbox/company.sqlite3", sandbox=True,
        )
        replay_company = CompanySimulator(replay)
        replay_profile = replay_company.get_employee_skill_profile(
            "ACME-001", "AGENT-001",
        )
        self.assertEqual(len(replay_profile["skills"]), 2)
        replay_task = replay_company._get_work_item(target["work_item_id"])
        self.assertEqual(len(replay_task["required_skills"]), 2)
        replay_suggestions = replay_company.suggest_work_item_assignees(
            target["work_item_id"],
        )
        self.assertTrue(replay_suggestions[0]["skills_qualified"])

        self.company.assign_work_item(target["work_item_id"], "AGENT-001")
        self.company.start_work_item(target["work_item_id"], actor_id="AGENT-001")
        with self.assertRaisesRegex(SimulationError, "only before work starts"):
            self.company.set_work_item_required_skills(
                target["work_item_id"], [{"name": "Python", "min_level": 1}],
            )

    def test_skill_profile_and_task_requirements_validate_duplicates_and_levels(self):
        with self.assertRaisesRegex(SimulationError, "Duplicate employee skill"):
            self.company.set_employee_skill_profile("ACME-001", "AGENT-001", [
                {"name": "Python", "level": 3, "verified": False},
                {"name": " python ", "level": 4, "verified": False},
            ])
        with self.assertRaisesRegex(SimulationError, "integer from 1 to 5"):
            self.company.set_employee_skill_profile("ACME-001", "AGENT-001", [
                {"name": "Python", "level": 6, "verified": False},
            ])
        target = self.create_item()
        with self.assertRaisesRegex(SimulationError, "Duplicate required skill"):
            self.company.set_work_item_required_skills(target["work_item_id"], [
                {"name": "Python", "min_level": 2},
                {"name": "python", "min_level": 3},
            ])
        with self.assertRaisesRegex(SimulationError, "integer from 1 to 5"):
            self.company.set_work_item_required_skills(target["work_item_id"], [
                {"name": "Python", "min_level": 0},
            ])
        self.assertEqual(
            self.company.get_employee_skill_profile("ACME-001", "AGENT-001"),
            None,
        )


    def test_finished_stock_recommendations_respect_pipeline_and_material_availability(self):
        product = self.company.create_product(
            "ACME-001", "Precision pump", "PHYSICAL_PRODUCT",
            "A precision pump used to test replenishment planning.",
        )
        for status in ("PLANNING", "DEVELOPMENT", "PROTOTYPE"):
            self.company.change_product_status(product["product_id"], status)
        self.company.change_product_status(
            product["product_id"], "AVAILABLE",
            release_note="Released for finished stock replenishment planning.",
        )
        material = self.company.create_resource(
            "ACME-001", "Pump alloy", "MATERIAL", "kg", quantity=10,
        )
        self.company.set_product_recipe(product["product_id"], [{
            "resource_id": material["resource_id"],
            "quantity_per_unit": 2,
        }])
        with self.assertRaisesRegex(SimulationError, "greater than the reorder point"):
            self.company.set_product_reorder_policy(product["product_id"], 5, 5)

        policy_product = self.company.set_product_reorder_policy(
            product["product_id"], reorder_point=2, target_stock=8,
        )
        self.assertEqual(
            (policy_product["reorder_point"], policy_product["target_stock"]),
            (2, 8),
        )

        recommendation = self.company.production_recommendations("ACME-001")[0]
        self.assertEqual(recommendation["available_stock"], 0)
        self.assertEqual(recommendation["recommended_quantity"], 8)
        self.assertEqual(recommendation["max_producible_quantity"], 5)
        self.assertEqual(recommendation["actionable_quantity"], 5)
        self.assertEqual(recommendation["status"], "PARTIAL_MATERIALS")
        self.assertEqual(recommendation["material_requirements"][0]["shortage_quantity"], 6)
        self.assertTrue(any(
            alert["type"] == "FINISHED_STOCK_REORDER"
            and alert["reference_id"] == product["product_id"]
            for alert in self.company.report()["alerts"]
        ))

        first_order = self.company.create_recommended_production_order(product["product_id"])
        self.assertEqual(first_order["quantity"], 5)
        self.assertEqual(first_order["status"], "RESERVED")
        with self.assertRaisesRegex(SimulationError, "not currently actionable"):
            self.company.create_recommended_production_order(product["product_id"])

        blocked_recommendation = self.company.production_recommendations("ACME-001")[0]
        self.assertEqual(blocked_recommendation["active_production_quantity"], 5)
        self.assertEqual(blocked_recommendation["projected_stock"], 5)
        self.assertEqual(blocked_recommendation["recommended_quantity"], 3)
        self.assertEqual(blocked_recommendation["max_producible_quantity"], 0)
        self.assertEqual(blocked_recommendation["status"], "MATERIAL_SHORTAGE")

        self.company.start_production_order(first_order["production_order_id"])
        self.company.complete_production_order(first_order["production_order_id"])
        self.company.adjust_resource_stock(
            material["resource_id"], 6, "Restock material for the remaining target quantity.",
        )

        ready_recommendation = self.company.production_recommendations("ACME-001")[0]
        self.assertEqual(ready_recommendation["recommended_quantity"], 3)
        self.assertEqual(ready_recommendation["max_producible_quantity"], 3)
        self.assertEqual(ready_recommendation["actionable_quantity"], 3)
        self.assertEqual(ready_recommendation["status"], "READY")

        second_order = self.company.create_recommended_production_order(product["product_id"])
        self.assertEqual(second_order["quantity"], 3)
        self.company.start_production_order(second_order["production_order_id"])
        self.company.complete_production_order(second_order["production_order_id"])

        final_product = self.company._get_product(product["product_id"])
        self.assertEqual(final_product["stock_quantity"], 8)
        final_recommendation = self.company.production_recommendations("ACME-001")[0]
        self.assertEqual(final_recommendation["projected_stock"], 8)
        self.assertEqual(final_recommendation["recommended_quantity"], 0)
        self.assertEqual(final_recommendation["status"], "STOCK_SUFFICIENT")
        self.assertFalse(any(
            alert["type"] == "FINISHED_STOCK_REORDER"
            and alert["reference_id"] == product["product_id"]
            for alert in self.company.report()["alerts"]
        ))

        replay = SimulationEngine(
            self.root, self.root / "sandbox/company.sqlite3", sandbox=True,
        )
        replay_company = CompanySimulator(replay)
        replay_product = replay_company._get_product(product["product_id"])
        self.assertEqual(
            (replay_product["reorder_point"], replay_product["target_stock"], replay_product["stock_quantity"]),
            (2, 8, 8),
        )
        self.assertEqual(
            replay_company.production_recommendations("ACME-001")[0]["status"],
            "STOCK_SUFFICIENT",
        )


    def test_employee_training_changes_verified_skill_only_after_approval_and_replays(self):
        training = self.company.create_employee_training(
            "ACME-001", "AGENT-001", "Python", 2, "Python fundamentals",
        )
        self.assertEqual(training["status"], "PLANNED")
        self.assertIsNone(self.company.get_employee_skill_profile("ACME-001", "AGENT-001"))

        self.assertEqual(training["program_id"], "python-foundations")
        self.assertEqual(len(training["program_snapshot"]["modules"]), 2)
        self.assertEqual(training["completed_modules"], {})
        self.company.start_employee_training(training["training_id"])
        with self.assertRaisesRegex(SimulationError, "Only the employee"):
            self.company.complete_employee_training_module(
                training["training_id"], "AGENT-002", "python-basics",
                "Evidence submitted by the wrong employee.",
            )
        with self.assertRaisesRegex(SimulationError, "Unknown module"):
            self.company.complete_employee_training_module(
                training["training_id"], "AGENT-001", "not-a-module",
                "Evidence for an unknown module should not be accepted.",
            )
        with self.assertRaisesRegex(SimulationError, "every programme module"):
            self.company.submit_employee_training(
                training["training_id"], "AGENT-001",
                "Completed exercises and passed the practical code review.",
            )
        for module_id in ("python-basics", "python-tests"):
            training = self.company.complete_employee_training_module(
                training["training_id"], "AGENT-001", module_id,
                f"Evidence for completing the {module_id} practical exercise.",
            )
        self.assertEqual(set(training["completed_modules"]), {"python-basics", "python-tests"})
        with self.assertRaisesRegex(SimulationError, "already been completed"):
            self.company.complete_employee_training_module(
                training["training_id"], "AGENT-001", "python-basics",
                "Attempt to submit duplicate module evidence.",
            )
        submitted = self.company.submit_employee_training(
            training["training_id"],
            "AGENT-001",
            "Completed exercises and passed the practical code review.",
        )
        self.assertEqual(submitted["status"], "SUBMITTED_FOR_REVIEW")
        self.assertIsNone(self.company.get_employee_skill_profile("ACME-001", "AGENT-001"))

        criteria = {
            item["criterion_id"]: "MET"
            for item in self.company.get_employee_training_review_checklist(
                training["training_id"],
            )["criteria"]
        }
        reviewed = self.company.review_employee_training(
            training["training_id"],
            "ACCEPTED",
            reviewer_id="OWNER",
            feedback="Evidence checked against the exercise requirements.",
            criterion_results=criteria,
        )
        self.assertEqual(reviewed["training"]["status"], "ACCEPTED")
        skill = reviewed["skill_profile"]["skills"][0]
        self.assertEqual((skill["name"], skill["level"], skill["verified"]), ("Python", 2, True))
        self.assertEqual(skill["source_training_id"], training["training_id"])
        self.assertEqual(skill["training_history"], [training["training_id"]])

        replay = SimulationEngine(
            self.root, self.root / "sandbox/company.sqlite3", sandbox=True,
        )
        replay_company = CompanySimulator(replay)
        replay_training = replay_company.list_employee_trainings()[0]
        replay_profile = replay_company.get_employee_skill_profile("ACME-001", "AGENT-001")
        self.assertEqual(replay_training["status"], "ACCEPTED")
        self.assertEqual(set(replay_training["completed_modules"]), {"python-basics", "python-tests"})
        self.assertEqual(replay_training["program_id"], "python-foundations")
        self.assertEqual(replay_profile["skills"][0]["level"], 2)
        self.assertTrue(replay_profile["skills"][0]["verified"])

    def test_curriculum_training_requires_every_human_criterion_to_be_met_and_replays(self):
        training = self.company.create_employee_training(
            "ACME-001", "AGENT-001", "Python", 2, "Python criterion review",
        )
        self.company.start_employee_training(training["training_id"])
        for module_id in ("python-basics", "python-tests"):
            self.company.complete_employee_training_module(
                training["training_id"], "AGENT-001", module_id,
                f"Evidence for completing {module_id} and its practical exercise.",
            )
        self.company.submit_employee_training(
            training["training_id"], "AGENT-001",
            "Completed the programme exercises and documented the results.",
        )
        checklist = self.company.get_employee_training_review_checklist(training["training_id"])
        self.assertTrue(checklist["requires_criterion_review"])
        self.assertGreater(len(checklist["criteria"]), 0)
        self.assertTrue(checklist["read_only"])
        with self.assertRaisesRegex(SimulationError, "every curriculum acceptance criterion"):
            self.company.review_employee_training(training["training_id"], "ACCEPTED")

        incomplete = {
            item["criterion_id"]: "MET" for item in checklist["criteria"]
        }
        incomplete[checklist["criteria"][0]["criterion_id"]] = "NEEDS_MORE_EVIDENCE"
        with self.assertRaisesRegex(SimulationError, "every criterion is marked MET"):
            self.company.review_employee_training(
                training["training_id"], "ACCEPTED",
                criterion_results=incomplete,
            )

        accepted = self.company.review_employee_training(
            training["training_id"], "ACCEPTED",
            criterion_results={
                item["criterion_id"]: {
                    "status": "MET",
                    "note": "Reviewer inspected the submitted evidence.",
                }
                for item in checklist["criteria"]
            },
        )
        self.assertEqual(accepted["training"]["status"], "ACCEPTED")
        self.assertEqual(
            set(accepted["training"]["review_criteria"]),
            {item["criterion_id"] for item in checklist["criteria"]},
        )

        replay = SimulationEngine(
            self.root, self.root / "sandbox/company.sqlite3", sandbox=True,
        )
        replayed = CompanySimulator(replay).list_employee_trainings()[0]
        self.assertEqual(replayed["review_criteria"], accepted["training"]["review_criteria"])

    def test_rejected_training_does_not_change_skill_profile_and_requires_independent_review(self):
        training = self.company.create_employee_training(
            "ACME-001", "AGENT-001", "SQL", 1, "SQL basics",
        )
        with self.assertRaisesRegex(SimulationError, "Only submitted"):
            self.company.review_employee_training(training["training_id"], "ACCEPTED")
        self.company.start_employee_training(training["training_id"])
        with self.assertRaisesRegex(SimulationError, "Only the employee"):
            self.company.submit_employee_training(
                training["training_id"], "AGENT-002", "Completed the required exercises.",
            )
        for module_id in ("sql-queries", "sql-integrity"):
            self.company.complete_employee_training_module(
                training["training_id"], "AGENT-001", module_id,
                f"Evidence for completing {module_id} with verified SQL results.",
            )
        self.company.submit_employee_training(
            training["training_id"], "AGENT-001", "Completed the required SQL exercises.",
        )
        with self.assertRaisesRegex(SimulationError, "cannot approve their own"):
            self.company.review_employee_training(
                training["training_id"], "ACCEPTED", reviewer_id="AGENT-001",
            )

        reviewed = self.company.review_employee_training(
            training["training_id"], "REJECTED",
            reviewer_id="OWNER", feedback="Evidence did not demonstrate the target level.",
        )
        self.assertEqual(reviewed["training"]["status"], "REJECTED")
        self.assertIsNone(reviewed["skill_profile"])
        self.assertIsNone(self.company.get_employee_skill_profile("ACME-001", "AGENT-001"))

    def test_employee_training_rejects_duplicate_active_and_non_increasing_targets(self):
        self.company.set_employee_skill_profile("ACME-001", "AGENT-001", [{
            "name": "Python", "level": 3, "verified": True,
            "evidence": "Reviewed previous code and practical tests.",
        }])
        with self.assertRaisesRegex(SimulationError, "higher than"):
            self.company.create_employee_training(
                "ACME-001", "AGENT-001", "Python", 3, "Python refresh",
            )
        training = self.company.create_employee_training(
            "ACME-001", "AGENT-001", "Python", 4, "Advanced Python",
        )
        with self.assertRaisesRegex(SimulationError, "already exists"):
            self.company.create_employee_training(
                "ACME-001", "AGENT-001", " python ", 5, "Another Python course",
            )
        with self.assertRaisesRegex(SimulationError, "integer from 1 to 5"):
            self.company.create_employee_training(
                "ACME-001", "AGENT-001", "SQL", 6, "Invalid SQL course",
            )
        self.assertEqual(len(self.company.list_employee_trainings()), 1)
        self.assertEqual(self.company.get_employee_skill_profile(
            "ACME-001", "AGENT-001",
        )["skills"][0]["level"], 3)



    def _create_promotion_test_position(self):
        self.engine.create_entity(
            "position-ACME-001-TECH-LEAD",
            "position",
            {
                "position_id": "TECH-LEAD",
                "department": "Technical",
                "role": "Technical Team Manager",
                "quantity": "1",
                "occupancy_status": "vacant",
                "verification_status": "not_filled",
            },
            status="vacant",
        )
        return "position-ACME-001-TECH-LEAD"

    def _complete_accepted_employee_task(self):
        item = self.company.create_work_item(
            "ACME-001",
            "Ship reviewed technical improvement",
            "Implement and document a small technical improvement with test evidence.",
            "Technical",
        )
        self.company.assign_work_item(item["work_item_id"], "AGENT-001")
        self.company.start_work_item(item["work_item_id"], actor_id="AGENT-001")
        self.company.submit_work_item(
            item["work_item_id"],
            "AGENT-001",
            "Implemented the improvement and added regression tests.",
        )
        self.company.review_work_item(item["work_item_id"], "ACCEPTED", reviewer_id="OWNER")
        return item

    def test_promotion_recommendations_apply_career_criteria_and_do_not_write_during_read(self):
        position = self._create_promotion_test_position()
        self.engine.update_entity(
            "employment-ACME-001-AGENT-001",
            {"start_date": "2025-12-01"},
        )
        self.company.set_employee_skill_profile(
            "ACME-001", "AGENT-001", [{
                "name": "Python", "level": 4, "verified": True,
                "evidence": "Reviewed source changes and the regression test suite.",
            }],
        )
        self._complete_accepted_employee_task()
        policy = self.company.set_position_career_requirements(
            position,
            {
                "min_tenure_days": 30,
                "min_accepted_tasks": 1,
                "max_failed_attempts": 1,
                "required_skills": [{"name": "Python", "min_level": 3}],
                "eligible_source_departments": ["Technical"],
                "eligible_source_roles": ["Programmer"],
            },
        )
        self.assertEqual(policy["target_role"], "Technical Team Manager")
        self.assertEqual(policy["min_tenure_days"], 30)

        sequence_before = self.engine.state["sequence"]
        recommendations = self.company.recommend_promotions(position)
        self.assertEqual(self.engine.state["sequence"], sequence_before)
        self.assertEqual(len(recommendations), 2)
        candidate = next(row for row in recommendations if row["employee_id"] == "AGENT-001")
        not_ready = next(row for row in recommendations if row["employee_id"] == "AGENT-002")
        self.assertTrue(candidate["eligible"])
        self.assertFalse(not_ready["eligible"])
        self.assertEqual(candidate["employee_id"], "AGENT-001")
        self.assertEqual(candidate["tenure_days"], 31)
        self.assertEqual(candidate["accepted_tasks"], 1)
        self.assertEqual(candidate["matched_skills"], ["Python"])
        self.assertEqual(candidate["target_role"], "Technical Team Manager")

    def test_promotion_proposal_requires_eligibility_and_approval_never_changes_hr(self):
        position = self._create_promotion_test_position()
        self.engine.update_entity(
            "employment-ACME-001-AGENT-001",
            {"start_date": "2025-12-01"},
        )
        self.company.set_employee_skill_profile(
            "ACME-001", "AGENT-001", [{
                "name": "Python", "level": 4, "verified": True,
                "evidence": "Reviewed source changes and the regression test suite.",
            }],
        )
        self._complete_accepted_employee_task()
        self.company.set_position_career_requirements(
            position,
            {
                "min_tenure_days": 30,
                "min_accepted_tasks": 1,
                "max_failed_attempts": 1,
                "required_skills": [{"name": "Python", "min_level": 3}],
                "eligible_source_departments": ["Technical"],
                "eligible_source_roles": ["Programmer"],
            },
        )

        before_employment = dict(
            self.engine.state["entities"]["employment-ACME-001-AGENT-001"]["attributes"],
        )
        proposal = self.company.create_promotion_proposal(
            position, "AGENT-001", actor_id="OWNER",
        )
        self.assertEqual(proposal["status"], "PROPOSED")
        self.assertEqual(proposal["target_role"], "Technical Team Manager")
        with self.assertRaisesRegex(SimulationError, "active promotion proposal"):
            self.company.create_promotion_proposal(position, "AGENT-001")

        with self.assertRaisesRegex(SimulationError, "cannot approve their own"):
            self.company.review_promotion_proposal(
                proposal["proposal_id"], "APPROVED", reviewer_id="AGENT-001",
            )
        with self.assertRaisesRegex(SimulationError, "Only OWNER"):
            self.company.review_promotion_proposal(
                proposal["proposal_id"], "APPROVED", reviewer_id="AGENT-002",
            )
        reviewed = self.company.review_promotion_proposal(
            proposal["proposal_id"], "APPROVED", reviewer_id="OWNER",
            feedback="Career criteria and performance evidence reviewed.",
        )
        self.assertEqual(reviewed["status"], "APPROVED_FOR_HR_REVIEW")
        self.assertEqual(
            self.engine.state["entities"]["employment-ACME-001-AGENT-001"]["attributes"],
            before_employment,
        )
        self.assertEqual(
            self.engine.state["entities"]["position-ACME-001-TECH-LEAD"]["attributes"]["occupancy_status"],
            "vacant",
        )

        replay = SimulationEngine(
            self.root, self.root / "sandbox/company.sqlite3", sandbox=True,
        )
        replay_company = CompanySimulator(replay)
        replayed_proposal = replay_company.list_promotion_proposals()[0]
        self.assertEqual(replayed_proposal["status"], "APPROVED_FOR_HR_REVIEW")
        self.assertEqual(
            replay_company.get_position_career_requirements(position)["target_role"],
            "Technical Team Manager",
        )
        self.assertEqual(
            replay.state["entities"]["employment-ACME-001-AGENT-001"]["attributes"]["role"],
            "Programmer",
        )

    def test_promotion_requirements_report_ineligible_candidates_and_validate_fields(self):
        position = self._create_promotion_test_position()
        policy = self.company.set_position_career_requirements(
            position,
            {
                "min_tenure_days": 60,
                "min_accepted_tasks": 2,
                "max_failed_attempts": 0,
                "required_skills": [{"name": "Python", "min_level": 3}],
                "eligible_source_departments": ["Technical"],
                "eligible_source_roles": ["Programmer"],
            },
        )
        self.assertEqual(policy["required_skills"][0]["min_level"], 3)
        recommendation = self.company.recommend_promotions(position)[0]
        self.assertFalse(recommendation["eligible"])
        self.assertIn("brak wymaganego stażu", recommendation["reasons"])
        self.assertIn("zaakceptowane zadania 0/2", recommendation["reasons"])
        self.assertIn("brak kompetencji: Python", recommendation["reasons"])
        with self.assertRaisesRegex(SimulationError, "does not meet the career requirements"):
            self.company.create_promotion_proposal(
                position, "AGENT-001",
            )

        with self.assertRaisesRegex(SimulationError, "min_tenure_days"):
            self.company.set_position_career_requirements(
                position, {"min_tenure_days": -1},
            )
        with self.assertRaisesRegex(SimulationError, "Duplicate value"):
            self.company.set_position_career_requirements(
                position,
                {"eligible_source_roles": ["Programmer", " programmer "]},
            )



    def _create_review_task(self, title, *, due_at=None):
        item = self.company.create_work_item(
            "ACME-001", title,
            "Complete a measurable task and provide evidence for the periodic review.",
            "Technical", due_at=due_at,
        )
        self.company.assign_work_item(item["work_item_id"], "AGENT-001")
        self.company.start_work_item(item["work_item_id"], actor_id="AGENT-001")
        return item

    def test_performance_review_evidence_measures_tasks_training_and_verified_skill_growth(self):
        self.company.set_employee_skill_profile("ACME-001", "AGENT-001", [{
            "name": "Python", "level": 3, "verified": True,
            "evidence": "Reviewed source changes and the regression test suite.",
        }])

        accepted = self._create_review_task(
            "Accepted in period", due_at="2026-01-01T10:00:00Z",
        )
        self.company.submit_work_item(
            accepted["work_item_id"], "AGENT-001",
            "Completed the task and added focused regression coverage.",
        )
        self.company.review_work_item(accepted["work_item_id"], "ACCEPTED", reviewer_id="OWNER")

        rework = self._create_review_task("Returned for revision")
        self.company.submit_work_item(
            rework["work_item_id"], "AGENT-001",
            "Submitted an initial implementation for reviewer feedback.",
        )
        self.company.review_work_item(
            rework["work_item_id"], "CHANGES_REQUESTED",
            "Please include a reproducible test case.",
            reviewer_id="OWNER",
        )

        failed = self._create_review_task("Failed in period")
        self.company.fail_work_item(
            failed["work_item_id"], "AGENT-001", "The controlled test run failed.",
        )

        training = self.company.create_employee_training(
            "ACME-001", "AGENT-001", "SQL", 1, "SQL fundamentals",
        )
        self.company.start_employee_training(training["training_id"])
        for module_id in ("sql-queries", "sql-integrity"):
            self.company.complete_employee_training_module(
                training["training_id"], "AGENT-001", module_id,
                f"Evidence for completing {module_id} and documenting query results.",
            )
        self.company.submit_employee_training(
            training["training_id"], "AGENT-001",
            "Completed SQL exercises and documented query results.",
        )
        criteria = {
            item["criterion_id"]: "MET"
            for item in self.company.get_employee_training_review_checklist(
                training["training_id"],
            )["criteria"]
        }
        self.company.review_employee_training(
            training["training_id"], "ACCEPTED", reviewer_id="OWNER",
            criterion_results=criteria,
        )
        self.engine.advance_time(days=1)

        evidence = self.company.get_employee_performance_evidence(
            "ACME-001", "AGENT-001", "2026-01-01", "2026-01-01",
        )
        self.assertEqual(evidence["tasks_assigned_in_period"], 3)
        self.assertEqual(evidence["tasks_submitted_in_period"], 2)
        self.assertEqual(evidence["tasks_accepted_in_period"], 1)
        self.assertEqual(evidence["rework_requests_in_period"], 1)
        self.assertEqual(evidence["failed_attempts_in_period"], 1)
        self.assertEqual(evidence["accepted_on_time"], 1)
        self.assertEqual(evidence["accepted_late"], 0)
        self.assertEqual(evidence["on_time_rate_pct"], 100.0)
        self.assertEqual(evidence["acceptance_rate_pct"], 50.0)
        self.assertEqual(evidence["accepted_trainings_in_period"], 1)
        self.assertEqual(evidence["training_skill_level_gain"], 1)
        improved = {item["name"]: item for item in evidence["verified_skills_improved"]}
        self.assertEqual(improved["Python"]["level_gain"], 3)
        self.assertEqual(improved["SQL"]["level_gain"], 1)
        self.assertFalse(evidence["collaboration_data_available"])
        self.assertIn("No collaboration events were recorded", evidence["collaboration_data_note"])

    def test_performance_review_submission_finalization_and_replay_do_not_change_hr(self):
        task = self._create_review_task(
            "Review lifecycle task", due_at="2026-01-01T10:00:00Z",
        )
        self.company.submit_work_item(
            task["work_item_id"], "AGENT-001",
            "Completed the work and attached test evidence for review.",
        )
        self.company.review_work_item(task["work_item_id"], "ACCEPTED", reviewer_id="OWNER")
        self.engine.advance_time(days=1)

        before_employment = dict(
            self.engine.state["entities"]["employment-ACME-001-AGENT-001"]["attributes"],
        )
        before_person = dict(
            self.engine.state["entities"]["agent-AGENT-001"]["attributes"],
        )
        review = self.company.create_employee_performance_review(
            "ACME-001", "AGENT-001", "2026-01-01", "2026-01-01",
        )
        self.assertEqual(review["status"], "DRAFT")
        with self.assertRaisesRegex(SimulationError, "already exists"):
            self.company.create_employee_performance_review(
                "ACME-001", "AGENT-001", "2026-01-01", "2026-01-01",
            )

        ratings = {
            "quality": 4,
            "timeliness": 5,
            "collaboration": 3,
            "competency_development": 4,
        }
        evidence = {
            "quality": "Accepted deliverable met the documented task requirements.",
            "timeliness": "The accepted task met its recorded deadline.",
            "collaboration": "Reviewer observed clear handoffs and useful status updates.",
            "competency_development": "The employee completed a verified training activity.",
        }
        with self.assertRaisesRegex(SimulationError, "cannot evaluate their own"):
            self.company.submit_employee_performance_review(
                review["review_id"], ratings, evidence, evaluator_id="AGENT-001",
            )
        with self.assertRaisesRegex(SimulationError, "Unknown employee"):
            self.company.submit_employee_performance_review(
                review["review_id"], ratings, evidence, evaluator_id="UNKNOWN-EMPLOYEE",
            )
        with self.assertRaisesRegex(SimulationError, "exactly quality"):
            self.company.submit_employee_performance_review(
                review["review_id"], {"quality": 5}, evidence, evaluator_id="AGENT-002",
            )
        with self.assertRaisesRegex(SimulationError, "integer from 1 to 5"):
            self.company.submit_employee_performance_review(
                review["review_id"],
                {**ratings, "quality": True}, evidence, evaluator_id="AGENT-002",
            )
        with self.assertRaisesRegex(SimulationError, "8–1500 characters"):
            self.company.submit_employee_performance_review(
                review["review_id"], ratings,
                {**evidence, "collaboration": "short"},
                evaluator_id="AGENT-002",
            )

        submitted = self.company.submit_employee_performance_review(
            review["review_id"], ratings, evidence, evaluator_id="AGENT-002",
        )
        self.assertEqual(submitted["status"], "SUBMITTED_FOR_REVIEW")
        self.assertEqual(submitted["overall_score"], 4.0)
        with self.assertRaisesRegex(SimulationError, "Only OWNER"):
            self.company.finalize_employee_performance_review(
                review["review_id"], "ACCEPTED", reviewer_id="AGENT-002",
            )

        finalized = self.company.finalize_employee_performance_review(
            review["review_id"], "ACCEPTED",
            reviewer_id="OWNER", feedback="Periodic assessment reviewed and accepted.",
        )
        self.assertEqual(finalized["status"], "ACCEPTED")
        self.assertEqual(
            self.engine.state["entities"]["employment-ACME-001-AGENT-001"]["attributes"],
            before_employment,
        )
        self.assertEqual(
            self.engine.state["entities"]["agent-AGENT-001"]["attributes"],
            before_person,
        )

        replay = SimulationEngine(
            self.root, self.root / "sandbox/company.sqlite3", sandbox=True,
        )
        replay_company = CompanySimulator(replay)
        replayed = replay_company.list_employee_performance_reviews()[0]
        self.assertEqual(replayed["status"], "ACCEPTED")
        self.assertEqual(replayed["ratings"], ratings)
        self.assertEqual(replayed["overall_score"], 4.0)
        self.assertEqual(
            replayed["metrics_snapshot"]["tasks_accepted_in_period"], 1,
        )
        self.assertEqual(
            replay.state["entities"]["employment-ACME-001-AGENT-001"]["attributes"],
            before_employment,
        )

    def test_performance_review_validates_periods_and_allows_replacement_after_rejection(self):
        with self.assertRaisesRegex(SimulationError, "YYYY-MM-DD"):
            self.company.create_employee_performance_review(
                "ACME-001", "AGENT-001", "2026/01/01", "2026-01-01",
            )
        with self.assertRaisesRegex(SimulationError, "cannot precede"):
            self.company.create_employee_performance_review(
                "ACME-001", "AGENT-001", "2026-01-02", "2026-01-01",
            )
        with self.assertRaisesRegex(SimulationError, "must be closed"):
            self.company.create_employee_performance_review(
                "ACME-001", "AGENT-001", "2026-01-01", "2026-01-02",
            )
        self.engine.advance_time(days=1)

        review = self.company.create_employee_performance_review(
            "ACME-001", "AGENT-001", "2026-01-01", "2026-01-01",
        )
        ratings = {
            "quality": 3, "timeliness": 3,
            "collaboration": 3, "competency_development": 3,
        }
        evidence = {
            dimension: "Evidence reviewed and recorded for this assessment."
            for dimension in self.company.PERFORMANCE_REVIEW_DIMENSIONS
        }
        self.company.submit_employee_performance_review(
            review["review_id"], ratings, evidence, evaluator_id="AGENT-002",
        )
        rejected = self.company.finalize_employee_performance_review(
            review["review_id"], "REJECTED", reviewer_id="OWNER",
            feedback="Please revise the supporting assessment.",
        )
        self.assertEqual(rejected["status"], "REJECTED")

        replacement = self.company.create_employee_performance_review(
            "ACME-001", "AGENT-001", "2026-01-01", "2026-01-01",
        )
        self.assertNotEqual(replacement["review_id"], review["review_id"])
        with self.assertRaisesRegex(SimulationError, "Only draft"):
            self.company.submit_employee_performance_review(
                review["review_id"], ratings, evidence, evaluator_id="AGENT-002",
            )



    def test_collaboration_events_are_validated_counted_and_replayed(self):
        item = self.create_item()
        before_employment = dict(
            self.engine.state["entities"]["employment-ACME-001-AGENT-001"]["attributes"],
        )
        before_person = dict(
            self.engine.state["entities"]["agent-AGENT-001"]["attributes"],
        )
        recorded = [
            ("HANDOFF", "AGENT-001", "AGENT-002", "Transferred the task with a clear handoff note."),
            ("HELP_REQUEST", "AGENT-001", "AGENT-002", "Requested a review of the database migration plan."),
            ("HELP_RESPONSE", "AGENT-002", "AGENT-001", "Provided a detailed response with a test example."),
            ("PEER_REVIEW", "AGENT-002", "AGENT-001", "Reviewed the implementation and identified edge cases."),
            ("JOINT_CONTRIBUTION", "AGENT-001", "AGENT-002", "Both employees contributed to the release checklist."),
        ]
        for event_type, actor_id, other_id, evidence in recorded:
            self.company.record_employee_collaboration_event(
                item["work_item_id"], event_type, actor_id, other_id, evidence,
            )

        with self.assertRaisesRegex(SimulationError, "two different employees"):
            self.company.record_employee_collaboration_event(
                item["work_item_id"], "HANDOFF", "AGENT-001", "AGENT-001",
                "This should not be recorded.",
            )
        with self.assertRaisesRegex(SimulationError, "8–1500 characters"):
            self.company.record_employee_collaboration_event(
                item["work_item_id"], "HELP_REQUEST", "AGENT-001", "AGENT-002", "short",
            )
        with self.assertRaisesRegex(SimulationError, "Unknown employee"):
            self.company.record_employee_collaboration_event(
                item["work_item_id"], "HELP_REQUEST", "AGENT-001", "UNKNOWN",
                "A documented request with sufficient evidence.",
            )
        with self.assertRaisesRegex(SimulationError, "event type must be"):
            self.company.record_employee_collaboration_event(
                item["work_item_id"], "CHAT", "AGENT-001", "AGENT-002",
                "This event type is not supported.",
            )

        self.engine.advance_time(days=1)
        evidence = self.company.get_employee_performance_evidence(
            "ACME-001", "AGENT-001", "2026-01-01", "2026-01-01",
        )
        self.assertTrue(evidence["collaboration_data_available"])
        self.assertEqual(evidence["collaboration_events_in_period"], 5)
        self.assertEqual(evidence["collaboration_metrics"]["handoffs_given"], 1)
        self.assertEqual(evidence["collaboration_metrics"]["help_requests_sent"], 1)
        self.assertEqual(evidence["collaboration_metrics"]["help_responses_received"], 1)
        self.assertEqual(evidence["collaboration_metrics"]["peer_reviews_received"], 1)
        self.assertEqual(evidence["collaboration_metrics"]["joint_work_contributions"], 1)
        self.assertEqual(len(evidence["collaboration_events"]), 5)
        self.assertIn("not an automatic score", evidence["collaboration_data_note"])

        current_task = self.company._get_work_item(item["work_item_id"])
        self.assertIsNone(current_task.get("assignee_id"))
        self.assertEqual(
            self.engine.state["entities"]["employment-ACME-001-AGENT-001"]["attributes"],
            before_employment,
        )
        self.assertEqual(
            self.engine.state["entities"]["agent-AGENT-001"]["attributes"],
            before_person,
        )

        replay = SimulationEngine(
            self.root, self.root / "sandbox/company.sqlite3", sandbox=True,
        )
        replay_company = CompanySimulator(replay)
        replay_events = replay_company.list_employee_collaboration_events(
            employee_id="AGENT-001",
        )
        self.assertEqual(len(replay_events), 5)
        replay_evidence = replay_company.get_employee_performance_evidence(
            "ACME-001", "AGENT-001", "2026-01-01", "2026-01-01",
        )
        self.assertEqual(
            replay_evidence["collaboration_metrics"],
            evidence["collaboration_metrics"],
        )

    def test_collaboration_report_aggregates_employee_department_and_organization(self):
        item = self.create_item()
        self.company.record_employee_collaboration_event(item["work_item_id"], "HANDOFF", "AGENT-001", "AGENT-002", "A documented handoff with the implementation context.")
        self.company.record_employee_collaboration_event(item["work_item_id"], "HELP_RESPONSE", "AGENT-002", "AGENT-001", "Provided a detailed response and verified the edge cases.")
        self.engine.advance_time(days=1)
        report = self.company.get_collaboration_report("2026-01-01", "2026-01-01", "ACME-001")
        self.assertTrue(report["read_only"])
        self.assertEqual(report["active_employees"], 2)
        self.assertEqual(report["events_in_period"], 2)
        self.assertEqual(report["employees_with_events"], 2)
        self.assertEqual(report["metrics"]["handoffs_given"], 1)
        self.assertEqual(report["metrics"]["help_responses_given"], 1)
        self.assertEqual(len(report["by_department"]), 2)
        self.assertEqual(sum(row["events_in_period"] for row in report["by_department"]), 4)
        self.assertEqual(len(report["by_employee"]), 2)
        self.assertIn("not collaboration quality", report["interpretation_note"])
        all_report = self.company.get_collaboration_report("2026-01-01", "2026-01-01")
        self.assertEqual(all_report["events_in_period"], 2)
        with self.assertRaisesRegex(SimulationError, "must be closed"):
            self.company.get_collaboration_report(self.engine.simulation_time.date().isoformat(), self.engine.simulation_time.date().isoformat(), "ACME-001")
    def test_collaboration_period_comparison_returns_department_and_employee_deltas(self):
        item = self.create_item()
        self.company.record_employee_collaboration_event(item["work_item_id"], "HANDOFF", "AGENT-001", "AGENT-002", "A documented handoff during the first reporting period.")
        self.engine.advance_time(days=1)
        self.company.record_employee_collaboration_event(item["work_item_id"], "HELP_REQUEST", "AGENT-001", "AGENT-002", "A documented request for help during the second reporting period.")
        self.engine.advance_time(days=1)
        result = self.company.compare_collaboration_periods(
            "2026-01-01", "2026-01-01", "2026-01-02", "2026-01-02", "ACME-001",
        )
        self.assertTrue(result["read_only"])
        self.assertEqual(result["events_change"], 0)
        self.assertEqual(result["metric_changes"]["help_requests_sent"], 1)
        self.assertEqual(result["metric_changes"]["handoffs_given"], -1)
        self.assertEqual(len(result["by_department"]), 2)
        self.assertEqual(len(result["by_employee"]), 2)
        self.assertIn("not necessarily mean better", result["interpretation_note"])
    def test_collaboration_event_requires_two_active_employees_of_task_organization(self):
        item = self.create_item()
        with self.assertRaisesRegex(SimulationError, "Unknown employee"):
            self.company.record_employee_collaboration_event(
                item["work_item_id"], "PEER_REVIEW", "AGENT-001", "AGENT-003",
                "A peer review with documented evidence.",
            )
        self.assertEqual(self.company.list_employee_collaboration_events(), [])


    def test_department_efficiency_report_is_read_only_and_reports_skill_coverage_and_backlog(self):
        self.create_item()
        self.engine.advance_time(days=1)
        report = self.company.get_department_efficiency_report(
            "2026-01-01", "2026-01-01", "ACME-001",
        )
        self.assertTrue(report["read_only"])
        self.assertEqual(report["active_employees"], 2)
        self.assertEqual(len(report["by_department"]), 2)
        self.assertEqual(sum(row["current_backlog"] for row in report["by_department"]), 1)
        self.assertTrue(all(row["verified_skill_records"] == 0 for row in report["by_department"]))
        self.assertIn("not a productivity score", report["interpretation_note"])
        with self.assertRaisesRegex(SimulationError, "must be closed"):
            self.company.get_department_efficiency_report(
                self.engine.simulation_time.date().isoformat(),
                self.engine.simulation_time.date().isoformat(),
                "ACME-001",
            )


if __name__ == "__main__":
    unittest.main()
