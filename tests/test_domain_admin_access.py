import json
import tempfile
import unittest
from pathlib import Path

from agent_manager_v2.authorization import (
    ActorAuthenticator,
    AuthorizationError,
    AuthorizationPolicy,
    load_domain_permission_grants,
)
from agent_manager_v2.write_api import DomainCommand, DomainCommandType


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

    def test_policy_authorizes_valid_proof_and_grant(self):
        authenticator = ActorAuthenticator("test-secret-that-is-at-least-32-bytes-long")
        policy = AuthorizationPolicy(
            {("AI-CORPO-000", "recruitment_write"): frozenset({"HR-001"})},
            authenticator,
        )
        actor = authenticator.authenticate("HR-001", "AI-CORPO-000")
        command = DomainCommand(
            operation_id="AUTH-TEST-0001",
            command_type=DomainCommandType.CREATE_APPLICATION,
            actor_id="HR-001",
            actor_organization="AI-CORPO-000",
            reason="Authorization test",
            expected_head_sha="a" * 40,
            expected_record_versions={},
        )
        policy.authorize(actor, command)

    def test_policy_rejects_invalid_proof(self):
        authenticator = ActorAuthenticator("test-secret-that-is-at-least-32-bytes-long")
        policy = AuthorizationPolicy(
            {("AI-CORPO-000", "recruitment_write"): frozenset({"HR-001"})},
            authenticator,
        )
        actor = authenticator.authenticate("HR-001", "AI-CORPO-000")
        forged_actor = type(actor)(actor.actor_id, actor.organization_id, "0" * 64)
        command = DomainCommand(
            operation_id="AUTH-TEST-0002",
            command_type=DomainCommandType.CREATE_APPLICATION,
            actor_id="HR-001",
            actor_organization="AI-CORPO-000",
            reason="Authorization test",
            expected_head_sha="a" * 40,
            expected_record_versions={},
        )
        with self.assertRaises(AuthorizationError):
            policy.authorize(forged_actor, command)

    def test_policy_rejects_actor_without_grant(self):
        authenticator = ActorAuthenticator("test-secret-that-is-at-least-32-bytes-long")
        policy = AuthorizationPolicy(
            {("AI-CORPO-000", "recruitment_write"): frozenset({"HR-001"})},
            authenticator,
        )
        actor = authenticator.authenticate("HR-002", "AI-CORPO-000")
        command = DomainCommand(
            operation_id="AUTH-TEST-0003",
            command_type=DomainCommandType.CREATE_APPLICATION,
            actor_id="HR-002",
            actor_organization="AI-CORPO-000",
            reason="Authorization test",
            expected_head_sha="a" * 40,
            expected_record_versions={},
        )
        with self.assertRaises(AuthorizationError):
            policy.authorize(actor, command)


if __name__ == "__main__":
    unittest.main()
