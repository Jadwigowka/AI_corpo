from agent_manager_v2.cycles import candidate_job_interest

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from agent_manager_v2.communication import CommunicationService
from agent_manager_v2.cycles import CycleError, CycleRunner
from agent_manager_v2.registry import AuditReport
from agent_manager_v2.runtime import AgentRuntimeGateway, RuntimeGateError


class CandidateRuntimeContextTests(unittest.TestCase):
    def test_unemployed_candidate_can_receive_isolated_context_without_verified_runtime(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            shared = root / "shared_memory"
            shared.mkdir(parents=True)
            (shared / "WORLD_MEMORY.md").write_text("# Public world memory\n", encoding="utf-8")
            (shared / "EVENT_LOG.md").write_text("# Public event log\n", encoding="utf-8")
            memory = root / "personal_memory" / "CAND-001"
            memory.mkdir(parents=True)
            for filename in ("index.md", "pamiec.md", "osobowosc.md"):
                (memory / filename).write_text("candidate data", encoding="utf-8")
            (memory / "profil.json").write_text(
                json.dumps({"agent_id": "CAND-001"}), encoding="utf-8"
            )
            agent = {
                "agent_id": "CAND-001",
                "employment_status": "unemployed",
                "runtime_status": "not_verified",
            }
            report = AuditReport(agents=[agent])
            communication = CommunicationService(root, [agent], enabled=True)
            gateway = AgentRuntimeGateway(root, report, communication)

            context = gateway.build_candidate_context("CAND-001")

            self.assertEqual(context.agent_id, "CAND-001")
            self.assertEqual(context.profile["agent_id"], "CAND-001")

    def test_employed_agent_is_rejected_from_candidate_context(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            agent = {
                "agent_id": "EMP-001",
                "employment_status": "active_working_assignment",
                "runtime_status": "verified",
            }
            report = AuditReport(agents=[agent])
            communication = CommunicationService(root, [agent], enabled=True)
            gateway = AgentRuntimeGateway(root, report, communication)

            with self.assertRaises(RuntimeGateError):
                gateway.build_candidate_context("EMP-001")


class CandidateRunnerGateTests(unittest.TestCase):
    def _runner(self, root, agent):
        (root / "core").mkdir()
        (root / "core" / "WORLD_CONFIG.json").write_text(
            json.dumps({"runtime_status": "STOPPED", "agent_autostart_enabled": False}),
            encoding="utf-8",
        )
        report = AuditReport(agents=[agent])
        communication = SimpleNamespace(enabled=True)
        gateway = SimpleNamespace(communication=communication)
        client = SimpleNamespace()
        return CycleRunner(root, report, gateway, client)

    def test_selected_unemployed_candidate_can_start_without_starting_world(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            agent = {
                "agent_id": "CAND-001",
                "employment_status": "unemployed",
                "runtime_status": "not_verified",
            }
            runner = self._runner(root, agent)
            runner._run_candidates = lambda _targets: None

            runner.start_candidates(["CAND-001"])
            runner.worker.join(timeout=2)

            self.assertFalse(runner.running)

    def test_pending_hire_cannot_be_started_as_job_seeking_candidate(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            agent = {
                "agent_id": "CAND-002",
                "employment_status": "accepted_pending_start",
                "runtime_status": "not_verified",
            }
            runner = self._runner(root, agent)

            with self.assertRaises(CycleError):
                runner.start_candidates(["CAND-002"])



    def test_candidate_interest_resolves_legacy_department_and_role_columns(self):
        self.assertEqual(
            candidate_job_interest({
                "manager_id": "Operations-1",
                "career_interest_department": "Assistant",
            }),
            ("Operations-1", "Assistant"),
        )

    def test_candidate_interest_prefers_explicit_preferred_role(self):
        self.assertEqual(
            candidate_job_interest({
                "career_interest_department": "Technical",
                "career_interest_role": "Programmer",
                "preferred_department": "Finance",
                "preferred_role": "Analyst",
            }),
            ("Finance", "Analyst"),
        )

if __name__ == "__main__":
    unittest.main()
