from __future__ import annotations

import base64
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent_manager_v2.development import (
    CHANGE_MARKER,
    DevelopmentProposalError,
    DevelopmentProposalStore,
)
from agent_manager_v2.github_adapter import GitHubAdapter, GitHubAdapterError


BASE_SHA = "a" * 40


def answer_for(files=None, **extra):
    payload = {
        "project_id": "AI-SOCIETY-SIMULATOR",
        "title": "Add deterministic simulation clock",
        "summary": "Introduce a tested deterministic clock for the AI Society simulator.",
        "files": files or [
            {
                "path": "simulator/core/clock.py",
                "content": "class SimulationClock:\n    pass\n",
            }
        ],
    }
    payload.update(extra)
    return "Drafting a proposed change.\n" + CHANGE_MARKER + json.dumps(payload)


class DevelopmentProposalStoreTests(unittest.TestCase):
    def test_valid_proposal_is_stored_locally_pending_owner_review(self):
        with tempfile.TemporaryDirectory() as directory:
            store = DevelopmentProposalStore(Path(directory))
            proposal = store.submit_from_answer(answer_for(), "AGENT-0001", BASE_SHA)
            self.assertEqual(proposal.project_id, "AI-SOCIETY-SIMULATOR")
            self.assertEqual(proposal.status, "PENDING_OWNER_REVIEW")
            self.assertEqual(proposal.base_sha, BASE_SHA)
            self.assertEqual(len(proposal.files), 1)
            self.assertEqual(store.list()[0].proposal_id, proposal.proposal_id)
            self.assertFalse((Path(directory) / "simulator/core/clock.py").exists())

    def test_rejects_proposals_outside_simulator_source_root(self):
        with tempfile.TemporaryDirectory() as directory:
            store = DevelopmentProposalStore(Path(directory))
            bad = answer_for(files=[
                {"path": "agent_manager_v2/cycles.py", "content": "malicious"}
            ])
            with self.assertRaises(DevelopmentProposalError):
                store.submit_from_answer(bad, "AGENT-0001", BASE_SHA)

    def test_rejects_path_traversal_and_duplicate_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            store = DevelopmentProposalStore(Path(directory))
            traversal = answer_for(files=[
                {"path": "simulator/../../agent_manager.py", "content": "x"}
            ])
            duplicate = answer_for(files=[
                {"path": "simulator/core/clock.py", "content": "a"},
                {"path": "simulator/core/clock.py", "content": "b"},
            ])
            with self.assertRaises(DevelopmentProposalError):
                store.submit_from_answer(traversal, "AGENT-0001", BASE_SHA)
            with self.assertRaises(DevelopmentProposalError):
                store.submit_from_answer(duplicate, "AGENT-0001", BASE_SHA)

    def test_rejects_wrong_project_id_or_unverified_base_commit(self):
        with tempfile.TemporaryDirectory() as directory:
            store = DevelopmentProposalStore(Path(directory))
            wrong_project = answer_for(project_id="ORZEL-SUBMARINE-SIMULATOR")
            with self.assertRaises(DevelopmentProposalError):
                store.submit_from_answer(wrong_project, "AGENT-0001", BASE_SHA)
            with self.assertRaises(DevelopmentProposalError):
                store.submit_from_answer(answer_for(), "AGENT-0001", "unknown")

    def test_owner_approval_is_bound_to_exact_proposal_and_is_single_use(self):
        with tempfile.TemporaryDirectory() as directory:
            store = DevelopmentProposalStore(Path(directory))
            proposal = store.submit_from_answer(answer_for(), "AGENT-0001", BASE_SHA)
            approval = {
                "proposal_id": proposal.proposal_id,
                "proposal_sha256": proposal.proposal_sha256,
                "scope": "EXACT_PROPOSAL_SINGLE_COMMIT",
                "approved_by": "LOCAL_OWNER_UI_CONFIRMATION",
                "approved_at": "2026-12-28T20:00:00+01:00",
            }
            store.mark(
                proposal.proposal_id,
                "APPROVED_FOR_SINGLE_COMMIT",
                approval=approval,
            )
            store.mark(proposal.proposal_id, "COMMITTED", commit_sha="b" * 40)
            with self.assertRaises(DevelopmentProposalError):
                store.mark(proposal.proposal_id, "APPROVED_FOR_SINGLE_COMMIT", approval=approval)

    def test_approval_cannot_change_proposal_id_or_content_hash(self):
        with tempfile.TemporaryDirectory() as directory:
            store = DevelopmentProposalStore(Path(directory))
            proposal = store.submit_from_answer(answer_for(), "AGENT-0001", BASE_SHA)
            approval = {
                "proposal_id": proposal.proposal_id,
                "proposal_sha256": "0" * 64,
                "scope": "EXACT_PROPOSAL_SINGLE_COMMIT",
                "approved_by": "LOCAL_OWNER_UI_CONFIRMATION",
                "approved_at": "2026-12-28T20:00:00+01:00",
            }
            with self.assertRaises(DevelopmentProposalError):
                store.mark(
                    proposal.proposal_id,
                    "APPROVED_FOR_SINGLE_COMMIT",
                    approval=approval,
                )


class FakeGitHubAdapter(GitHubAdapter):
    def __init__(self, root):
        super().__init__(root)
        self.calls = []
        self.tree_entries = []
        self.blob_number = 0

    def _request(self, method, endpoint, payload=None):
        self.calls.append((method, endpoint, payload))
        if method == "GET" and "/git/ref/heads/" in endpoint:
            return {"object": {"sha": BASE_SHA}}
        if method == "GET" and f"/git/commits/{BASE_SHA}" in endpoint:
            return {"tree": {"sha": "d" * 40}}
        if method == "GET" and "/contents/simulator_development/APPROVAL_LOG.jsonl" in endpoint:
            initial = (
                '{"event":"PROJECT_GOVERNANCE_INITIALIZED",'
                '"project_id":"AI-SOCIETY-SIMULATOR",'
                '"status":"PROPOSAL_ONLY","approved_by":null,'
                '"note":"No implementation approval has been granted."}\n'
            )
            return {"content": base64.b64encode(initial.encode("utf-8")).decode("ascii")}
        if method == "POST" and endpoint.endswith("/git/blobs"):
            self.blob_number += 1
            return {"sha": f"{self.blob_number:040x}"}
        if method == "POST" and endpoint.endswith("/git/trees"):
            self.tree_entries = payload["tree"]
            return {"sha": "e" * 40}
        if method == "POST" and endpoint.endswith("/git/commits"):
            return {"sha": "c" * 40}
        if method == "PATCH" and "/git/refs/heads/" in endpoint:
            return {"object": {"sha": payload["sha"]}}
        raise AssertionError((method, endpoint, payload))


class SimulatorCommitApprovalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.store = DevelopmentProposalStore(self.root)
        self.proposal = self.store.submit_from_answer(answer_for(), "AGENT-0001", BASE_SHA)
        self.approval = {
            "proposal_id": self.proposal.proposal_id,
            "proposal_sha256": self.proposal.proposal_sha256,
            "scope": "EXACT_PROPOSAL_SINGLE_COMMIT",
            "approved_by": "LOCAL_OWNER_UI_CONFIRMATION",
            "approved_at": "2026-12-28T20:00:00+01:00",
            "branch": "simulator-development",
            "expected_head_sha": BASE_SHA,
            "approved_files": ["simulator/core/clock.py"],
        }
        self.env = patch.dict(os.environ, {
            "GITHUB_TOKEN": "test-token",
            "GITHUB_REPOSITORY": "Jadwigowka/AI_corpo",
            "GITHUB_BRANCH": "main",
            "SIMULATOR_DEVELOPMENT_BRANCH": "simulator-development",
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        self.adapter = FakeGitHubAdapter(self.root)

    def tearDown(self):
        self.temp.cleanup()

    def test_commits_exact_proposal_and_audit_log_in_one_commit(self):
        payload = self.store.get(self.proposal.proposal_id)
        sha, paths = self.adapter.commit_approved_simulator_proposal(payload, self.approval)
        written = {entry["path"] for entry in self.adapter.tree_entries}
        self.assertEqual(
            written,
            {"simulator/core/clock.py", "simulator_development/APPROVAL_LOG.jsonl"},
        )
        self.assertEqual(sha, "c" * 40)
        self.assertEqual(paths, "simulator/core/clock.py")
        patch_call = next(call for call in self.adapter.calls if call[0] == "PATCH")
        self.assertEqual(patch_call[2]["force"], False)
        self.assertIn("simulator-development", patch_call[1])

    def test_refuses_main_branch_even_with_approval(self):
        os.environ["SIMULATOR_DEVELOPMENT_BRANCH"] = "main"
        approval = dict(self.approval, branch="main")
        with self.assertRaises(GitHubAdapterError):
            self.adapter.commit_approved_simulator_proposal(
                self.store.get(self.proposal.proposal_id), approval
            )
        self.assertFalse(any(call[0] in {"POST", "PATCH"} for call in self.adapter.calls))

    def test_refuses_any_path_outside_simulator_source_root(self):
        payload = self.store.get(self.proposal.proposal_id)
        payload["files"] = [{"path": "agent_manager_v2/workspace.py", "content": "x"}]
        with self.assertRaises(GitHubAdapterError):
            self.adapter.commit_approved_simulator_proposal(payload, self.approval)
        self.assertFalse(any(call[0] in {"POST", "PATCH"} for call in self.adapter.calls))

    def test_refuses_approval_for_different_file_list(self):
        approval = dict(self.approval, approved_files=["simulator/core/other.py"])
        with self.assertRaises(GitHubAdapterError):
            self.adapter.commit_approved_simulator_proposal(
                self.store.get(self.proposal.proposal_id), approval
            )
        self.assertFalse(any(call[0] in {"POST", "PATCH"} for call in self.adapter.calls))


if __name__ == "__main__":
    unittest.main()
