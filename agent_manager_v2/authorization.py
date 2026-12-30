from __future__ import annotations

import hashlib
import hmac
import json
import fcntl
import os
import uuid
from datetime import datetime, timezone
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

    GLOBAL_SCOPED_ROLES = frozenset({
        "shared_memory_admin", "platform_audit_reader", "domain_report_reader", "usage_report_reader", "company_simulator_operator", "simulator_proposal_reviewer",
    })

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
        scope = "GLOBAL" if role in self.GLOBAL_SCOPED_ROLES else actor.organization_id
        allowed = self._grants.get((scope, role), frozenset())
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



def _record_admin_read_audit(
    root_path: str | Path,
    actor: AuthenticatedActor | None,
    action: str,
    resource_id: str,
    decision: str,
) -> None:
    root = Path(root_path).resolve()
    data_dir = root / "agent_manager_data"
    audit_file = data_dir / "data_access_audit.jsonl"
    if root not in audit_file.parents or data_dir.is_symlink() or audit_file.is_symlink():
        raise OSError("Administrator audit paths must remain inside the data directory and cannot be symlinks.")
    data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(data_dir, 0o700)
    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    descriptor = os.open(audit_file, flags, 0o600)
    with os.fdopen(descriptor, "a", encoding="utf-8") as stream:
        os.fchmod(stream.fileno(), 0o600)
        fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        event = {
            "event_id": uuid.uuid4().hex,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "actor_id": getattr(actor, "actor_id", "UNKNOWN"),
            "actor_organization_id": getattr(actor, "organization_id", None),
            "action": action,
            "resource_id": resource_id,
            "classification": "CONFIDENTIAL",
            "decision": decision,
        }
        stream.write(json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
        fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def authorize_audited_capability(
    root_path: str | Path,
    policy: AuthorizationPolicy | None,
    actor: AuthenticatedActor | None,
    role: str,
    action: str,
    resource_id: str,
) -> None:
    """Require a verified role grant and audit allowed/denied privileged access."""
    try:
        if policy is None or actor is None:
            raise AuthorizationError("A verified administrator identity is required.")
        policy.authorize_read(actor, role)
    except (AttributeError, PermissionError, TypeError) as exc:
        try:
            _record_admin_read_audit(root_path, actor, action, resource_id, "DENIED")
        except OSError as audit_exc:
            raise AuthorizationError(f"Access denied; audit logging failed: {audit_exc}") from audit_exc
        raise AuthorizationError(str(exc)) from exc
    try:
        _record_admin_read_audit(root_path, actor, action, resource_id, "ALLOWED")
    except OSError as exc:
        raise AuthorizationError(f"Access blocked because audit logging failed: {exc}") from exc


def authorize_audited_read(
    root_path: str | Path,
    policy: AuthorizationPolicy | None,
    actor: AuthenticatedActor | None,
    role: str,
    action: str,
    resource_id: str,
) -> None:
    """Require a verified role grant and audit both allowed and denied report reads."""
    authorize_audited_capability(
        root_path, policy, actor, role, action, resource_id
    )


def load_domain_permission_grants(root_path: str | Path) -> dict[tuple[str, str], frozenset[str]]:
    """Load local administrator grants; a missing file means no permissions."""
    root = Path(root_path).resolve()
    data_dir = root / "agent_manager_data"
    path = data_dir / "domain_permissions.json"
    if data_dir.is_symlink() or path.is_symlink():
        raise ValueError("Domain permission configuration paths must not be symlinks.")
    if data_dir.exists() and not data_dir.is_dir():
        raise ValueError("Agent manager data path must be a directory.")
    if not path.exists():
        return {}
    if not path.is_file():
        raise ValueError("Domain permission configuration must be a regular file.")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Cannot read domain permission configuration: {exc}") from exc
    if not isinstance(payload, dict) or set(payload) != {"version", "grants"}:
        raise ValueError("Domain permission configuration must contain only version and grants.")
    if payload.get("version") != 1 or not isinstance(payload.get("grants"), list):
        raise ValueError("Unsupported domain permission configuration format.")
    allowed_roles = set(AuthorizationPolicy.REQUIRED_ROLE.values()) | {"communications_admin", "shared_memory_admin", "platform_audit_reader", "domain_report_reader", "agent_registry_reader", "agent_runtime_operator", "usage_report_reader", "company_simulator_operator", "simulator_proposal_reviewer"}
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
