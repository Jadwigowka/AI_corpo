from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Mapping

from .authorization import AuthenticatedActor, AuthorizationPolicy
from .application_history import APPLICATIONS_PATH, STATUS_HISTORY_PATH, validate_application_status_history
from .recruitment_history import (OPENINGS_PATH, RECRUITMENT_HISTORY_PATH, validate_new_opening_history, validate_recruitment_status_history)
from .domain_validation import validate_application_registries
from .employment_validation import (
    validate_employment_start_transition,
    validate_hire_transition,
    validate_hired_employment_consistency,
    validate_no_unapproved_hire_transition,
)
from .github_data_adapter import (
    AUDIT_LOG_PATH,
    OPERATION_LEDGER_PATH,
    GitHubDataAdapter,
    GitCommitResult,
)
from .operation_ledger import OperationLedger, OperationRecord, OperationStatus
from .write_api import DomainCommand, DomainCommandType, DomainSnapshot, DomainWritePlanner, WritePlan


class DomainWritesDisabled(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class DomainWriteResult:
    operation_id: str
    plan: WritePlan | None
    commit: GitCommitResult | None
    already_committed: bool = False


def _request_hash(command: DomainCommand, proposed_files: Mapping[str, str]) -> tuple[str, str]:
    command_payload = {
        "operation_id": command.operation_id,
        "command_type": command.command_type.value,
        "actor_id": command.actor_id,
        "actor_organization": command.actor_organization,
        "reason": command.reason,
        "expected_head_sha": command.expected_head_sha,
        "expected_record_versions": dict(sorted(command.expected_record_versions.items())),
    }
    canonical_command = json.dumps(
        command_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    command_sha = hashlib.sha256(canonical_command.encode("utf-8")).hexdigest()
    request_payload = {
        "command_sha256": command_sha,
        "proposed_files": [
            {"path": path, "content_sha256": hashlib.sha256(content.encode("utf-8")).hexdigest()}
            for path, content in sorted(proposed_files.items())
        ],
    }
    canonical_request = json.dumps(
        request_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return command_sha, hashlib.sha256(canonical_request.encode("utf-8")).hexdigest()


class DomainWriteService:
    """Coordinates authorization, planning, validation and one-commit persistence."""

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

    def set_authorization(self, authorization: AuthorizationPolicy) -> None:
        """Replace the active policy after a trusted local administrator session changes."""
        if not isinstance(authorization, AuthorizationPolicy):
            raise TypeError("authorization must be an AuthorizationPolicy instance.")
        self._authorization = authorization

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
        if command.command_type == DomainCommandType.HIRE_AGENT:
            validate_hire_transition(
                snapshot.files,
                proposed_files,
                actor_id=actor.actor_id,
                organization_id=actor.organization_id,
            )
        elif command.command_type == DomainCommandType.CONFIRM_EMPLOYMENT_START:
            validate_employment_start_transition(
                snapshot.files,
                proposed_files,
                actor_id=actor.actor_id,
                organization_id=actor.organization_id,
            )
        else:
            validate_no_unapproved_hire_transition(snapshot.files, complete_files)
        validate_application_registries(complete_files, allow_hired=True)
        if STATUS_HISTORY_PATH in proposed_files:
            validate_application_status_history(
                proposed_files[STATUS_HISTORY_PATH],
                applications_csv=complete_files.get(APPLICATIONS_PATH),
            )
        if RECRUITMENT_HISTORY_PATH in proposed_files:
            validate_recruitment_status_history(
                proposed_files[RECRUITMENT_HISTORY_PATH],
                openings_csv=complete_files.get(OPENINGS_PATH),
            )
        if command.command_type == DomainCommandType.CREATE_RECRUITMENT_OPENING:
            if OPENINGS_PATH in proposed_files:
                validate_new_opening_history(
                    proposed_files.get(RECRUITMENT_HISTORY_PATH, snapshot.files.get(RECRUITMENT_HISTORY_PATH, "")),
                    openings_csv=proposed_files[OPENINGS_PATH],
                    previous_openings_csv=snapshot.files.get(OPENINGS_PATH, ""),
                    previous_history_csv=snapshot.files.get(RECRUITMENT_HISTORY_PATH, ""),
                )
        validate_hired_employment_consistency(complete_files)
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
        self._authorization.authorize(actor, command)
        command_sha, request_sha = _request_hash(command, proposed_files)
        ledger_content = snapshot.files.get(OPERATION_LEDGER_PATH, "")
        audit_content = snapshot.files.get(AUDIT_LOG_PATH, "")
        ledger = OperationLedger.from_jsonl(ledger_content)

        existing = ledger.get(command.operation_id)
        if existing is not None:
            if (
                existing.command_sha256 != command_sha
                or existing.result != f"request_sha256={request_sha}"
            ):
                raise ValueError("operation_id was previously used for a different request.")
            if existing.status == OperationStatus.COMMITTED:
                return DomainWriteResult(command.operation_id, None, None, already_committed=True)
            raise RuntimeError("Existing operation is not in a safely retryable terminal state.")

        plan = self.prepare(actor, command, snapshot, proposed_files)
        if not self._writes_enabled:
            raise DomainWritesDisabled("Domain writes are disabled; use prepare() for dry-run planning.")

        record = OperationRecord(
            operation_id=command.operation_id,
            command_sha256=plan.command_sha256,
            plan_sha256=plan.plan_sha256,
            status=OperationStatus.COMMITTED,
            actor_id=command.actor_id,
            actor_organization=command.actor_organization,
            reason=command.reason,
            created_at=timestamp,
            result=f"request_sha256={request_sha}",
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
        new_audit_content = audit_content + json.dumps(
            audit_event, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ) + "\n"

        commit = self._adapter.commit(
            plan,
            operation_ledger=ledger.to_jsonl(),
            audit_log=new_audit_content,
        )
        return DomainWriteResult(command.operation_id, plan, commit)
