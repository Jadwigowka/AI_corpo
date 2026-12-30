import base64
import unittest

from agent_manager_v2.authorization import ActorAuthenticator, AuthorizationPolicy
from agent_manager_v2.domain_validation import APPLICATIONS_PATH, OPENINGS_PATH
from agent_manager_v2.domain_write_service import DomainWriteService, DomainWritesDisabled
from agent_manager_v2.github_data_adapter import GitHubDataAdapter
from agent_manager_v2.github_snapshot import GitHubSnapshotReader, SNAPSHOT_PATHS, SnapshotReadError
from agent_manager_v2.write_api import DomainCommand, DomainCommandType, DomainWritePlanner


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
AGENTS_HEADER = "agent_id,display_name,status\n"


class InMemoryGitHubTransport:
    """Small GitHub Git-Data API fake used to test the read-to-plan integration."""

    def __init__(self, files):
        self.files = dict(files)
        self.calls = []
        self.tree = {
            path: {"path": path, "type": "blob", "sha": self._blob_sha(path)}
            for path in self.files
        }
        self.truncated = False

    def _blob_sha(self, path):
        return base64.b64encode(self.files[path].encode("utf-8")).decode("ascii")

    def request(self, method, path, payload=None):
        self.calls.append((method, path, payload))
        if method == "GET" and path.endswith("/git/ref/heads/main"):
            return {"object": {"sha": HEAD}}
        if method == "GET" and path.endswith(f"/git/commits/{HEAD}"):
            return {"tree": {"sha": "b" * 40}}
        if method == "GET" and path.endswith("/git/trees/b" * 0):
            raise AssertionError("unreachable")
        if method == "GET" and "/git/trees/" in path:
            return {"truncated": self.truncated, "tree": list(self.tree.values())}
        if method == "GET" and "/git/blobs/" in path:
            blob_sha = path.rsplit("/", 1)[-1]
            for filename, entry in self.tree.items():
                if entry["sha"] == blob_sha:
                    raw = base64.b64encode(self.files[filename].encode("utf-8")).decode("ascii")
                    return {"content": raw}
            raise AssertionError(f"Unknown blob: {blob_sha}")
        raise AssertionError((method, path, payload))


def valid_repository_files():
    files = {
        APPLICATIONS_PATH: APPLICATIONS_HEADER,
        OPENINGS_PATH: OPENINGS_HEADER,
        "society/registry/agents.csv": AGENTS_HEADER,
        "organizations/REGISTRY.csv": "organization_id,type,name\n",
        "economy/ledger/ACCOUNTS.csv": "account_id\n",
        "economy/ledger/TRANSACTIONS.csv": "transaction_id\n",
        "economy/ledger/JOURNAL.csv": "journal_id\n",
        "audit/DOMAIN_OPERATIONS.jsonl": "",
        "audit/DOMAIN_EVENTS.jsonl": "",
    }
    return files


class DomainIntegrationTests(unittest.TestCase):
    def test_snapshot_to_authorized_dry_run_plan(self):
        transport = InMemoryGitHubTransport(valid_repository_files())
        snapshot = GitHubSnapshotReader(
            transport, "Jadwigowka/AI_corpo", "main"
        ).read_snapshot()

        authenticator = ActorAuthenticator(
            "integration-test-secret-with-at-least-32-bytes"
        )
        actor = authenticator.authenticate("HR-001", "AI-CORPO-000")
        policy = AuthorizationPolicy(
            {("AI-CORPO-000", "recruitment_write"): frozenset({"HR-001"})},
            authenticator,
        )
        service = DomainWriteService(
            planner=DomainWritePlanner(),
            authorization=policy,
            adapter=GitHubDataAdapter(transport, "Jadwigowka/AI_corpo", "main"),
            writes_enabled=False,
        )
        command = DomainCommand(
            operation_id="INTEGRATION-0001",
            command_type=DomainCommandType.CREATE_APPLICATION,
            actor_id="HR-001",
            actor_organization="AI-CORPO-000",
            reason="Integration test dry run",
            expected_head_sha=snapshot.commit_sha,
            expected_record_versions={},
        )
        proposed = {
            APPLICATIONS_PATH: APPLICATIONS_HEADER
            + "APP-1,AGENT-1,AI-CORPO-000,,POS-1,Engineer,,DRAFT,,,,,,,\n"
        }

        plan = service.prepare(actor, command, snapshot, proposed)

        self.assertEqual(plan.base_commit_sha, HEAD)
        self.assertEqual(plan.operation_id, "INTEGRATION-0001")
        self.assertEqual(tuple(change.path for change in plan.changes), (APPLICATIONS_PATH,))
        with self.assertRaises(DomainWritesDisabled):
            service.execute(
                actor,
                command,
                snapshot,
                proposed,
                timestamp="2026-12-30T09:00:00Z",
            )
        # Snapshot reads are allowed; disabled execution must not begin Git writes.
        self.assertFalse(any(method in {"POST", "PATCH", "PUT"} for method, _, _ in transport.calls))

    def test_snapshot_refuses_truncated_repository_tree(self):
        transport = InMemoryGitHubTransport(valid_repository_files())
        transport.truncated = True
        with self.assertRaises(SnapshotReadError):
            GitHubSnapshotReader(
                transport, "Jadwigowka/AI_corpo", "main"
            ).read_snapshot()

    def test_snapshot_refuses_missing_required_domain_file(self):
        files = valid_repository_files()
        del files[OPENINGS_PATH]
        transport = InMemoryGitHubTransport(files)
        with self.assertRaises(SnapshotReadError):
            GitHubSnapshotReader(
                transport, "Jadwigowka/AI_corpo", "main"
            ).read_snapshot()


if __name__ == "__main__":
    unittest.main()
