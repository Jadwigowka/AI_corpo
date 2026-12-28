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
MAX_CONTEXT_BYTES = 90000
MAX_FILE_BYTES = 100000
MAX_CHANGE_BYTES = 250000

PROTECTED_PREFIXES = (
    "personal_memory/", "agent_manager_data/", "agent_manager_v2/",
    "society/", "core/", "shared/", "government/", "economy/",
    "banking/", "politics/", "communication/", ".github/workflows/",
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
        commit = self._request("GET", f"{base}/git/commits/{head_sha}")
        tree = self._request("GET", f"{base}/git/trees/{commit['tree']['sha']}?recursive=1")
        blocks: list[str] = []
        used = 0
        for item in tree.get("tree", []):
            path = item.get("path", "")
            if item.get("type") != "blob" or not self.path_allowed(path):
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
        return f"Repository: {repository}\nBranch: {branch}\nHead: {head_sha}\n" + "".join(blocks), head_sha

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
