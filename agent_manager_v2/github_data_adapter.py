from __future__ import annotations

import hashlib
import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Mapping, Protocol

from .write_api import DomainCommandType, PlannedFileChange, WritePlan, allowed_paths_for_command


OPERATION_LEDGER_PATH = "audit/DOMAIN_OPERATIONS.jsonl"
AUDIT_LOG_PATH = "audit/DOMAIN_EVENTS.jsonl"

MAX_FILE_BYTES = 250_000
MAX_TOTAL_BYTES = 1_000_000

_DOMAIN_PATHS = {
    "CREATE_APPLICATION": {"society/applications/APPLICATIONS.csv"},
    "UPDATE_APPLICATION_STATUS": {"society/applications/APPLICATIONS.csv"},
    "CREATE_RECRUITMENT_OPENING": {"society/applications/RECRUITMENT_OPENINGS.csv"},
    "UPDATE_RECRUITMENT_STATUS": {"society/applications/RECRUITMENT_OPENINGS.csv"},
}


class GitHubTransport(Protocol):
    def request(self, method: str, path: str, payload: Mapping[str, Any] | None = None) -> dict[str, Any]:
        ...


class GitHubTransportError(RuntimeError):
    pass


class GitHubWriteConflict(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class GitCommitResult:
    commit_sha: str
    parent_sha: str
    changed_paths: tuple[str, ...]


class UrllibGitHubTransport:
    """Small standard-library GitHub REST transport. The token is runtime-only."""

    def __init__(self, token: str, api_base: str = "https://api.github.com") -> None:
        if not token.strip():
            raise ValueError("A runtime GitHub token is required.")
        self._token = token
        self._api_base = api_base.rstrip("/")

    def request(self, method: str, path: str, payload: Mapping[str, Any] | None = None) -> dict[str, Any]:
        body = None if payload is None else json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            self._api_base + path,
            data=body,
            method=method,
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": "Bearer " + self._token,
                "X-GitHub-Api-Version": "2022-11-28",
                "Content-Type": "application/json",
                "User-Agent": "AI-corpo-domain-write-adapter",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                raw = response.read().decode("utf-8")
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            if exc.code in (409, 422):
                raise GitHubWriteConflict(f"GitHub rejected a conflicting ref update: {detail}") from exc
            raise GitHubTransportError(f"GitHub API returned HTTP {exc.code}: {detail}") from exc
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise GitHubTransportError("GitHub request failed or returned an invalid response.") from exc


class GitHubDataAdapter:
    """Creates one Git Data API commit for all domain files, ledger and audit records."""

    def __init__(self, transport: GitHubTransport, repository: str, branch: str = "main") -> None:
        if "/" not in repository or not branch.strip():
            raise ValueError("repository must be owner/name and branch must be non-empty.")
        self._transport = transport
        self._owner, self._repo = repository.split("/", 1)
        self._branch = branch

    def commit(
        self,
        plan: WritePlan,
        *,
        operation_ledger: str,
        audit_log: str,
    ) -> GitCommitResult:
        try:
            allowed = allowed_paths_for_command(plan)
        except (KeyError, ValueError) as exc:
            raise ValueError("Unsupported domain command or unsafe organization path.") from exc
        changes = {change.path: change.content for change in plan.changes}
        if len(changes) != len(plan.changes):
            raise ValueError("Write plan contains duplicate paths.")
        for change in plan.changes:
            actual_hash = hashlib.sha256(change.content.encode("utf-8")).hexdigest()
            if actual_hash != change.content_sha256:
                raise ValueError(f"Content hash mismatch for {change.path}.")
        if not changes or set(changes) - allowed:
            raise ValueError("Write plan contains a path outside the command allowlist.")
        if plan.command_type == DomainCommandType.HIRE_AGENT and set(changes) != allowed:
            raise ValueError("HIRE_AGENT must commit all required employment registers together.")
        if OPERATION_LEDGER_PATH in changes or AUDIT_LOG_PATH in changes:
            raise ValueError("System ledger paths cannot be supplied as domain changes.")

        files = dict(changes)
        files[OPERATION_LEDGER_PATH] = operation_ledger
        files[AUDIT_LOG_PATH] = audit_log
        sizes = {path: len(content.encode("utf-8")) for path, content in files.items()}
        if any(size > MAX_FILE_BYTES for size in sizes.values()):
            raise ValueError("A domain write file exceeds the configured size limit.")
        if sum(sizes.values()) > MAX_TOTAL_BYTES:
            raise ValueError("The complete domain commit exceeds the configured size limit.")

        prefix = f"/repos/{self._owner}/{self._repo}"
        encoded_branch = urllib.parse.quote(self._branch, safe="")
        ref = self._transport.request("GET", f"{prefix}/git/ref/heads/{encoded_branch}")
        current_sha = ref.get("object", {}).get("sha")
        if current_sha != plan.base_commit_sha:
            raise GitHubWriteConflict("Branch head changed after the domain snapshot was read.")

        parent = self._transport.request("GET", f"{prefix}/git/commits/{plan.base_commit_sha}")
        base_tree = parent.get("tree", {}).get("sha")
        if not base_tree:
            raise GitHubTransportError("Base commit did not include a tree SHA.")

        tree_entries = []
        for path, content in sorted(files.items()):
            blob = self._transport.request(
                "POST",
                f"{prefix}/git/blobs",
                {"content": content, "encoding": "utf-8"},
            )
            tree_entries.append({
                "path": path,
                "mode": "100644",
                "type": "blob",
                "sha": blob["sha"],
            })

        tree = self._transport.request(
            "POST",
            f"{prefix}/git/trees",
            {"base_tree": base_tree, "tree": tree_entries},
        )
        commit = self._transport.request(
            "POST",
            f"{prefix}/git/commits",
            {
                "message": f"Domain operation {plan.operation_id}",
                "tree": tree["sha"],
                "parents": [plan.base_commit_sha],
            },
        )
        commit_sha = commit.get("sha")
        if not commit_sha:
            raise GitHubTransportError("GitHub did not return a commit SHA.")

        # Non-force update: a competing commit based on the same parent cannot overwrite the newer head.
        updated_ref = self._transport.request(
            "PATCH",
            f"{prefix}/git/refs/heads/{encoded_branch}",
            {"sha": commit_sha, "force": False},
        )
        if updated_ref.get("object", {}).get("sha") != commit_sha:
            raise GitHubTransportError("GitHub did not confirm the requested branch update.")
        return GitCommitResult(
            commit_sha=commit_sha,
            parent_sha=plan.base_commit_sha,
            changed_paths=tuple(sorted(files)),
        )
