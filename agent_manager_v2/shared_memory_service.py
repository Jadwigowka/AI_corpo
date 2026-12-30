from __future__ import annotations

import fcntl
import hmac
import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class SharedMemoryError(ValueError):
    pass


class SharedMemoryService:
    """Read public world memory and manage locally stored owner-reviewed proposals."""

    PUBLIC_FILES = ("WORLD_MEMORY.md", "EVENT_LOG.md")
    CATEGORIES = {
        "WORLD_FACT", "EVENT", "LAW", "INSTITUTION",
        "ECONOMY", "RELATIONSHIP", "OTHER",
    }
    CREDIBILITIES = {"CONFIRMED", "REPORTED", "DISPUTED", "RETRACTED"}
    _SECRET_MARKERS = (
        "api_key=", "api_key:", "bearer ", "password=", "password:",
        "token=", "token:", "secret=", "client_secret=",
        "authorization:", "-----begin private key",
    )
    _ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$")

    def __init__(self, root: Path, authorization_policy=None, actor=None):
        self.root = Path(root).resolve()
        self.memory_dir = (self.root / "shared_memory").resolve()
        self.data_dir = (self.root / "agent_manager_data").resolve()
        self.proposals_file = self.data_dir / "shared_memory_proposals.jsonl"
        self.lock_file = self.data_dir / "shared_memory.lock"
        self.audit_file = self.data_dir / "shared_memory_review_audit.jsonl"
        self.access_audit_file = self.data_dir / "shared_memory_access_audit.jsonl"
        self.authorization_policy = authorization_policy
        self.actor = actor
        if any(self.root not in path.parents for path in (
            self.memory_dir, self.data_dir, self.proposals_file,
            self.lock_file, self.audit_file, self.access_audit_file,
        )):
            raise SharedMemoryError("Shared-memory path escapes repository root.")

    def _locked(self):
        if self.data_dir.is_symlink() or self.lock_file.is_symlink():
            raise SharedMemoryError("Shared-memory storage paths must not be symlinks.")
        self.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self.data_dir, 0o700)
        flags = os.O_RDWR | os.O_APPEND | os.O_CREAT
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        descriptor = os.open(self.lock_file, flags, 0o600)
        stream = os.fdopen(descriptor, "a+", encoding="utf-8")
        os.fchmod(stream.fileno(), 0o600)
        fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        return stream

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    def read_public_memory(self) -> dict[str, str]:
        result: dict[str, str] = {}
        for filename in self.PUBLIC_FILES:
            path = (self.memory_dir / filename).resolve()
            if self.memory_dir not in path.parents or not path.is_file():
                raise SharedMemoryError(f"Missing or unsafe shared-memory file: {filename}")
            result[filename] = path.read_text(encoding="utf-8")
        return result

    def propose(
        self,
        *,
        agent_id: str,
        category: str,
        title: str,
        content: str,
        source: str,
        event_time: str | None = None,
        credibility: str = "REPORTED",
    ) -> dict[str, Any]:
        agent_id = str(agent_id).strip()
        category = str(category).strip().upper()
        title = str(title).strip()
        content = str(content).strip()
        source = str(source).strip()
        credibility = str(credibility).strip().upper()

        if not self._ID_RE.fullmatch(agent_id):
            raise SharedMemoryError("Invalid proposing agent ID.")
        if category not in self.CATEGORIES:
            raise SharedMemoryError("Unsupported shared-memory category.")
        if credibility not in self.CREDIBILITIES:
            raise SharedMemoryError("Unsupported credibility status.")
        if not title or len(title) > 160 or not content or len(content) > 5000:
            raise SharedMemoryError("Title/content is empty or exceeds its length limit.")
        if not source or len(source) > 1000:
            raise SharedMemoryError("A source or explanation is required.")
        combined = (title + "\n" + content + "\n" + source).lower()
        if any(marker in combined for marker in self._SECRET_MARKERS):
            raise SharedMemoryError("Credential-like content cannot enter shared memory.")
        if any(term in combined for term in ("private message", "private conversation", "personal memory")):
            raise SharedMemoryError("Private or personal information cannot enter shared memory.")
        if event_time is not None:
            if not isinstance(event_time, str) or not event_time.strip() or len(event_time) > 64:
                raise SharedMemoryError("Invalid event timestamp.")
            try:
                datetime.fromisoformat(event_time.strip().replace("Z", "+00:00"))
            except ValueError as exc:
                raise SharedMemoryError("Event timestamp must use ISO 8601 format.") from exc

        proposal = {
            "proposal_id": "SMP-" + uuid.uuid4().hex,
            "category": category,
            "title": title,
            "content": content,
            "event_time": event_time,
            "recorded_at": self._now(),
            "source": source,
            "proposed_by": agent_id,
            "credibility": credibility,
            "visibility": "WORLD_PUBLIC",
            "approval_status": "PROPOSED",
        }
        with self._locked() as stream:
            try:
                if self.proposals_file.is_symlink():
                    raise SharedMemoryError("Shared-memory proposal storage must not be a symlink.")
                with self.proposals_file.open("a", encoding="utf-8") as proposals:
                    os.chmod(self.proposals_file, 0o600)
                    fcntl.flock(proposals.fileno(), fcntl.LOCK_EX)
                    proposals.write(json.dumps(proposal, ensure_ascii=False, sort_keys=True) + "\n")
                    proposals.flush()
                    os.fsync(proposals.fileno())
            finally:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
        return proposal

    def _record_access_event(self, action: str, decision: str, proposal_id: str = "queue") -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        if self.data_dir.is_symlink() or self.access_audit_file.is_symlink():
            raise OSError("Shared-memory access audit paths must not be symlinks.")
        os.chmod(self.data_dir, 0o700)
        flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        descriptor = os.open(self.access_audit_file, flags, 0o600)
        with os.fdopen(descriptor, "a", encoding="utf-8") as stream:
            os.fchmod(stream.fileno(), 0o600)
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
            event = {
                "event_id": uuid.uuid4().hex,
                "timestamp": self._now(),
                "actor_id": getattr(self.actor, "actor_id", "UNKNOWN"),
                "organization_id": getattr(self.actor, "organization_id", None),
                "action": action,
                "resource_id": proposal_id,
                "decision": decision,
            }
            stream.write(json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
            fcntl.flock(stream.fileno(), fcntl.LOCK_UN)

    def _authorize_and_audit(self, action: str, proposal_id: str = "queue") -> None:
        try:
            if self.authorization_policy is None or self.actor is None:
                raise PermissionError("Verified administrator access is required for shared-memory review.")
            self.authorization_policy.authorize_read(self.actor, "shared_memory_admin")
        except (AttributeError, PermissionError, TypeError) as exc:
            try:
                self._record_access_event(action, "DENIED", proposal_id)
            except OSError as audit_exc:
                raise SharedMemoryError(f"Access denied; audit logging failed: {audit_exc}") from audit_exc
            raise SharedMemoryError(str(exc)) from exc
        try:
            self._record_access_event(action, "ALLOWED", proposal_id)
        except OSError as exc:
            raise SharedMemoryError(f"Access blocked because audit logging failed: {exc}") from exc

    def list_proposals(self, status: str | None = None) -> list[dict[str, Any]]:
        self._authorize_and_audit("list_shared_memory_proposals")
        normalized_status = str(status).strip().upper() if status else None
        if normalized_status and normalized_status not in {"PROPOSED", "APPROVED", "REJECTED"}:
            raise SharedMemoryError("Unsupported proposal status.")
        with self._locked() as lock:
            try:
                if self.proposals_file.is_symlink():
                    raise SharedMemoryError("Shared-memory proposal storage must not be a symlink.")
                if not self.proposals_file.exists():
                    return []
                records = []
                seen: set[str] = set()
                for line_number, line in enumerate(
                    self.proposals_file.read_text(encoding="utf-8").splitlines(), start=1
                ):
                    if not line.strip():
                        continue
                    try:
                        item = json.loads(line)
                    except json.JSONDecodeError as exc:
                        raise SharedMemoryError(
                            f"Malformed proposal record at line {line_number}."
                        ) from exc
                    proposal_id = item.get("proposal_id") if isinstance(item, dict) else None
                    if not isinstance(proposal_id, str) or proposal_id in seen:
                        raise SharedMemoryError(
                            f"Missing or duplicate proposal ID at line {line_number}."
                        )
                    seen.add(proposal_id)
                    if item.get("approval_status") not in {"PROPOSED", "APPROVED", "REJECTED"}:
                        raise SharedMemoryError(
                            f"Invalid proposal status at line {line_number}."
                        )
                    if normalized_status is None or item["approval_status"] == normalized_status:
                        records.append(item)
                return records
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)

    def review_proposal(
        self,
        proposal_id: str,
        decision: str,
        *,
        owner_secret: str,
        reason: str = "",
    ) -> dict[str, Any]:
        proposal_id = str(proposal_id).strip()
        decision = str(decision).strip().upper()
        self._authorize_and_audit("review_shared_memory_proposal", proposal_id)
        reason = str(reason).strip()
        if not self._ID_RE.fullmatch(proposal_id):
            raise SharedMemoryError("Invalid proposal ID.")
        if decision not in {"APPROVE", "REJECT"}:
            raise SharedMemoryError("Decision must be APPROVE or REJECT.")
        if not isinstance(reason, str) or len(reason) > 1000:
            raise SharedMemoryError("Review reason must not exceed 1000 characters.")
        expected_secret = os.environ.get("AI_CORPO_SHARED_MEMORY_OWNER_SECRET", "")
        if len(expected_secret.encode("utf-8")) < 32 or not isinstance(owner_secret, str):
            try:
                self._record_access_event("owner_secret_verification", "DENIED", proposal_id)
            except OSError as exc:
                raise SharedMemoryError(f"Owner review blocked because audit logging failed: {exc}") from exc
            raise SharedMemoryError(
                "Owner review is disabled: configure AI_CORPO_SHARED_MEMORY_OWNER_SECRET "
                "with at least 32 UTF-8 bytes."
            )
        if not hmac.compare_digest(expected_secret, owner_secret):
            try:
                self._record_access_event("owner_secret_verification", "DENIED", proposal_id)
            except OSError as exc:
                raise SharedMemoryError(f"Owner review blocked because audit logging failed: {exc}") from exc
            raise SharedMemoryError("Owner authentication failed.")

        with self._locked() as lock:
            try:
                proposals = []
                if self.proposals_file.is_symlink():
                    raise SharedMemoryError("Shared-memory proposal storage must not be a symlink.")
                if self.proposals_file.exists():
                    seen_ids: set[str] = set()
                    for line_number, line in enumerate(
                        self.proposals_file.read_text(encoding="utf-8").splitlines(), start=1
                    ):
                        if not line.strip():
                            continue
                        try:
                            item = json.loads(line)
                        except json.JSONDecodeError as exc:
                            raise SharedMemoryError(
                                f"Malformed proposal record at line {line_number}."
                            ) from exc
                        if not isinstance(item, dict):
                            raise SharedMemoryError(
                                f"Invalid proposal record at line {line_number}."
                            )
                        item_id = item.get("proposal_id")
                        if not isinstance(item_id, str) or item_id in seen_ids:
                            raise SharedMemoryError(
                                f"Missing or duplicate proposal ID at line {line_number}."
                            )
                        seen_ids.add(item_id)
                        if item.get("approval_status") not in {"PROPOSED", "APPROVED", "REJECTED"}:
                            raise SharedMemoryError(
                                f"Invalid proposal status at line {line_number}."
                            )
                        proposals.append(item)
                proposal = next(
                    (item for item in proposals if item["proposal_id"] == proposal_id),
                    None,
                )
                if proposal is None:
                    raise SharedMemoryError(f"Unknown proposal: {proposal_id}")
                target_status = "APPROVED" if decision == "APPROVE" else "REJECTED"
                if proposal["approval_status"] == target_status:
                    return {**proposal, "idempotent_replay": True}
                if proposal["approval_status"] != "PROPOSED":
                    raise SharedMemoryError("A reviewed proposal cannot be reviewed again.")

                audit_event = {
                    "event_id": f"{proposal_id}:{target_status}",
                    "proposal_id": proposal_id,
                    "decision": target_status,
                    "reviewer_id": "OWNER",
                    "reason": reason,
                    "recorded_at": self._now(),
                }
                self._append_audit_once(audit_event)
                if decision == "APPROVE":
                    self._publish_proposal(proposal)

                updated = [
                    {**item, "approval_status": target_status,
                     "reviewed_at": audit_event["recorded_at"],
                     "reviewed_by": "OWNER", "review_reason": reason}
                    if item["proposal_id"] == proposal_id else item
                    for item in proposals
                ]
                self._replace_proposals(updated)
                return next(item for item in updated if item["proposal_id"] == proposal_id)
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)

    def _append_audit_once(self, event: dict[str, Any]) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        if self.data_dir.is_symlink() or self.audit_file.is_symlink():
            raise SharedMemoryError("Shared-memory review audit paths must not be symlinks.")
        existing_ids = set()
        if self.audit_file.exists():
            for line_number, line in enumerate(
                self.audit_file.read_text(encoding="utf-8").splitlines(), start=1
            ):
                try:
                    record = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise SharedMemoryError(
                        f"Malformed review audit record at line {line_number}."
                    ) from exc
                if isinstance(record, dict) and isinstance(record.get("event_id"), str):
                    existing_ids.add(record["event_id"])
        if event["event_id"] in existing_ids:
            return
        flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        descriptor = os.open(self.audit_file, flags, 0o600)
        with os.fdopen(descriptor, "a", encoding="utf-8") as stream:
            os.fchmod(stream.fileno(), 0o600)
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
            stream.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
            fcntl.flock(stream.fileno(), fcntl.LOCK_UN)

    def _publish_proposal(self, proposal: dict[str, Any]) -> None:
        filename = "EVENT_LOG.md" if proposal["category"] == "EVENT" else "WORLD_MEMORY.md"
        path = (self.memory_dir / filename).resolve()
        if self.memory_dir not in path.parents or not path.is_file():
            raise SharedMemoryError(f"Missing or unsafe shared-memory file: {filename}")
        marker = f"<!-- SHARED-MEMORY-PROPOSAL:{proposal['proposal_id']} -->"
        current = path.read_text(encoding="utf-8")
        if marker in current:
            return
        lines = [
            "",
            marker,
            f"## {proposal['title']}",
            f"- Proposal: {proposal['proposal_id']}",
            f"- Category: {proposal['category']}",
            f"- Credibility: {proposal['credibility']}",
            f"- Event time: {proposal.get('event_time') or 'not specified'}",
            f"- Source: {proposal['source']}",
            f"- Proposed by: {proposal['proposed_by']}",
            "",
            proposal["content"],
            "",
        ]
        with path.open("a", encoding="utf-8") as stream:
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
            stream.write("\n".join(lines))
            stream.flush()
            os.fsync(stream.fileno())
            fcntl.flock(stream.fileno(), fcntl.LOCK_UN)

    def _replace_proposals(self, proposals: list[dict[str, Any]]) -> None:
        temporary = self.proposals_file.with_name(
            self.proposals_file.name + f".{uuid.uuid4().hex}.tmp"
        )
        try:
            with temporary.open("x", encoding="utf-8") as stream:
                os.chmod(temporary, 0o600)
                for proposal in proposals:
                    stream.write(json.dumps(proposal, ensure_ascii=False, sort_keys=True) + "\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.proposals_file)
        finally:
            if temporary.exists():
                temporary.unlink()
