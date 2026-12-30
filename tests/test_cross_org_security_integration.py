import json
import tempfile
import unittest
from pathlib import Path

from agent_manager_v2.authorization import ActorAuthenticator, AuthorizationPolicy
from agent_manager_v2.communication import AgentMailbox, CommunicationError, CommunicationService
from agent_manager_v2.data_access import DataAccessDenied, DataAccessPolicy, DataResource, AuditedDataAccess
from agent_manager_v2.shared_memory_service import SharedMemoryError, SharedMemoryService


class CrossOrganizationSecurityIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.agents = [
            {"agent_id": "AGENT-A1", "runtime_status": "verified", "current_organization_id": "ORG-A"},
            {"agent_id": "AGENT-A2", "runtime_status": "verified", "current_organization_id": "ORG-A"},
            {"agent_id": "AGENT-B1", "runtime_status": "verified", "current_organization_id": "ORG-B"},
        ]
        self.communication = CommunicationService(self.root, self.agents, enabled=True)
        self.sender = AgentMailbox(self.communication, "AGENT-A1")
        self.recipient = AgentMailbox(self.communication, "AGENT-A2")
        self.foreign_agent = AgentMailbox(self.communication, "AGENT-B1")
        self.authenticator = ActorAuthenticator("cross-org-integration-auth-secret-32-bytes")
        self.admin_actor = self.authenticator.authenticate("ADMIN-A", "ORG-A")
        self.admin_policy = AuthorizationPolicy(
            {
                ("ORG-A", "communications_admin"): frozenset({"ADMIN-A"}),
                ("GLOBAL", "shared_memory_admin"): frozenset({"ADMIN-A"}),
            },
            self.authenticator,
        )
        self.communication.set_admin_authorization(self.admin_policy)

    def tearDown(self):
        self.temp.cleanup()

    def test_mailbox_acl_and_shared_memory_acl_hold_across_organizations(self):
        message = self.sender.send(
            ["AGENT-A2"], "Cross-org boundary", "This body must never enter access audit records."
        )

        self.assertEqual(len(self.communication.admin_inbox("AGENT-A2", self.admin_actor)), 1)
        with self.assertRaisesRegex(CommunicationError, "outside their organization"):
            self.communication.admin_inbox("AGENT-B1", self.admin_actor)
        with self.assertRaisesRegex(CommunicationError, "Only the original sender or a recipient"):
            self.communication.get_message(message["message_id"], "AGENT-B1")
        self.assertEqual(self.foreign_agent.inbox(), [])

        proposal_service = SharedMemoryService(self.root)
        proposal_service.propose(
            agent_id="AGENT-A1",
            category="WORLD_FACT",
            title="Pending public fact",
            content="A public fact awaiting review.",
            source="Cross-organization integration fixture.",
        )
        global_shared_memory = SharedMemoryService(
            self.root, self.admin_policy, self.admin_actor
        )
        self.assertEqual(len(global_shared_memory.list_proposals()), 1)
        foreign_admin = self.authenticator.authenticate("ADMIN-B", "ORG-B")
        foreign_shared_memory = SharedMemoryService(
            self.root, self.admin_policy, foreign_admin
        )
        with self.assertRaises(SharedMemoryError):
            foreign_shared_memory.list_proposals()

        audit_path = self.root / "agent_manager_data" / "data_access_audit.jsonl"
        events = [json.loads(line) for line in audit_path.read_text(encoding="utf-8").splitlines()]
        self.assertTrue(any(
            row["action"] == "admin_read_mailbox"
            and row["actor_organization_id"] == "ORG-A"
            and row["decision"] == "ALLOWED"
            for row in events
        ))
        self.assertTrue(any(
            row["action"] == "admin_read_mailbox"
            and row["decision"] == "DENIED"
            for row in events
        ))
        self.assertTrue(any(
            row["actor_id"] == "AGENT-B1" and row["decision"] == "DENIED"
            for row in events
        ))
        self.assertTrue(all(
            "subject" not in row and "body" not in row and "content" not in row
            for row in events
        ))

        shared_audit = self.root / "agent_manager_data" / "shared_memory_access_audit.jsonl"
        shared_events = [json.loads(line) for line in shared_audit.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(shared_events[-1]["decision"], "DENIED")
        self.assertEqual(shared_events[-1]["organization_id"], "ORG-B")

    def test_organization_acl_denies_foreign_resource_and_audits_attempt(self):
        policy = DataAccessPolicy({
            ("ORG-A", "organization_member", "read"): frozenset({"AGENT-A1"}),
        })
        access = AuditedDataAccess(self.root, policy)
        with self.assertRaises(DataAccessDenied):
            access.authorize(
                actor_id="AGENT-A1",
                actor_organization_id="ORG-A",
                action="read",
                resource=DataResource(
                    "organization_documents/ORG-B",
                    "ORGANIZATION",
                    organization_id="ORG-B",
                ),
            )
        audit_path = self.root / "agent_manager_data" / "data_access_audit.jsonl"
        events = [json.loads(line) for line in audit_path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(events[-1]["decision"], "DENIED")
        self.assertEqual(events[-1]["resource_id"], "organization_documents/ORG-B")


if __name__ == "__main__":
    unittest.main()
