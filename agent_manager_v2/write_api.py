from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Mapping


class DomainCommandType(StrEnum):
    CREATE_APPLICATION = "CREATE_APPLICATION"
    UPDATE_APPLICATION_STATUS = "UPDATE_APPLICATION_STATUS"
    CREATE_RECRUITMENT_OPENING = "CREATE_RECRUITMENT_OPENING"
    UPDATE_RECRUITMENT_STATUS = "UPDATE_RECRUITMENT_STATUS"


class PlanStatus(StrEnum):
    READY = "READY"
    REJECTED_VALIDATION = "REJECTED_VALIDATION"
    CONFLICT = "CONFLICT"


@dataclass(frozen=True, slots=True)
class DomainCommand:
    operation_id: str
    command_type: DomainCommandType
    actor_id: str
    actor_organization: str
    reason: str
    expected_head_sha: str
    expected_record_versions: Mapping[str, str]


@dataclass(frozen=True, slots=True)
class DomainSnapshot:
    commit_sha: str
    files: Mapping[str, str]
    record_versions: Mapping[str, str]


@dataclass(frozen=True, slots=True)
class PlannedFileChange:
    path: str
    content: str
    previous_content_sha256: str | None
    content_sha256: str


@dataclass(frozen=True, slots=True)
class WritePlan:
    operation_id: str
    command_type: DomainCommandType
    actor_id: str
    actor_organization: str
    reason: str
    base_commit_sha: str
    command_sha256: str
    changes: tuple[PlannedFileChange, ...]
    status: PlanStatus = PlanStatus.READY


class PlanValidationError(ValueError):
    pass


class PlanConflictError(RuntimeError):
    pass


_ALLOWED_PATHS = {
    DomainCommandType.CREATE_APPLICATION: {
        "society/applications/APPLICATIONS.csv",
    },
    DomainCommandType.UPDATE_APPLICATION_STATUS: {
        "society/applications/APPLICATIONS.csv",
    },
    DomainCommandType.CREATE_RECRUITMENT_OPENING: {
        "society/applications/RECRUITMENT_OPENINGS.csv",
    },
    DomainCommandType.UPDATE_RECRUITMENT_STATUS: {
        "society/applications/RECRUITMENT_OPENINGS.csv",
    },
}
_OPERATION_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{7,127}$")
_SHA = re.compile(r"^[0-9a-f]{40}$")


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _canonical_command(command: DomainCommand) -> str:
    payload = {
        "operation_id": command.operation_id,
        "command_type": command.command_type.value,
        "actor_id": command.actor_id,
        "actor_organization": command.actor_organization,
        "reason": command.reason,
        "expected_head_sha": command.expected_head_sha,
        "expected_record_versions": dict(sorted(command.expected_record_versions.items())),
    }
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


class DomainWritePlanner:
    """Pure planner. It never writes files, calls GitHub, or changes registries."""

    def build_plan(
        self,
        command: DomainCommand,
        snapshot: DomainSnapshot,
        proposed_files: Mapping[str, str],
    ) -> WritePlan:
        self._validate_command(command)
        if command.expected_head_sha != snapshot.commit_sha:
            raise PlanConflictError("Repository head differs from the command's expected SHA.")

        allowed = _ALLOWED_PATHS[command.command_type]
        if not proposed_files:
            raise PlanValidationError("A write plan must contain at least one file change.")
        if set(proposed_files) - allowed:
            forbidden = sorted(set(proposed_files) - allowed)
            raise PlanValidationError("Command cannot modify these paths: " + ", ".join(forbidden))

        changes: list[PlannedFileChange] = []
        for path, content in sorted(proposed_files.items()):
            if not isinstance(content, str):
                raise PlanValidationError(f"{path}: content must be UTF-8 text.")
            previous = snapshot.files.get(path)
            if previous == content:
                raise PlanValidationError(f"{path}: proposed content is identical to the current content.")
            changes.append(
                PlannedFileChange(
                    path=path,
                    content=content,
                    previous_content_sha256=_sha256(previous) if previous is not None else None,
                    content_sha256=_sha256(content),
                )
            )

        expected_versions = dict(command.expected_record_versions)
        for record_id, expected_version in expected_versions.items():
            current_version = snapshot.record_versions.get(record_id)
            if current_version != expected_version:
                raise PlanConflictError(
                    f"Record {record_id} changed: expected {expected_version!r}, "
                    f"found {current_version!r}."
                )

        return WritePlan(
            operation_id=command.operation_id,
            command_type=command.command_type,
            actor_id=command.actor_id,
            actor_organization=command.actor_organization,
            reason=command.reason,
            base_commit_sha=snapshot.commit_sha,
            command_sha256=_sha256(_canonical_command(command)),
            changes=tuple(changes),
        )

    @staticmethod
    def _validate_command(command: DomainCommand) -> None:
        if not _OPERATION_ID.fullmatch(command.operation_id):
            raise PlanValidationError("operation_id must be 8–128 safe characters.")
        if not command.actor_id.strip():
            raise PlanValidationError("actor_id is required.")
        if not command.actor_organization.strip():
            raise PlanValidationError("actor_organization is required.")
        if not command.reason.strip():
            raise PlanValidationError("A reason is required for every domain write.")
        if not _SHA.fullmatch(command.expected_head_sha):
            raise PlanValidationError("expected_head_sha must be a full 40-character Git commit SHA.")
        if not isinstance(command.command_type, DomainCommandType):
            raise PlanValidationError("Unsupported domain command type.")
        if any(not key.strip() or not value.strip() for key, value in command.expected_record_versions.items()):
            raise PlanValidationError("Record IDs and expected versions must be non-empty.")
