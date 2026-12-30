import json
import tempfile
import unittest
from pathlib import Path

from agent_manager_v2.backup_restore import (
    BackupError,
    create_external_backup,
    restore_backup_bundle,
    verify_backup_bundle,
)


HEAD = "a" * 40


class ExternalBackupRestoreTests(unittest.TestCase):
    def test_backup_is_created_outside_repository_and_restores_exact_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            repository = root / "repository"
            repository.mkdir()
            destination = root / "backups" / "ai-corpo.backup"
            source_files = {
                "society/registry/agents.csv": "agent_id,display_name\nA-1,Example\n",
                "agent_manager_data/cycle_board.md": "# Local board\n",
            }

            backup_path = create_external_backup(
                source_files, HEAD, destination, repository
            )

            self.assertTrue(backup_path.is_file())
            self.assertFalse(backup_path.is_relative_to(repository))
            payload = verify_backup_bundle(backup_path.read_bytes())
            self.assertEqual(payload["commit_sha"], HEAD)

            restore_path = root / "restored"
            restored = restore_backup_bundle(backup_path.read_bytes(), restore_path)
            self.assertEqual(
                set(restored),
                {"society/registry/agents.csv", "agent_manager_data/cycle_board.md"},
            )
            for relative, expected in source_files.items():
                self.assertEqual(
                    (restore_path / relative).read_text(encoding="utf-8"), expected
                )

    def test_backup_inside_repository_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            repository = Path(temporary) / "repository"
            repository.mkdir()
            with self.assertRaises(BackupError):
                create_external_backup(
                    {"example.txt": "data"},
                    HEAD,
                    repository / "backup.json",
                    repository,
                )
            self.assertEqual(list(repository.iterdir()), [])

    def test_existing_backup_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            repository = root / "repository"
            repository.mkdir()
            destination = root / "backup.json"
            destination.write_bytes(b"keep existing")
            with self.assertRaises(BackupError):
                create_external_backup(
                    {"example.txt": "new data"}, HEAD, destination, repository
                )
            self.assertEqual(destination.read_bytes(), b"keep existing")

    def test_corrupt_backup_is_rejected_before_restore_writes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            repository = root / "repository"
            repository.mkdir()
            backup = create_external_backup(
                {"example.txt": "original"}, HEAD, root / "backup.json", repository
            )
            payload = json.loads(backup.read_text(encoding="utf-8"))
            payload["files"]["example.txt"]["content"] = "tampered"
            restore_destination = root / "restore"
            with self.assertRaises(BackupError):
                restore_backup_bundle(
                    json.dumps(payload).encode("utf-8"), restore_destination
                )
            self.assertFalse(restore_destination.exists())


if __name__ == "__main__":
    unittest.main()
