from __future__ import annotations

import fcntl
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class SharedMemoryError(ValueError):
    pass


class SharedMemoryService:
    """Read public world memory and persist unapproved agent proposals locally."""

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

    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self.memory_dir = (self.root / "shared_memory").resolve()
        self.proposals_file = (self.root / "agent_manager_data" / "shared_memory_proposals.jsonl").resolve()
        if self.root not in self.memory_dir.parents or self.root not in self.proposals_file.parents:
            raise SharedMemoryError("Shared-memory path escapes repository root.")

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
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "source": source,
            "proposed_by": agent_id,
            "credibility": credibility,
            "visibility": "WORLD_PUBLIC",
            "approval_status": "PROPOSED",
        }
        self.proposals_file.parent.mkdir(parents=True, exist_ok=True)
        with self.proposals_file.open("a", encoding="utf-8") as stream:
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
            stream.write(json.dumps(proposal, ensure_ascii=False, sort_keys=True) + "\n")
            stream.flush()
            import os
            os.fsync(stream.fileno())
            fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
        return proposal
