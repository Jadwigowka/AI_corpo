from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from simulator.company_finance import CompanyFinanceSimulator, _format_signed_srt
from simulator.economy import EconomySimulator, EconomyError
from simulator.engine import SimulationEngine, SimulationError


class CompanyFinanceSimulatorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "core").mkdir()
        (self.root / "core/WORLD_CONFIG.json").write_text(json.dumps({
            "world_id": "AI-SOCIETY-COMPANY-FINANCE-TEST",
            "name": "Company Finance Test World",
            "runtime_status": "STOPPED",
            "simulation_time": "2026-01-01T00:00:00Z",
        }), encoding="utf-8")
        self.engine = SimulationEngine(
            self.root,
            self.root / "sandbox/company-finance.sqlite3",
            sandbox=True,
        )
        self.engine.create_entity("org-ACME-001", "organization", {
            "organization_id": "ACME-001",
            "name": "Acme Test Company",
            "type": "CORPORATION",
            "status": "EXISTING",
            "financial_operations_enabled": "false",
        }, status="EXISTING")
        self.economy = EconomySimulator(self.engine)
        self.owner_secret = "owner-finance-test-secret"
        self.economy.configure_owner_auth(self.owner_secret, self.owner_secret)
        self.economy.open_circulation_account("OWNER", self.owner_secret)
        self.economy.open_account(
            "ACME-CASH", "ORGANIZATION", "ACME-001", "OWNER",
        )
        self.economy.open_account(
            "ACME-PAYABLE", "ORGANIZATION", "ACME-001", "OWNER",
            account_type="LIABILITY",
        )
        self.economy.open_account(
            "ACME-EQUITY", "ORGANIZATION", "ACME-001", "OWNER",
            account_type="EQUITY",
        )
        self.economy.open_account(
            "ACME-REVENUE", "ORGANIZATION", "ACME-001", "OWNER",
            account_type="REVENUE",
        )
        self.economy.open_account(
            "ACME-EXPENSE", "ORGANIZATION", "ACME-001", "OWNER",
            account_type="EXPENSE",
        )
        self.economy.open_account(
            "AGENT-WALLET", "AGENT", "AGENT-001", "OWNER",
        )
        self.economy.request_issuance(
            "FINANCE-ISSUANCE-001",
            "OWNER",
            "ACME-CASH",
            10000,
            "Company test capital",
            "Seed an isolated test account for ledger reporting.",
            "FINANCE-ISSUANCE-REFERENCE-001",
        )
        approval_phrase = (
            "APPROVE SRT ISSUANCE FINANCE-ISSUANCE-001 10000 ACME-CASH"
        )
        self.economy.approve_issuance(
            "FINANCE-ISSUANCE-001",
            self.owner_secret,
            approval_phrase,
            "FINANCE-OWNER-APPROVAL-001",
        )
        self.economy.execute_issuance(
            "FINANCE-ISSUANCE-001",
            self.owner_secret,
            "EXECUTE APPROVED SRT ISSUANCE FINANCE-ISSUANCE-001",
        )
        self.finance = CompanyFinanceSimulator(self.engine)

    def tearDown(self):
        self.temp.cleanup()

    def test_signed_srt_formatter_handles_negative_minor_units(self):
        self.assertEqual(_format_signed_srt(0), "0.00")
        self.assertEqual(_format_signed_srt(-1), "-0.01")
        self.assertEqual(_format_signed_srt(-50), "-0.50")
        self.assertEqual(_format_signed_srt(-150), "-1.50")

    def test_company_financial_report_aggregates_account_types_without_mutation(self):
        before_sequence = self.engine.state["sequence"]
        report = self.finance.report("ACME-001")
        after_sequence = self.engine.state["sequence"]

        self.assertEqual(before_sequence, after_sequence)
        self.assertEqual(report["mode"], "SANDBOX")
        self.assertFalse(report["official_world_modified"])
        self.assertEqual(len(report["organizations"]), 1)
        company = report["organization"]
        self.assertEqual(company["name"], "Acme Test Company")
        self.assertFalse(company["financial_operations_enabled"])
        self.assertEqual(company["account_count"], 5)
        self.assertEqual(company["balance_sheet"]["assets_minor"], 10000)
        self.assertEqual(company["balance_sheet"]["liabilities_minor"], 0)
        self.assertEqual(company["balance_sheet"]["equity_minor"], 0)
        self.assertEqual(company["income_statement"]["recorded_revenue_minor"], 0)
        self.assertEqual(company["income_statement"]["recorded_expenses_minor"], 0)
        self.assertFalse(company["income_statement"]["complete_profitability_statement"])
        self.assertEqual(company["asset_activity"]["transaction_count"], 1)
        self.assertEqual(company["asset_activity"]["gross_inflows_minor"], 10000)
        self.assertEqual(company["asset_activity"]["gross_outflows_minor"], 0)
        self.assertIn(
            "Priced customer and intercompany settlements recognize seller revenue and buyer purchase expense in the same signed journal transaction.",
            company["reporting_limitations"],
        )
        self.assertIn(
            "Payroll payments recognize gross employer wage expense and gross employee wage income; employee withholding expense, employer tax payable and government tax revenue are posted through the signed payroll and remittance journals.",
            company["reporting_limitations"],
        )

    def test_asset_activity_nets_internal_organization_transfers_and_tracks_payroll(self):
        self.economy.transfer(
            "ACME-CASH",
            "AGENT-WALLET",
            2500,
            "OWNER",
            "FINANCE-PAYROLL-001",
            "PAYROLL-ACME-001-2026-01",
            "Test payroll payment.",
            owner_secret=self.owner_secret,
            transaction_type="PAYROLL",
        )
        self.economy.transfer(
            "AGENT-WALLET",
            "ACME-CASH",
            500,
            "OWNER",
            "FINANCE-REFUND-001",
            "COMPANY-ASSET-INFLOW-001",
            "Test incoming transfer.",
            owner_secret=self.owner_secret,
        )
        self.economy.open_account(
            "ACME-SECOND-CASH", "ORGANIZATION", "ACME-001", "OWNER",
        )
        self.economy.transfer(
            "ACME-CASH",
            "ACME-SECOND-CASH",
            1000,
            "OWNER",
            "FINANCE-INTERNAL-TRANSFER-001",
            "COMPANY-INTERNAL-TRANSFER-001",
            "Move funds between company accounts.",
            owner_secret=self.owner_secret,
        )

        company = self.finance.report("ACME-001")["organization"]
        activity = company["asset_activity"]
        self.assertEqual(company["balance_sheet"]["assets_minor"], 8000)
        self.assertEqual(activity["gross_inflows_minor"], 10500)
        self.assertEqual(activity["gross_outflows_minor"], 2500)
        self.assertEqual(activity["net_change_minor"], 8000)
        self.assertEqual(
            activity["by_transaction_type"]["PAYROLL"]["asset_outflows_minor"],
            2500,
        )
        self.assertEqual(activity["by_transaction_type"]["INTERNAL_TRANSFER"]["net_asset_change_minor"], 500)

    def test_all_organization_reports_include_zero_account_organizations(self):
        self.engine.create_entity("org-EMPTY-001", "organization", {
            "organization_id": "EMPTY-001",
            "name": "Empty Organization",
            "type": "COMPANY",
        }, status="EXISTING")
        report = self.finance.report()
        self.assertEqual(report["totals"]["organizations"], 2)
        self.assertEqual(report["totals"]["organizations_with_accounts"], 1)
        self.assertEqual(report["totals"]["asset_balances_minor"], 10000)
        self.assertEqual(
            next(
                item for item in report["organizations"]
                if item["organization_id"] == "EMPTY-001"
            )["account_count"],
            0,
        )

    def test_unknown_organization_is_rejected(self):
        with self.assertRaisesRegex(SimulationError, "Unknown organization"):
            self.finance.report("UNKNOWN-ORG")

    def test_company_financial_report_rejects_live_world_engine(self):
        live_engine = SimulationEngine(
            self.root,
            self.root / "world/company-finance.sqlite3",
            sandbox=False,
        )
        with self.assertRaisesRegex(SimulationError, "isolated sandbox"):
            CompanyFinanceSimulator(live_engine)


if __name__ == "__main__":
    unittest.main()
