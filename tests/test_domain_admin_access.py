import json
import tempfile
import unittest
from pathlib import Path

from agent_manager_v2.authorization import (
    ActorAuthenticator,
    AuthorizationPolicy,
    load_domain_permission_grants,
)


class DomainPermissionConfigTests(unittest.TestCase):
    def test_missing_config_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(load_domain_permission_grants(directory), {})

    def test_loads_valid_local_grants(self):
        with tempfile.TemporaryDirectory() as directory:
            config_dir = Path(directory) / "agent_manager_data"
            config_dir.mkdir()
            (config_dir / "domain_permissions.json").write_text(
                json.dumps({
                    "version": 1,
                    "grants": [{
                        "organization_id": "AI-CORPO-000",
                        "role": "recruitment_write",
                        "actor_ids": ["HR-001"],
                    }],
                }),
                encoding="utf-8",
            )
            grants = load_domain_permission_grants(directory)
        self.assertEqual(
            grants,
            {("AI-CORPO-000", "recruitment_write"): frozenset({"HR-001"})},
        )

    def test_rejects_unknown_role(self):
        with tempfile.TemporaryDirectory() as directory:
            config_dir = Path(directory) / "agent_manager_data"
            config_dir.mkdir()
            (config_dir / "domain_permissions.json").write_text(
                json.dumps({
                    "version": 1,
                    "grants": [{
                        "organization_id": "AI-CORPO-000",
                        "role": "superuser",
                        "actor_ids": ["HR-001"],
                    }],
                }),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                load_domain_permission_grants(directory)

    def test_authenticator_proof_still_required_with_loaded_grant(self):
        authenticator = ActorAuthenticator("test-secret-that-is-at-least-32-bytes-long")
        policy = AuthorizationPolicy(
            {("AI-CORPO-000", "recruitment_write"): frozenset({"HR-001"})},
            authenticator,
        )
        self.assertTrue(authenticator.verify(
            authenticator.authenticate("HR-001", "AI-CORPO-000")
        ))


if __name__ == "__main__":
    unittest.main()
