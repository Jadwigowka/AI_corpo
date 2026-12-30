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
from agent_manager_v2.domain_write_service import DomainWriteService
from agent_manager_v2.github_data_adapter import GitHubDataAdapter
from agent_manager_v2.write_api import (
    DomainCommand,
    DomainCommandType,
    DomainSnapshot,
    DomainWritePlanner,
)


HEAD = "a" * 40
APPLICATIONS_PATH = "society/applications/APPLICATIONS.csv"
OPENINGS_PATH = "society/applications/RECRUITMENT_OPENINGS.csv"
APPLICATIONS_HEADER = (
    "application_id,agent_id,organization_id,opening_id,position_id,"
    "position_title_snapshot,submitted_at,status,status_updated_at,"
    "applicant_note,decision_by,decision_note,offer_reference,expires_at,source_reference\n"
)
OPENINGS_HEADER = (
    "opening_id,organization_id,position_id,position_title_snapshot,status,"
    "opened_at,closes_at,approved_by,approval_reference,max_applications,source_reference\n"
)


class NoNetworkTransport:
    def __init__(self):
        self.calls = []

    def request(self, method, path, payload=None):
        self.calls.append((method, path, payload))
        raise AssertionError("Integration dry-run must not access the network.")


class DomainAdminWriteIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.root = Path(self.temp_dir.name)
        config_dir = self.root / "agent_manager_data"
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
        self.secret = "integration-test-secret-with-at-least-32-bytes"
        self.authenticator = ActorAuthenticator(self.secret)
        self.transport = NoNetworkTransport()
        self.service = DomainWriteService(
            planner=DomainWritePlanner(),
            authorization=AuthorizationPolicy({}),
            adapter=GitHubDataAdapter(
                self.transport, "Jadwigowka/AI_corpo", "main"
            ),
            writes_enabled=False,
        )
        self.snapshot = DomainSnapshot(
            HEAD,
            {
                APPLICATIONS_PATH: APPLICATIONS_HEADER,
                OPENINGS_PATH: OPENINGS_HEADER,
            },
            {},
        )
        self.command = DomainCommand(
            operation_id="INTEG-00000001",
            command_type=DomainCommandType.CREATE_APPLICATION,
            actor_id="HR-001",
            actor_organization="AI-CORPO-000",
            reason="Integration test of trusted admin flow",
            expected_head_sha=HEAD,
            expected_record_versions={},
        )
        self.proposed = {
            APPLICATIONS_PATH: APPLICATIONS_HEADER
            + "APP-INT-1,AGENT-INT-1,AI-CORPO-000,,POS-1,Engineer,,DRAFT,,,,,,,\n"
        }

    def test_local_grant_authenticates_actor_and_prepares_domain_plan(self):
        grants = load_domain_permission_grants(self.root)
        actor = self.authenticator.authenticate("HR-001", "AI-CORPO-000")
        policy = AuthorizationPolicy(grants, self.authenticator)
        self.service.set_authorization(policy)

        plan = self.service.prepare(actor, self.command, self.snapshot, self.proposed)

        self.assertEqual(plan.operation_id, "INTEG-00000001")
        self.assertEqual(plan.base_commit_sha, HEAD)
        self.assertEqual(tuple(change.path for change in plan.changes), (APPLICATIONS_PATH,))
        self.assertEqual(self.transport.calls, [])

    def test_logout_policy_revokes_previous_admin_session(self):
        grants = load_domain_permission_grants(self.root)
        actor = self.authenticator.authenticate("HR-001", "AI-CORPO-000")
        self.service.set_authorization(AuthorizationPolicy(grants, self.authenticator))
        self.service.prepare(actor, self.command, self.snapshot, self.proposed)

        self.service.set_authorization(AuthorizationPolicy({}))

        with self.assertRaises(AuthorizationError):
            self.service.prepare(actor, self.command, self.snapshot, self.proposed)
        self.assertEqual(self.transport.calls, [])

    def test_actor_from_another_organization_is_rejected(self):
        grants = load_domain_permission_grants(self.root)
        self.service.set_authorization(AuthorizationPolicy(grants, self.authenticator))
        foreign_actor = self.authenticator.authenticate("HR-001", "OTHER-ORG")

        with self.assertRaises(AuthorizationError):
            self.service.prepare(foreign_actor, self.command, self.snapshot, self.proposed)
        self.assertEqual(self.transport.calls, [])


if __name__ == "__main__":
    unittest.main()
