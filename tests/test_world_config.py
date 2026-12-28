import json
import tempfile
import unittest
from pathlib import Path

from agent_manager_v2.world import audit_world_configuration


class WorldConfigurationAuditTests(unittest.TestCase):
    def make_root(self, root: Path):
        (root / "core").mkdir()
        (root / "shared").mkdir()
        (root / "core/WORLD_CONFIG.json").write_text(json.dumps({
            "world_id": "AI-SOCIETY-TEST",
            "name": "AI Society Test",
            "schema_version": "0.1.0",
            "architecture_status": "DESIGN_ONLY",
            "runtime_status": "STOPPED",
            "default_currency": "SRT",
            "currency_status": "INACTIVE",
            "organizations": {},
            "financial_operations_enabled": False,
            "currency_issuance_enabled": False,
            "owner_approval_required_for_issuance": True,
            "agent_autostart_enabled": False,
        }), encoding="utf-8")
        (root / "shared/MODULE_REGISTRY.json").write_text(json.dumps({
            "schema_version": "0.1.0",
            "modules": [{"id": "CORE", "path": "core/", "status": "PARTIALLY_IMPLEMENTED"}],
            "runtime_status": "STOPPED",
            "activation_requires_owner_decision": True,
        }), encoding="utf-8")

    def test_valid_configuration_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_root(root)
            result = audit_world_configuration(root)
            self.assertEqual(result.errors, [])
            self.assertEqual(result.module_count, 1)
            self.assertEqual(result.world["runtime_status"], "STOPPED")

    def test_partially_implemented_module_status_is_valid(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_root(root)
            result = audit_world_configuration(root)
            self.assertEqual(result.errors, [])

    def test_currency_issuance_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_root(root)
            path = root / "core/WORLD_CONFIG.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            data["currency_issuance_enabled"] = True
            path.write_text(json.dumps(data), encoding="utf-8")
            result = audit_world_configuration(root)
            self.assertTrue(any("issuance is blocked" in item for item in result.errors))

    def test_owner_approval_cannot_be_disabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_root(root)
            path = root / "core/WORLD_CONFIG.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            data["owner_approval_required_for_issuance"] = False
            path.write_text(json.dumps(data), encoding="utf-8")
            result = audit_world_configuration(root)
            self.assertTrue(any("owner approval" in item.lower() for item in result.errors))

    def test_module_path_cannot_escape_repository(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_root(root)
            path = root / "shared/MODULE_REGISTRY.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            data["modules"][0]["path"] = "../outside/"
            path.write_text(json.dumps(data), encoding="utf-8")
            result = audit_world_configuration(root)
            self.assertTrue(any("inside the repository" in item for item in result.errors))

    def test_module_path_rejects_windows_separator_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_root(root)
            path = root / "shared/MODULE_REGISTRY.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            data["modules"][0]["path"] = "..\\outside/"
            path.write_text(json.dumps(data), encoding="utf-8")
            result = audit_world_configuration(root)
            self.assertTrue(any("inside the repository" in item for item in result.errors))

    def test_module_directory_must_exist(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_root(root)
            path = root / "shared/MODULE_REGISTRY.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            data["modules"][0]["path"] = "missing/"
            path.write_text(json.dumps(data), encoding="utf-8")
            result = audit_world_configuration(root)
            self.assertTrue(any("directory does not exist" in item for item in result.errors))

    def test_non_string_runtime_status_is_reported_without_crashing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_root(root)
            path = root / "core/WORLD_CONFIG.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            data["runtime_status"] = []
            path.write_text(json.dumps(data), encoding="utf-8")
            result = audit_world_configuration(root)
            self.assertTrue(any("runtime_status" in item for item in result.errors))

    def test_non_string_module_status_is_reported_without_crashing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_root(root)
            path = root / "shared/MODULE_REGISTRY.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            data["modules"][0]["status"] = {}
            path.write_text(json.dumps(data), encoding="utf-8")
            result = audit_world_configuration(root)
            self.assertTrue(any("status is not a recognized" in item for item in result.errors))

    def test_duplicate_module_ids_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_root(root)
            path = root / "shared/MODULE_REGISTRY.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            data["modules"].append({"id": "CORE", "path": "core/", "status": "DESIGN_ONLY"})
            path.write_text(json.dumps(data), encoding="utf-8")
            result = audit_world_configuration(root)
            self.assertTrue(any("duplicate module id" in item for item in result.errors))


if __name__ == "__main__":
    unittest.main()
