from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

from .write_api import DomainCommand, DomainCommandType


class AuthorizationError(PermissionError):
    pass


@dataclass(frozen=True, slots=True)
class AuthenticatedActor:
    actor_id: str
    organization_id: str
    authenticated: bool


class AuthorizationPolicy:
    """Fail-closed role grants. Roles must come from trusted manager configuration, not agent input."""

    REQUIRED_ROLE = {
        DomainCommandType.CREATE_APPLICATION: "recruitment_write",
        DomainCommandType.UPDATE_APPLICATION_STATUS: "recruitment_decide",
        DomainCommandType.CREATE_RECRUITMENT_OPENING: "recruitment_admin",
        DomainCommandType.UPDATE_RECRUITMENT_STATUS: "recruitment_admin",
    }

    def __init__(self, grants: Mapping[tuple[str, str], frozenset[str]]) -> None:
        normalized = {}
        for key, actor_ids in grants.items():
            if not isinstance(key, tuple) or len(key) != 2:
                raise ValueError("Grant keys must be (organization_id, role) pairs.")
            organization_id, role = key
            if not organization_id.strip() or not role.strip():
                raise ValueError("Grant organization and role are required.")
            normalized[(organization_id, role)] = frozenset(actor_ids)
        self._grants = MappingProxyType(normalized)

    def authorize(self, actor: AuthenticatedActor, command: DomainCommand) -> None:
        if not actor.authenticated:
            raise AuthorizationError("Actor identity has not been authenticated.")
        if not actor.actor_id.strip() or not actor.organization_id.strip():
            raise AuthorizationError("Authenticated actor identity is incomplete.")
        if actor.actor_id != command.actor_id:
            raise AuthorizationError("Command actor does not match authenticated identity.")
        if actor.organization_id != command.actor_organization:
            raise AuthorizationError("Command organization does not match authenticated identity.")
        role = self.REQUIRED_ROLE.get(command.command_type)
        if role is None:
            raise AuthorizationError("No permission rule exists for this command.")
        allowed = self._grants.get((actor.organization_id, role), frozenset())
        if actor.actor_id not in allowed:
            raise AuthorizationError(f"Actor lacks the required {role!r} permission.")
