from __future__ import annotations

import base64
import csv
import hashlib
import io
import urllib.parse
from typing import Mapping

from .github_data_adapter import GitHubTransport
from .write_api import DomainSnapshot


SNAPSHOT_PATHS = (
    "society/applications/APPLICATIONS.csv",
    "society/applications/RECRUITMENT_OPENINGS.csv",
    "audit/DOMAIN_OPERATIONS.jsonl",
    "audit/DOMAIN_EVENTS.jsonl",
)


class SnapshotReadError(RuntimeError):
    pass


class GitHubSnapshotReader:
    """Reads one immutable commit tree and derives record versions from canonical CSV rows."""

    def __init__(self, transport: GitHubTransport, repository: str, branch: str = "main") -> None:
        if "/" not in repository or not branch.strip():
            raise ValueError("repository must be owner/name and branch must be non-empty.")
        self._transport = transport
        self._owner, self._repo = repository.split("/", 1)
        self._branch = branch

    def read_snapshot(self) -> DomainSnapshot:
        prefix = f"/repos/{self._owner}/{self._repo}"
        branch = urllib.parse.quote(self._branch, safe="")
        ref = self._transport.request("GET", f"{prefix}/git/ref/heads/{branch}")
        commit_sha = ref.get("object", {}).get("sha")
        if not commit_sha:
            raise SnapshotReadError("Branch ref did not return a commit SHA.")
        commit = self._transport.request("GET", f"{prefix}/git/commits/{commit_sha}")
        tree_sha = commit.get("tree", {}).get("sha")
        if not tree_sha:
            raise SnapshotReadError("Commit did not return a tree SHA.")
        tree = self._transport.request("GET", f"{prefix}/git/trees/{tree_sha}?recursive=1")
        if tree.get("truncated"):
            raise SnapshotReadError("GitHub returned a truncated repository tree; refusing an incomplete snapshot.")
        entries = {
            item.get("path"): item
            for item in tree.get("tree", [])
            if item.get("type") == "blob"
        }

        files: dict[str, str] = {}
        for path in SNAPSHOT_PATHS:
            item = entries.get(path)
            if item is None:
                if path.startswith("audit/"):
                    files[path] = ""
                    continue
                raise SnapshotReadError(f"Required domain file is missing: {path}")
            blob = self._transport.request("GET", f"{prefix}/git/blobs/{item['sha']}")
            try:
                raw = base64.b64decode("".join(blob["content"].split()), validate=True)
                files[path] = raw.decode("utf-8")
            except (KeyError, ValueError, UnicodeDecodeError) as exc:
                raise SnapshotReadError(f"Cannot decode domain file: {path}") from exc

        return DomainSnapshot(
            commit_sha=commit_sha,
            files=files,
            record_versions=self._record_versions(files),
        )

    @staticmethod
    def _record_versions(files: Mapping[str, str]) -> dict[str, str]:
        versions: dict[str, str] = {}
        schemas = {
            "society/applications/APPLICATIONS.csv": ("application_id", "application"),
            "society/applications/RECRUITMENT_OPENINGS.csv": ("opening_id", "opening"),
        }
        for path, (id_field, prefix) in schemas.items():
            reader = csv.DictReader(io.StringIO(files[path]))
            for row in reader:
                record_id = (row.get(id_field) or "").strip()
                if not record_id:
                    raise SnapshotReadError(f"{path}: record without {id_field}.")
                canonical = "\x1f".join((row.get(key) or "") for key in (reader.fieldnames or ()))
                versions[f"{prefix}:{record_id}"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        return versions
