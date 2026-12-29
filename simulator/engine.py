from __future__ import annotations

import json
import math
import re
import uuid
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .store import ZERO_HASH, EventStore, IntegrityError, StoredEvent, StoreError, utc_iso

_ENTITY_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_RESERVED_EVENT_TYPES = {
    "world.created",
    "world.time_advanced",
    "world.metadata_updated",
    "simulation.event_scheduled",
    "simulation.event_cancelled",
    "simulation.event_executed",
    "simulation.event_failed",
}


class SimulationError(RuntimeError):
    pass


def parse_datetime(value: datetime | str) -> datetime:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise SimulationError(f"Invalid ISO-8601 datetime: {value}") from exc
    if value.tzinfo is None:
        raise SimulationError("Simulation datetimes must include a timezone.")
    return value.astimezone(timezone.utc)


def _empty_state(world_id: str) -> dict[str, Any]:
    return {
        "world_id": world_id,
        "schema_version": "1.0.0",
        "simulation_time": None,
        "entities": {},
        "metadata": {},
        "scheduled_events": {},
        "executed_events": [],
        "cancelled_events": [],
        "failed_events": [],
        "domain_events": [],
        "sequence": 0,
        "last_event_hash": "0" * 64,
    }


def _validate_entity_id(entity_id: Any) -> str:
    if not isinstance(entity_id, str) or not _ENTITY_ID.fullmatch(entity_id):
        raise SimulationError("Entity ID must be 1–128 safe characters.")
    return entity_id


def _reduce_domain_event(state: dict[str, Any], event_type: str, payload: dict[str, Any], event: StoredEvent) -> None:
    if event_type == "entity.created":
        entity_id = _validate_entity_id(payload.get("entity_id"))
        if entity_id in state["entities"]:
            raise SimulationError(f"Entity already exists: {entity_id}")
        entity_type = payload.get("entity_type")
        attributes = payload.get("attributes", {})
        if not isinstance(entity_type, str) or not entity_type.strip():
            raise SimulationError("entity_type must be a non-empty string.")
        if not isinstance(attributes, dict):
            raise SimulationError("Entity attributes must be an object.")
        state["entities"][entity_id] = {
            "entity_id": entity_id,
            "entity_type": entity_type.strip(),
            "status": str(payload.get("status", "ACTIVE")),
            "attributes": deepcopy(attributes),
            "created_at": event.occurred_at,
            "updated_at": event.occurred_at,
        }
        return

    if event_type == "entity.updated":
        entity_id = _validate_entity_id(payload.get("entity_id"))
        entity = state["entities"].get(entity_id)
        patch = payload.get("attributes")
        if entity is None:
            raise SimulationError(f"Unknown entity: {entity_id}")
        if not isinstance(patch, dict):
            raise SimulationError("Entity update attributes must be an object.")
        entity["attributes"].update(deepcopy(patch))
        entity["updated_at"] = event.occurred_at
        return

    if event_type == "entity.status_changed":
        entity_id = _validate_entity_id(payload.get("entity_id"))
        entity = state["entities"].get(entity_id)
        status = payload.get("status")
        if entity is None:
            raise SimulationError(f"Unknown entity: {entity_id}")
        if not isinstance(status, str) or not status.strip():
            raise SimulationError("Entity status must be a non-empty string.")
        entity["status"] = status.strip()
        entity["updated_at"] = event.occurred_at
        entity["status_reason"] = str(payload.get("reason", ""))
        return

    if event_type == "entity.archived":
        entity_id = _validate_entity_id(payload.get("entity_id"))
        entity = state["entities"].get(entity_id)
        if entity is None:
            raise SimulationError(f"Unknown entity: {entity_id}")
        entity["status"] = "ARCHIVED"
        entity["updated_at"] = event.occurred_at
        return

    if event_type == "world.metadata_updated":
        metadata = payload.get("patch")
        if not isinstance(metadata, dict):
            raise SimulationError("World metadata patch must be an object.")
        state["metadata"].update(deepcopy(metadata))
        return

    if event_type.startswith("world.") or event_type.startswith("entity."):
        raise SimulationError(f"Unsupported core event type: {event_type}")

    state["domain_events"].append({
        "event_id": event.event_id,
        "event_type": event_type,
        "occurred_at": event.occurred_at,
        "payload": deepcopy(payload),
    })


def _apply_event(state: dict[str, Any], event: StoredEvent) -> None:
    payload = event.payload
    event_type = event.event_type

    if event_type == "world.created":
        if state["simulation_time"] is not None:
            raise IntegrityError("World initialization event appears more than once.")
        if payload.get("world_id") != state["world_id"]:
            raise IntegrityError("World initialization has a different world_id.")
        state["simulation_time"] = utc_iso(parse_datetime(payload["simulation_time"]))

    elif event_type == "world.time_advanced":
        target = utc_iso(parse_datetime(payload.get("to")))
        if state["simulation_time"] is None:
            raise IntegrityError("Cannot advance time before world initialization.")
        if parse_datetime(target) < parse_datetime(state["simulation_time"]):
            raise IntegrityError("Simulation time cannot move backwards.")
        state["simulation_time"] = target

    elif event_type == "simulation.event_scheduled":
        schedule_id = _validate_entity_id(payload.get("schedule_id"))
        due_at = utc_iso(parse_datetime(payload.get("due_at")))
        if schedule_id in state["scheduled_events"]:
            raise SimulationError(f"Scheduled event already exists: {schedule_id}")
        state["scheduled_events"][schedule_id] = {
            "schedule_id": schedule_id,
            "due_at": due_at,
            "event_type": payload["event_type"],
            "payload": deepcopy(payload.get("event_payload", {})),
        }

    elif event_type == "simulation.event_cancelled":
        schedule_id = _validate_entity_id(payload.get("schedule_id"))
        if schedule_id not in state["scheduled_events"]:
            raise SimulationError(f"Scheduled event does not exist: {schedule_id}")
        state["scheduled_events"].pop(schedule_id)
        state["cancelled_events"].append({
            "schedule_id": schedule_id,
            "cancelled_at": event.occurred_at,
            "reason": str(payload.get("reason", "")),
        })

    elif event_type == "simulation.event_executed":
        schedule_id = _validate_entity_id(payload.get("schedule_id"))
        scheduled = state["scheduled_events"].pop(schedule_id, None)
        if scheduled is None:
            raise IntegrityError(f"Executed scheduled event is missing: {schedule_id}")
        nested_type = scheduled["event_type"]
        nested_payload = scheduled["payload"]
        _reduce_domain_event(state, nested_type, nested_payload, event)
        state["executed_events"].append({
            "schedule_id": schedule_id,
            "event_type": nested_type,
            "occurred_at": event.occurred_at,
            "payload": deepcopy(nested_payload),
        })

    elif event_type == "simulation.event_failed":
        schedule_id = _validate_entity_id(payload.get("schedule_id"))
        scheduled = state["scheduled_events"].pop(schedule_id, None)
        if scheduled is None:
            raise IntegrityError(f"Failed scheduled event is missing: {schedule_id}")
        state["failed_events"].append({
            "schedule_id": schedule_id,
            "event_type": scheduled["event_type"],
            "occurred_at": event.occurred_at,
            "error": str(payload.get("error", "Unknown event failure")),
        })

    elif event_type in {"entity.created", "entity.updated", "entity.status_changed", "entity.archived", "world.metadata_updated"}:
        _reduce_domain_event(state, event_type, payload, event)

    else:
        _reduce_domain_event(state, event_type, payload, event)

    state["sequence"] = event.sequence
    state["last_event_hash"] = event.event_hash


class SimulationEngine:
    """Deterministic event-sourced world engine.

    A normal engine may advance only when WORLD_CONFIG.runtime_status is RUNNING.
    Sandbox engines use an isolated database and never change world configuration.
    """

    def __init__(
        self,
        repository_root: Path,
        database_path: Path | None = None,
        *,
        sandbox: bool = False,
        snapshot_interval: int = 50,
    ):
        self.root = Path(repository_root).resolve()
        self.config_path = self.root / "core" / "WORLD_CONFIG.json"
        if not self.config_path.is_file():
            raise SimulationError(f"World configuration not found: {self.config_path}")
        try:
            self.config = json.loads(self.config_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise SimulationError(f"Cannot load world configuration: {exc}") from exc
        self.world_id = self.config.get("world_id")
        if not isinstance(self.world_id, str) or not self.world_id:
            raise SimulationError("WORLD_CONFIG.json has no valid world_id.")
        if database_path is None:
            database_path = self.root / "agent_manager_data" / "simulator" / (
                "sandbox.sqlite3" if sandbox else "world.sqlite3"
            )
        self.sandbox = sandbox
        self.snapshot_interval = max(1, int(snapshot_interval))
        self.store = EventStore(database_path)
        if self.store.count() == 0:
            start_value = self.config.get("simulation_time")
            start = parse_datetime(start_value) if start_value else datetime.now(timezone.utc)
            try:
                event = self.store.append(
                    self.world_id,
                    start,
                    "world.created",
                    {"world_id": self.world_id, "simulation_time": utc_iso(start)},
                    expected_previous_hash=ZERO_HASH,
                )
            except StoreError as exc:
                raise SimulationError(str(exc)) from exc
            state = _empty_state(self.world_id)
            _apply_event(state, event)
        self.state = self.replay()

    def replay(self) -> dict[str, Any]:
        self.store.verify()
        state = _empty_state(self.world_id)
        events = self.store.read_events()
        if not events:
            raise IntegrityError("Event store has no world initialization event.")
        for event in events:
            if event.world_id != self.world_id:
                raise IntegrityError("Event belongs to a different world.")
            _apply_event(state, event)
        return state

    def audit(self) -> dict[str, Any]:
        integrity = self.store.verify()
        replayed = self.replay()
        return {
            **integrity,
            "world_id": self.world_id,
            "simulation_time": replayed["simulation_time"],
            "entities": len(replayed["entities"]),
            "scheduled_events": len(replayed["scheduled_events"]),
            "replay_ok": replayed["sequence"] == integrity["last_sequence"],
            "sandbox": self.sandbox,
        }

    def _record(self, event_type: str, payload: dict[str, Any], occurred_at: datetime | str | None = None) -> StoredEvent:
        timestamp = occurred_at or self.state["simulation_time"]
        preview = StoredEvent(
            sequence=self.state["sequence"] + 1,
            event_id="preview",
            world_id=self.world_id,
            occurred_at=utc_iso(timestamp),
            event_type=event_type,
            payload=payload,
            previous_hash=self.state["last_event_hash"],
            event_hash="0" * 64,
        )
        _apply_event(deepcopy(self.state), preview)
        try:
            event = self.store.append(
                self.world_id,
                timestamp,
                event_type,
                payload,
                expected_previous_hash=self.state["last_event_hash"],
            )
        except StoreError as exc:
            raise SimulationError(str(exc)) from exc
        _apply_event(self.state, event)
        if event.sequence % self.snapshot_interval == 0:
            self.store.save_snapshot(event.sequence, self.state, event.event_hash)
        return event

    def record_domain_event(
        self,
        event_type: str,
        payload: dict[str, Any],
        occurred_at: datetime | str | None = None,
    ) -> StoredEvent:
        self._ensure_running()
        if not isinstance(event_type, str) or not re.fullmatch(
            r"(?:company|economy|banking|politics|society|government)\.[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*",
            event_type,
        ):
            raise SimulationError("Only supported namespaced simulation domain events are accepted.")
        if event_type in _RESERVED_EVENT_TYPES:
            raise SimulationError("Reserved simulation event type.")
        if not isinstance(payload, dict):
            raise SimulationError("Domain event payload must be an object.")
        return self._record(event_type, payload, occurred_at)

    def _ensure_running(self) -> None:
        if self.sandbox:
            return
        if self.config.get("runtime_status") != "RUNNING":
            raise SimulationError(
                "World runtime is STOPPED. Use an isolated sandbox or explicitly activate the world first."
            )

    @property
    def simulation_time(self) -> datetime:
        return parse_datetime(self.state["simulation_time"])

    def create_entity(
        self,
        entity_id: str,
        entity_type: str,
        attributes: dict[str, Any] | None = None,
        status: str = "ACTIVE",
    ) -> StoredEvent:
        self._ensure_running()
        identifier = _validate_entity_id(entity_id)
        if identifier in self.state["entities"]:
            raise SimulationError(f"Entity already exists: {identifier}")
        if not isinstance(entity_type, str) or not entity_type.strip():
            raise SimulationError("entity_type must be a non-empty string.")
        if attributes is not None and not isinstance(attributes, dict):
            raise SimulationError("Entity attributes must be an object.")
        if not isinstance(status, str) or not status.strip():
            raise SimulationError("Entity status must be a non-empty string.")
        return self._record("entity.created", {
            "entity_id": identifier,
            "entity_type": entity_type,
            "attributes": attributes or {},
            "status": status,
        })

    def update_entity(self, entity_id: str, attributes: dict[str, Any]) -> StoredEvent:
        self._ensure_running()
        identifier = _validate_entity_id(entity_id)
        if identifier not in self.state["entities"]:
            raise SimulationError(f"Unknown entity: {identifier}")
        if not isinstance(attributes, dict):
            raise SimulationError("Entity update attributes must be an object.")
        return self._record("entity.updated", {
            "entity_id": identifier,
            "attributes": attributes,
        })

    def change_entity_status(self, entity_id: str, status: str, reason: str = "") -> StoredEvent:
        self._ensure_running()
        identifier = _validate_entity_id(entity_id)
        if identifier not in self.state["entities"]:
            raise SimulationError(f"Unknown entity: {identifier}")
        if not isinstance(status, str) or not status.strip():
            raise SimulationError("Entity status must be a non-empty string.")
        return self._record("entity.status_changed", {
            "entity_id": identifier,
            "status": status,
            "reason": reason,
        })

    def archive_entity(self, entity_id: str) -> StoredEvent:
        self._ensure_running()
        identifier = _validate_entity_id(entity_id)
        if identifier not in self.state["entities"]:
            raise SimulationError(f"Unknown entity: {identifier}")
        return self._record("entity.archived", {"entity_id": identifier})

    def update_metadata(self, patch: dict[str, Any]) -> StoredEvent:
        self._ensure_running()
        if not isinstance(patch, dict):
            raise SimulationError("World metadata patch must be an object.")
        return self._record("world.metadata_updated", {"patch": patch})

    def schedule(
        self,
        event_type: str,
        payload: dict[str, Any],
        due_at: datetime | str,
        schedule_id: str | None = None,
    ) -> str:
        self._ensure_running()
        if not isinstance(event_type, str) or not event_type.strip():
            raise SimulationError("Scheduled event type must be a non-empty string.")
        if event_type in _RESERVED_EVENT_TYPES:
            raise SimulationError("Core event types cannot be scheduled directly.")
        if not isinstance(payload, dict):
            raise SimulationError("Scheduled event payload must be an object.")
        due = parse_datetime(due_at)
        if due < self.simulation_time:
            raise SimulationError("Cannot schedule an event in the past.")
        identifier = _validate_entity_id(schedule_id or f"evt-{uuid.uuid4().hex}")
        self._record("simulation.event_scheduled", {
            "schedule_id": identifier,
            "due_at": utc_iso(due),
            "event_type": event_type.strip(),
            "event_payload": payload,
        })
        return identifier

    def cancel_scheduled(self, schedule_id: str, reason: str = "") -> StoredEvent:
        self._ensure_running()
        identifier = _validate_entity_id(schedule_id)
        if identifier not in self.state["scheduled_events"]:
            raise SimulationError(f"Scheduled event does not exist: {identifier}")
        return self._record("simulation.event_cancelled", {
            "schedule_id": identifier,
            "reason": reason,
        })

    def advance_time(self, *, hours: float = 0, days: float = 0) -> dict[str, Any]:
        self._ensure_running()
        if (not math.isfinite(hours) or not math.isfinite(days)
                or hours < 0 or days < 0 or (hours == 0 and days == 0)):
            raise SimulationError("Time advance must be a finite positive number of hours or days.")
        delta = timedelta(hours=hours, days=days)
        target = self.simulation_time + delta
        due_events = sorted(
            (item for item in self.state["scheduled_events"].values() if parse_datetime(item["due_at"]) <= target),
            key=lambda item: (item["due_at"], item["schedule_id"]),
        )
        executed = []
        failed = []
        for item in due_events:
            due = parse_datetime(item["due_at"])
            if due > self.simulation_time:
                self._record("world.time_advanced", {"to": utc_iso(due)}, occurred_at=due)
            try:
                self._record(
                    "simulation.event_executed",
                    {"schedule_id": item["schedule_id"]},
                    occurred_at=due,
                )
                executed.append(item["schedule_id"])
            except SimulationError as exc:
                self._record(
                    "simulation.event_failed",
                    {"schedule_id": item["schedule_id"], "error": str(exc)},
                    occurred_at=due,
                )
                failed.append({"schedule_id": item["schedule_id"], "error": str(exc)})
        if target > self.simulation_time:
            self._record("world.time_advanced", {"to": utc_iso(target)}, occurred_at=target)
        return {
            "simulation_time": self.state["simulation_time"],
            "events_executed": executed,
            "events_failed": failed,
            "sequence": self.state["sequence"],
        }

    def status(self) -> dict[str, Any]:
        return {
            "world_id": self.world_id,
            "configured_runtime_status": self.config.get("runtime_status"),
            "mode": "SANDBOX" if self.sandbox else "WORLD",
            "simulation_time": self.state["simulation_time"],
            "sequence": self.state["sequence"],
            "entities": len(self.state["entities"]),
            "scheduled_events": len(self.state["scheduled_events"]),
            "executed_events": len(self.state["executed_events"]),
            "failed_events": len(self.state["failed_events"]),
            "domain_events": len(self.state["domain_events"]),
        }
