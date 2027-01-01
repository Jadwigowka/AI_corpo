import json
from dataclasses import asdict
import tempfile
import unittest
from pathlib import Path

from agent_manager_v2.authorization import (
    ActorAuthenticator,
    AuthenticatedActor,
    AuthorizationError,
    AuthorizationPolicy,
)
from agent_manager_v2.backup_restore import (
    BackupError,
    build_backup_bundle,
    restore_backup_bundle,
    verify_backup_bundle,
)
from agent_manager_v2.domain_write_service import DomainWriteService, DomainWritesDisabled
from agent_manager_v2.domain_validation import (
    APPLICATIONS_PATH,
    OPENINGS_PATH,
    DomainValidationError,
    validate_application_registries,
)
from agent_manager_v2.github_data_adapter import (
    AUDIT_LOG_PATH,
    OPERATION_LEDGER_PATH,
    GitHubDataAdapter,
    GitHubWriteConflict,
)
from agent_manager_v2.operation_ledger import (
    OperationLedger,
    OperationLedgerError,
    OperationRecord,
    OperationStatus,
)
from agent_manager_v2.write_api import (
    DomainCommand,
    DomainCommandType,
    DomainSnapshot,
    DomainWritePlanner,
)


HEAD = "a" * 40
APP_HEADER = (
    "application_id,agent_id,organization_id,opening_id,position_id,"
    "position_title_snapshot,submitted_at,status,status_updated_at,"
    "applicant_note,decision_by,decision_note,offer_reference,expires_at,source_reference\n"
)
OPEN_HEADER = (
    "opening_id,organization_id,position_id,position_title_snapshot,status,"
    "opened_at,closes_at,approved_by,approval_reference,max_applications,source_reference\n"
)


def make_command(**overrides):
    values = {
        "operation_id": "OP-00000001",
        "command_type": DomainCommandType.CREATE_APPLICATION,
        "actor_id": "HR-001",
        "actor_organization": "AI-CORPO-000",
        "reason": "Approved recruitment test",
        "expected_head_sha": HEAD,
        "expected_record_versions": {},
    }
    values.update(overrides)
    return DomainCommand(**values)


class FakeTransport:
    def __init__(self):
        self.calls = []
        self.tree_entries = None
        self.branch_sha = HEAD

    def request(self, method, path, payload=None):
        self.calls.append((method, path, payload))
        if method == "GET" and "/git/ref/" in path:
            return {"object": {"sha": self.branch_sha}}
        if method == "GET" and "/git/commits/" in path:
            return {"tree": {"sha": "b" * 40}}
        if method == "POST" and path.endswith("/git/blobs"):
            return {"sha": "c" * 40}
        if method == "POST" and path.endswith("/git/trees"):
            self.tree_entries = payload["tree"]
            return {"sha": "d" * 40}
        if method == "POST" and path.endswith("/git/commits"):
            return {"sha": "e" * 40}
        if method == "PATCH" and "/git/refs/" in path:
            return {"object": {"sha": "e" * 40}}
        raise AssertionError((method, path, payload))


class OperationLedgerTests(unittest.TestCase):
    def make_record(self, **overrides):
        values = {
            "operation_id": "OP-00000001",
            "command_sha256": "1" * 64,
            "plan_sha256": "2" * 64,
            "status": OperationStatus.COMMITTED,
            "actor_id": "HR-001",
            "actor_organization": "AI-CORPO-000",
            "reason": "Approved",
            "created_at": "2026-12-28T12:00:00Z",
            "result": "Committed",
        }
        values.update(overrides)
        return OperationRecord(**values)

    def test_round_trip_jsonl(self):
        ledger = OperationLedger()
        ledger.reserve(self.make_record())
        restored = OperationLedger.from_jsonl(ledger.to_jsonl())
        self.assertEqual(restored.get("OP-00000001"), self.make_record())

    def test_same_operation_is_idempotent(self):
        ledger = OperationLedger()
        record = self.make_record()
        ledger.reserve(record)
        self.assertEqual(ledger.reserve(record), record)
        self.assertEqual(len(ledger.records()), 1)

    def test_rejects_reused_id_with_different_hash(self):
        ledger = OperationLedger()
        ledger.reserve(self.make_record())
        with self.assertRaises(OperationLedgerError):
            ledger.reserve(self.make_record(plan_sha256="3" * 64))

    def test_rejects_duplicate_ids_when_loading(self):
        record = self.make_record()
        line = json.dumps({**asdict(record), "status": record.status.value})
        with self.assertRaises(OperationLedgerError):
            OperationLedger.from_jsonl(line + "\n" + line)


class AuthorizationTests(unittest.TestCase):
    def test_requires_valid_local_proof_trusted_grant_and_matching_identity(self):
        authenticator = ActorAuthenticator("test-secret-that-is-at-least-32-bytes-long")
        policy = AuthorizationPolicy({
            ("AI-CORPO-000", "recruitment_write"): frozenset({"HR-001"})
        }, authenticator)
        command = make_command()
        actor = authenticator.authenticate("HR-001", "AI-CORPO-000")
        policy.authorize(actor, command)
        with self.assertRaises(AuthorizationError):
            policy.authorize(authenticator.authenticate("HR-002", "AI-CORPO-000"), command)
        with self.assertRaises(AuthorizationError):
            policy.authorize(AuthenticatedActor("HR-001", "AI-CORPO-000", "0" * 64), command)
        with self.assertRaises(AuthorizationError):
            policy.authorize(
                authenticator.authenticate("HR-001", "OTHER-ORG"),
                command,
            )

    def test_authenticator_rejects_short_secret(self):
        with self.assertRaises(ValueError):
            ActorAuthenticator("too-short")


class DomainValidationTests(unittest.TestCase):
    def test_empty_canonical_registries_are_valid(self):
        validate_application_registries({
            APPLICATIONS_PATH: APP_HEADER,
            OPENINGS_PATH: OPEN_HEADER,
        })

    def test_draft_opening_is_valid_without_approval_metadata(self):
        row = "OPEN-1,AI-CORPO-000,POS-1,Engineer,DRAFT,,,,,5,\n"
        validate_application_registries({
            APPLICATIONS_PATH: APP_HEADER,
            OPENINGS_PATH: OPEN_HEADER + row,
        })

    def test_opening_requires_approval_metadata(self):
        row = "OPEN-1,AI-CORPO-000,POS-1,Engineer,OPEN,2026-12-28,,,,5,\n"
        with self.assertRaises(DomainValidationError):
            validate_application_registries({
                APPLICATIONS_PATH: APP_HEADER,
                OPENINGS_PATH: OPEN_HEADER + row,
            })

    def test_submitted_application_must_reference_an_opening(self):
        row = "APP-1,AGENT-1,AI-CORPO-000,,POS-1,Engineer,2026-12-28,SUBMITTED,2026-12-28,,,,,,\n"
        with self.assertRaises(DomainValidationError):
            validate_application_registries({
                APPLICATIONS_PATH: APP_HEADER + row,
                OPENINGS_PATH: OPEN_HEADER,
            })

    def test_blocks_hired_status_without_hr_transaction(self):
        row = "APP-1,AGENT-1,AI-CORPO-000,,POS-1,Engineer,,HIRED,,,,,,,\n"
        with self.assertRaises(DomainValidationError):
            validate_application_registries({
                APPLICATIONS_PATH: APP_HEADER + row,
                OPENINGS_PATH: OPEN_HEADER,
            })

    def test_rejects_duplicate_open_position(self):
        row1 = "OPEN-1,AI-CORPO-000,POS-1,Engineer,OPEN,2026-12-28,,HR-001,DEC-1,5,\n"
        row2 = "OPEN-2,AI-CORPO-000,POS-1,Engineer,OPEN,2026-12-28,,HR-001,DEC-2,5,\n"
        with self.assertRaises(DomainValidationError):
            validate_application_registries({
                APPLICATIONS_PATH: APP_HEADER,
                OPENINGS_PATH: OPEN_HEADER + row1 + row2,
            })


class GitHubDataAdapterTests(unittest.TestCase):
    def test_commits_domain_data_ledger_and_audit_in_one_tree(self):
        transport = FakeTransport()
        adapter = GitHubDataAdapter(transport, "Jadwigowka/AI_corpo", "main")
        plan = DomainWritePlanner().build_plan(
            make_command(),
            DomainSnapshot(HEAD, {APPLICATIONS_PATH: APP_HEADER}, {}),
            {APPLICATIONS_PATH: APP_HEADER + "APP-1,AGENT-1,AI-CORPO-000,,POS-1,Engineer,,DRAFT,,,,,,,\n"},
        )
        result = adapter.commit(plan, operation_ledger="{}", audit_log="{}")
        self.assertEqual(result.commit_sha, "e" * 40)
        self.assertEqual(
            {item["path"] for item in transport.tree_entries},
            {APPLICATIONS_PATH, OPERATION_LEDGER_PATH, AUDIT_LOG_PATH},
        )
        self.assertEqual(transport.calls[-1][0], "PATCH")
        self.assertIs(transport.calls[-1][2]["force"], False)

    def test_rejects_stale_branch_head_before_creating_blobs(self):
        transport = FakeTransport()
        transport.branch_sha = "f" * 40
        adapter = GitHubDataAdapter(transport, "Jadwigowka/AI_corpo", "main")
        plan = DomainWritePlanner().build_plan(
            make_command(),
            DomainSnapshot(HEAD, {APPLICATIONS_PATH: APP_HEADER}, {}),
            {APPLICATIONS_PATH: APP_HEADER + "APP-1,AGENT-1,AI-CORPO-000,,POS-1,Engineer,,DRAFT,,,,,,,\n"},
        )
        with self.assertRaises(GitHubWriteConflict):
            adapter.commit(plan, operation_ledger="", audit_log="")
        self.assertEqual(len(transport.calls), 1)

    def test_rejects_unauthorized_path_before_network_calls(self):
        transport = FakeTransport()
        adapter = GitHubDataAdapter(transport, "Jadwigowka/AI_corpo", "main")
        plan = DomainWritePlanner().build_plan(
            make_command(),
            DomainSnapshot(HEAD, {APPLICATIONS_PATH: APP_HEADER}, {}),
            {APPLICATIONS_PATH: APP_HEADER + "APP-1,AGENT-1,AI-CORPO-000,,POS-1,Engineer,,DRAFT,,,,,,,\n"},
        )
        object.__setattr__(plan, "changes", plan.changes + (plan.changes[0].__class__(
            "organizations/corporations/AI-CORPO-000/HR/data.csv", "x", None, "0" * 64
        ),))
        with self.assertRaises(ValueError):
            adapter.commit(plan, operation_ledger="", audit_log="")
        self.assertEqual(transport.calls, [])


class DomainWriteServiceTests(unittest.TestCase):
    def test_open_recruitment_creation_requires_history_register(self):
        from agent_manager_v2.recruitment_history import RECRUITMENT_HISTORY_PATH
        from agent_manager_v2.write_api import PlanValidationError

        command = make_command(command_type=DomainCommandType.CREATE_RECRUITMENT_OPENING)
        snapshot = DomainSnapshot(
            HEAD,
            {APPLICATIONS_PATH: APP_HEADER, OPENINGS_PATH: OPEN_HEADER,
             RECRUITMENT_HISTORY_PATH: "event_id,opening_id,previous_status,next_status,changed_at,changed_by,approval_reference\\n"},
            {},
        )
        open_row = "OPEN-001,AI-CORPO-000,POS-001,Engineer,OPEN,2027-01-01,,HR-001,APPROVAL-001,,\\n"
        with self.assertRaisesRegex(PlanValidationError, "initial status history"):
            DomainWritePlanner().build_plan(
                command, snapshot, {OPENINGS_PATH: OPEN_HEADER + open_row},
            )

    def test_prepare_is_allowed_but_execution_is_disabled_by_default(self):
        authenticator = ActorAuthenticator("test-secret-that-is-at-least-32-bytes-long")
        actor = authenticator.authenticate("HR-001", "AI-CORPO-000")
        policy = AuthorizationPolicy({
            ("AI-CORPO-000", "recruitment_write"): frozenset({"HR-001"})
        }, authenticator)
        transport = FakeTransport()
        service = DomainWriteService(
            planner=DomainWritePlanner(),
            authorization=policy,
            adapter=GitHubDataAdapter(transport, "Jadwigowka/AI_corpo", "main"),
        )
        snapshot = DomainSnapshot(
            HEAD,
            {APPLICATIONS_PATH: APP_HEADER, OPENINGS_PATH: OPEN_HEADER},
            {},
        )
        proposed = {
            APPLICATIONS_PATH: APP_HEADER
            + "APP-1,AGENT-1,AI-CORPO-000,,POS-1,Engineer,,DRAFT,,,,,,,\n"
        }
        plan = service.prepare(actor, make_command(), snapshot, proposed)
        self.assertEqual(plan.operation_id, "OP-00000001")
        with self.assertRaises(DomainWritesDisabled):
            service.execute(
                actor, make_command(), snapshot, proposed,
                timestamp="2026-12-28T12:00:00Z",
            )
        self.assertEqual(transport.calls, [])


class BackupRestoreTests(unittest.TestCase):
    def test_backup_verification_and_restore(self):
        bundle = build_backup_bundle({"society/applications/APPLICATIONS.csv": APP_HEADER}, HEAD)
        manifest = verify_backup_bundle(bundle)
        self.assertEqual(manifest["commit_sha"], HEAD)
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "restored"
            written = restore_backup_bundle(bundle, destination)
            self.assertEqual(written, ("society/applications/APPLICATIONS.csv",))
            self.assertEqual(
                (destination / "society/applications/APPLICATIONS.csv").read_text(encoding="utf-8"),
                APP_HEADER,
            )

    def test_rejects_tampered_backup_and_nonempty_restore_target(self):
        bundle = build_backup_bundle({"safe/file.txt": "original"}, HEAD)
        payload = json.loads(bundle)
        payload["files"]["safe/file.txt"]["content"] = "tampered"
        with self.assertRaises(BackupError):
            verify_backup_bundle(json.dumps(payload).encode("utf-8"))
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory)
            (destination / "existing.txt").write_text("keep", encoding="utf-8")
            with self.assertRaises(BackupError):
                restore_backup_bundle(bundle, destination)


if __name__ == "__main__":
    unittest.main()
