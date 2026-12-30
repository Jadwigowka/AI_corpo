from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .communication import AgentMailbox, CommunicationError, CommunicationService
from .data_access import AuditedDataAccess, DataAccessPolicy, DataResource, load_data_access_grants
from .registry import AuditReport
from .shared_memory_service import SharedMemoryService


class RuntimeGateError(RuntimeError):
    pass


@dataclass(frozen=True)
class AgentContext:
    agent_id: str
    profile: dict[str, Any]
    memory: dict[str, str]
    inbox: tuple[dict[str, Any], ...]
    shared_memory: dict[str, str]


class AgentRuntimeGateway:
    """Builds trusted context; shared world memory is read-only for agents.

    Agents can submit proposals through propose_shared_memory(). Proposals are
    stored separately and remain unapproved until an owner review process acts.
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
        self.shared_memory = SharedMemoryService(self.root)
        try:
            policy = DataAccessPolicy(load_data_access_grants(self.root))
        except (OSError, ValueError) as exc:
            raise RuntimeGateError(f"Data-access policy could not be loaded safely: {exc}") from exc
        self.data_access = AuditedDataAccess(self.root, policy)

    def _require_verified_agent(self, agent_id: str) -> dict[str, str]:
        if not self.report.ok:
            raise RuntimeGateError("Registry audit must pass before accessing runtime context.")
        agent = self.agents.get(agent_id)
        if agent is None:
            raise RuntimeGateError("Unknown agent ID.")
        if agent.get("runtime_status", "").strip() != "verified":
            raise RuntimeGateError("Agent runtime identity is not verified.")
        return agent

    def mailbox_for(self, authenticated_agent_id: str) -> AgentMailbox:
        self._require_verified_agent(authenticated_agent_id)
        if not self.communication.enabled:
            raise RuntimeGateError("Communication is disabled.")
        return AgentMailbox(self.communication, authenticated_agent_id)

    def mark_inbox_read(
        self,
        authenticated_agent_id: str,
        message_ids: list[str],
    ) -> list[dict[str, Any]]:
        mailbox = self.mailbox_for(authenticated_agent_id)
        if not isinstance(message_ids, list):
            raise RuntimeGateError("message_ids must be a list.")
        try:
            return [mailbox.read(message_id) for message_id in message_ids]
        except CommunicationError as exc:
            raise RuntimeGateError(str(exc)) from exc

    def _read_personal_context(self, agent_id: str) -> tuple[dict[str, Any], dict[str, str]]:
        agent = self.agents.get(agent_id)
        if agent is None:
            raise RuntimeGateError("Unknown personal-memory owner.")
        try:
            self.data_access.authorize(
                actor_id=agent_id,
                actor_organization_id=(agent.get("current_organization_id") or "").strip() or None,
                action="read",
                resource=DataResource(
                    resource_id=f"personal_memory/{agent_id}",
                    classification="PRIVATE",
                    owner_id=agent_id,
                ),
            )
        except (PermissionError, OSError) as exc:
            raise RuntimeGateError(f"Personal-memory access was denied: {exc}") from exc

        memory_path = self.root / "personal_memory" / agent_id
        resolved_memory = memory_path.resolve()
        if self.root not in resolved_memory.parents or memory_path.is_symlink():
            raise RuntimeGateError("Personal-memory path escapes repository root.")
        memory: dict[str, str] = {}
        for filename in self.MEMORY_FILES:
            path = memory_path / filename
            resolved_path = path.resolve()
            if path.is_symlink() or resolved_memory not in resolved_path.parents or not resolved_path.is_file():
                raise RuntimeGateError(f"Missing or unsafe personal-memory file: {filename}")
            memory[filename] = resolved_path.read_text(encoding="utf-8")
        profile_path = memory_path / "profil.json"
        resolved_profile = profile_path.resolve()
        if profile_path.is_symlink() or resolved_memory not in resolved_profile.parents or not resolved_profile.is_file():
            raise RuntimeGateError("Missing or unsafe personal profile.")
        try:
            profile = json.loads(resolved_profile.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RuntimeGateError(f"Personal profile is invalid: {exc}") from exc
        if not isinstance(profile, dict) or profile.get("agent_id") != agent_id:
            raise RuntimeGateError("Personal profile identity does not match the requested owner.")
        return profile, memory

    def build_candidate_context(self, candidate_id: str) -> AgentContext:
        """Read-only context for isolated recruitment; unemployed status is mandatory."""
        if not self.report.ok:
            raise RuntimeGateError("Registry audit must pass before candidate context is built.")
        agent = self.agents.get(candidate_id)
        if agent is None or agent.get("employment_status", "").strip() != "unemployed":
            raise RuntimeGateError("Recruitment mode is limited to registered unemployed candidates.")
        profile, memory = self._read_personal_context(candidate_id)
        inbox = tuple(self.communication.inbox(candidate_id)) if self.communication.enabled else ()
        return AgentContext(
            candidate_id, profile, memory, inbox, self.shared_memory.read_public_memory()
        )

    def build_context(self, authenticated_agent_id: str) -> AgentContext:
        self._require_verified_agent(authenticated_agent_id)
        profile, memory = self._read_personal_context(authenticated_agent_id)
        inbox: tuple[dict[str, Any], ...] = ()
        if self.communication.enabled:
            inbox = tuple(self.mailbox_for(authenticated_agent_id).inbox())
        return AgentContext(
            agent_id=authenticated_agent_id,
            profile=profile,
            memory=memory,
            inbox=inbox,
            shared_memory=self.shared_memory.read_public_memory(),
        )

    def propose_shared_memory(
        self,
        authenticated_agent_id: str,
        *,
        category: str,
        title: str,
        content: str,
        source: str,
        event_time: str | None = None,
        credibility: str = "REPORTED",
    ) -> dict[str, Any]:
        self._require_verified_agent(authenticated_agent_id)
        try:
            return self.shared_memory.propose(
                agent_id=authenticated_agent_id,
                category=category,
                title=title,
                content=content,
                source=source,
                event_time=event_time,
                credibility=credibility,
            )
        except (ValueError, OSError) as exc:
            raise RuntimeGateError(str(exc)) from exc
