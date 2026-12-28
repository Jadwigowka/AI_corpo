from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from agent_manager_v2.cycles import CycleRunner
from agent_manager_v2.registry import AuditReport
from simulator import CompanySimulator, SimulationEngine


class FakeAssignments:
    def resolve(self, employee_id=None, department=None):
        return {"provider": "openrouter", "model": "test-model"}


class FakeClient:
    def __init__(self):
        self.assignments = FakeAssignments()
        self.calls = []

    def complete(self, messages, employee_id=None, department=None):
        self.calls.append((messages, employee_id, department))
        return "Completed the assigned task and prepared a reviewable deliverable.", "test-model"


class FakeGateway:
    def __init__(self):
        self.communication = SimpleNamespace(enabled=False)

    def build_context(self, agent_id):
        return SimpleNamespace(
            profile={"agent_id": agent_id, "role": "Programmer"},
            memory={"osobowosc.md": "Practical.", "pamiec.md": "No previous task."},
            inbox=(),
        )


class CompanyTaskCycleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "core").mkdir()
        (self.root / "core/WORLD_CONFIG.json").write_text(json.dumps({
            "world_id": "AI-SOCIETY-CYCLE-TEST",
            "name": "Cycle Test",
            "runtime_status": "STOPPED",
            "agent_autostart_enabled": False,
        }), encoding="utf-8")
        (self.root / "organizations/corporations/ACME-001").mkdir(parents=True)
        (self.root / "organizations/corporations/ACME-001/PROFILE.md").write_text(
            "# Acme\nA test company profile.",
            encoding="utf-8",
        )
        self.database = self.root / "agent_manager_data/simulator/sandbox.sqlite3"
        self.engine = SimulationEngine(self.root, self.database, sandbox=True)
        self.engine.create_entity("org-ACME-001", "organization", {
            "organization_id": "ACME-001",
            "name": "Acme",
            "type": "CORPORATION",
            "status": "EXISTING",
            "profile_path": "organizations/corporations/ACME-001/PROFILE.md",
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
        company = CompanySimulator(self.engine)
        project = company.create_project(
            "ACME-001",
            "Internal product",
            "Develop an internal digital product for company operations.",
        )
        company.change_project_status(project["project_id"], "PLANNING")
        company.change_project_status(project["project_id"], "ACTIVE")
        milestone = company.create_milestone(
            project["project_id"],
            "Prototype",
            "Prepare the first working prototype for review.",
        )
        resource = company.create_resource(
            "ACME-001",
            "Test server",
            "HARDWARE",
            "pcs",
            quantity=2,
        )
        company.reserve_resource(
            resource["resource_id"],
            1,
            project_id=project["project_id"],
            reason="Prototype environment.",
        )
        product = company.create_product(
            "ACME-001",
            "Internal Portal",
            "DIGITAL_PRODUCT",
            "Internal portal for company workflows.",
            project_id=project["project_id"],
        )
        item = company.create_work_item(
            "ACME-001",
            "Build a small feature",
            "Prepare a technical proposal for the requested feature.",
            "Technical",
            project_id=project["project_id"],
            milestone_id=milestone["milestone_id"],
        )
        company.assign_work_item(item["work_item_id"], "AGENT-001")

        self.agent = {
            "agent_id": "AGENT-001",
            "hr_employee_id": "AGENT-001",
            "employment_status": "active_working_assignment",
            "current_organization_id": "ACME-001",
            "current_role": "Programmer",
        }
        self.report = AuditReport(
            agents=[self.agent],
            organizations={
                "ACME-001": {
                    "organization_id": "ACME-001",
                    "name": "Acme",
                    "profile_path": "organizations/corporations/ACME-001/PROFILE.md",
                    "agents_enabled": "true",
                }
            },
            hr_records={
                "AGENT-001": {
                    "employee_id": "AGENT-001",
                    "department": "Technical",
                    "role": "Programmer",
                    "_organization_id": "ACME-001",
                }
            },
            launchable_agents=["AGENT-001"],
        )
        self.client = FakeClient()
        self.runner = CycleRunner(self.root, self.report, FakeGateway(), self.client)

    def tearDown(self):
        self.temp.cleanup()

    def test_assigned_work_item_is_executed_and_submitted_for_review(self):
        self.runner._run([self.agent], once=True)
        company = CompanySimulator(
            SimulationEngine(self.root, self.database, sandbox=True)
        )
        work_item = company.list_work_items()[0]
        self.assertEqual(work_item["status"], "SUBMITTED_FOR_REVIEW")
        self.assertIn("reviewable deliverable", work_item["result"])
        self.assertEqual(len(self.client.calls), 1)
        task_messages = [
            message["content"]
            for message in self.client.calls[0][0]
            if message["role"] == "user"
        ]
        self.assertTrue(any("WYKONAJ PRZYDZIELONE ZADANIE" in value for value in task_messages))
        task_prompt = "\n".join(task_messages)
        self.assertIn("Internal product", task_prompt)
        self.assertIn("Prototype", task_prompt)
        self.assertIn("Internal Portal", task_prompt)
        self.assertIn("Test server", task_prompt)
        self.assertNotIn("price", task_prompt.lower())

    def test_cycle_does_not_consume_work_assigned_to_another_agent(self):
        other = dict(self.agent, agent_id="AGENT-OTHER", hr_employee_id="AGENT-OTHER")
        self.runner._run([other], once=True)
        company = CompanySimulator(
            SimulationEngine(self.root, self.database, sandbox=True)
        )
        self.assertEqual(company.list_work_items()[0]["status"], "ASSIGNED")
        self.assertEqual(self.client.calls, [])


if __name__ == "__main__":
    unittest.main()
