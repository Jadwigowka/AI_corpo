from __future__ import annotations

import fcntl
import json
import os
import uuid
from datetime import datetime, timezone
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping


class DataAccessDenied(PermissionError):
    """Raised when a principal has no explicit access to a classified resource."""


@dataclass(frozen=True, slots=True)
class DataResource:
    resource_id: str
    classification: str
    owner_id: str | None = None
    organization_id: str | None = None
    required_role: str | None = None


class DataAccessPolicy:
    """Fail-closed ACL for agent, organization and shared data.

    Grants are trusted local configuration, never roles supplied by an agent
    or model. A resource's owner is the only principal who can access PRIVATE
    data. SECRET data is deliberately outside this local storage layer.
    """

    ACTIONS = frozenset({"read", "write"})
    ROLES = frozenset({
        "organization_member", "hr_reader", "hr_writer", "data_steward",
    })
    CLASSIFICATIONS = frozenset({
        "PUBLIC", "ORGANIZATION", "CONFIDENTIAL", "PRIVATE", "SECRET",
    })

    def __init__(
        self,
        grants: Mapping[tuple[str, str, str], frozenset[str]] | None = None,
    ) -> None:
        normalized: dict[tuple[str, str, str], frozenset[str]] = {}
        for key, actor_ids in (grants or {}).items():
            if not isinstance(key, tuple) or len(key) != 3:
                raise ValueError("ACL grant keys must be (organization_id, role, action).")
            organization_id, role, action = key
            if (
                not isinstance(organization_id, str) or not organization_id.strip()
                or role not in self.ROLES or action not in self.ACTIONS
            ):
                raise ValueError("Invalid ACL grant scope, role or action.")
            if not actor_ids or any(
                not isinstance(actor_id, str) or not actor_id.strip()
                for actor_id in actor_ids
            ):
                raise ValueError("ACL grants require non-empty actor IDs.")
            normalized[key] = frozenset(actor_ids)
        self._grants = normalized

    def authorize(
        self,
        *,
        actor_id: str,
        actor_organization_id: str | None,
        action: str,
        resource: DataResource,
    ) -> None:
        if not isinstance(actor_id, str) or not actor_id.strip():
            raise DataAccessDenied("A verified actor ID is required.")
        if action not in self.ACTIONS:
            raise DataAccessDenied("Unsupported data-access action.")
        if not isinstance(resource, DataResource) or not resource.resource_id.strip():
            raise DataAccessDenied("A valid resource descriptor is required.")
        classification = resource.classification
        if classification not in self.CLASSIFICATIONS:
            raise DataAccessDenied("Unknown data classification.")
        if classification == "SECRET":
            raise DataAccessDenied("SECRET data cannot be accessed through this store.")

        if classification == "PUBLIC" and action == "read":
            return

        if classification == "PRIVATE":
            if resource.owner_id and actor_id == resource.owner_id:
                return
            raise DataAccessDenied("PRIVATE data is accessible only to its owner.")

        organization_id = resource.organization_id
        if not organization_id or actor_organization_id != organization_id:
            raise DataAccessDenied("Organization boundary mismatch.")

        if classification == "ORGANIZATION":
            role = "organization_member"
        elif classification == "CONFIDENTIAL":
            role = resource.required_role
            if role not in self.ROLES:
                raise DataAccessDenied("CONFIDENTIAL data requires an explicit ACL role.")
        elif classification == "PUBLIC":
            role = "data_steward"
        else:
            raise DataAccessDenied("No access rule exists for this classification.")

        allowed = self._grants.get((organization_id, role, action), frozenset())
        if actor_id not in allowed:
            raise DataAccessDenied(
                f"Actor lacks {action!r} access to {classification} resource."
            )


def load_data_access_grants(root_path: str | Path) -> dict[tuple[str, str, str], frozenset[str]]:
    """Load administrator-managed ACL grants from ignored local data.

    Missing configuration means no grants. Malformed configuration fails closed.
    """
    root = Path(root_path).resolve()
    data_dir = root / "agent_manager_data"
    path = data_dir / "data_access_permissions.json"
    if data_dir.is_symlink() or path.is_symlink():
        raise ValueError("ACL configuration paths must not be symlinks.")
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Cannot read ACL configuration: {exc}") from exc
    if not isinstance(payload, dict) or set(payload) != {"version", "grants"}:
        raise ValueError("ACL configuration must contain only version and grants.")
    if payload["version"] != 1 or not isinstance(payload["grants"], list):
        raise ValueError("Unsupported ACL configuration format.")

    grants: dict[tuple[str, str, str], frozenset[str]] = {}
    for item in payload["grants"]:
        if not isinstance(item, dict) or set(item) != {
            "organization_id", "role", "action", "actor_ids",
        }:
            raise ValueError("Each ACL grant requires organization_id, role, action and actor_ids.")
        organization_id = item["organization_id"]
        role = item["role"]
        action = item["action"]
        actor_ids = item["actor_ids"]
        if (
            not isinstance(organization_id, str) or not organization_id.strip()
            or role not in DataAccessPolicy.ROLES
            or action not in DataAccessPolicy.ACTIONS
            or not isinstance(actor_ids, list) or not actor_ids
            or any(not isinstance(actor_id, str) or not actor_id.strip() for actor_id in actor_ids)
        ):
            raise ValueError("Invalid ACL grant.")
        key = (organization_id, role, action)
        if key in grants:
            raise ValueError(f"Duplicate ACL grant for {organization_id}/{role}/{action}.")
        grants[key] = frozenset(actor_ids)
    return grants



class AuditedDataAccess:
    """Enforces the ACL and records metadata for allowed and denied attempts.

    The audit contains identifiers and decisions only, never resource contents.
    Audit failures are fail-closed: a read is not allowed if it cannot be logged.
    """

    def __init__(self, root_path: str | Path, policy: DataAccessPolicy) -> None:
        self.root = Path(root_path).resolve()
        self.policy = policy
        self.data_dir = self.root / "agent_manager_data"
        self.audit_file = self.data_dir / "data_access_audit.jsonl"

    def _record(
        self,
        *,
        actor_id: str,
        action: str,
        resource: DataResource,
        decision: str,
    ) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        if self.data_dir.is_symlink() or self.audit_file.is_symlink():
            raise OSError("Data-access audit paths must not be symlinks.")
        os.chmod(self.data_dir, 0o700)
        flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        descriptor = os.open(self.audit_file, flags, 0o600)
        with os.fdopen(descriptor, "a", encoding="utf-8") as stream:
            os.fchmod(stream.fileno(), 0o600)
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
            event = {
                "event_id": uuid.uuid4().hex,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "actor_id": actor_id,
                "action": action,
                "resource_id": resource.resource_id,
                "classification": resource.classification,
                "decision": decision,
            }
            stream.write(json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\\n")
            stream.flush()
            os.fsync(stream.fileno())
            fcntl.flock(stream.fileno(), fcntl.LOCK_UN)

    def authorize(
        self,
        *,
        actor_id: str,
        actor_organization_id: str | None,
        action: str,
        resource: DataResource,
    ) -> None:
        try:
            self.policy.authorize(
                actor_id=actor_id,
                actor_organization_id=actor_organization_id,
                action=action,
                resource=resource,
            )
        except DataAccessDenied:
            try:
                self._record(
                    actor_id=actor_id, action=action,
                    resource=resource, decision="DENIED",
                )
            except OSError as exc:
                raise DataAccessDenied(f"Access denied; audit logging failed: {exc}") from exc
            raise
        try:
            self._record(
                actor_id=actor_id, action=action,
                resource=resource, decision="ALLOWED",
            )
        except OSError as exc:
            raise DataAccessDenied(f"Access blocked because audit logging failed: {exc}") from exc
