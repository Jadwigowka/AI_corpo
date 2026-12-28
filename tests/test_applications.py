import tempfile
import unittest
from pathlib import Path

from agent_manager_v2.applications import ApplicationDirectory, validate_transition
from agent_manager_v2.directory import SocietyDirectory


class ApplicationTransitionTests(unittest.TestCase):
    def test_valid_transitions(self):
        validate_transition("DRAFT", "SUBMITTED")
        validate_transition("OFFERED", "ACCEPTED_PENDING_HR")
        validate_transition("ACCEPTED_PENDING_HR", "HIRED")

    def test_invalid_transition_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_transition("SUBMITTED", "HIRED")
        with self.assertRaises(ValueError):
            validate_transition("HIRED", "SUBMITTED")

    def test_unknown_status_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_transition("UNKNOWN", "SUBMITTED")

    def test_repository_application_register_is_empty_and_read_only(self):
        root = Path(__file__).resolve().parents[1]
        directory = ApplicationDirectory(root, SocietyDirectory(root))
        self.assertEqual(directory.list(), ())
        self.assertIsNone(directory.get("APP-000001"))

    def test_duplicate_active_application_is_rejected(self):
        root = Path(__file__).resolve().parents[1]
        path = root / "society/applications/APPLICATIONS.csv"
        original = path.read_text(encoding="utf-8")
        try:
            row = "APP-000001,CAND-008,AI-CORPO-000,POS-001,Assistant,2026-12-28T00:00:00Z,SUBMITTED,2026-12-28T00:00:00Z,,,,,,test"
            path.write_text(original + row + "\n" + row.replace("APP-000001", "APP-000002") + "\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                ApplicationDirectory(root)
        finally:
            path.write_text(original, encoding="utf-8")


if __name__ == "__main__":
    unittest.main()
