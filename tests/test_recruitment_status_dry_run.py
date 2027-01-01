import unittest

from agent_manager_v2.application_history import APPLICATIONS_PATH
from agent_manager_v2.authorization import ActorAuthenticator, AuthorizationPolicy, AuthorizationError
from agent_manager_v2.domain_write_service import DomainWriteService, DomainWritesDisabled
from agent_manager_v2.github_data_adapter import GitHubDataAdapter
from agent_manager_v2.recruitment_history import (
    OPENINGS_PATH,
    RECRUITMENT_HISTORY_PATH,
    build_recruitment_status_update,
)
from agent_manager_v2.write_api import (
    DomainCommand,
    DomainCommandType,
    DomainSnapshot,
    DomainWritePlanner,
    PlanConflictError,
    PlanValidationError,
)


HEAD = "a" * 40
APPLICATIONS_HEADER = (
    "application_id,agent_id,organization_id,opening_id,position_id,"
    "position_title_snapshot,submitted_at,status,status_updated_at,"
    "applicant_note,decision_by,decision_note,offer_reference,expires_at,source_reference\n"
)
OPENINGS_HEADER = (
    "opening_id,organization_id,position_id,position_title_snapshot,status,"
    "opened_at,closes_at,approved_by,approval_reference,max_applications,source_reference\n"
)
HISTORY_HEADER = (
    "event_id,opening_id,previous_status,next_status,changed_at,changed_by,approval_reference\n"
)
DRAFT_OPENING = (
    OPENINGS_HEADER
    + "OPEN-001,AI-CORPO-000,POS-001,Engineer,DRAFT,,,,,5,\n"
)


class NoNetworkTransport:
    def __init__(self):
        self.calls = []

    def request(self, method, path, payload=None):
        self.calls.append((method, path, payload))
        raise AssertionError("Dry-run must not call the GitHub transport.")


class RecruitmentStatusDryRunIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.authenticator = ActorAuthenticator(
            "test-secret-that-is-at-least-32-bytes-long"
        )
        self.actor = self.authenticator.authenticate("HR-001", "AI-CORPO-000")
        self.policy = AuthorizationPolicy(
            {("AI-CORPO-000", "recruitment_admin"): frozenset({"HR-001"})},
            self.authenticator,
        )
        self.transport = NoNetworkTransport()
        self.service = DomainWriteService(
            planner=DomainWritePlanner(),
            authorization=self.policy,
            adapter=GitHubDataAdapter(
                self.transport, "Jadwigowka/AI_corpo", "main"
            ),
        )
        self.snapshot = DomainSnapshot(
            HEAD,
            {
                APPLICATIONS_PATH: APPLICATIONS_HEADER,
                OPENINGS_PATH: DRAFT_OPENING,
                RECRUITMENT_HISTORY_PATH: HISTORY_HEADER,
            },
            {"opening:OPEN-001": "record-version-1"},
        )
        self.proposed = build_recruitment_status_update(
            DRAFT_OPENING,
            HISTORY_HEADER,
            event_id="EVT-STATUS-001",
            opening_id="OPEN-001",
            next_status="CANCELLED",
            updated_at="2027-01-02",
            changed_by="HR-001",
        )
        self.command = DomainCommand(
            operation_id="PREVIEW-STATUS-001",
            command_type=DomainCommandType.UPDATE_RECRUITMENT_STATUS,
            actor_id="HR-001",
            actor_organization="AI-CORPO-000",
            reason="Integration test of a read-only recruitment status preview.",
            expected_head_sha=HEAD,
            expected_record_versions={
                "opening:OPEN-001": "record-version-1"
            },
        )

    def test_prepares_both_registers_without_network_or_persistence(self):
        plan = self.service.prepare(
            self.actor, self.command, self.snapshot, self.proposed
        )
        self.assertEqual(
            {change.path for change in plan.changes},
            {OPENINGS_PATH, RECRUITMENT_HISTORY_PATH},
        )
        self.assertEqual(plan.base_commit_sha, HEAD)
        self.assertEqual(self.transport.calls, [])

        with self.assertRaises(DomainWritesDisabled):
            self.service.execute(
                self.actor,
                self.command,
                self.snapshot,
                self.proposed,
                timestamp="2027-01-02T00:00:00Z",
            )
        self.assertEqual(self.transport.calls, [])

    def test_rejects_non_atomic_single_register_update(self):
        with self.assertRaisesRegex(
            PlanValidationError, "must change RECRUITMENT_OPENINGS.csv and RECRUITMENT_STATUS_HISTORY.csv atomically"
        ):
            self.service.prepare(
                self.actor,
                self.command,
                self.snapshot,
                {OPENINGS_PATH: self.proposed[OPENINGS_PATH]},
            )
        self.assertEqual(self.transport.calls, [])

    def test_rejects_stale_repository_head(self):
        stale_command = DomainCommand(
            operation_id="PREVIEW-STATUS-002",
            command_type=DomainCommandType.UPDATE_RECRUITMENT_STATUS,
            actor_id="HR-001",
            actor_organization="AI-CORPO-000",
            reason="Stale snapshot regression test.",
            expected_head_sha="b" * 40,
            expected_record_versions={
                "opening:OPEN-001": "record-version-1"
            },
        )
        with self.assertRaises(PlanConflictError):
            self.service.prepare(
                self.actor, stale_command, self.snapshot, self.proposed
            )
        self.assertEqual(self.transport.calls, [])

    def test_rejects_stale_opening_record_version(self):
        stale_command = DomainCommand(
            operation_id="PREVIEW-STATUS-003",
            command_type=DomainCommandType.UPDATE_RECRUITMENT_STATUS,
            actor_id="HR-001",
            actor_organization="AI-CORPO-000",
            reason="Stale record regression test.",
            expected_head_sha=HEAD,
            expected_record_versions={
                "opening:OPEN-001": "old-record-version"
            },
        )
        with self.assertRaises(PlanConflictError):
            self.service.prepare(
                self.actor, stale_command, self.snapshot, self.proposed
            )
        self.assertEqual(self.transport.calls, [])

    def test_rejects_actor_without_recruitment_admin_grant(self):
        unauthorized = self.authenticator.authenticate(
            "HR-002", "AI-CORPO-000"
        )
        command = DomainCommand(
            operation_id="PREVIEW-STATUS-004",
            command_type=DomainCommandType.UPDATE_RECRUITMENT_STATUS,
            actor_id="HR-002",
            actor_organization="AI-CORPO-000",
            reason="Authorization regression test.",
            expected_head_sha=HEAD,
            expected_record_versions={
                "opening:OPEN-001": "record-version-1"
            },
        )
        with self.assertRaises(AuthorizationError):
            self.service.prepare(
                unauthorized, command, self.snapshot, self.proposed
            )
        self.assertEqual(self.transport.calls, [])


if __name__ == "__main__":
    unittest.main()
