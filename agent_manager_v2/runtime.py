from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .communication import AgentMailbox, CommunicationService
from .registry import AuditReport


class RuntimeGateError(RuntimeError):
    pass


@dataclass(frozen=True)
class AgentContext:
    agent_id: str
    profile: dict[str, Any]
    memory: dict[str, str]
    inbox: tuple[dict[str, Any], ...]


class AgentRuntimeGateway:
    """Builds a trusted, read-only context for one agent.

    This is an integration boundary, not an execution engine. It does not call
    an LLM, start a process, change HR, or write personal memory.
    """

    MEMORY_FILES = ("index.md", "pamiec.md", "osobowosc.md")

    def __init__(
        self,
        root: Path,
        report: AuditReport,
        communication: CommunicationService,
    ):
        self.root = Path(root).resolve()
        self.report = report
        self.communication = communication
        self.agents = {row["agent_id"]: row for row in report.agents}

    def mailbox_for(self, authenticated_agent_id: str) -> AgentMailbox:
        if authenticated_agent_id not in self.agents:
            raise RuntimeGateError("Agent is not present in the validated Society registry.")
        if self.agents[authenticated_agent_id].get("runtime_status", "").strip() != "verified":
            raise RuntimeGateError("Agent runtime identity is not verified.")
        if not self.communication.enabled:
            raise RuntimeGateError("Communication is disabled.")
        return AgentMailbox(self.communication, authenticated_agent_id)

    def build_candidate_context(self, candidate_id: str) -> AgentContext:
        """Read-only context for isolated recruitment; unemployed status is mandatory."""
        if not self.report.ok:
            raise RuntimeGateError("Registry audit must pass before candidate context is built.")
        agent = self.agents.get(candidate_id)
        if agent is None or agent.get("employment_status", "").strip() != "unemployed":
            raise RuntimeGateError("Recruitment mode is limited to registered unemployed candidates.")
        memory_path = (self.root / "personal_memory" / candidate_id).resolve()
        if self.root not in memory_path.parents:
            raise RuntimeGateError("Candidate memory path escapes repository root.")
        memory: dict[str, str] = {}
        for filename in self.MEMORY_FILES:
            path = memory_path / filename
            if not path.is_file():
                raise RuntimeGateError(f"Missing candidate memory file: {filename}")
            memory[filename] = path.read_text(encoding="utf-8")
        profile_path = memory_path / "profil.json"
        profile = json.loads(profile_path.read_text(encoding="utf-8"))
        inbox = tuple(self.communication.inbox(candidate_id)) if self.communication.enabled else ()
        return AgentContext(candidate_id, profile, memory, inbox)

    def build_context(self, authenticated_agent_id: str) -> AgentContext:
        if not self.report.ok:
            raise RuntimeGateError("Registry audit must pass before building agent context.")
        agent = self.agents.get(authenticated_agent_id)
        if agent is None:
            raise RuntimeGateError("Unknown agent ID.")
        if agent.get("runtime_status", "").strip() != "verified":
            raise RuntimeGateError("Agent runtime identity is not verified.")
        memory_path = (self.root / "personal_memory" / authenticated_agent_id).resolve()
        if self.root not in memory_path.parents:
            raise RuntimeGateError("Personal-memory path escapes repository root.")
        memory: dict[str, str] = {}
        for filename in self.MEMORY_FILES:
            path = memory_path / filename
            if not path.is_file():
                raise RuntimeGateError(f"Missing personal-memory file: {filename}")
            memory[filename] = path.read_text(encoding="utf-8")
        profile_path = memory_path / "profil.json"
        profile = json.loads(profile_path.read_text(encoding="utf-8"))
        inbox: tuple[dict[str, Any], ...] = ()
        if self.communication.enabled:
            inbox = tuple(self.communication.inbox(authenticated_agent_id))
        return AgentContext(
            agent_id=authenticated_agent_id,
            profile=profile,
            memory=memory,
            inbox=inbox,
        )
