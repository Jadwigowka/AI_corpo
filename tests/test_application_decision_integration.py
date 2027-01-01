import json
import tempfile
import unittest
from pathlib import Path

from agent_manager_v2.application_history import (
    APPLICATIONS_PATH,
    STATUS_HISTORY_PATH,
    STATUS_HISTORY_FIELDS,
    build_application_status_update,
)
from agent_manager_v2.authorization import (
    ActorAuthenticator,
    AuthorizationPolicy,
    load_domain_permission_grants,
)
from agent_manager_v2.domain_write_service import DomainWriteService, DomainWritesDisabled
from agent_manager_v2.github_data_adapter import GitHubDataAdapter
from agent_manager_v2.write_api import (
    DomainCommand,
    DomainCommandType,
    DomainSnapshot,
    DomainWritePlanner,
    PlanConflictError,
)


HEAD = "a" * 40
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
APPLICATION_ROW = (
    "APP-INT-001,AGENT-INT-001,AI-CORPO-000,OPEN-INT-001,POS-001,"
    "Engineer,2027-01-01,SUBMITTED,2027-01-01,,,,,,\n"
)
OPENING_ROW = (
    "OPEN-INT-001,AI-CORPO-000,POS-001,Engineer,OPEN,"
    "2027-01-01,,HR-001,APPROVAL-001,10,\n"
)
EMPTY_HISTORY = ",".join(STATUS_HISTORY_FIELDS) + "\n"


class NoNetworkTransport:
    def __init__(self):
        self.calls = []

    def request(self, method, path, payload=None):
        self.calls.append((method, path, payload))
        raise AssertionError("A dry-run recruitment decision must not access the network.")


class RecruitmentDecisionIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.root = Path(self.temp_dir.name)
        data_dir = self.root / "agent_manager_data"
        data_dir.mkdir()
        (data_dir / "domain_permissions.json").write_text(
            json.dumps({
                "version": 1,
                "grants": [{
                    "organization_id": "AI-CORPO-000",
                    "role": "recruitment_decide",
                    "actor_ids": ["HR-001"],
                }],
            }),
            encoding="utf-8",
        )
        self.authenticator = ActorAuthenticator(
            "recruitment-integration-secret-at-least-32-bytes"
        )
        grants = load_domain_permission_grants(self.root)
        self.policy = AuthorizationPolicy(grants, self.authenticator)
        self.transport = NoNetworkTransport()
        self.service = DomainWriteService(
            planner=DomainWritePlanner(),
            authorization=self.policy,
            adapter=GitHubDataAdapter(
                self.transport, "Jadwigowka/AI_corpo", "main"
            ),
            writes_enabled=False,
        )
        self.actor = self.authenticator.authenticate("HR-001", "AI-CORPO-000")
        self.applications = APPLICATIONS_HEADER + APPLICATION_ROW
        self.openings = OPENINGS_HEADER + OPENING_ROW
        self.snapshot = DomainSnapshot(
            HEAD,
            {
                APPLICATIONS_PATH: self.applications,
                STATUS_HISTORY_PATH: EMPTY_HISTORY,
                OPENINGS_PATH: self.openings,
            },
            {"APP-INT-001": "record-version-1"},
        )
        self.command = DomainCommand(
            operation_id="DECISION-INT-0001",
            command_type=DomainCommandType.UPDATE_APPLICATION_STATUS,
            actor_id="HR-001",
            actor_organization="AI-CORPO-000",
            reason="Integration test of a reviewed recruitment decision",
            expected_head_sha=HEAD,
            expected_record_versions={"APP-INT-001": "record-version-1"},
        )

    def test_authenticated_decision_prepares_both_registers_without_writing(self):
        proposed = build_application_status_update(
            self.applications,
            EMPTY_HISTORY,
            event_id="EVENT-INT-001",
            application_id="APP-INT-001",
            next_status="UNDER_REVIEW",
            updated_at="2027-01-01",
            changed_by="HR-001",
            decision_note="Meets initial requirements",
        )

        plan = self.service.prepare(
            self.actor, self.command, self.snapshot, proposed
        )

        self.assertEqual(plan.base_commit_sha, HEAD)
        self.assertEqual(
            {change.path for change in plan.changes},
            {APPLICATIONS_PATH, STATUS_HISTORY_PATH},
        )
        self.assertEqual(
            {change.path: change.content for change in plan.changes},
            proposed,
        )
        self.assertEqual(self.transport.calls, [])

        with self.assertRaises(DomainWritesDisabled):
            self.service.execute(
                self.actor,
                self.command,
                self.snapshot,
                proposed,
                timestamp="2027-01-01T12:00:00Z",
            )

        self.assertEqual(self.transport.calls, [])

    def test_decision_is_rejected_without_recruitment_decide_grant(self):
        actor_without_grant = self.authenticator.authenticate(
            "HR-002", "AI-CORPO-000"
        )
        proposed = build_application_status_update(
            self.applications,
            EMPTY_HISTORY,
            event_id="EVENT-INT-002",
            application_id="APP-INT-001",
            next_status="UNDER_REVIEW",
            updated_at="2027-01-01",
            changed_by="HR-002",
        )

        with self.assertRaises(PermissionError):
            self.service.prepare(
                actor_without_grant, self.command, self.snapshot, proposed
            )

        self.assertEqual(self.transport.calls, [])


    def test_decision_is_rejected_when_repository_head_is_stale(self):
        stale_command = DomainCommand(
            operation_id="DECISION-INT-0002",
            command_type=DomainCommandType.UPDATE_APPLICATION_STATUS,
            actor_id="HR-001",
            actor_organization="AI-CORPO-000",
            reason="Stale snapshot regression test",
            expected_head_sha="b" * 40,
            expected_record_versions={"APP-INT-001": "record-version-1"},
        )
        proposed = build_application_status_update(
            self.applications,
            EMPTY_HISTORY,
            event_id="EVENT-INT-003",
            application_id="APP-INT-001",
            next_status="UNDER_REVIEW",
            updated_at="2027-01-01",
            changed_by="HR-001",
        )

        with self.assertRaises(PlanConflictError):
            self.service.prepare(
                self.actor, stale_command, self.snapshot, proposed
            )

        self.assertEqual(self.transport.calls, [])

    def test_decision_is_rejected_when_application_record_version_is_stale(self):
        stale_command = DomainCommand(
            operation_id="DECISION-INT-0003",
            command_type=DomainCommandType.UPDATE_APPLICATION_STATUS,
            actor_id="HR-001",
            actor_organization="AI-CORPO-000",
            reason="Stale record version regression test",
            expected_head_sha=HEAD,
            expected_record_versions={"APP-INT-001": "old-record-version"},
        )
        proposed = build_application_status_update(
            self.applications,
            EMPTY_HISTORY,
            event_id="EVENT-INT-004",
            application_id="APP-INT-001",
            next_status="UNDER_REVIEW",
            updated_at="2027-01-01",
            changed_by="HR-001",
        )

        with self.assertRaises(PlanConflictError):
            self.service.prepare(
                self.actor, stale_command, self.snapshot, proposed
            )

        self.assertEqual(self.transport.calls, [])


if __name__ == "__main__":
    unittest.main()
