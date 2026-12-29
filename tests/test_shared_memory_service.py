import json
import tempfile
import unittest
from pathlib import Path

from agent_manager_v2.shared_memory_service import SharedMemoryError, SharedMemoryService


class SharedMemoryServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        memory = self.root / "shared_memory"
        memory.mkdir()
        (memory / "WORLD_MEMORY.md").write_text("# Public facts\nNo approved events yet.\n", encoding="utf-8")
        (memory / "EVENT_LOG.md").write_text("# Events\nEmpty.\n", encoding="utf-8")
        self.service = SharedMemoryService(self.root)

    def tearDown(self):
        self.temp.cleanup()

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


if __name__ == "__main__":
    unittest.main()
