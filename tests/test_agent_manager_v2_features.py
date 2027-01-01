import json
import tempfile
import unittest
from pathlib import Path

from agent_manager_v2.providers import ModelAssignments, ProviderError, PROVIDERS
from agent_manager_v2.sessions import ManualChatStore, ManualChatService, SessionError
from agent_manager_v2.cycles import CycleRunner, CycleError, partition_selected_agents
from agent_manager_v2.github_adapter import GitHubAdapter
from agent_manager_v2.registry import AuditReport


class ProviderAssignmentTests(unittest.TestCase):
    def test_provider_catalog_contains_all_supported_providers(self):
        self.assertEqual(set(PROVIDERS), {"openrouter", "alibaba", "groq", "gemini", "deepseek", "ajax"})

    def test_assignment_priority_employee_then_department_then_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            assignments = ModelAssignments(Path(tmp))
            assignments.assign_default("openrouter", "model-default")
            assignments.assign_department("Engineering", "groq", "model-department")
            assignments.assign_employee("AGENT-001", "deepseek", "model-agent")
            self.assertEqual(assignments.resolve()["model"], "model-default")
            self.assertEqual(assignments.resolve(department="Engineering")["model"], "model-department")
            self.assertEqual(assignments.resolve("AGENT-001", "Engineering")["model"], "model-agent")

    def test_assignments_are_local_and_clearable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            assignments = ModelAssignments(root)
            assignments.assign_employee("AGENT-001", "gemini", "gemini-test")
            raw = (root / "agent_manager_data/model_assignments.json").read_text(encoding="utf-8")
            self.assertNotIn("API_KEY", raw)
            assignments.clear_employee("AGENT-001")
            self.assertEqual(assignments.resolve("AGENT-001")["provider"], "openrouter")

    def test_invalid_provider_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ProviderError):
                ModelAssignments(Path(tmp)).assign_default("unknown", "model")


class ManualChatStoreTests(unittest.TestCase):
    def test_manual_chats_are_separate_and_persisted_per_agent(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = ManualChatStore(Path(tmp))
            chat_id = "f2a0a4e0-8d0d-4c45-8b5a-ef1f6b8d2a9a"
            messages = [{"role": "user", "content": "Hello"}, {"role": "assistant", "content": "Hi"}]
            store.save("AGENT-001", chat_id, messages)
            self.assertEqual(store.load("AGENT-001", chat_id), messages)
            self.assertEqual(len(store.list("AGENT-001")), 1)
            self.assertEqual(store.list("AGENT-002"), [])
            self.assertTrue((Path(tmp) / "agent_manager_data/AGENT-001/chats" / f"{chat_id}.json").is_file())

    def test_chat_path_rejects_invalid_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(SessionError):
                ManualChatStore(Path(tmp)).load("AGENT-001", "../../bad")

    def test_loads_legacy_v1_employee_id_chat(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = ManualChatStore(root)
            chat_id = "f2a0a4e0-8d0d-4c45-8b5a-ef1f6b8d2a9a"
            path = root / "agent_manager_data/AGENT-001/chats" / f"{chat_id}.json"
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps({
                "employee_id": "AGENT-001",
                "chat_id": chat_id,
                "messages": [{"role": "user", "content": "Legacy conversation"}],
            }), encoding="utf-8")
            self.assertEqual(store.load("AGENT-001", chat_id)[0]["content"], "Legacy conversation")

    def test_manual_chat_rejects_agent_outside_runtime_allowlist(self):
        class Gateway:
            class Report:
                launchable_agents = []
            report = Report()
        class Client:
            pass
        class Assignments:
            pass
        with tempfile.TemporaryDirectory() as tmp:
            service = ManualChatService(Gateway(), Client(), Assignments(), ManualChatStore(Path(tmp)))
            with self.assertRaises(SessionError):
                service.reply("AGENT-001", "f2a0a4e0-8d0d-4c45-8b5a-ef1f6b8d2a9a", "Hello")


class CycleGateTests(unittest.TestCase):
    def test_selected_agents_are_partitioned_without_blocking_unemployed_candidates(self):
        agents = {
            "READY": {"employment_status": "active_working_assignment"},
            "PENDING": {"employment_status": "accepted_pending_start"},
            "UNEMPLOYED": {"employment_status": "unemployed"},
            "PROVISIONAL": {"employment_status": "role_recorded_launch_unverified"},
        }
        employees, candidates, blocked = partition_selected_agents(
            ["READY", "PENDING", "UNEMPLOYED", "PROVISIONAL"],
            agents,
            ["READY"],
        )
        self.assertEqual(employees, ["READY"])
        self.assertEqual(candidates, ["UNEMPLOYED"])
        self.assertEqual(blocked, ["PENDING", "PROVISIONAL"])

    def test_cycle_runner_allows_stopped_world(self):
        class Gateway:
            pass
        class Client:
            pass
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "core").mkdir()
            (root / "core/WORLD_CONFIG.json").write_text(json.dumps({
                "runtime_status": "STOPPED",
                "agent_autostart_enabled": False,
            }), encoding="utf-8")
            report = AuditReport(agents=[{"agent_id": "AGENT-001"}], launchable_agents=["AGENT-001"])
            runner = CycleRunner(root, report, Gateway(), Client())
            targets = runner.validate_targets(["AGENT-001"])
            self.assertEqual([row["agent_id"] for row in targets], ["AGENT-001"])

    def test_cycle_runner_refuses_unverified_or_ineligible_agents(self):
        class Gateway:
            pass
        class Client:
            pass
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "core").mkdir()
            (root / "core/WORLD_CONFIG.json").write_text(json.dumps({
                "runtime_status": "RUNNING",
                "agent_autostart_enabled": False,
            }), encoding="utf-8")
            report = AuditReport(
                agents=[{"agent_id": "AGENT-001"}],
                launchable_agents=[],
                launchability_reasons={
                    "AGENT-001": ["tożsamość runtime niepotwierdzona (runtime_status=not_verified, wymagane verified)"]
                },
            )
            runner = CycleRunner(root, report, Gateway(), Client())
            with self.assertRaisesRegex(CycleError, "runtime_status=not_verified"):
                runner.validate_targets(["AGENT-001"])


class GitHubPathPolicyTests(unittest.TestCase):
    def test_allowed_project_files(self):
        self.assertTrue(GitHubAdapter.path_allowed("projects/demo/README.md"))
        self.assertTrue(GitHubAdapter.path_allowed("src/module.py"))

    def test_protected_files_and_sensitive_paths_rejected(self):
        for path in (
            "personal_memory/AGENT-001/pamiec.md",
            "organizations/corporations/AI-CORPO-000/HR/pracownicy.csv",
            "core/WORLD_CONFIG.json",
            "agent_manager_v2/cycles.py",
            ".env",
            "docs/api_token.txt",
            "keys/private.pem",
            "../outside.md",
            "/absolute/path.md",
        ):
            with self.subTest(path=path):
                self.assertFalse(GitHubAdapter.path_allowed(path))


if __name__ == "__main__":
    unittest.main()
