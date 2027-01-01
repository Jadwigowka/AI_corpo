from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType
from typing import Mapping


class DomainCommandType(str, Enum):
    CREATE_APPLICATION = "CREATE_APPLICATION"
    UPDATE_APPLICATION_STATUS = "UPDATE_APPLICATION_STATUS"
    CREATE_RECRUITMENT_OPENING = "CREATE_RECRUITMENT_OPENING"
    UPDATE_RECRUITMENT_STATUS = "UPDATE_RECRUITMENT_STATUS"
    HIRE_AGENT = "HIRE_AGENT"
    CONFIRM_EMPLOYMENT_START = "CONFIRM_EMPLOYMENT_START"


class PlanStatus(str, Enum):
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

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "expected_record_versions",
            MappingProxyType(dict(self.expected_record_versions)),
        )


@dataclass(frozen=True, slots=True)
class DomainSnapshot:
    commit_sha: str
    files: Mapping[str, str]
    record_versions: Mapping[str, str]

    def __post_init__(self) -> None:
        object.__setattr__(self, "files", MappingProxyType(dict(self.files)))
        object.__setattr__(
            self,
            "record_versions",
            MappingProxyType(dict(self.record_versions)),
        )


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
    plan_sha256: str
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
        "society/applications/APPLICATION_STATUS_HISTORY.csv",
    },
    DomainCommandType.CREATE_RECRUITMENT_OPENING: {
        "society/applications/RECRUITMENT_OPENINGS.csv",
        "society/applications/RECRUITMENT_STATUS_HISTORY.csv",
    },
    DomainCommandType.UPDATE_RECRUITMENT_STATUS: {
        "society/applications/RECRUITMENT_OPENINGS.csv",
        "society/applications/RECRUITMENT_STATUS_HISTORY.csv",
    },
}
_OPERATION_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{7,127}$")
_SHA = re.compile(r"^[0-9a-f]{40}$")

_ORGANIZATION_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{1,63}$")


def allowed_paths_for_command(command: DomainCommand) -> set[str]:
    if command.command_type in {
        DomainCommandType.HIRE_AGENT,
        DomainCommandType.CONFIRM_EMPLOYMENT_START,
    }:
        organization_id = command.actor_organization
        if not _ORGANIZATION_ID.fullmatch(organization_id):
            raise PlanValidationError("Employment command requires a safe corporation organization ID.")
        paths = {
            "society/registry/agents.csv",
            f"organizations/corporations/{organization_id}/HR/pracownicy.csv",
            f"organizations/corporations/{organization_id}/HR/stanowiska.csv",
        }
        if command.command_type == DomainCommandType.HIRE_AGENT:
            paths.add("society/applications/APPLICATIONS.csv")
        return paths
    return set(_ALLOWED_PATHS[command.command_type])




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


def _canonical_plan_sha256(
    command: DomainCommand,
    changes: tuple[PlannedFileChange, ...],
) -> str:
    payload = {
        "command": json.loads(_canonical_command(command)),
        "changes": [
            {
                "path": change.path,
                "previous_content_sha256": change.previous_content_sha256,
                "content_sha256": change.content_sha256,
            }
            for change in changes
        ],
    }
    canonical = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return _sha256(canonical)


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

        allowed = allowed_paths_for_command(command)
        if command.command_type == DomainCommandType.CREATE_RECRUITMENT_OPENING:
            openings_path = "society/applications/RECRUITMENT_OPENINGS.csv"
            history_path = "society/applications/RECRUITMENT_STATUS_HISTORY.csv"
            if openings_path not in proposed_files:
                raise PlanValidationError("Recruitment opening creation must update RECRUITMENT_OPENINGS.csv.")
            try:
                current_reader = csv.DictReader(io.StringIO(snapshot.files.get(openings_path, "")))
                proposed_reader = csv.DictReader(io.StringIO(proposed_files[openings_path]))
                canonical_fields = (
                    "opening_id", "organization_id", "position_id", "position_title_snapshot", "status",
                    "opened_at", "closes_at", "approved_by", "approval_reference", "max_applications", "source_reference",
                )
                if tuple(proposed_reader.fieldnames or ()) != canonical_fields:
                    raise PlanValidationError("RECRUITMENT_OPENINGS.csv header does not match the canonical schema.")
                previous_ids = {row.get("opening_id", "") for row in current_reader}
                creates_open = any(
                    row.get("opening_id", "") not in previous_ids and row.get("status") == "OPEN"
                    for row in proposed_reader
                )
            except csv.Error as exc:
                raise PlanValidationError("RECRUITMENT_OPENINGS.csv is not valid CSV.") from exc
            if creates_open and history_path not in proposed_files:
                raise PlanValidationError("Creating an OPEN recruitment opening requires its initial status history event atomically.")
            if history_path in proposed_files and set(proposed_files) != {openings_path, history_path}:
                raise PlanValidationError("Recruitment opening creation must update the opening and history registers together.")
            if history_path in proposed_files and proposed_files[history_path] == snapshot.files.get(history_path):
                raise PlanValidationError("Recruitment opening creation must append a new history event.")
        if command.command_type in {
            DomainCommandType.HIRE_AGENT,
            DomainCommandType.CONFIRM_EMPLOYMENT_START,
        } and set(proposed_files) != allowed:
            raise PlanValidationError("Employment commands must update every required Society/HR register in one operation.")
        if command.command_type == DomainCommandType.UPDATE_APPLICATION_STATUS and set(proposed_files) != allowed:
            raise PlanValidationError("Application status updates must change APPLICATIONS.csv and APPLICATION_STATUS_HISTORY.csv atomically.")
        if command.command_type == DomainCommandType.UPDATE_RECRUITMENT_STATUS and set(proposed_files) != allowed:
            raise PlanValidationError("Recruitment status updates must change RECRUITMENT_OPENINGS.csv and RECRUITMENT_STATUS_HISTORY.csv atomically.")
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

        for record_id, expected_version in command.expected_record_versions.items():
            current_version = snapshot.record_versions.get(record_id)
            if current_version != expected_version:
                raise PlanConflictError(
                    f"Record {record_id} changed: expected {expected_version!r}, "
                    f"found {current_version!r}."
                )

        planned_changes = tuple(changes)
        return WritePlan(
            operation_id=command.operation_id,
            command_type=command.command_type,
            actor_id=command.actor_id,
            actor_organization=command.actor_organization,
            reason=command.reason,
            base_commit_sha=snapshot.commit_sha,
            command_sha256=_sha256(_canonical_command(command)),
            plan_sha256=_canonical_plan_sha256(command, planned_changes),
            changes=planned_changes,
        )

    @staticmethod
    def _validate_command(command: DomainCommand) -> None:
        if not isinstance(command.operation_id, str) or not _OPERATION_ID.fullmatch(command.operation_id):
            raise PlanValidationError("operation_id must be 8–128 safe characters.")
        if not isinstance(command.actor_id, str) or not command.actor_id.strip():
            raise PlanValidationError("actor_id is required.")
        if not isinstance(command.actor_organization, str) or not command.actor_organization.strip():
            raise PlanValidationError("actor_organization is required.")
        if not isinstance(command.reason, str) or not command.reason.strip():
            raise PlanValidationError("A reason is required for every domain write.")
        if not isinstance(command.expected_head_sha, str) or not _SHA.fullmatch(command.expected_head_sha):
            raise PlanValidationError("expected_head_sha must be a full 40-character Git commit SHA.")
        if not isinstance(command.command_type, DomainCommandType):
            raise PlanValidationError("Unsupported domain command type.")
        if not isinstance(command.expected_record_versions, Mapping):
            raise PlanValidationError("expected_record_versions must be a mapping.")
        if any(
            not isinstance(key, str)
            or not key.strip()
            or not isinstance(value, str)
            or not value.strip()
            for key, value in command.expected_record_versions.items()
        ):
            raise PlanValidationError("Record IDs and expected versions must be non-empty strings.")
