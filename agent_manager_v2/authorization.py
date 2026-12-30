from __future__ import annotations

import hashlib
import hmac
import json
from pathlib import Path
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
    proof: str


class ActorAuthenticator:
    """Issues verifiable local actor proofs from a manager-only secret."""

    def __init__(self, secret: str) -> None:
        if not isinstance(secret, str) or len(secret.encode("utf-8")) < 32:
            raise ValueError("DOMAIN_AUTH_SECRET must contain at least 32 UTF-8 bytes.")
        self._secret = secret.encode("utf-8")

    @staticmethod
    def _payload(actor_id: str, organization_id: str) -> bytes:
        if not actor_id.strip() or not organization_id.strip():
            raise ValueError("Actor and organization IDs are required.")
        return (actor_id + "\\0" + organization_id).encode("utf-8")

    def authenticate(self, actor_id: str, organization_id: str) -> AuthenticatedActor:
        payload = self._payload(actor_id, organization_id)
        proof = hmac.new(self._secret, payload, hashlib.sha256).hexdigest()
        return AuthenticatedActor(actor_id, organization_id, proof)

    def verify(self, actor: AuthenticatedActor) -> bool:
        try:
            payload = self._payload(actor.actor_id, actor.organization_id)
        except (AttributeError, ValueError):
            return False
        expected = hmac.new(self._secret, payload, hashlib.sha256).hexdigest()
        return isinstance(actor.proof, str) and hmac.compare_digest(expected, actor.proof)


class AuthorizationPolicy:
    """Fail-closed role grants; actor identity must carry a valid local HMAC proof."""

    REQUIRED_ROLE = {
        DomainCommandType.CREATE_APPLICATION: "recruitment_write",
        DomainCommandType.UPDATE_APPLICATION_STATUS: "recruitment_decide",
        DomainCommandType.CREATE_RECRUITMENT_OPENING: "recruitment_admin",
        DomainCommandType.UPDATE_RECRUITMENT_STATUS: "recruitment_admin",
        DomainCommandType.HIRE_AGENT: "employment_admin",
        DomainCommandType.CONFIRM_EMPLOYMENT_START: "employment_start_confirm",
    }

    def __init__(
        self,
        grants: Mapping[tuple[str, str], frozenset[str]],
        authenticator: ActorAuthenticator | None = None,
    ) -> None:
        normalized = {}
        for key, actor_ids in grants.items():
            if not isinstance(key, tuple) or len(key) != 2:
                raise ValueError("Grant keys must be (organization_id, role) pairs.")
            organization_id, role = key
            if not organization_id.strip() or not role.strip():
                raise ValueError("Grant organization and role are required.")
            normalized[(organization_id, role)] = frozenset(actor_ids)
        self._grants = MappingProxyType(normalized)
        self._authenticator = authenticator

    def authorize_read(self, actor: AuthenticatedActor, role: str) -> None:
        """Authorize a read-only administrative capability using a verified actor proof."""
        if self._authenticator is None or not self._authenticator.verify(actor):
            raise AuthorizationError("Actor identity has no valid proof from the trusted manager authenticator.")
        if not isinstance(role, str) or not role.strip():
            raise AuthorizationError("A read permission role is required.")
        allowed = self._grants.get((actor.organization_id, role), frozenset())
        if actor.actor_id not in allowed:
            raise AuthorizationError(f"Actor lacks the required {role!r} permission.")

    def authorize(self, actor: AuthenticatedActor, command: DomainCommand) -> None:
        if self._authenticator is None or not self._authenticator.verify(actor):
            raise AuthorizationError("Actor identity has no valid proof from the trusted manager authenticator.")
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



def load_domain_permission_grants(root_path: str | Path) -> dict[tuple[str, str], frozenset[str]]:
    """Load local administrator grants; a missing file means no permissions."""
    path = Path(root_path) / "agent_manager_data" / "domain_permissions.json"
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Cannot read domain permission configuration: {exc}") from exc
    if not isinstance(payload, dict) or set(payload) != {"version", "grants"}:
        raise ValueError("Domain permission configuration must contain only version and grants.")
    if payload.get("version") != 1 or not isinstance(payload.get("grants"), list):
        raise ValueError("Unsupported domain permission configuration format.")
    allowed_roles = set(AuthorizationPolicy.REQUIRED_ROLE.values()) | {"communications_admin", "shared_memory_admin"}
    grants: dict[tuple[str, str], frozenset[str]] = {}
    for item in payload["grants"]:
        if not isinstance(item, dict) or set(item) != {"organization_id", "role", "actor_ids"}:
            raise ValueError("Each permission grant must contain organization_id, role and actor_ids.")
        organization_id = item["organization_id"]
        role = item["role"]
        actor_ids = item["actor_ids"]
        if (
            not isinstance(organization_id, str) or not organization_id.strip()
            or not isinstance(role, str) or role not in allowed_roles
            or not isinstance(actor_ids, list) or not actor_ids
            or any(not isinstance(actor_id, str) or not actor_id.strip() for actor_id in actor_ids)
        ):
            raise ValueError("Invalid organization, role or actor_ids in permission grant.")
        key = (organization_id, role)
        if key in grants:
            raise ValueError(f"Duplicate permission grant for {organization_id}/{role}.")
        grants[key] = frozenset(actor_ids)
    return grants
