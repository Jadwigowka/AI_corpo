from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from simulator.__main__ import main


class IntegratedWorldReportCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "core").mkdir()
        (self.root / "core/WORLD_CONFIG.json").write_text(json.dumps({
            "world_id": "AI-SOCIETY-WORLD-REPORT-CLI-TEST",
            "name": "World Report CLI Test",
            "runtime_status": "STOPPED",
            "simulation_time": "2026-01-01T00:00:00Z",
        }), encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def test_world_report_cli_returns_all_domains_in_sandbox(self):
        output = io.StringIO()
        with patch(
            "sys.argv",
            ["simulator", "--root", str(self.root), "--sandbox-world-report"],
        ), redirect_stdout(output):
            code = main()

        report = json.loads(output.getvalue())
        self.assertEqual(code, 0)
        self.assertEqual(report["mode"], "SANDBOX")
        self.assertEqual(report["domains"]["company_finance"]["mode"], "SANDBOX")
        self.assertFalse(report["domains"]["company_finance"]["complete_profitability_reporting"])
        self.assertEqual(report["summary"]["company_recorded_assets_minor"], 0)
        self.assertEqual(
            set(report["domains"]),
            {"companies", "company_finance", "economy", "public_budget", "politics", "parliament", "government", "legislation", "payroll", "government_execution"},
        )
        self.assertFalse(report["official_world_modified"])
        self.assertEqual(report["domains"]["payroll"]["salary_policy_count"], 0)
        self.assertEqual(report["domains"]["payroll"]["completed_batch_count"], 0)
        self.assertEqual(report["domains"]["government_execution"]["ministry_directive_count"], 0)
        self.assertEqual(report["domains"]["government_execution"]["execution_work_item_count"], 0)
        self.assertTrue(
            (self.root / "agent_manager_data/simulator/sandbox.sqlite3").is_file()
        )
        self.assertFalse(
            (self.root / "agent_manager_data/simulator/world.sqlite3").exists()
        )


if __name__ == "__main__":
    unittest.main()
