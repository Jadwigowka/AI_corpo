from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any, Mapping


MODULE_STATUSES = {
    "DESIGN_ONLY", "IMPLEMENTED_UNTESTED", "PARTIALLY_IMPLEMENTED",
    "TESTED", "ACTIVE", "SUSPENDED", "RETIRED", "INACTIVE",
    "LOCAL_FOUNDATION_INACTIVE", "EXISTING_ORGANIZATION",
}
MODULE_ID_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")
VERSION_RE = re.compile(r"^[0-9]+\\.[0-9]+\\.[0-9]+$")


class ContractValidationError(ValueError):
    """Raised when a module or domain payload violates its public contract."""


@dataclass(frozen=True, slots=True)
class ModuleDescriptor:
    module_id: str
    path: str
    status: str
    version: str = "1.0.0"
    dependencies: tuple[str, ...] = ()
    capabilities: tuple[str, ...] = ()

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "ModuleDescriptor":
        if not isinstance(value, Mapping):
            raise ContractValidationError("Module descriptor must be an object.")
        module_id = value.get("id")
        path = value.get("path")
        status = value.get("status")
        version = value.get("version", "1.0.0")
        dependencies = value.get("dependencies", [])
        capabilities = value.get("capabilities", [])
        if not isinstance(module_id, str) or not MODULE_ID_RE.fullmatch(module_id):
            raise ContractValidationError("Module id must be an uppercase identifier.")
        if not isinstance(path, str) or not path.strip():
            raise ContractValidationError(f"{module_id}: path must be a non-empty relative path.")
        pure_path = PurePosixPath(path)
        if "\\\\" in path or pure_path.is_absolute() or ".." in pure_path.parts:
            raise ContractValidationError(f"{module_id}: module path must stay inside the repository.")
        if not isinstance(status, str) or status not in MODULE_STATUSES:
            raise ContractValidationError(f"{module_id}: unsupported module status.")
        if not isinstance(version, str) or not VERSION_RE.fullmatch(version):
            raise ContractValidationError(f"{module_id}: version must use MAJOR.MINOR.PATCH.")
        for label, items in (("dependencies", dependencies), ("capabilities", capabilities)):
            if not isinstance(items, list) or any(not isinstance(item, str) or not item.strip() for item in items):
                raise ContractValidationError(f"{module_id}: {label} must be a list of non-empty strings.")
            if len(items) != len(set(items)):
                raise ContractValidationError(f"{module_id}: {label} contains duplicates.")
        return cls(module_id, pure_path.as_posix().rstrip("/") + "/", status, version,
                   tuple(dependencies), tuple(capabilities))


@dataclass(frozen=True, slots=True)
class ModuleRegistry:
    schema_version: str
    runtime_status: str
    activation_requires_owner_decision: bool
    modules: tuple[ModuleDescriptor, ...] = field(default_factory=tuple)

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "ModuleRegistry":
        if not isinstance(value, Mapping):
            raise ContractValidationError("Module registry must be an object.")
        version = value.get("schema_version")
        runtime = value.get("runtime_status")
        owner_gate = value.get("activation_requires_owner_decision")
        raw_modules = value.get("modules")
        if not isinstance(version, str) or not version.strip():
            raise ContractValidationError("Module registry schema_version is required.")
        if not isinstance(runtime, str) or runtime not in {"STOPPED", "RUNNING", "SUSPENDED"}:
            raise ContractValidationError("Module registry runtime_status is invalid.")
        if owner_gate is not True:
            raise ContractValidationError("Module activation must require an owner decision.")
        if not isinstance(raw_modules, list) or not raw_modules:
            raise ContractValidationError("Module registry modules must be a non-empty list.")
        modules = tuple(ModuleDescriptor.from_mapping(item) for item in raw_modules)
        ids = [item.module_id for item in modules]
        paths = [item.path for item in modules]
        if len(ids) != len(set(ids)):
            raise ContractValidationError("Module registry contains duplicate module IDs.")
        if len(paths) != len(set(paths)):
            raise ContractValidationError("Module registry contains duplicate module paths.")
        known = set(ids)
        for module in modules:
            missing = set(module.dependencies) - known
            if missing:
                raise ContractValidationError(
                    f"{module.module_id}: unknown dependencies: {', '.join(sorted(missing))}."
                )
            if module.module_id in module.dependencies:
                raise ContractValidationError(f"{module.module_id}: module cannot depend on itself.")
        return cls(version, runtime, owner_gate, modules)


@dataclass(frozen=True, slots=True)
class FieldRule:
    value_type: str
    required: bool = True
    choices: tuple[Any, ...] = ()
    min_length: int | None = None
    max_length: int | None = None


@dataclass(frozen=True, slots=True)
class DomainSchema:
    schema_id: str
    version: str
    fields: Mapping[str, FieldRule]
    allow_additional_fields: bool = False

    def validate(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        if not isinstance(payload, Mapping):
            raise ContractValidationError(f"{self.schema_id}: payload must be an object.")
        errors: list[str] = []
        for name, rule in self.fields.items():
            if name not in payload:
                if rule.required:
                    errors.append(f"missing required field {name}")
                continue
            value = payload[name]
            expected = {
                "string": str, "integer": int, "number": (int, float),
                "boolean": bool, "object": Mapping, "array": list,
            }.get(rule.value_type)
            if expected is None:
                errors.append(f"field {name} has unsupported schema type {rule.value_type}")
                continue
            if not isinstance(value, expected) or (rule.value_type in {"integer", "number"} and isinstance(value, bool)):
                errors.append(f"field {name} must be {rule.value_type}")
                continue
            if rule.choices and value not in rule.choices:
                errors.append(f"field {name} has an unsupported value")
            if isinstance(value, str):
                if rule.min_length is not None and len(value) < rule.min_length:
                    errors.append(f"field {name} is shorter than {rule.min_length}")
                if rule.max_length is not None and len(value) > rule.max_length:
                    errors.append(f"field {name} is longer than {rule.max_length}")
        if not self.allow_additional_fields:
            extras = sorted(set(payload) - set(self.fields))
            if extras:
                errors.append("unexpected fields: " + ", ".join(extras))
        if errors:
            raise ContractValidationError(f"{self.schema_id}@{self.version}: " + "; ".join(errors))
        return dict(payload)
