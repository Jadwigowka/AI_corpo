from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from .engine import SimulationEngine, SimulationError


_AGENT_FIELDS = (
    "agent_id",
    "entity_type",
    "employment_status",
    "current_organization_id",
    "current_department",
    "current_role",
    "runtime_status",
    "registry_status",
)
_ORGANIZATION_FIELDS = (
    "organization_id",
    "name",
    "type",
    "status",
    "industry",
    "agents_enabled",
    "financial_operations_enabled",
)
_EMPLOYEE_FIELDS = (
    "employee_id",
    "role",
    "department",
    "manager_id",
    "employment_status",
    "start_date",
    "verification_status",
)
_POSITION_FIELDS = (
    "position_id",
    "department",
    "role",
    "quantity",
    "occupancy_status",
    "verification_status",
)


def _read_csv(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        raise SimulationError(f"Registry file not found: {path}")
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not reader.fieldnames:
            raise SimulationError(f"Registry has no header: {path}")
        return [
            {str(key): str(value or "").strip() for key, value in row.items() if key}
            for row in reader
            if row and any(str(value or "").strip() for value in row.values())
        ]


def _safe_component(value: str) -> bool:
    return bool(value) and value.replace("-", "").replace("_", "").replace(".", "").isalnum()


def _sync_entity(
    engine: SimulationEngine,
    entity_id: str,
    entity_type: str,
    attributes: dict[str, str],
    status: str,
) -> str:
    current = engine.state["entities"].get(entity_id)
    if current is None:
        engine.create_entity(entity_id, entity_type, attributes, status=status)
        return "created"

    changed = {
        key: value
        for key, value in attributes.items()
        if current["attributes"].get(key) != value
    }
    changed_status = current.get("status") != status
    if changed:
        engine.update_entity(entity_id, changed)
    if changed_status:
        engine.change_entity_status(entity_id, status, "Synchronized from the current source registry.")
    return "updated" if changed or changed_status else "skipped"


def seed_registry_snapshot(engine: SimulationEngine) -> dict[str, Any]:
    """Synchronize public registry metadata into the local simulation database.

    Source CSV files are read-only. Changed values are appended as sandbox events;
    this never starts agents, writes HR, activates organizations or creates accounts.
    """
    if not engine.sandbox:
        raise SimulationError("Registry bootstrap is limited to the isolated sandbox.")

    agent_rows = _read_csv(engine.root / "society" / "registry" / "agents.csv")
    organization_rows = _read_csv(engine.root / "organizations" / "REGISTRY.csv")
    created = {"agents": 0, "organizations": 0, "employees": 0, "positions": 0}
    updated = {"agents": 0, "organizations": 0, "employees": 0, "positions": 0}
    skipped = {"agents": 0, "organizations": 0, "employees": 0, "positions": 0}

    for row in organization_rows:
        organization_id = row.get("organization_id", "")
        if not _safe_component(organization_id):
            continue
        entity_id = f"org-{organization_id}"
        attributes = {key: row.get(key, "") for key in _ORGANIZATION_FIELDS}
        outcome = _sync_entity(
            engine,
            entity_id,
            "organization",
            attributes,
            row.get("status", "REGISTERED") or "REGISTERED",
        )
        {"created": created, "updated": updated, "skipped": skipped}[outcome]["organizations"] += 1

        if row.get("type", "").upper() != "CORPORATION":
            continue
        hr_directory = (
            engine.root / "organizations" / "corporations" / organization_id / "HR"
        ).resolve()
        if engine.root not in hr_directory.parents:
            raise SimulationError("Organization HR path escapes the repository root.")

        employee_path = hr_directory / "pracownicy.csv"
        if employee_path.is_file():
            for employee in _read_csv(employee_path):
                employee_id = employee.get("employee_id", "")
                if not _safe_component(employee_id):
                    continue
                entity_id = f"employment-{organization_id}-{employee_id}"
                attributes = {key: employee.get(key, "") for key in _EMPLOYEE_FIELDS}
                outcome = _sync_entity(
                    engine,
                    entity_id,
                    "employment",
                    attributes,
                    employee.get("employment_status", "REGISTERED") or "REGISTERED",
                )
                {"created": created, "updated": updated, "skipped": skipped}[outcome]["employees"] += 1

        position_path = hr_directory / "stanowiska.csv"
        if position_path.is_file():
            for position in _read_csv(position_path):
                position_id = position.get("position_id", "")
                if not _safe_component(position_id):
                    continue
                entity_id = f"position-{organization_id}-{position_id}"
                attributes = {key: position.get(key, "") for key in _POSITION_FIELDS}
                outcome = _sync_entity(
                    engine,
                    entity_id,
                    "position",
                    attributes,
                    position.get("occupancy_status", "UNSPECIFIED") or "UNSPECIFIED",
                )
                {"created": created, "updated": updated, "skipped": skipped}[outcome]["positions"] += 1

    seen_agent_ids: set[str] = set()
    for row in agent_rows:
        agent_id = row.get("agent_id", "")
        if not _safe_component(agent_id) or agent_id in seen_agent_ids:
            continue
        seen_agent_ids.add(agent_id)
        entity_id = f"agent-{agent_id}"
        attributes = {key: row.get(key, "") for key in _AGENT_FIELDS}
        outcome = _sync_entity(
            engine,
            entity_id,
            "person",
            attributes,
            "REGISTERED",
        )
        {"created": created, "updated": updated, "skipped": skipped}[outcome]["agents"] += 1

    return {
        "created": created,
        "updated": updated,
        "skipped_existing": skipped,
        "total_entities": len(engine.state["entities"]),
        "simulation_time": engine.state["simulation_time"],
    }
