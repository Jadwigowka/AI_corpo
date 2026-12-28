from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from enum import Enum
from typing import Iterable


class OperationStatus(str, Enum):
    COMMITTED = "COMMITTED"
    REJECTED = "REJECTED"
    CONFLICT = "CONFLICT"


@dataclass(frozen=True, slots=True)
class OperationRecord:
    operation_id: str
    command_sha256: str
    plan_sha256: str
    status: OperationStatus
    actor_id: str
    actor_organization: str
    reason: str
    created_at: str
    result: str = ""


class OperationLedgerError(ValueError):
    pass


_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{7,127}$")
_HASH = re.compile(r"^[0-9a-f]{64}$")


class OperationLedger:
    """Append-only ledger model. Persist its serialized form in the same Git commit as domain data."""

    def __init__(self, records: Iterable[OperationRecord] = ()) -> None:
        self._records = list(records)
        seen: dict[str, OperationRecord] = {}
        for record in self._records:
            self._validate_record(record)
            previous = seen.get(record.operation_id)
            if previous is not None:
                raise OperationLedgerError("Duplicate operation_id in ledger.")
            seen[record.operation_id] = record
        self._by_id = seen

    @staticmethod
    def _validate_record(record: OperationRecord) -> None:
        if not _ID.fullmatch(record.operation_id):
            raise OperationLedgerError("Invalid operation_id.")
        if not _HASH.fullmatch(record.command_sha256) or not _HASH.fullmatch(record.plan_sha256):
            raise OperationLedgerError("Invalid operation hash.")
        if not record.actor_id.strip() or not record.actor_organization.strip():
            raise OperationLedgerError("Actor identity is required.")
        if not record.reason.strip() or not record.created_at.strip():
            raise OperationLedgerError("Reason and timestamp are required.")

    def get(self, operation_id: str) -> OperationRecord | None:
        return self._by_id.get(operation_id)

    def reserve(self, record: OperationRecord) -> OperationRecord:
        self._validate_record(record)
        previous = self._by_id.get(record.operation_id)
        if previous is not None:
            if (
                previous.command_sha256 != record.command_sha256
                or previous.plan_sha256 != record.plan_sha256
            ):
                raise OperationLedgerError("operation_id was already used with different content.")
            return previous
        self._records.append(record)
        self._by_id[record.operation_id] = record
        return record

    def records(self) -> tuple[OperationRecord, ...]:
        return tuple(self._records)

    def to_jsonl(self) -> str:
        lines = []
        for record in self._records:
            payload = asdict(record)
            payload["status"] = record.status.value
            lines.append(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
        return "\n".join(lines) + ("\n" if lines else "")

    @classmethod
    def from_jsonl(cls, content: str) -> "OperationLedger":
        records = []
        for line_number, line in enumerate(content.splitlines(), start=1):
            if not line.strip():
                continue
            try:
                payload = json.loads(line)
                payload["status"] = OperationStatus(payload["status"])
                records.append(OperationRecord(**payload))
            except (ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
                raise OperationLedgerError(f"Invalid ledger entry on line {line_number}.") from exc
        return cls(records)
