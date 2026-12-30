import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent_manager_v2.shared_memory_service import SharedMemoryError, SharedMemoryService
from agent_manager_v2.authorization import ActorAuthenticator, AuthorizationPolicy


class SharedMemoryServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        memory = self.root / "shared_memory"
        memory.mkdir()
        (memory / "WORLD_MEMORY.md").write_text("# Public facts\nNo approved events yet.\n", encoding="utf-8")
        (memory / "EVENT_LOG.md").write_text("# Events\nEmpty.\n", encoding="utf-8")
        authenticator = ActorAuthenticator("unit-test-domain-auth-secret-32-bytes")
        actor = authenticator.authenticate("OWNER-001", "AI-CORPO-000")
        policy = AuthorizationPolicy(
            {("GLOBAL", "shared_memory_admin"): frozenset({"OWNER-001"})},
            authenticator,
        )
        self.service = SharedMemoryService(self.root, policy, actor)

    def tearDown(self):
        self.temp.cleanup()

    def test_proposal_queue_access_is_audited_and_requires_verified_admin(self):
        proposal = self.service.propose(
            agent_id="AGENT-001", category="WORLD_FACT",
            title="Queue item", content="Pending public fact.",
            source="Test source.",
        )
        self.assertEqual(self.service.list_proposals()[0]["proposal_id"], proposal["proposal_id"])
        audit = self.root / "agent_manager_data/shared_memory_access_audit.jsonl"
        events = [json.loads(line) for line in audit.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(events[-1]["decision"], "ALLOWED")
        self.assertEqual(events[-1]["action"], "list_shared_memory_proposals")

        denied = SharedMemoryService(self.root, AuthorizationPolicy({}, ActorAuthenticator(
            "unit-test-domain-auth-secret-32-bytes"
        )), self.service.actor)
        with self.assertRaises(SharedMemoryError):
            denied.list_proposals()
        events = [json.loads(line) for line in audit.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(events[-1]["decision"], "DENIED")

        org_only_policy = AuthorizationPolicy(
            {("AI-CORPO-000", "shared_memory_admin"): frozenset({"OWNER-001"})},
            ActorAuthenticator("unit-test-domain-auth-secret-32-bytes"),
        )
        org_only = SharedMemoryService(self.root, org_only_policy, self.service.actor)
        with self.assertRaises(SharedMemoryError):
            org_only.list_proposals()
        events = [json.loads(line) for line in audit.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(events[-1]["decision"], "DENIED")

    def test_shared_memory_access_fails_closed_when_audit_is_a_symlink(self):
        proposal = self.service.propose(
            agent_id="AGENT-001", category="WORLD_FACT",
            title="Queue item", content="Pending public fact.",
            source="Test source.",
        )
        audit = self.root / "agent_manager_data/shared_memory_access_audit.jsonl"
        audit.parent.mkdir(parents=True, exist_ok=True)
        outside = self.root / "outside-audit.jsonl"
        outside.write_text("", encoding="utf-8")
        audit.symlink_to(outside)
        with self.assertRaises(SharedMemoryError):
            self.service.list_proposals()
        self.assertEqual(outside.read_text(encoding="utf-8"), "")

    def test_reads_only_public_world_documents(self):
        result = self.service.read_public_memory()
        self.assertIn("WORLD_MEMORY.md", result)
        self.assertIn("EVENT_LOG.md", result)
        self.assertEqual(len(result), 2)

    def test_agent_proposal_is_stored_as_unapproved(self):
        proposal = self.service.propose(
            agent_id="AGENT-001",
            category="WORLD_FACT",
            title="Observed public fact",
            content="A public event was observed.",
            source="Direct observation; pending verification.",
        )
        self.assertEqual(proposal["approval_status"], "PROPOSED")
        self.assertEqual(proposal["visibility"], "WORLD_PUBLIC")
        lines = (self.root / "agent_manager_data/shared_memory_proposals.jsonl").read_text(encoding="utf-8").splitlines()
        stored = json.loads(lines[0])
        self.assertEqual(stored["proposal_id"], proposal["proposal_id"])

    def test_rejects_credentials_and_private_content(self):
        for content in ("api_key=abc123", "This is a private message from someone."):
            with self.subTest(content=content):
                with self.assertRaises(SharedMemoryError):
                    self.service.propose(
                        agent_id="AGENT-001",
                        category="OTHER",
                        title="Rejected",
                        content=content,
                        source="Agent report",
                    )

    def test_rejects_invalid_timestamp_and_more_secret_formats(self):
        for event_time in ("yesterday", "", "2026-99-99"):
            with self.subTest(event_time=event_time):
                with self.assertRaises(SharedMemoryError):
                    self.service.propose(
                        agent_id="AGENT-001",
                        category="EVENT",
                        title="Invalid timestamp",
                        content="Public event.",
                        source="Test source.",
                        event_time=event_time,
                    )
        for content in ("api_key: abc", "Authorization: Bearer abc", "client_secret=abc"):
            with self.subTest(content=content):
                with self.assertRaises(SharedMemoryError):
                    self.service.propose(
                        agent_id="AGENT-001",
                        category="OTHER",
                        title="Credential test",
                        content=content,
                        source="Test source.",
                    )

    def test_rejects_unknown_category(self):
        with self.assertRaises(SharedMemoryError):
            self.service.propose(
                agent_id="AGENT-001",
                category="PERSONAL",
                title="Private detail",
                content="Should not be stored.",
                source="Agent report",
            )



    def test_owner_approval_publishes_to_public_memory_and_records_audit(self):
        proposal = self.service.propose(
            agent_id="AGENT-001", category="WORLD_FACT",
            title="Approved public fact",
            content="The public registry was reviewed by the owner.",
            source="Verified registry record REG-001.",
            credibility="CONFIRMED",
        )
        secret = "test-shared-memory-owner-secret-32-bytes"
        with patch.dict(os.environ, {"AI_CORPO_SHARED_MEMORY_OWNER_SECRET": secret}):
            approved = self.service.review_proposal(
                proposal["proposal_id"], "APPROVE",
                owner_secret=secret, reason="Source checked.",
            )
            replay = self.service.review_proposal(
                proposal["proposal_id"], "APPROVE",
                owner_secret=secret, reason="Source checked.",
            )
        self.assertEqual(approved["approval_status"], "APPROVED")
        self.assertTrue(replay["idempotent_replay"])
        public = self.service.read_public_memory()["WORLD_MEMORY.md"]
        self.assertIn(proposal["proposal_id"], public)
        self.assertIn("The public registry was reviewed by the owner.", public)
        audit_lines = (
            self.root / "agent_manager_data/shared_memory_review_audit.jsonl"
        ).read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(audit_lines), 1)
        self.assertEqual(json.loads(audit_lines[0])["decision"], "APPROVED")

    def test_event_approval_publishes_to_event_log(self):
        proposal = self.service.propose(
            agent_id="AGENT-001", category="EVENT",
            title="Approved event",
            content="A verified event occurred in the sandbox.",
            source="Event record EVT-001.",
        )
        secret = "test-shared-memory-owner-secret-32-bytes"
        with patch.dict(os.environ, {"AI_CORPO_SHARED_MEMORY_OWNER_SECRET": secret}):
            self.service.review_proposal(
                proposal["proposal_id"], "APPROVE", owner_secret=secret
            )
        memory = self.service.read_public_memory()
        self.assertIn(proposal["proposal_id"], memory["EVENT_LOG.md"])
        self.assertNotIn(proposal["proposal_id"], memory["WORLD_MEMORY.md"])

    def test_rejection_is_audited_but_not_published(self):
        proposal = self.service.propose(
            agent_id="AGENT-001", category="WORLD_FACT",
            title="Rejected fact",
            content="This claim was not supported by evidence.",
            source="Unverified report.",
        )
        secret = "test-shared-memory-owner-secret-32-bytes"
        with patch.dict(os.environ, {"AI_CORPO_SHARED_MEMORY_OWNER_SECRET": secret}):
            rejected = self.service.review_proposal(
                proposal["proposal_id"], "REJECT",
                owner_secret=secret, reason="Insufficient evidence.",
            )
        self.assertEqual(rejected["approval_status"], "REJECTED")
        self.assertNotIn(
            proposal["proposal_id"],
            self.service.read_public_memory()["WORLD_MEMORY.md"],
        )
        self.assertEqual(len(self.service.list_proposals("REJECTED")), 1)

    def test_review_fails_closed_without_owner_secret(self):
        proposal = self.service.propose(
            agent_id="AGENT-001", category="WORLD_FACT",
            title="Pending fact",
            content="Awaiting an owner decision.",
            source="Test source.",
        )
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(SharedMemoryError, "review is disabled"):
                self.service.review_proposal(
                    proposal["proposal_id"], "APPROVE", owner_secret="anything"
                )
        self.assertEqual(
            self.service.list_proposals("PROPOSED")[0]["proposal_id"],
            proposal["proposal_id"],
        )

    def test_public_memory_refresh_reads_newly_published_content_without_recreation(self):
        proposal = self.service.propose(
            agent_id="AGENT-001", category="WORLD_FACT",
            title="Hot refreshed fact",
            content="Newly approved content is visible on the next context read.",
            source="Verified source.",
        )
        secret = "test-shared-memory-owner-secret-32-bytes"
        with patch.dict(os.environ, {"AI_CORPO_SHARED_MEMORY_OWNER_SECRET": secret}):
            self.service.review_proposal(
                proposal["proposal_id"], "APPROVE", owner_secret=secret
            )
        refreshed = self.service.read_public_memory()
        self.assertIn(proposal["proposal_id"], refreshed["WORLD_MEMORY.md"])

if __name__ == "__main__":
    unittest.main()
