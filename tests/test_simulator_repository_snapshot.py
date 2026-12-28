from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from simulator.bootstrap import seed_registry_snapshot
from simulator.companies import CompanySimulator
from simulator.engine import SimulationEngine


class RepositoryCompanySnapshotTests(unittest.TestCase):
    def test_real_repository_snapshot_is_read_only_and_reports_launch_readiness(self):
        repository_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "sandbox.sqlite3"
            engine = SimulationEngine(repository_root, database, sandbox=True)
            result = seed_registry_snapshot(engine)
            report = CompanySimulator(engine).report()

            self.assertEqual(result["created"]["organizations"], 3)
            self.assertGreater(result["created"]["agents"], 0)
            self.assertGreater(result["created"]["employees"], 0)
            self.assertGreater(result["created"]["positions"], 0)

            companies = {
                item["organization_id"]: item
                for item in report["organizations"]
            }
            self.assertIn("AI-CORPO-000", companies)
            self.assertIn("CORP-001", companies)
            self.assertIn("CORP-002", companies)
            self.assertEqual(companies["AI-CORPO-000"]["employees_active"], 2)
            self.assertEqual(companies["AI-CORPO-000"]["employees_runtime_ready"], 2)
            self.assertFalse(companies["AI-CORPO-000"]["financial_operations_enabled"])
            self.assertFalse(report["financial_operations_performed"])

            self.assertEqual(engine.config["runtime_status"], "STOPPED")
            self.assertEqual(engine.config["financial_operations_enabled"], False)
            self.assertEqual(engine.store.verify()["event_count"], engine.store.count())


if __name__ == "__main__":
    unittest.main()
