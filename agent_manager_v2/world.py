from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from .module_api import ContractValidationError, ModuleRegistry


ALLOWED_WORLD_RUNTIME_STATES = {"STOPPED", "RUNNING", "SUSPENDED"}
ALLOWED_MODULE_STATUSES = {
    "DESIGN_ONLY",
    "IMPLEMENTED_UNTESTED",
    "PARTIALLY_IMPLEMENTED",
    "TESTED",
    "ACTIVE",
    "SUSPENDED",
    "RETIRED",
    "INACTIVE",
    "LOCAL_FOUNDATION_INACTIVE",
    "EXISTING_ORGANIZATION",
}
REQUIRED_WORLD_FIELDS = {
    "world_id": str,
    "name": str,
    "schema_version": str,
    "architecture_status": str,
    "runtime_status": str,
    "default_currency": str,
    "currency_status": str,
    "organizations": dict,
    "financial_operations_enabled": bool,
    "currency_issuance_enabled": bool,
    "owner_approval_required_for_issuance": bool,
    "agent_autostart_enabled": bool,
}


@dataclass
class WorldAudit:
    world: dict[str, Any] | None = None
    module_count: int = 0
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _read_object(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as stream:
        value = json.load(stream)
    if not isinstance(value, dict):
        raise ValueError("JSON root must be an object.")
    return value


def audit_world_configuration(root: Path) -> WorldAudit:
    """Validate world safety gates and the declared module registry.

    This is a read-only audit. It never activates a module or changes world state.
    """
    root = Path(root).resolve()
    result = WorldAudit()
    world_path = root / "core/WORLD_CONFIG.json"
    try:
        world = _read_object(world_path)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        result.errors.append(f"Invalid WORLD_CONFIG.json: {exc}")
        return result

    result.world = world
    for field_name, expected_type in REQUIRED_WORLD_FIELDS.items():
        if field_name not in world:
            result.errors.append(f"WORLD_CONFIG.json: missing required field {field_name}.")
            continue
        value = world[field_name]
        if not isinstance(value, expected_type):
            result.errors.append(
                f"WORLD_CONFIG.json: {field_name} must be {expected_type.__name__}."
            )
    for field_name in ("world_id", "name", "schema_version", "default_currency"):
        value = world.get(field_name)
        if isinstance(value, str) and not value.strip():
            result.errors.append(f"WORLD_CONFIG.json: {field_name} cannot be empty.")

    runtime_status = world.get("runtime_status")
    if not isinstance(runtime_status, str) or runtime_status not in ALLOWED_WORLD_RUNTIME_STATES:
        result.errors.append(
            "WORLD_CONFIG.json: runtime_status must be STOPPED, RUNNING or SUSPENDED."
        )
    if world.get("owner_approval_required_for_issuance") is not True:
        result.errors.append(
            "WORLD_CONFIG.json: owner approval for currency issuance must remain required."
        )
    if world.get("currency_issuance_enabled") is True:
        result.errors.append(
            "Currency issuance is blocked in the official world: the sandbox owner-approval workflow does not activate official monetary operations."
        )
    if world.get("agent_autostart_enabled") is not False:
        result.warnings.append(
            "Agent autostart is not explicitly disabled; manual launch must remain required."
        )

    module_path = root / "shared/MODULE_REGISTRY.json"
    try:
        registry = _read_object(module_path)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        result.errors.append(f"Invalid MODULE_REGISTRY.json: {exc}")
        return result

    modules = registry.get("modules")
    if not isinstance(modules, list):
        result.errors.append("MODULE_REGISTRY.json: modules must be a list.")
        return result

    try:
        ModuleRegistry.from_mapping(registry)
    except ContractValidationError as exc:
        result.errors.append(f"Invalid MODULE_REGISTRY.json contract: {exc}")

    if registry.get("activation_requires_owner_decision") is not True:
        result.errors.append(
            "MODULE_REGISTRY.json: activation_requires_owner_decision must be true."
        )
    if registry.get("runtime_status") != runtime_status:
        result.errors.append(
            "MODULE_REGISTRY.json and WORLD_CONFIG.json runtime_status values must match."
        )

    seen_ids: set[str] = set()
    seen_paths: set[str] = set()
    for index, module in enumerate(modules):
        prefix = f"MODULE_REGISTRY.json: modules[{index}]"
        if not isinstance(module, dict):
            result.errors.append(f"{prefix} must be an object.")
            continue
        module_id = module.get("id")
        module_rel = module.get("path")
        status = module.get("status")
        if not isinstance(module_id, str) or not module_id.strip():
            result.errors.append(f"{prefix}.id must be a non-empty string.")
        elif module_id in seen_ids:
            result.errors.append(f"{prefix}: duplicate module id {module_id}.")
        else:
            seen_ids.add(module_id)
        if not isinstance(module_rel, str) or not module_rel.strip():
            result.errors.append(f"{prefix}.path must be a non-empty relative path.")
            continue
        pure_path = PurePosixPath(module_rel)
        if "\\" in module_rel or pure_path.is_absolute() or ".." in pure_path.parts:
            result.errors.append(f"{prefix}.path must stay inside the repository.")
            continue
        normalized = pure_path.as_posix().rstrip("/") + "/"
        if normalized in seen_paths:
            result.errors.append(f"{prefix}: duplicate module path {normalized}.")
        seen_paths.add(normalized)
        resolved = (root / normalized).resolve()
        if root not in resolved.parents or not resolved.is_dir():
            result.errors.append(f"{prefix}: module directory does not exist inside the repository.")
        if not isinstance(status, str) or status not in ALLOWED_MODULE_STATUSES:
            result.errors.append(f"{prefix}.status is not a recognized module status.")
    result.module_count = len(modules)
    if not modules:
        result.errors.append("MODULE_REGISTRY.json must declare at least one module.")

    return result
