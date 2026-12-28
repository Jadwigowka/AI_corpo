from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any


PROJECT_ID = "AI-SOCIETY-SIMULATOR"
CHANGE_MARKER = "GITHUB_CHANGES_JSON:"
_ALLOWED_SUFFIXES = {".py", ".md", ".txt", ".json", ".toml", ".yaml", ".yml", ".csv"}
_MAX_FILES = 5
_MAX_FILE_BYTES = 100_000
_MAX_TOTAL_BYTES = 250_000
_PROPOSAL_ID = re.compile(r"^[0-9a-f]{24}$")


class DevelopmentProposalError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class DevelopmentProposal:
    proposal_id: str
    agent_id: str
    project_id: str
    title: str
    summary: str
    created_at: str
    base_sha: str
    proposal_sha256: str
    files: tuple[dict[str, str], ...]
    status: str
    status_note: str = ""
    commit_sha: str = ""


class DevelopmentProposalStore:
    """Local queue for simulator proposals; it never commits or edits simulator source."""

    def __init__(self, repository_root: Path):
        self.root = Path(repository_root).resolve()
        self.queue = (self.root / "agent_manager_data" / "simulator_development" / "proposals").resolve()
        if self.root not in self.queue.parents:
            raise DevelopmentProposalError("Proposal queue path escapes repository root.")

    @staticmethod
    def _canonical_hash(payload: dict[str, Any]) -> str:
        canonical = json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return hashlib.sha256(canonical).hexdigest()

    @staticmethod
    def _validate_files(files: Any) -> tuple[dict[str, str], ...]:
        if not isinstance(files, list) or not 1 <= len(files) <= _MAX_FILES:
            raise DevelopmentProposalError("A simulator proposal must contain between 1 and 5 files.")
        validated: list[dict[str, str]] = []
        seen: set[str] = set()
        total_bytes = 0

        for item in files:
            if not isinstance(item, dict):
                raise DevelopmentProposalError("Invalid file entry in simulator proposal.")
            path = item.get("path")
            content = item.get("content")
            if not isinstance(path, str) or not path or path.startswith("/") or "\\" in path:
                raise DevelopmentProposalError(f"Invalid simulator source path: {path!r}")
            parts = PurePosixPath(path).parts
            if (
                len(parts) < 2
                or parts[0] != "simulator"
                or any(part in {"", ".", ".."} for part in parts)
                or PurePosixPath(path).suffix.lower() not in _ALLOWED_SUFFIXES
            ):
                raise DevelopmentProposalError(
                    f"Only source files under simulator/ may be proposed; rejected {path!r}."
                )
            if path in seen:
                raise DevelopmentProposalError(f"Duplicate proposal path: {path}")
            seen.add(path)
            if not isinstance(content, str):
                raise DevelopmentProposalError(f"File content must be text: {path}")
            size = len(content.encode("utf-8"))
            if size > _MAX_FILE_BYTES:
                raise DevelopmentProposalError(f"Proposed file exceeds 100 KB: {path}")
            total_bytes += size
            validated.append({"path": path, "content": content})

        if total_bytes > _MAX_TOTAL_BYTES:
            raise DevelopmentProposalError("Simulator proposal exceeds the 250 KB total change limit.")
        return tuple(validated)

    @classmethod
    def parse_answer(
        cls,
        answer: str,
        agent_id: str,
        base_sha: str | None,
        *,
        created_at: str | None = None,
    ) -> dict[str, Any]:
        if CHANGE_MARKER not in answer:
            raise DevelopmentProposalError("Agent response contains no simulator proposal marker.")
        if not base_sha or not re.fullmatch(r"[0-9a-f]{40}", base_sha):
            raise DevelopmentProposalError("Proposal has no verified 40-character GitHub base commit SHA.")

        raw = answer.split(CHANGE_MARKER, 1)[1].strip()
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise DevelopmentProposalError(f"Invalid simulator proposal JSON: {exc}") from exc
        if not isinstance(payload, dict) or payload.get("project_id") != PROJECT_ID:
            raise DevelopmentProposalError(f"Proposal must target project {PROJECT_ID}.")
        title = payload.get("title")
        summary = payload.get("summary")
        if not isinstance(title, str) or not 4 <= len(title.strip()) <= 120:
            raise DevelopmentProposalError("Proposal title must contain 4–120 characters.")
        if not isinstance(summary, str) or not 12 <= len(summary.strip()) <= 4000:
            raise DevelopmentProposalError("Proposal summary must contain 12–4000 characters.")

        files = cls._validate_files(payload.get("files"))
        created = created_at or datetime.now(timezone.utc).isoformat()
        canonical = {
            "project_id": PROJECT_ID,
            "agent_id": agent_id,
            "title": title.strip(),
            "summary": summary.strip(),
            "created_at": created,
            "base_sha": base_sha,
            "files": list(files),
        }
        digest = cls._canonical_hash(canonical)
        return {
            **canonical,
            "proposal_id": digest[:24],
            "proposal_sha256": digest,
            "status": "PENDING_OWNER_REVIEW",
            "status_note": "",
            "commit_sha": "",
            "raw_answer": answer,
        }

    def submit_from_answer(
        self,
        answer: str,
        agent_id: str,
        base_sha: str | None,
    ) -> DevelopmentProposal:
        payload = self.parse_answer(answer, agent_id, base_sha)
        self.queue.mkdir(parents=True, exist_ok=True)
        path = self._path(payload["proposal_id"])
        if path.exists():
            existing = self._read(path)
            if existing.get("proposal_sha256") != payload["proposal_sha256"]:
                raise DevelopmentProposalError("Proposal ID collision; refusing to overwrite the queue.")
            return self._to_record(existing)
        self._write(payload)
        return self._to_record(payload)

    def list(self) -> list[DevelopmentProposal]:
        if not self.queue.is_dir():
            return []
        rows = []
        for path in sorted(self.queue.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True):
            try:
                payload = self._read(path)
                rows.append(self._to_record(payload))
            except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
                continue
        return rows

    def get(self, proposal_id: str) -> dict[str, Any]:
        path = self._path(proposal_id)
        if not path.is_file():
            raise DevelopmentProposalError("Simulator proposal was not found.")
        payload = self._read(path)
        if payload.get("proposal_id") != proposal_id:
            raise DevelopmentProposalError("Proposal identity mismatch.")
        return payload

    def mark(
        self,
        proposal_id: str,
        status: str,
        *,
        status_note: str = "",
        commit_sha: str = "",
        approval: dict[str, Any] | None = None,
    ) -> DevelopmentProposal:
        allowed = {
            "PENDING_OWNER_REVIEW",
            "APPROVED_FOR_SINGLE_COMMIT",
            "REJECTED",
            "COMMITTED",
            "STALE",
            "FAILED",
        }
        if status not in allowed:
            raise DevelopmentProposalError("Unsupported simulator proposal status.")
        payload = self.get(proposal_id)
        current = payload.get("status")
        transitions = {
            "PENDING_OWNER_REVIEW": {"APPROVED_FOR_SINGLE_COMMIT", "REJECTED"},
            "APPROVED_FOR_SINGLE_COMMIT": {"COMMITTED", "STALE", "FAILED"},
        }
        if status not in transitions.get(current, set()):
            raise DevelopmentProposalError(f"Invalid proposal status transition: {current} -> {status}.")
        if status == "APPROVED_FOR_SINGLE_COMMIT":
            if not isinstance(approval, dict):
                raise DevelopmentProposalError("Owner confirmation metadata is required.")
            if (
                approval.get("proposal_id") != proposal_id
                or approval.get("proposal_sha256") != payload.get("proposal_sha256")
                or approval.get("scope") != "EXACT_PROPOSAL_SINGLE_COMMIT"
                or approval.get("approved_by") != "LOCAL_OWNER_UI_CONFIRMATION"
                or not approval.get("approved_at")
            ):
                raise DevelopmentProposalError("Approval metadata does not match the exact proposal.")
            payload["approval"] = approval
        payload["status"] = status
        payload["status_note"] = status_note
        if commit_sha:
            payload["commit_sha"] = commit_sha
        self._write(payload)
        return self._to_record(payload)

    def _path(self, proposal_id: str) -> Path:
        if not isinstance(proposal_id, str) or not _PROPOSAL_ID.fullmatch(proposal_id):
            raise DevelopmentProposalError("Invalid simulator proposal ID.")
        path = (self.queue / f"{proposal_id}.json").resolve()
        if self.queue not in path.parents:
            raise DevelopmentProposalError("Proposal path escapes the local queue.")
        return path

    @staticmethod
    def _read(path: Path) -> dict[str, Any]:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise DevelopmentProposalError("Malformed proposal queue entry.")
        return payload

    def _write(self, payload: dict[str, Any]) -> None:
        path = self._path(payload["proposal_id"])
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        temporary.replace(path)

    @staticmethod
    def _to_record(payload: dict[str, Any]) -> DevelopmentProposal:
        return DevelopmentProposal(
            proposal_id=payload["proposal_id"],
            agent_id=payload["agent_id"],
            project_id=payload["project_id"],
            title=payload["title"],
            summary=payload["summary"],
            created_at=payload["created_at"],
            base_sha=payload["base_sha"],
            proposal_sha256=payload["proposal_sha256"],
            files=tuple(payload["files"]),
            status=payload["status"],
            status_note=payload.get("status_note", ""),
            commit_sha=payload.get("commit_sha", ""),
        )
