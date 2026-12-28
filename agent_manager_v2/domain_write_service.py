from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Mapping

from .authorization import AuthenticatedActor, AuthorizationPolicy
from .domain_validation import validate_application_registries
from .github_data_adapter import (
    AUDIT_LOG_PATH,
    OPERATION_LEDGER_PATH,
    GitHubDataAdapter,
    GitCommitResult,
)
from .operation_ledger import OperationLedger, OperationRecord, OperationStatus
from .write_api import DomainCommand, DomainSnapshot, DomainWritePlanner, WritePlan


class DomainWritesDisabled(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class DomainWriteResult:
    operation_id: str
    plan: WritePlan
    commit: GitCommitResult | None
    already_committed: bool = False


class DomainWriteService:
    """Coordinates authorization, planning, whole-snapshot validation and one-commit persistence."""

    def __init__(
        self,
        *,
        planner: DomainWritePlanner,
        authorization: AuthorizationPolicy,
        adapter: GitHubDataAdapter,
        writes_enabled: bool = False,
    ) -> None:
        self._planner = planner
        self._authorization = authorization
        self._adapter = adapter
        self._writes_enabled = writes_enabled

    def prepare(
        self,
        actor: AuthenticatedActor,
        command: DomainCommand,
        snapshot: DomainSnapshot,
        proposed_files: Mapping[str, str],
    ) -> WritePlan:
        self._authorization.authorize(actor, command)
        plan = self._planner.build_plan(command, snapshot, proposed_files)
        complete_files = dict(snapshot.files)
        complete_files.update(proposed_files)
        validate_application_registries(complete_files)
        return plan

    def execute(
        self,
        actor: AuthenticatedActor,
        command: DomainCommand,
        snapshot: DomainSnapshot,
        proposed_files: Mapping[str, str],
        *,
        timestamp: str,
    ) -> DomainWriteResult:
        plan = self.prepare(actor, command, snapshot, proposed_files)
        if not self._writes_enabled:
            raise DomainWritesDisabled("Domain writes are disabled; use prepare() for dry-run planning.")

        ledger_content = snapshot.files.get(OPERATION_LEDGER_PATH, "")
        audit_content = snapshot.files.get(AUDIT_LOG_PATH, "")
        ledger = OperationLedger.from_jsonl(ledger_content)
        existing = ledger.get(command.operation_id)
        if existing is not None:
            if existing.command_sha256 != plan.command_sha256 or existing.plan_sha256 != plan.plan_sha256:
                raise ValueError("operation_id was previously used for a different command or plan.")
            if existing.status == OperationStatus.COMMITTED:
                return DomainWriteResult(command.operation_id, plan, None, already_committed=True)
            raise RuntimeError("Existing operation is not in a safely retryable terminal state.")

        record = OperationRecord(
            operation_id=command.operation_id,
            command_sha256=plan.command_sha256,
            plan_sha256=plan.plan_sha256,
            status=OperationStatus.COMMITTED,
            actor_id=command.actor_id,
            actor_organization=command.actor_organization,
            reason=command.reason,
            created_at=timestamp,
            result="Committed atomically with the domain changes.",
        )
        ledger.reserve(record)

        audit_event = {
            "event_type": "DOMAIN_OPERATION_COMMITTED",
            "operation_id": command.operation_id,
            "command_type": command.command_type.value,
            "actor_id": command.actor_id,
            "actor_organization": command.actor_organization,
            "timestamp": timestamp,
            "base_commit_sha": snapshot.commit_sha,
            "command_sha256": plan.command_sha256,
            "plan_sha256": plan.plan_sha256,
            "changed_paths": [change.path for change in plan.changes],
        }
        new_audit_content = audit_content
        new_audit_content += json.dumps(
            audit_event, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ) + "\n"

        commit = self._adapter.commit(
            plan,
            operation_ledger=ledger.to_jsonl(),
            audit_log=new_audit_content,
        )
        return DomainWriteResult(command.operation_id, plan, commit)
