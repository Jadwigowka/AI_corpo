from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ZERO_HASH = "0" * 64


class StoreError(RuntimeError):
    pass


class IntegrityError(StoreError):
    pass


def utc_iso(value: datetime | str) -> str:
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if value.tzinfo is None:
        raise ValueError("Datetime must include a timezone.")
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def event_digest(event: dict[str, Any]) -> str:
    body = {key: value for key, value in event.items() if key != "event_hash"}
    return hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class StoredEvent:
    sequence: int
    event_id: str
    world_id: str
    occurred_at: str
    event_type: str
    payload: dict[str, Any]
    previous_hash: str
    event_hash: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "sequence": self.sequence,
            "event_id": self.event_id,
            "world_id": self.world_id,
            "occurred_at": self.occurred_at,
            "event_type": self.event_type,
            "payload": self.payload,
            "previous_hash": self.previous_hash,
            "event_hash": self.event_hash,
        }


class EventStore:
    """Append-only SQLite event store with a verifiable SHA-256 hash chain."""

    def __init__(self, path: Path):
        self.path = Path(path).expanduser().resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 30000")
        return connection

    def _initialize(self) -> None:
        with closing(self._connect()) as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS events (
                    sequence INTEGER PRIMARY KEY,
                    event_id TEXT NOT NULL UNIQUE,
                    world_id TEXT NOT NULL,
                    occurred_at TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    previous_hash TEXT NOT NULL,
                    event_hash TEXT NOT NULL UNIQUE
                );
                CREATE TABLE IF NOT EXISTS snapshots (
                    sequence INTEGER PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    state_json TEXT NOT NULL,
                    event_hash TEXT NOT NULL
                );
                CREATE TRIGGER IF NOT EXISTS events_no_update
                BEFORE UPDATE ON events BEGIN
                    SELECT RAISE(ABORT, 'event log is append-only');
                END;
                CREATE TRIGGER IF NOT EXISTS events_no_delete
                BEFORE DELETE ON events BEGIN
                    SELECT RAISE(ABORT, 'event log is append-only');
                END;
                """
            )

    def count(self) -> int:
        with closing(self._connect()) as connection:
            row = connection.execute("SELECT COUNT(*) AS amount FROM events").fetchone()
            return int(row["amount"])

    def append(
        self,
        world_id: str,
        occurred_at: datetime | str,
        event_type: str,
        payload: dict[str, Any],
        *,
        expected_previous_hash: str | None = None,
    ) -> StoredEvent:
        if not isinstance(world_id, str) or not world_id.strip():
            raise ValueError("world_id must be a non-empty string.")
        if not isinstance(event_type, str) or not event_type.strip():
            raise ValueError("event_type must be a non-empty string.")
        if not isinstance(payload, dict):
            raise ValueError("Event payload must be an object.")

        timestamp = utc_iso(occurred_at)
        event_id = str(uuid.uuid4())
        with closing(self._connect()) as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT sequence, event_hash, world_id FROM events ORDER BY sequence DESC LIMIT 1"
            ).fetchone()
            if row:
                if row["world_id"] != world_id:
                    connection.rollback()
                    raise StoreError("This event store belongs to a different world_id.")
                previous_hash = str(row["event_hash"])
                if expected_previous_hash is not None and previous_hash != expected_previous_hash:
                    connection.rollback()
                    raise StoreError(
                        "Concurrent simulation update detected. Reload the latest world state before writing."
                    )
                sequence = int(row["sequence"]) + 1
            else:
                previous_hash = ZERO_HASH
                if expected_previous_hash is not None and expected_previous_hash != ZERO_HASH:
                    connection.rollback()
                    raise StoreError(
                        "Concurrent simulation initialization detected. Reload the latest world state before writing."
                    )
                sequence = 1

            data = {
                "sequence": sequence,
                "event_id": event_id,
                "world_id": world_id,
                "occurred_at": timestamp,
                "event_type": event_type.strip(),
                "payload": payload,
                "previous_hash": previous_hash,
            }
            digest = event_digest(data)
            connection.execute(
                """INSERT INTO events
                   (sequence, event_id, world_id, occurred_at, event_type,
                    payload_json, previous_hash, event_hash)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    sequence,
                    event_id,
                    world_id,
                    timestamp,
                    event_type.strip(),
                    canonical_json(payload),
                    previous_hash,
                    digest,
                ),
            )
            connection.commit()

        return StoredEvent(
            sequence=sequence,
            event_id=event_id,
            world_id=world_id,
            occurred_at=timestamp,
            event_type=event_type.strip(),
            payload=payload,
            previous_hash=previous_hash,
            event_hash=digest,
        )

    def read_events(
        self,
        after_sequence: int = 0,
        limit: int | None = None,
        newest_first: bool = False,
    ) -> list[StoredEvent]:
        if after_sequence < 0:
            raise ValueError("after_sequence cannot be negative.")
        query = "SELECT * FROM events WHERE sequence > ? ORDER BY sequence "
        query += "DESC" if newest_first else "ASC"
        parameters: list[Any] = [after_sequence]
        if limit is not None:
            if limit < 1:
                return []
            query += " LIMIT ?"
            parameters.append(limit)
        with closing(self._connect()) as connection:
            rows = connection.execute(query, parameters).fetchall()
        return [
            StoredEvent(
                sequence=int(row["sequence"]),
                event_id=row["event_id"],
                world_id=row["world_id"],
                occurred_at=row["occurred_at"],
                event_type=row["event_type"],
                payload=json.loads(row["payload_json"]),
                previous_hash=row["previous_hash"],
                event_hash=row["event_hash"],
            )
            for row in rows
        ]

    def verify(self) -> dict[str, Any]:
        events = self.read_events()
        expected_sequence = 1
        previous_hash = ZERO_HASH
        world_id: str | None = None
        for event in events:
            data = event.as_dict()
            if event.sequence != expected_sequence:
                raise IntegrityError(
                    f"Event sequence gap: expected {expected_sequence}, got {event.sequence}."
                )
            if world_id is None:
                world_id = event.world_id
            elif event.world_id != world_id:
                raise IntegrityError("Event log contains more than one world_id.")
            if event.previous_hash != previous_hash:
                raise IntegrityError(f"Broken hash link at event {event.sequence}.")
            if event_digest(data) != event.event_hash:
                raise IntegrityError(f"Event hash mismatch at event {event.sequence}.")
            previous_hash = event.event_hash
            expected_sequence += 1
        return {
            "ok": True,
            "event_count": len(events),
            "world_id": world_id,
            "last_sequence": events[-1].sequence if events else 0,
            "last_hash": previous_hash,
        }

    def save_snapshot(self, sequence: int, state: dict[str, Any], event_hash: str) -> None:
        if sequence < 1:
            raise ValueError("Snapshot sequence must be positive.")
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT event_hash FROM events WHERE sequence = ?", (sequence,)
            ).fetchone()
            if row is None or row["event_hash"] != event_hash:
                raise IntegrityError("Snapshot does not match the event at its sequence.")
            connection.execute(
                """INSERT OR REPLACE INTO snapshots
                   (sequence, created_at, state_json, event_hash)
                   VALUES (?, ?, ?, ?)""",
                (
                    sequence,
                    utc_iso(datetime.now(timezone.utc)),
                    canonical_json(state),
                    event_hash,
                ),
            )

    def latest_snapshot(self) -> tuple[int, dict[str, Any], str] | None:
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT sequence, state_json, event_hash FROM snapshots ORDER BY sequence DESC LIMIT 1"
            ).fetchone()
        if row is None:
            return None
        return int(row["sequence"]), json.loads(row["state_json"]), str(row["event_hash"])
