import unittest

from agent_manager_v2.module_api import (
    ContractValidationError,
    DomainSchema,
    FieldRule,
    ModuleRegistry,
)


class SharedModuleContractTests(unittest.TestCase):
    def valid_registry(self):
        return {
            "schema_version": "1.0.0",
            "runtime_status": "STOPPED",
            "activation_requires_owner_decision": True,
            "modules": [
                {"id": "CORE", "path": "core/", "status": "TESTED"},
                {"id": "SOCIETY", "path": "society/", "status": "INACTIVE",
                 "dependencies": ["CORE"]},
            ],
        }

    def test_registry_loads_and_normalizes_paths(self):
        registry = ModuleRegistry.from_mapping(self.valid_registry())
        self.assertEqual(registry.modules[0].path, "core/")
        self.assertEqual(registry.modules[1].dependencies, ("CORE",))

    def test_unknown_dependency_is_rejected(self):
        data = self.valid_registry()
        data["modules"][1]["dependencies"] = ["MISSING"]
        with self.assertRaisesRegex(ContractValidationError, "unknown dependencies"):
            ModuleRegistry.from_mapping(data)

    def test_duplicate_ids_are_rejected(self):
        data = self.valid_registry()
        data["modules"].append({"id": "CORE", "path": "other/", "status": "TESTED"})
        with self.assertRaisesRegex(ContractValidationError, "duplicate module IDs"):
            ModuleRegistry.from_mapping(data)

    def test_activation_gate_is_mandatory(self):
        data = self.valid_registry()
        data["activation_requires_owner_decision"] = False
        with self.assertRaisesRegex(ContractValidationError, "owner decision"):
            ModuleRegistry.from_mapping(data)


class DomainSchemaTests(unittest.TestCase):
    def setUp(self):
        self.schema = DomainSchema(
            schema_id="society.agent",
            version="1.0.0",
            fields={
                "agent_id": FieldRule("string", min_length=2, max_length=64),
                "status": FieldRule("string", choices=("active", "inactive")),
                "age": FieldRule("integer", required=False),
            },
        )

    def test_valid_payload_is_returned(self):
        payload = {"agent_id": "AGENT-01", "status": "active", "age": 12}
        self.assertEqual(self.schema.validate(payload), payload)

    def test_missing_required_field_is_rejected(self):
        with self.assertRaisesRegex(ContractValidationError, "missing required field"):
            self.schema.validate({"agent_id": "AGENT-01"})

    def test_invalid_enum_and_extra_fields_are_rejected(self):
        with self.assertRaises(ContractValidationError):
            self.schema.validate({
                "agent_id": "AGENT-01", "status": "unknown", "unexpected": True
            })

    def test_boolean_is_not_accepted_as_integer(self):
        with self.assertRaisesRegex(ContractValidationError, "must be integer"):
            self.schema.validate({"agent_id": "AGENT-01", "status": "active", "age": True})


if __name__ == "__main__":
    unittest.main()
