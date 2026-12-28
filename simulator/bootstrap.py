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


def seed_registry_snapshot(engine: SimulationEngine) -> dict[str, Any]:
    """Import public registry metadata into the local simulation database.

    This is a read-only import of versioned CSV data. It does not start agents,
    change HR, activate organizations, or create financial accounts.
    """
    if not engine.sandbox:
        raise SimulationError("Registry bootstrap is limited to the isolated sandbox.")

    agent_rows = _read_csv(engine.root / "society" / "registry" / "agents.csv")
    organization_rows = _read_csv(engine.root / "organizations" / "REGISTRY.csv")
    created = {"agents": 0, "organizations": 0, "employees": 0, "positions": 0}
    skipped = {"agents": 0, "organizations": 0, "employees": 0, "positions": 0}

    for row in organization_rows:
        organization_id = row.get("organization_id", "")
        if not _safe_component(organization_id):
            continue
        entity_id = f"org-{organization_id}"
        if entity_id in engine.state["entities"]:
            skipped["organizations"] += 1
        else:
            attributes = {key: row.get(key, "") for key in _ORGANIZATION_FIELDS}
            engine.create_entity(
                entity_id,
                "organization",
                attributes,
                status=row.get("status", "REGISTERED") or "REGISTERED",
            )
            created["organizations"] += 1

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
                if entity_id in engine.state["entities"]:
                    skipped["employees"] += 1
                    continue
                attributes = {key: employee.get(key, "") for key in _EMPLOYEE_FIELDS}
                engine.create_entity(
                    entity_id,
                    "employment",
                    attributes,
                    status=employee.get("employment_status", "REGISTERED") or "REGISTERED",
                )
                created["employees"] += 1

        position_path = hr_directory / "stanowiska.csv"
        if position_path.is_file():
            for position in _read_csv(position_path):
                position_id = position.get("position_id", "")
                if not _safe_component(position_id):
                    continue
                entity_id = f"position-{organization_id}-{position_id}"
                if entity_id in engine.state["entities"]:
                    skipped["positions"] += 1
                    continue
                attributes = {key: position.get(key, "") for key in _POSITION_FIELDS}
                engine.create_entity(
                    entity_id,
                    "position",
                    attributes,
                    status=position.get("occupancy_status", "UNSPECIFIED") or "UNSPECIFIED",
                )
                created["positions"] += 1

    seen_agent_ids: set[str] = set()
    for row in agent_rows:
        agent_id = row.get("agent_id", "")
        if not _safe_component(agent_id) or agent_id in seen_agent_ids:
            continue
        seen_agent_ids.add(agent_id)
        entity_id = f"agent-{agent_id}"
        if entity_id in engine.state["entities"]:
            skipped["agents"] += 1
            continue
        attributes = {key: row.get(key, "") for key in _AGENT_FIELDS}
        engine.create_entity(
            entity_id,
            "person",
            attributes,
            status="REGISTERED",
        )
        created["agents"] += 1

    return {
        "created": created,
        "skipped_existing": skipped,
        "total_entities": len(engine.state["entities"]),
        "simulation_time": engine.state["simulation_time"],
    }
