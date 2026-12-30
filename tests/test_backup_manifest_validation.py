import json
import unittest

from agent_manager_v2.backup_restore import BackupError, build_backup_bundle, verify_backup_bundle


HEAD = "a" * 40


class BackupManifestValidationTests(unittest.TestCase):
    def test_valid_bundle_round_trips(self):
        bundle = build_backup_bundle({"society/registry/agents.csv": "agent_id\n"}, HEAD)
        payload = verify_backup_bundle(bundle)
        self.assertEqual(payload["commit_sha"], HEAD)
        self.assertEqual(payload["files"]["society/registry/agents.csv"]["content"], "agent_id\n")

    def test_non_object_json_is_rejected_with_backup_error(self):
        with self.assertRaises(BackupError):
            verify_backup_bundle(b"[]")

    def test_invalid_commit_sha_is_rejected(self):
        payload = {
            "format": "AI_CORPO_BACKUP_V1",
            "commit_sha": "not-a-commit",
            "files": {},
        }
        with self.assertRaises(BackupError):
            verify_backup_bundle(json.dumps(payload).encode())

    def test_malformed_checksum_is_rejected(self):
        payload = {
            "format": "AI_CORPO_BACKUP_V1",
            "commit_sha": HEAD,
            "files": {
                "example.txt": {"content": "data", "sha256": "bad"},
            },
        }
        with self.assertRaises(BackupError):
            verify_backup_bundle(json.dumps(payload).encode())

    def test_checksum_mismatch_is_rejected(self):
        payload = {
            "format": "AI_CORPO_BACKUP_V1",
            "commit_sha": HEAD,
            "files": {
                "example.txt": {"content": "changed", "sha256": "0" * 64},
            },
        }
        with self.assertRaises(BackupError):
            verify_backup_bundle(json.dumps(payload).encode())


if __name__ == "__main__":
    unittest.main()
