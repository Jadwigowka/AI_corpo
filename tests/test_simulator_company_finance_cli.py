from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from simulator.__main__ import main


class CompanyFinanceCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "core").mkdir()
        (self.root / "core/WORLD_CONFIG.json").write_text(json.dumps({
            "world_id": "AI-SOCIETY-COMPANY-FINANCE-CLI-TEST",
            "name": "Company Finance CLI Test",
            "runtime_status": "STOPPED",
            "simulation_time": "2026-01-01T00:00:00Z",
        }), encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def test_company_finance_report_cli_returns_all_organizations(self):
        output = io.StringIO()
        with patch(
            "sys.argv",
            [
                "simulator", "--root", str(self.root),
                "--sandbox-company-finance-report",
            ],
        ), redirect_stdout(output):
            code = main()

        report = json.loads(output.getvalue())
        self.assertEqual(code, 0)
        self.assertEqual(report["mode"], "SANDBOX")
        self.assertEqual(report["organizations"], [])
        self.assertEqual(report["totals"]["organizations"], 0)
        self.assertFalse(report["official_world_modified"])
        self.assertFalse(report["complete_profitability_reporting"])
        self.assertTrue(
            (self.root / "agent_manager_data/simulator/sandbox.sqlite3").is_file()
        )
        self.assertFalse(
            (self.root / "agent_manager_data/simulator/world.sqlite3").exists()
        )

    def test_company_finance_report_cli_accepts_an_organization_id(self):
        output = io.StringIO()
        with (
            patch(
                "sys.argv",
                [
                    "simulator", "--root", str(self.root),
                    "--sandbox-company-finance-report", "ACME-001",
                ],
            ),
            patch(
                "simulator.__main__.CompanyFinanceSimulator.report",
                return_value={
                    "mode": "SANDBOX",
                    "organization": {"organization_id": "ACME-001"},
                    "official_world_modified": False,
                },
            ) as report_method,
            redirect_stdout(output),
        ):
            code = main()

        self.assertEqual(code, 0)
        self.assertEqual(
            json.loads(output.getvalue())["organization"]["organization_id"],
            "ACME-001",
        )
        report_method.assert_called_once_with("ACME-001")


if __name__ == "__main__":
    unittest.main()
