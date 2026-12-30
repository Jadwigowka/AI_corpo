from __future__ import annotations

from typing import Any

from .companies import CompanySimulator
from .company_finance import CompanyFinanceSimulator
from .economy import EconomySimulator
from .government import GovernmentSimulator
from .legislation import LegislationSimulator
from .parliament import ParliamentSimulator
from .politics import PoliticsSimulator
from .payroll import PayrollSimulator
from .government_execution import GovernmentExecutionSimulator
from .engine import SimulationEngine, SimulationError


class WorldReportSimulator:
    """Read-only cross-domain dashboard for the isolated simulation sandbox."""

    def __init__(self, engine: SimulationEngine):
        if not isinstance(engine, SimulationEngine):
            raise SimulationError("WorldReportSimulator requires a SimulationEngine.")
        if not engine.sandbox:
            raise SimulationError("Integrated world reports are restricted to the isolated sandbox.")
        self.engine = engine

    def report(self) -> dict[str, Any]:
        status = self.engine.status()
        company = CompanySimulator(self.engine).report()
        company_finance = CompanyFinanceSimulator(self.engine).report()
        economy_simulator = EconomySimulator(self.engine)
        economy = economy_simulator.report()
        public_budget = economy_simulator.public_budget_report()
        politics = PoliticsSimulator(self.engine).report()
        parliament = ParliamentSimulator(self.engine).report()
        government = GovernmentSimulator(self.engine).report()
        legislation = LegislationSimulator(self.engine).report()
        payroll = PayrollSimulator(self.engine).report()
        government_execution = GovernmentExecutionSimulator(self.engine).report()

        return {
            "mode": "SANDBOX",
            "official_world_modified": False,
            "simulation": status,
            "summary": {
                "organizations": company["totals"]["organizations"],
                "companies_with_financial_accounts": company_finance["totals"]["organizations_with_accounts"],
                "company_financial_accounts": company_finance["totals"]["accounts"],
                "company_recorded_assets_minor": company_finance["totals"]["asset_balances_minor"],
                "company_recorded_liabilities_minor": company_finance["totals"]["liability_balances_minor"],
                "company_recorded_equity_minor": company_finance["totals"]["equity_balances_minor"],
                "company_recorded_revenue_minor": company_finance["totals"]["recorded_revenue_minor"],
                "company_recorded_expenses_minor": company_finance["totals"]["recorded_expenses_minor"],
                "company_recorded_result_minor": company_finance["totals"]["recorded_result_minor"],
                "company_asset_inflows_minor": company_finance["totals"]["asset_inflows_minor"],
                "company_asset_outflows_minor": company_finance["totals"]["asset_outflows_minor"],
                "employees": company["totals"]["employees"],
                "active_employees": company["totals"]["active_employees"],
                "projects": company["totals"]["projects"],
                "open_work_items": company["totals"]["work_items"],
                "economy_accounts": economy["account_count"],
                "economy_transactions": economy["transaction_count"],
                "market_sales": economy["market_sales_count"],
                "political_parties": politics["party_count"],
                "elections": politics["election_count"],
                "parliaments": parliament["parliament_count"],
                "bills": parliament["bill_count"],
                "governments": government["government_count"],
                "active_governments": government["active_government_count"],
                "ministries": government["ministry_count"],
                "laws": legislation["law_count"],
                "payroll_salary_policies": payroll["salary_policy_count"],
                "payroll_tax_policies": payroll["payroll_tax_policy_count"],
                "completed_payroll_batches": payroll["completed_batch_count"],
                "payroll_paid_minor": payroll["total_payroll_paid_minor"],
                "payroll_gross_paid_minor": payroll["total_payroll_paid_minor"],
                "payroll_net_paid_minor": sum(
                    item.get("total_net_paid_minor", item["total_paid_minor"])
                    for item in payroll["completed_batches"]
                ),
                "payroll_withheld_minor": payroll["total_payroll_withheld_minor"],
                "payroll_withholding_gross_minor": payroll["total_payroll_withholding_gross_minor"],
                "payroll_withholding_reversed_minor": payroll["total_payroll_withholding_reversed_minor"],
                "payroll_withholding_net_collected_minor": payroll["total_payroll_withholding_net_collected_minor"],
                "government_directives": government_execution["ministry_directive_count"],
                "government_execution_work_items": government_execution["execution_work_item_count"],
                "government_overdue_executions": government_execution["overdue_execution_count"],
                "public_budget_accounts": public_budget["government_budget_account_count"],
                "public_budget_available_minor": public_budget["totals"]["available_minor"],
                "public_budget_sales_tax_collected_minor": public_budget["totals"]["sales_tax_collected_minor"],
                "public_budget_payroll_withholding_gross_minor": public_budget["totals"]["payroll_withholding_gross_minor"],
                "public_budget_payroll_withholding_reversed_minor": public_budget["totals"]["payroll_withholding_reversed_minor"],
                "public_budget_payroll_withholding_collected_minor": public_budget["totals"]["payroll_withholding_collected_minor"],
            },
            "domains": {
                "companies": company,
                "company_finance": company_finance,
                "economy": economy,
                "public_budget": public_budget,
                "politics": politics,
                "parliament": parliament,
                "government": government,
                "legislation": legislation,
                "payroll": payroll,
                "government_execution": government_execution,
            },
        }
