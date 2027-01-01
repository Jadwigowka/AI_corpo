import json
import tempfile
import unittest
from pathlib import Path

from agent_manager_v2.communication import AgentMailbox, CommunicationError, CommunicationService
from agent_manager_v2.registry import RegistryLoader
from agent_manager_v2.runtime import AgentRuntimeGateway, RuntimeGateError


class RegistryLoaderTests(unittest.TestCase):
    def make_root(self, root: Path, runtime_status: str = "not_verified") -> None:
        (root / "society/registry").mkdir(parents=True)
        org_dir = root / "organizations/corporations/ORG-001/HR"
        org_dir.mkdir(parents=True)
        (org_dir.parent / "profile.md").write_text("# Test organization", encoding="utf-8")
        (org_dir / "pracownicy.csv").write_text(
            "employee_id,role,department,manager_id,employment_status,verification_status\\n",
            encoding="utf-8",
        )
        (org_dir / "stanowiska.csv").write_text(
            "position_id,department,role,quantity,occupancy_status,verification_status\\n",
            encoding="utf-8",
        )
        (root / "core").mkdir()
        memory = root / "personal_memory/AGENT-001"
        memory.mkdir(parents=True)
        (memory / "index.md").write_text("# index", encoding="utf-8")
        (memory / "pamiec.md").write_text("", encoding="utf-8")
        (memory / "osobowosc.md").write_text("# persona", encoding="utf-8")
        (memory / "profil.json").write_text(json.dumps({"agent_id": "AGENT-001"}), encoding="utf-8")
        (root / "society/registry/agents.csv").write_text(
            "agent_id,hr_employee_id,social_status,employment_status,current_organization_id,pending_organization_id,runtime_status,memory_path\n"
            f"AGENT-001,,resident,unemployed,,,{runtime_status},personal_memory/AGENT-001\n",
            encoding="utf-8",
        )
        (root / "organizations/REGISTRY.csv").write_text(
            "organization_id,name,type,status,industry,profile_path,agents_enabled,financial_operations_enabled\n"
            "ORG-001,Test,CORPORATION,INACTIVE,TEST,organizations/corporations/ORG-001/profile.md,false,false\n",
            encoding="utf-8",
        )
        (root / "core/WORLD_CONFIG.json").write_text(
            json.dumps({
                "world_id": "AI-SOCIETY-TEST",
                "name": "AI Society Test",
                "schema_version": "0.1.0",
                "architecture_status": "DESIGN_ONLY",
                "runtime_status": "STOPPED",
                "timezone": "UTC",
                "default_currency": "SRT",
                "currency_status": "INACTIVE",
                "organizations": {},
                "government_status": "INACTIVE",
                "banking_status": "INACTIVE",
                "society_status": "INACTIVE",
                "politics_status": "INACTIVE",
                "communication_status": "LOCAL_FOUNDATION_INACTIVE",
                "events_status": "DESIGN_ONLY",
                "audit_status": "DESIGN_ONLY",
                "financial_operations_enabled": False,
                "currency_issuance_enabled": False,
                "owner_approval_required_for_issuance": True,
                "agent_autostart_enabled": False,
            }),
            encoding="utf-8",
        )
        (root / "shared").mkdir()
        (root / "shared/MODULE_REGISTRY.json").write_text(
            json.dumps({
                "schema_version": "0.1.0",
                "modules": [{"id": "CORE", "path": "core/", "status": "DESIGN_ONLY"}],
                "runtime_status": "STOPPED",
                "activation_requires_owner_decision": True,
            }),
            encoding="utf-8",
        )
        shared_memory = root / "shared_memory"
        shared_memory.mkdir()
        (shared_memory / "WORLD_MEMORY.md").write_text("# World\nPublic facts only.\n", encoding="utf-8")
        (shared_memory / "EVENT_LOG.md").write_text("# Events\nNo events.\n", encoding="utf-8")

    def test_valid_read_only_registry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_root(root)
            report = RegistryLoader(root).load()
            self.assertTrue(report.ok, report.errors)
            self.assertEqual(len(report.agents), 1)
            self.assertEqual(report.launchable_agents, [])

    def test_repository_registry_data_passes_full_audit(self):
        root = Path(__file__).resolve().parents[1]
        report = RegistryLoader(root).load()
        self.assertTrue(report.ok, report.errors)
        self.assertGreater(len(report.agents), 0)
        self.assertGreater(len(report.organizations), 0)
        self.assertGreater(len(report.hr_records), 0)
        self.assertGreater(report.position_count, 0)
        self.assertEqual(
            set(report.launchable_agents),
            {"GPT-6-CEO-001", "GPT-6-HR-001"},
        )
        self.assertEqual(report.launchability_reasons["GPT-6-CEO-001"], [])
        self.assertEqual(report.launchability_reasons["GPT-6-HR-001"], [])

    def test_world_configuration_rejects_enabled_currency_issuance(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_root(root)
            config_path = root / "core/WORLD_CONFIG.json"
            config = json.loads(config_path.read_text(encoding="utf-8"))
            config["currency_issuance_enabled"] = True
            config_path.write_text(json.dumps(config), encoding="utf-8")
            report = RegistryLoader(root).load()
            self.assertFalse(report.ok)
            self.assertTrue(any("issuance" in error.lower() for error in report.errors))

    def test_module_registry_is_required(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_root(root)
            (root / "shared/MODULE_REGISTRY.json").unlink()
            report = RegistryLoader(root).load()
            self.assertFalse(report.ok)
            self.assertTrue(any("MODULE_REGISTRY" in error for error in report.errors))

    def test_missing_memory_file_is_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_root(root)
            (root / "personal_memory/AGENT-001/pamiec.md").unlink()
            report = RegistryLoader(root).load()
            self.assertFalse(report.ok)
            self.assertTrue(any("pamiec.md" in error for error in report.errors))


class CommunicationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.agents = [
            {"agent_id": "AGENT-001", "current_organization_id": "ORG-001", "runtime_status": "verified"},
            {"agent_id": "AGENT-002", "current_organization_id": "ORG-001", "runtime_status": "verified"},
            {"agent_id": "AGENT-003", "current_organization_id": ""},
            {"agent_id": "AGENT-004", "current_organization_id": "ORG-002"},
        ]

    def tearDown(self):
        self.temp.cleanup()

    def test_disabled_by_default(self):
        service = CommunicationService(self.root, self.agents)
        with self.assertRaises(CommunicationError):
            service.send("AGENT-001", ["AGENT-002"], "Subject", "Body")

    def test_direct_message_and_inbox_isolation(self):
        service = CommunicationService(self.root, self.agents, enabled=True)
        sent = service.send("AGENT-001", ["AGENT-002"], "Hello", "Private message")
        self.assertEqual(sent["status"], "SENT")
        self.assertEqual(len(service.inbox("AGENT-002")), 1)
        self.assertEqual(service.inbox("AGENT-003"), [])
        self.assertEqual(len(service.sent("AGENT-001")), 1)

    def test_internal_message_is_limited_to_same_organization(self):
        service = CommunicationService(self.root, self.agents, enabled=True)
        with self.assertRaises(CommunicationError):
            service.send("AGENT-001", ["AGENT-003"], "Hello", "Body", "INTERNAL")

    def test_public_message_reaches_registered_agents(self):
        service = CommunicationService(self.root, self.agents, enabled=True)
        service.send("AGENT-001", None, "Notice", "Public notice", "PUBLIC", "PUBLIC")
        self.assertEqual(len(service.inbox("AGENT-002")), 1)
        self.assertEqual(len(service.inbox("AGENT-003")), 1)

    def test_official_message_requires_organization_membership(self):
        service = CommunicationService(self.root, self.agents, enabled=True)
        sent = service.send("AGENT-001", ["AGENT-004"], "Formal notice", "Cross-organization message", "OFFICIAL")
        self.assertEqual(sent["classification"], "ORGANIZATION")
        with self.assertRaises(CommunicationError):
            service.send("AGENT-003", ["AGENT-004"], "No authority", "No current organization", "OFFICIAL")

    def test_dev_message_is_private_and_can_cross_organizations(self):
        service = CommunicationService(self.root, self.agents, enabled=True)
        sent = service.send("AGENT-001", ["AGENT-004"], "Build issue", "Please inspect the API boundary.", "DEV")
        self.assertEqual(sent["type"], "DEV")
        self.assertEqual(sent["classification"], "PRIVATE")
        self.assertEqual(service.inbox("AGENT-004")[0]["message_id"], sent["message_id"])
        self.assertEqual(service.inbox("AGENT-002"), [])

    def test_dev_message_requires_explicit_recipient(self):
        service = CommunicationService(self.root, self.agents, enabled=True)
        with self.assertRaises(CommunicationError):
            service.send("AGENT-001", None, "Build issue", "No implicit broadcast.", "DEV")

    def test_agent_mailbox_binds_sender_identity(self):
        service = CommunicationService(self.root, self.agents, enabled=True)
        mailbox = AgentMailbox(service, "AGENT-001")
        sent = mailbox.send(["AGENT-002"], "Bound identity", "Sent through the agent mailbox")
        self.assertEqual(sent["sender_id"], "AGENT-001")
        self.assertEqual(len(mailbox.sent()), 1)
        with self.assertRaises(CommunicationError):
            AgentMailbox(service, "NOT-REGISTERED")
        self.agents[1]["runtime_status"] = "not_verified"
        with self.assertRaises(CommunicationError):
            AgentMailbox(service, "AGENT-002")

    def test_reply_uses_original_thread_and_checks_recipient(self):
        service = CommunicationService(self.root, self.agents, enabled=True)
        original = service.send("AGENT-001", ["AGENT-002"], "Hello", "First message")
        reply = service.send("AGENT-002", ["AGENT-001"], "Re: Hello", "Reply", reply_to=original["message_id"])
        self.assertEqual(reply["thread_id"], original["thread_id"])
        self.assertEqual(reply["reply_to"], original["message_id"])
        with self.assertRaises(CommunicationError):
            service.send("AGENT-003", ["AGENT-001"], "Re: Hello", "Unauthorized reply", reply_to=original["message_id"])

    def test_secret_classification_is_rejected(self):
        service = CommunicationService(self.root, self.agents, enabled=True)
        with self.assertRaises(CommunicationError):
            service.send("AGENT-001", ["AGENT-002"], "Secret", "Do not store", classification="SECRET")


class RuntimeGatewayTests(unittest.TestCase):
    def test_unverified_agent_cannot_receive_runtime_context(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            RegistryLoaderTests().make_root(root)
            report = RegistryLoader(root).load()
            service = CommunicationService(root, report.agents, enabled=True)
            gateway = AgentRuntimeGateway(root, report, service)
            with self.assertRaises(RuntimeGateError):
                gateway.build_context("AGENT-001")

    def test_runtime_context_uses_authenticated_id_and_local_inbox(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            RegistryLoaderTests().make_root(root, runtime_status="verified")
            report = RegistryLoader(root).load()
            service = CommunicationService(root, report.agents, enabled=True)
            service.send("AGENT-001", None, "Self test", "Local message", "PUBLIC", "PUBLIC")
            gateway = AgentRuntimeGateway(root, report, service)
            context = gateway.build_context("AGENT-001")
            self.assertEqual(context.agent_id, "AGENT-001")
            self.assertIn("osobowosc.md", context.memory)
            self.assertIn("WORLD_MEMORY.md", context.shared_memory)
            self.assertEqual(len(context.inbox), 1)


    def test_verified_agent_can_propose_but_unverified_agent_cannot(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            RegistryLoaderTests().make_root(root, runtime_status="verified")
            report = RegistryLoader(root).load()
            service = CommunicationService(root, report.agents, enabled=False)
            gateway = AgentRuntimeGateway(root, report, service)
            proposal = gateway.propose_shared_memory(
                "AGENT-001",
                category="EVENT",
                title="Public event proposal",
                content="A public event occurred.",
                source="Observation pending owner review.",
            )
            self.assertEqual(proposal["approval_status"], "PROPOSED")
            stored = root / "agent_manager_data/shared_memory_proposals.jsonl"
            self.assertTrue(stored.is_file())

            report.agents[0]["runtime_status"] = "not_verified"
            blocked_gateway = AgentRuntimeGateway(root, report, service)
            with self.assertRaises(RuntimeGateError):
                blocked_gateway.propose_shared_memory(
                    "AGENT-001",
                    category="EVENT",
                    title="Blocked proposal",
                    content="Should not be stored.",
                    source="Unverified identity.",
                )


if __name__ == "__main__":
    unittest.main()



class RuntimePersonalMemoryAccessTests(unittest.TestCase):
    def _gateway(self, root: Path):
        RegistryLoaderTests().make_root(root, runtime_status="verified")
        report = RegistryLoader(root).load()
        self.assertTrue(report.ok, report.errors)
        communication = CommunicationService(root, report.agents, enabled=False)
        return AgentRuntimeGateway(root, report, communication)

    def test_runtime_context_read_is_acl_checked_and_audited(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            gateway = self._gateway(root)
            context = gateway.build_context("AGENT-001")
            self.assertEqual(context.profile["agent_id"], "AGENT-001")
            audit_path = root / "agent_manager_data" / "data_access_audit.jsonl"
            rows = [json.loads(line) for line in audit_path.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["actor_id"], "AGENT-001")
            self.assertEqual(rows[0]["resource_id"], "personal_memory/AGENT-001")
            self.assertEqual(rows[0]["classification"], "PRIVATE")
            self.assertEqual(rows[0]["decision"], "ALLOWED")

    def test_runtime_rejects_personal_memory_symlink_escape(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            gateway = self._gateway(root)
            memory_dir = root / "personal_memory" / "AGENT-001"
            outside = root / "outside.md"
            outside.write_text("must not be read", encoding="utf-8")
            (memory_dir / "pamiec.md").unlink()
            (memory_dir / "pamiec.md").symlink_to(outside)
            with self.assertRaisesRegex(RuntimeGateError, "unsafe personal-memory file"):
                gateway.build_context("AGENT-001")
