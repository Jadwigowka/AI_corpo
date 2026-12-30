from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from simulator.engine import SimulationEngine, SimulationError
from simulator.world_report import WorldReportSimulator


class WorldReportSimulatorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "core").mkdir()
        (self.root / "core/WORLD_CONFIG.json").write_text(json.dumps({
            "world_id": "AI-SOCIETY-WORLD-REPORT-TEST",
            "name": "World Report Test",
            "runtime_status": "STOPPED",
            "simulation_time": "2026-01-01T00:00:00Z",
        }), encoding="utf-8")
        self.engine = SimulationEngine(
            self.root,
            self.root / "sandbox/world-report.sqlite3",
            sandbox=True,
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_report_combines_all_simulation_domains_without_mutation(self):
        before = self.engine.status()
        report = WorldReportSimulator(self.engine).report()
        after = self.engine.status()

        self.assertEqual(report["mode"], "SANDBOX")
        self.assertFalse(report["official_world_modified"])
        self.assertEqual(
            set(report["domains"]),
            {"companies", "company_finance", "economy", "public_budget", "politics", "parliament", "government", "legislation", "payroll", "government_execution"},
        )
        self.assertEqual(report["summary"]["organizations"], 0)
        self.assertEqual(report["summary"]["companies_with_financial_accounts"], 0)
        self.assertEqual(report["summary"]["company_financial_accounts"], 0)
        self.assertEqual(report["summary"]["company_recorded_assets_minor"], 0)
        self.assertEqual(report["summary"]["company_recorded_liabilities_minor"], 0)
        self.assertEqual(report["summary"]["company_recorded_equity_minor"], 0)
        self.assertEqual(report["summary"]["company_recorded_revenue_minor"], 0)
        self.assertEqual(report["summary"]["company_recorded_expenses_minor"], 0)
        self.assertEqual(report["summary"]["company_recorded_result_minor"], 0)
        self.assertFalse(report["domains"]["company_finance"]["complete_profitability_reporting"])
        self.assertEqual(report["summary"]["economy_accounts"], 0)
        self.assertEqual(report["summary"]["payroll_salary_policies"], 0)
        self.assertEqual(report["summary"]["payroll_tax_policies"], 0)
        self.assertEqual(report["summary"]["completed_payroll_batches"], 0)
        self.assertEqual(report["summary"]["payroll_paid_minor"], 0)
        self.assertEqual(report["summary"]["payroll_gross_paid_minor"], 0)
        self.assertEqual(report["summary"]["payroll_net_paid_minor"], 0)
        self.assertEqual(report["summary"]["payroll_withheld_minor"], 0)
        self.assertEqual(report["summary"]["payroll_withholding_gross_minor"], 0)
        self.assertEqual(report["summary"]["payroll_withholding_reversed_minor"], 0)
        self.assertEqual(report["summary"]["payroll_withholding_net_collected_minor"], 0)
        self.assertEqual(report["summary"]["public_budget_accounts"], 0)
        self.assertEqual(report["summary"]["public_budget_available_minor"], 0)
        self.assertEqual(report["summary"]["public_budget_payroll_withholding_gross_minor"], 0)
        self.assertEqual(report["summary"]["public_budget_payroll_withholding_reversed_minor"], 0)
        self.assertEqual(report["summary"]["public_budget_payroll_withholding_collected_minor"], 0)
        self.assertEqual(report["domains"]["public_budget"]["totals"]["payroll_withholding_gross_minor"], 0)
        self.assertEqual(report["domains"]["public_budget"]["totals"]["payroll_withholding_reversed_minor"], 0)
        self.assertEqual(
            report["domains"]["public_budget"]["totals"]["payroll_withholding_collected_minor"],
            0,
        )
        self.assertEqual(report["summary"]["government_directives"], 0)
        self.assertEqual(report["summary"]["government_execution_work_items"], 0)
        self.assertEqual(report["summary"]["political_parties"], 0)
        self.assertEqual(before["sequence"], after["sequence"])
        self.assertEqual(before["simulation_time"], after["simulation_time"])

    def test_report_refuses_official_world_engine(self):
        official = SimulationEngine(
            self.root,
            self.root / "world/world.sqlite3",
            sandbox=False,
        )
        with self.assertRaises(SimulationError):
            WorldReportSimulator(official)


if __name__ == "__main__":
    unittest.main()
