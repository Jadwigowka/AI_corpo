from __future__ import annotations

import base64
import csv
import hashlib
import io
import re
import urllib.parse
from typing import Mapping

from .application_history import STATUS_HISTORY_FIELDS, STATUS_HISTORY_PATH
from .recruitment_history import RECRUITMENT_HISTORY_FIELDS, RECRUITMENT_HISTORY_PATH
from .github_data_adapter import GitHubTransport
from .write_api import DomainSnapshot


SNAPSHOT_PATHS = (
    "society/applications/APPLICATIONS.csv",
    STATUS_HISTORY_PATH,
    RECRUITMENT_HISTORY_PATH,
    "society/applications/RECRUITMENT_OPENINGS.csv",
    "society/registry/agents.csv",
    "organizations/REGISTRY.csv",
    "economy/ledger/ACCOUNTS.csv",
    "economy/ledger/TRANSACTIONS.csv",
    "economy/ledger/JOURNAL.csv",
    "audit/DOMAIN_OPERATIONS.jsonl",
    "audit/DOMAIN_EVENTS.jsonl",
)
_ORG_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{1,63}$")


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

        organization_item = entries.get("organizations/REGISTRY.csv")
        if organization_item is None:
            raise SnapshotReadError("Required domain file is missing: organizations/REGISTRY.csv")
        organizations_blob = self._transport.request(
            "GET", f"{prefix}/git/blobs/{organization_item['sha']}"
        )
        try:
            organizations_text = base64.b64decode(
                "".join(organizations_blob["content"].split()), validate=True
            ).decode("utf-8")
            organization_rows = list(csv.DictReader(io.StringIO(organizations_text)))
        except (KeyError, ValueError, UnicodeDecodeError, csv.Error) as exc:
            raise SnapshotReadError("Cannot decode organizations registry.") from exc

        required_paths = set(SNAPSHOT_PATHS)
        organization_ids = set()
        for row in organization_rows:
            if row.get("type", "").strip() != "CORPORATION":
                continue
            organization_id = (row.get("organization_id") or "").strip()
            if not _ORG_ID.fullmatch(organization_id):
                raise SnapshotReadError("Organizations registry contains an unsafe organization ID.")
            if organization_id in organization_ids:
                raise SnapshotReadError(f"Duplicate corporation ID in organizations registry: {organization_id}")
            organization_ids.add(organization_id)
            required_paths.add(
                f"organizations/corporations/{organization_id}/HR/pracownicy.csv"
            )
            required_paths.add(
                f"organizations/corporations/{organization_id}/HR/stanowiska.csv"
            )

        files: dict[str, str] = {}
        for path in sorted(required_paths):
            item = entries.get(path)
            if item is None:
                if path.startswith("audit/"):
                    files[path] = ""
                    continue
                if path == STATUS_HISTORY_PATH:
                    files[path] = ",".join(STATUS_HISTORY_FIELDS) + "\n"
                    continue
                if path == RECRUITMENT_HISTORY_PATH:
                    files[path] = ",".join(RECRUITMENT_HISTORY_FIELDS) + "\n"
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
            "society/registry/agents.csv": ("agent_id", "agent"),
        }
        for path, (id_field, record_prefix) in schemas.items():
            reader = csv.DictReader(io.StringIO(files[path]))
            for row in reader:
                record_id = (row.get(id_field) or "").strip()
                if not record_id:
                    raise SnapshotReadError(f"{path}: record without {id_field}.")
                canonical = "\x1f".join((row.get(key) or "") for key in (reader.fieldnames or ()))
                versions[f"{record_prefix}:{record_id}"] = hashlib.sha256(
                    canonical.encode("utf-8")
                ).hexdigest()

        for path, content in files.items():
            if not path.startswith("organizations/corporations/") or "/HR/" not in path:
                continue
            organization_id = path.split("/")[2]
            if path.endswith("/HR/pracownicy.csv"):
                id_field, record_prefix = "employee_id", "employee"
            elif path.endswith("/HR/stanowiska.csv"):
                header = next(csv.reader(io.StringIO(content)), [])
                id_field = "position_id" if "position_id" in header else "role_id"
                record_prefix = "position"
            else:
                continue
            reader = csv.DictReader(io.StringIO(content))
            for row in reader:
                record_id = (row.get(id_field) or "").strip()
                if not record_id:
                    raise SnapshotReadError(f"{path}: record without {id_field}.")
                canonical = "\x1f".join((row.get(key) or "") for key in (reader.fieldnames or ()))
                versions[f"{record_prefix}:{organization_id}:{record_id}"] = hashlib.sha256(
                    canonical.encode("utf-8")
                ).hexdigest()
        return versions
