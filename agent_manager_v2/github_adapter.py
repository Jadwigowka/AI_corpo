from __future__ import annotations

import base64
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

CHANGE_MARKER = "GITHUB_CHANGES_JSON:"
MAX_CONTEXT_BYTES = 40000
MAX_FILE_BYTES = 100000
MAX_CHANGE_BYTES = 250000

PROTECTED_PREFIXES = (
    "personal_memory/", "agent_manager_data/", "agent_manager_v2/",
    "society/", "core/", "shared/", "government/", "economy/",
    "banking/", "politics/", "communication/", "simulator_development/", ".github/workflows/",
)
PROTECTED_EXACT = {
    "organizations/registry.csv",
    "agent_manager.py",
    "agent_manager.md",
    "agent_manager_v2.py",
    ".gitignore",
}
ALLOWED_SUFFIXES = {
    ".py", ".md", ".txt", ".json", ".toml", ".yaml", ".yml",
    ".csv", ".html", ".css", ".js", ".ts", ".xml", ".ini",
}


class GitHubAdapterError(RuntimeError):
    pass


class GitHubAdapter:
    """Restricted GitHub context and atomic multi-file commit adapter."""

    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self.api = "https://api.github.com"
        self._cached_context_head_sha: str | None = None
        self._cached_context_text = ""

    def _config(self) -> tuple[str, str, str]:
        token = os.getenv("GITHUB_TOKEN", "").strip()
        repository = os.getenv("GITHUB_REPOSITORY", "Jadwigowka/AI_corpo").strip()
        branch = os.getenv("GITHUB_BRANCH", "main").strip()
        if not token:
            raise GitHubAdapterError("Missing GITHUB_TOKEN in local .env; no GitHub write was attempted.")
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
            raise GitHubAdapterError("Invalid GITHUB_REPOSITORY.")
        if not re.fullmatch(r"[A-Za-z0-9._/-]+", branch) or ".." in branch.split("/"):
            raise GitHubAdapterError("Invalid GITHUB_BRANCH.")
        return token, repository, branch

    def _request(self, method: str, endpoint: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        token, _, _ = self._config()
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            self.api + endpoint,
            data=data,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "Content-Type": "application/json",
                "User-Agent": "AI-Society-Agent-Manager-v2",
            },
            method=method,
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                raw = response.read().decode("utf-8")
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise GitHubAdapterError(f"GitHub API HTTP {exc.code}: {detail[:600]}") from exc
        except urllib.error.URLError as exc:
            raise GitHubAdapterError(f"GitHub connection failed: {exc.reason}") from exc

    @staticmethod
    def path_allowed(path: str) -> bool:
        if not isinstance(path, str) or not path or path.startswith("/") or "\\" in path:
            return False
        parts = path.split("/")
        if any(part in {"", ".", ".."} for part in parts):
            return False
        lower = path.lower()
        if lower.startswith(PROTECTED_PREFIXES) or lower.startswith(".env"):
            return False
        sensitive_parts = ("secret", "credential", "password", "token", "private-key", "apikey")
        if any(part in lower for part in sensitive_parts) or lower.endswith((".pem", ".key", ".p12", ".pfx")):
            return False
        if lower in PROTECTED_EXACT:
            return False
        if lower.startswith("organizations/corporations/") and "/hr/" in f"/{lower}/":
            return False
        return Path(lower).suffix in ALLOWED_SUFFIXES

    def read_context(self) -> tuple[str, str]:
        _, repository, branch = self._config()
        base = f"/repos/{repository}"
        branch_q = urllib.parse.quote(branch, safe="")
        ref = self._request("GET", f"{base}/git/ref/heads/{branch_q}")
        head_sha = ref["object"]["sha"]
        if self._cached_context_head_sha == head_sha:
            return self._cached_context_text, head_sha
        commit = self._request("GET", f"{base}/git/commits/{head_sha}")
        tree = self._request("GET", f"{base}/git/trees/{commit['tree']['sha']}?recursive=1")
        blocks: list[str] = []
        used = 0
        for item in tree.get("tree", []):
            path = item.get("path", "")
            relevant = (
                path.startswith("simulator/")
                or path in {
                    "README.md",
                    "architecture/README.md",
                    "architecture/SYSTEM_OVERVIEW.md",
                }
            )
            if item.get("type") != "blob" or not relevant or not self.path_allowed(path):
                continue
            if item.get("size", 0) > 12000:
                continue
            encoded = urllib.parse.quote(path, safe="/")
            try:
                blob = self._request("GET", f"{base}/contents/{encoded}?ref={branch_q}")
                raw = base64.b64decode(blob.get("content", ""))
                content = raw.decode("utf-8", errors="replace")
            except Exception:
                continue
            block = f"\n\n### {path}\n{content[:12000]}"
            size = len(block.encode("utf-8"))
            if used + size > MAX_CONTEXT_BYTES:
                break
            used += size
            blocks.append(block)
        context_text = f"Repository: {repository}\nBranch: {branch}\n" + "".join(blocks)
        self._cached_context_head_sha = head_sha
        self._cached_context_text = context_text
        return context_text, head_sha

    def commit_agent_changes(self, answer: str, agent_id: str, expected_head_sha: str | None = None) -> tuple[str, str] | None:
        if CHANGE_MARKER not in answer:
            return None
        raw = answer.split(CHANGE_MARKER, 1)[1].strip()
        try:
            payload = json.loads(raw)
            files = payload["files"]
        except (json.JSONDecodeError, KeyError, TypeError) as exc:
            raise GitHubAdapterError(f"Invalid GITHUB_CHANGES_JSON payload: {exc}") from exc
        if not isinstance(files, list) or not 1 <= len(files) <= 5:
            raise GitHubAdapterError("A cycle may update between 1 and 5 files.")
        changes: dict[str, str] = {}
        total = 0
        for item in files:
            if not isinstance(item, dict):
                raise GitHubAdapterError("Invalid file entry in changes payload.")
            path, content = item.get("path"), item.get("content")
            if not self.path_allowed(path):
                raise GitHubAdapterError(f"Protected or invalid path: {path!r}")
            if not isinstance(content, str) or len(content.encode("utf-8")) > MAX_FILE_BYTES:
                raise GitHubAdapterError(f"Invalid or oversized content for {path}.")
            changes[path] = content
            total += len(content.encode("utf-8"))
        if total > MAX_CHANGE_BYTES:
            raise GitHubAdapterError("Change set exceeds 250 KB.")

        if not expected_head_sha:
            raise GitHubAdapterError("No verified repository snapshot was supplied; refusing an ungrounded write.")
        token, repository, branch = self._config()
        base = f"/repos/{repository}"
        branch_q = urllib.parse.quote(branch, safe="")
        ref = self._request("GET", f"{base}/git/ref/heads/{branch_q}")
        parent_sha = ref["object"]["sha"]
        if parent_sha != expected_head_sha:
            raise GitHubAdapterError("Repository branch changed after context retrieval; refusing a stale commit.")
        parent = self._request("GET", f"{base}/git/commits/{parent_sha}")
        tree_entries = []
        for path, content in changes.items():
            blob = self._request("POST", f"{base}/git/blobs", {"content": content, "encoding": "utf-8"})
            tree_entries.append({"path": path, "mode": "100644", "type": "blob", "sha": blob["sha"]})
        tree = self._request("POST", f"{base}/git/trees", {"base_tree": parent["tree"]["sha"], "tree": tree_entries})
        commit = self._request("POST", f"{base}/git/commits", {
            "message": f"AI Society cycle: {agent_id}",
            "tree": tree["sha"],
            "parents": [parent_sha],
        })
        # Ref update is non-force. GitHub rejects it if another writer moved the branch.
        self._request("PATCH", f"{base}/git/refs/heads/{branch_q}", {"sha": commit["sha"], "force": False})
        return commit["sha"], ", ".join(changes)


    def commit_approved_simulator_proposal(
        self,
        proposal: dict[str, Any],
        approval: dict[str, Any],
    ) -> tuple[str, str]:
        """Commit one exact simulator proposal plus its owner approval in a single non-force commit."""
        from datetime import datetime, timezone

        from .development import DevelopmentProposalStore, PROJECT_ID

        if not isinstance(proposal, dict) or not isinstance(approval, dict):
            raise GitHubAdapterError("A proposal and an explicit owner approval are required.")
        if proposal.get("project_id") != PROJECT_ID:
            raise GitHubAdapterError("Proposal targets an unknown simulator project.")
        if proposal.get("status") != "PENDING_OWNER_REVIEW":
            raise GitHubAdapterError("Only a pending, unapproved proposal can be committed.")
        if (
            approval.get("proposal_id") != proposal.get("proposal_id")
            or approval.get("proposal_sha256") != proposal.get("proposal_sha256")
            or approval.get("scope") != "EXACT_PROPOSAL_SINGLE_COMMIT"
            or approval.get("approved_by") != "LOCAL_OWNER_UI_CONFIRMATION"
        ):
            raise GitHubAdapterError("Owner approval does not match the exact proposal.")
        try:
            approved_at = datetime.fromisoformat(
                str(approval.get("approved_at", "")).replace("Z", "+00:00")
            )
        except ValueError as exc:
            raise GitHubAdapterError("Owner approval has an invalid timestamp.") from exc
        if approved_at.tzinfo is None or approved_at.utcoffset() is None:
            raise GitHubAdapterError("Owner approval timestamp must include a timezone.")

        files = proposal.get("files")
        if not isinstance(files, list) or not 1 <= len(files) <= 5:
            raise GitHubAdapterError("A simulator approval must contain between 1 and 5 files.")
        changes: dict[str, str] = {}
        total = 0
        for item in files:
            if not isinstance(item, dict):
                raise GitHubAdapterError("Invalid source file in simulator proposal.")
            path, content = item.get("path"), item.get("content")
            if (
                not isinstance(path, str)
                or not path.startswith("simulator/")
                or path.startswith("/")
                or "\\" in path
                or any(part in {"", ".", ".."} for part in path.split("/"))
                or not self.path_allowed(path)
            ):
                raise GitHubAdapterError(f"Only safe simulator/ source paths may be committed: {path!r}")
            if not isinstance(content, str):
                raise GitHubAdapterError(f"Invalid source content for {path!r}.")
            size = len(content.encode("utf-8"))
            if size > MAX_FILE_BYTES:
                raise GitHubAdapterError(f"Simulator source file exceeds 100 KB: {path}")
            if path in changes:
                raise GitHubAdapterError(f"Duplicate simulator source path: {path}")
            changes[path] = content
            total += size
        if total > MAX_CHANGE_BYTES:
            raise GitHubAdapterError("Simulator proposal exceeds the 250 KB limit.")

        canonical = {
            "project_id": proposal["project_id"],
            "agent_id": proposal["agent_id"],
            "title": proposal["title"],
            "summary": proposal["summary"],
            "created_at": proposal["created_at"],
            "base_sha": proposal["base_sha"],
            "files": files,
        }
        digest = DevelopmentProposalStore._canonical_hash(canonical)
        if digest != proposal.get("proposal_sha256") or digest[:24] != proposal.get("proposal_id"):
            raise GitHubAdapterError("Proposal content changed after it was submitted; approval is invalid.")

        expected_head = proposal.get("base_sha")
        if not isinstance(expected_head, str) or not re.fullmatch(r"[0-9a-f]{40}", expected_head):
            raise GitHubAdapterError("Proposal has no verified base commit.")
        token, repository, _configured_branch = self._config()
        branch = os.getenv("SIMULATOR_DEVELOPMENT_BRANCH", "").strip()
        if (
            not branch
            or branch in {"main", "master"}
            or not re.fullmatch(r"[A-Za-z0-9._/-]+", branch)
            or ".." in branch.split("/")
        ):
            raise GitHubAdapterError(
                "Set SIMULATOR_DEVELOPMENT_BRANCH to a dedicated non-main branch before approving simulator code."
            )
        if approval.get("branch") != branch or approval.get("expected_head_sha") != expected_head:
            raise GitHubAdapterError("Approval branch or base commit does not match the proposal.")
        if approval.get("approved_files") != sorted(changes):
            raise GitHubAdapterError("Approval file list does not match the exact proposal.")

        base = f"/repos/{repository}"
        branch_q = urllib.parse.quote(branch, safe="")
        ref = self._request("GET", f"{base}/git/ref/heads/{branch_q}")
        parent_sha = ref.get("object", {}).get("sha")
        if parent_sha != expected_head:
            raise GitHubAdapterError(
                "Simulator development branch moved after the proposal was created; approval is stale."
            )
        parent = self._request("GET", f"{base}/git/commits/{parent_sha}")

        log_path = "simulator_development/APPROVAL_LOG.jsonl"
        encoded_path = urllib.parse.quote(log_path, safe="/")
        try:
            current_log = self._request(
                "GET", f"{base}/contents/{encoded_path}?ref={branch_q}"
            )
            log_text = base64.b64decode(
                "".join(current_log.get("content", "").split()), validate=True
            ).decode("utf-8")
        except (GitHubAdapterError, ValueError, UnicodeDecodeError) as exc:
            raise GitHubAdapterError(
                f"Cannot read the existing simulator approval audit log: {exc}"
            ) from exc

        existing_records = []
        for line_number, line in enumerate(log_text.splitlines(), start=1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                raise GitHubAdapterError(
                    f"Approval audit log is malformed at line {line_number}."
                ) from exc
            existing_records.append(record)
        if any(record.get("proposal_id") == proposal["proposal_id"] for record in existing_records):
            raise GitHubAdapterError("This simulator proposal already has an approval audit record.")

        approval_record = {
            "event": "SIMULATOR_CHANGE_APPROVED_AND_COMMITTED",
            "project_id": PROJECT_ID,
            "proposal_id": proposal["proposal_id"],
            "proposal_sha256": digest,
            "agent_id": proposal["agent_id"],
            "approved_by": approval["approved_by"],
            "approved_at": approval["approved_at"],
            "branch": branch,
            "parent_sha": parent_sha,
            "files": sorted(changes),
            "approval_scope": "EXACT_PROPOSAL_SINGLE_COMMIT",
        }
        new_log = log_text.rstrip("\n") + "\n" + json.dumps(
            approval_record, ensure_ascii=False, sort_keys=True
        ) + "\n"

        tree_entries = []
        for path, content in changes.items():
            blob = self._request(
                "POST", f"{base}/git/blobs",
                {"content": content, "encoding": "utf-8"},
            )
            tree_entries.append({
                "path": path, "mode": "100644", "type": "blob", "sha": blob["sha"]
            })
        log_blob = self._request(
            "POST", f"{base}/git/blobs",
            {"content": new_log, "encoding": "utf-8"},
        )
        tree_entries.append({
            "path": log_path, "mode": "100644", "type": "blob", "sha": log_blob["sha"]
        })
        tree = self._request(
            "POST", f"{base}/git/trees",
            {"base_tree": parent["tree"]["sha"], "tree": tree_entries},
        )
        commit = self._request(
            "POST", f"{base}/git/commits",
            {
                "message": f"Owner-approved simulator development: {proposal['title']}",
                "tree": tree["sha"],
                "parents": [parent_sha],
            },
        )
        self._request(
            "PATCH",
            f"{base}/git/refs/heads/{branch_q}",
            {"sha": commit["sha"], "force": False},
        )
        return commit["sha"], ", ".join(sorted(changes))
