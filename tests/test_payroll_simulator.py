from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from simulator.economy import EconomyError, EconomySimulator
from simulator.company_finance import CompanyFinanceSimulator
from simulator.engine import SimulationEngine, SimulationError
from simulator.payroll import PayrollSimulator
from simulator.store import utc_iso
from simulator.world_report import WorldReportSimulator


class PayrollSimulatorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "core").mkdir()
        (self.root / "core/WORLD_CONFIG.json").write_text(json.dumps({
            "world_id": "AI-SOCIETY-PAYROLL-TEST",
            "name": "Payroll Test World",
            "runtime_status": "STOPPED",
            "simulation_time": "2026-01-15T12:00:00Z",
        }), encoding="utf-8")
        self.engine = SimulationEngine(
            self.root, self.root / "sandbox/payroll.sqlite3", sandbox=True,
        )
        self.economy = EconomySimulator(self.engine)
        self.owner_secret = "payroll-tests-owner-secret-long-enough"
        self.economy.configure_owner_auth(self.owner_secret, self.owner_secret)
        self.engine.create_entity("org-ACME-001", "organization", {
            "organization_id": "ACME-001",
            "name": "Acme",
            "type": "CORPORATION",
            "status": "EXISTING",
        }, status="EXISTING")
        self._employee("AGENT-001", "Programmer", "Technical")
        self._employee("AGENT-002", "HR Manager", "HR")
        self.economy.open_account(
            "ACME-PAYROLL", "ORGANIZATION", "ACME-001", "OWNER",
        )
        self.economy.open_account(
            "OPENING-EQUITY", "SYSTEM", "OPENING-EQUITY", "OWNER", "EQUITY",
        )
        self._fund_employer(5000)
        self.payroll = PayrollSimulator(self.engine)

    def tearDown(self):
        self.temp.cleanup()

    def _employee(self, employee_id, role, department, status="active_working_assignment"):
        self.engine.create_entity(
            f"employment-ACME-001-{employee_id}",
            "employment",
            {
                "employee_id": employee_id,
                "role": role,
                "department": department,
                "employment_status": status,
            },
            status=status,
        )

    def _fund_employer(self, amount_minor):
        transaction = {
            "transaction_id": "TXN-OPENING-0001",
            "operation_id": "OP-OPENING-PAYROLL-0001",
            "actor_id": "OWNER",
            "timestamp": "2026-01-15T12:00:00.000000Z",
            "transaction_type": "INTERNAL_TRANSFER",
            "status": "POSTED",
            "reference": "TEST-OPENING-CAPITAL",
            "description": "Test-only payroll opening balance.",
            "reverses_transaction_id": "",
        }
        entries = [
            {
                "entry_id": "ENT-OPENING-0001",
                "transaction_id": transaction["transaction_id"],
                "account_id": "ACME-PAYROLL",
                "side": "DEBIT",
                "amount_minor": str(amount_minor),
            },
            {
                "entry_id": "ENT-OPENING-0002",
                "transaction_id": transaction["transaction_id"],
                "account_id": "OPENING-EQUITY",
                "side": "CREDIT",
                "amount_minor": str(amount_minor),
            },
        ]
        payload = {"transaction": transaction, "entries": entries}
        payload["owner_signature"] = self.economy._sign_owner_payload(
            "economy.transaction_posted", payload, self.owner_secret,
        )
        self.engine.record_domain_event("economy.transaction_posted", payload)

    def _reverse_transaction(self, transaction_id):
        self.engine.advance_time(hours=1)
        return self.economy.reverse_payroll_withholding(
            transaction_id,
            "Test correction of payroll tax transfer",
            self.owner_secret,
        )

    def _set_standard_salaries(self):
        self.payroll.set_salary(
            "ACME-001", "AGENT-001", 1250, "2026-01",
            "OWNER-APPROVAL-SALARY-001", self.owner_secret,
        )
        self.payroll.set_salary(
            "ACME-001", "AGENT-002", 1750, "2026-01",
            "OWNER-APPROVAL-SALARY-002", self.owner_secret,
        )

    def test_preview_is_read_only_and_reports_missing_salary(self):
        before = self.engine.store.count()
        preview = self.payroll.preview("ACME-001", "2026-01", "ACME-PAYROLL")
        self.assertTrue(preview["read_only"])
        self.assertFalse(preview["ready"])
        self.assertEqual(preview["employees_missing_salary"], ["AGENT-001", "AGENT-002"])
        self.assertEqual(preview["total_due_minor"], 0)
        self.assertEqual(self.engine.store.count(), before)

    def test_owner_approved_salary_policy_and_successful_idempotent_batch(self):
        self._set_standard_salaries()
        preview = self.payroll.preview("ACME-001", "2026-01", "ACME-PAYROLL")
        self.assertTrue(preview["ready"])
        self.assertEqual(preview["total_due_minor"], 3000)
        self.assertEqual(preview["remaining_payable_minor"], 3000)

        result = self.payroll.run(
            "ACME-001", "2026-01", "ACME-PAYROLL", self.owner_secret,
        )
        self.assertTrue(result["paid"])
        self.assertEqual(result["employee_count"], 2)
        self.assertEqual(result["total_paid_minor"], 3000)
        payroll_transactions = [
            item for item in self.economy._load_snapshot()[1]
            if item["transaction_type"] == "PAYROLL"
        ]
        self.assertEqual(len(payroll_transactions), 2)
        self.assertEqual(
            sum(item["balance_minor"] for item in self.economy.report()["accounts"]
                if item["owner_type"] == "AGENT" and item["account_type"] == "ASSET"),
            3000,
        )
        financial_report = CompanyFinanceSimulator(self.engine).report("ACME-001")["organization"]
        self.assertEqual(financial_report["income_statement"]["recorded_expenses_minor"], 3000)
        agent_revenue = sum(
            item["balance_minor"] for item in self.economy.report()["accounts"]
            if item["owner_type"] == "AGENT" and item["account_type"] == "REVENUE"
        )
        self.assertEqual(agent_revenue, 3000)
        report = self.payroll.report()
        self.assertEqual(report["completed_batch_count"], 1)
        self.assertEqual(report["total_payroll_paid_minor"], 3000)
        self.assertEqual(
            self.payroll.preview("ACME-001", "2026-01", "ACME-PAYROLL")["already_paid_minor"],
            3000,
        )
        with self.assertRaisesRegex(SimulationError, "already completed"):
            self.payroll.run(
                "ACME-001", "2026-01", "ACME-PAYROLL", self.owner_secret,
            )

    def test_insufficient_funds_block_the_entire_batch_before_any_payout(self):
        self.payroll.set_salary(
            "ACME-001", "AGENT-001", 3500, "2026-01",
            "OWNER-APPROVAL-INSUFFICIENT-001", self.owner_secret,
        )
        self.payroll.set_salary(
            "ACME-001", "AGENT-002", 3000, "2026-01",
            "OWNER-APPROVAL-INSUFFICIENT-002", self.owner_secret,
        )
        preview = self.payroll.preview("ACME-001", "2026-01", "ACME-PAYROLL")
        self.assertFalse(preview["ready"])
        self.assertFalse(preview["funds_sufficient"])
        with self.assertRaisesRegex(SimulationError, "Insufficient available funds"):
            self.payroll.run(
                "ACME-001", "2026-01", "ACME-PAYROLL", self.owner_secret,
            )
        report = self.economy.report()
        self.assertFalse(any(item["owner_type"] == "AGENT" for item in report["accounts"]))
        self.assertEqual(report["transaction_count"], 1)

    def test_salary_effective_month_and_authorization_are_enforced(self):
        self._employee("AGENT-003", "Analyst", "Finance", status="accepted_pending_start")
        with self.assertRaisesRegex(SimulationError, "not an active employee"):
            self.payroll.set_salary(
                "ACME-001", "AGENT-003", 1000, "2026-01",
                "OWNER-APPROVAL-SALARY-003", self.owner_secret,
            )
        with self.assertRaisesRegex(EconomyError, "Owner authorization failed"):
            self.payroll.set_salary(
                "ACME-001", "AGENT-001", 1000, "2026-01",
                "OWNER-APPROVAL-SALARY-001", "wrong-owner-secret",
            )
        self.payroll.set_salary(
            "ACME-001", "AGENT-001", 1000, "2026-02",
            "OWNER-APPROVAL-SALARY-004", self.owner_secret,
        )
        january = self.payroll.preview("ACME-001", "2026-01", "ACME-PAYROLL")
        february = self.payroll.preview("ACME-001", "2026-02", "ACME-PAYROLL")
        self.assertIn("AGENT-001", january["employees_missing_salary"])
        self.assertNotIn("AGENT-001", february["employees_missing_salary"])
        with self.assertRaisesRegex(SimulationError, "already exists"):
            self.payroll.set_salary(
                "ACME-001", "AGENT-001", 1200, "2026-02",
                "OWNER-APPROVAL-SALARY-DUPLICATE", self.owner_secret,
            )

    def test_salary_policy_for_another_employee_is_frozen_after_batch_starts(self):
        self.economy.open_account(
            "PAYROLL-EMPLOYEE-001", "AGENT", "AGENT-001", "OWNER",
        )
        self.economy.transfer(
            "ACME-PAYROLL",
            "PAYROLL-EMPLOYEE-001",
            100,
            "OWNER",
            "PAYROLL-START-GUARD-001",
            "PAYROLL-ACME-001-2026-01",
            "Monthly salary for AGENT-001, period 2026-01.",
            owner_secret=self.owner_secret,
            transaction_type="PAYROLL",
        )
        with self.assertRaisesRegex(
            SimulationError,
            "cannot be changed after payroll payments for this organization",
        ):
            self.payroll.set_salary(
                "ACME-001",
                "AGENT-002",
                1750,
                "2026-01",
                "OWNER-APPROVAL-SALARY-LOCKED-002",
                self.owner_secret,
            )

    def test_partial_batch_can_be_resumed_without_double_payment(self):
        self._set_standard_salaries()
        original_transfer = self.payroll.economy.transfer
        calls = {"count": 0}

        def fail_second_transfer(*args, **kwargs):
            calls["count"] += 1
            if calls["count"] == 2:
                raise SimulationError("simulated interruption after first salary")
            return original_transfer(*args, **kwargs)

        self.payroll.economy.transfer = fail_second_transfer
        with self.assertRaisesRegex(SimulationError, "simulated interruption"):
            self.payroll.run(
                "ACME-001", "2026-01", "ACME-PAYROLL", self.owner_secret,
            )

        partial = self.payroll.preview("ACME-001", "2026-01", "ACME-PAYROLL")
        self.assertEqual(partial["already_paid_minor"], 1250)
        self.assertEqual(partial["remaining_payable_minor"], 1750)
        self.assertFalse(partial["batch_already_completed"])

        self.payroll.economy.transfer = original_transfer
        resumed = self.payroll.run(
            "ACME-001", "2026-01", "ACME-PAYROLL", self.owner_secret,
        )
        self.assertEqual(resumed["total_paid_minor"], 3000)
        self.assertTrue(resumed["payments"][0]["idempotent_replay"])
        self.assertFalse(resumed["payments"][1]["idempotent_replay"])
        self.assertEqual(self.economy.report()["transaction_count"], 3)
        self.assertEqual(self.payroll.report()["completed_batch_count"], 1)

        replay = SimulationEngine(
            self.root, self.root / "sandbox/payroll.sqlite3", sandbox=True,
        )
        replay_report = PayrollSimulator(replay).report()
        self.assertEqual(replay_report["completed_batch_count"], 1)
        self.assertEqual(replay_report["total_payroll_paid_minor"], 3000)

    def test_ledger_replay_rejects_payroll_from_non_organization_asset(self):
        self.economy.open_account(
            "BAD-PAYROLL-DEST", "AGENT", "AGENT-001", "OWNER",
        )
        timestamp = utc_iso(self.engine.simulation_time)
        transaction = {
            "transaction_id": "TXN-BAD-PAYROLL-001",
            "operation_id": "PAYROLL-BAD-OPERATION-001",
            "actor_id": "OWNER",
            "timestamp": timestamp,
            "transaction_type": "PAYROLL",
            "status": "POSTED",
            "reference": "PAYROLL-ACME-001-2026-01",
            "description": "Malformed payroll payment.",
            "reverses_transaction_id": "",
        }
        entries = [
            {
                "entry_id": "ENT-BAD-PAYROLL-001",
                "transaction_id": transaction["transaction_id"],
                "account_id": "OPENING-EQUITY",
                "side": "CREDIT",
                "amount_minor": "100",
            },
            {
                "entry_id": "ENT-BAD-PAYROLL-002",
                "transaction_id": transaction["transaction_id"],
                "account_id": "BAD-PAYROLL-DEST",
                "side": "DEBIT",
                "amount_minor": "100",
            },
        ]
        payload = {"transaction": transaction, "entries": entries}
        payload["owner_signature"] = self.economy._sign_owner_payload(
            "economy.transaction_posted", payload, self.owner_secret,
        )
        self.engine.record_domain_event(
            "economy.transaction_posted", payload, occurred_at=timestamp,
        )
        with self.assertRaisesRegex(EconomyError, "active SRT asset accounts"):
            self.economy._load_snapshot()


    def test_payroll_withholding_reversal_rejects_unrelated_transactions(self):
        with self.assertRaisesRegex(
            EconomyError,
            "Only an owner-authorized payroll withholding transfer may be reversed",
        ):
            self.economy.reverse_payroll_withholding(
                "TXN-00000001",
                "Attempt to reverse opening capital",
                self.owner_secret,
            )

    def test_owner_approved_withholding_splits_gross_salary_and_replays(self):
        self.economy.open_account(
            "PUBLIC-PAYROLL-TAX", "GOVERNMENT", "GOVERNMENT", "OWNER",
        )
        with patch.object(
            EconomySimulator,
            "_require_active_tax_law",
            return_value={"publication_reference": "GAZETTE-PAYROLL-TAX-001"},
        ) as active_law_check:
            policy = self.payroll.set_withholding_policy(
                "PAYROLL-TAX-ACME-2026-01",
                "ACME-001",
                1000,
                "2026-01",
                "PUBLIC-PAYROLL-TAX",
                "LAW-PAYROLL-TAX-001",
                "OWNER-PAYROLL-TAX-APPROVAL-001",
                self.owner_secret,
            )
            self.assertTrue(policy["owner_approved"])
            self._set_standard_salaries()

            preview = self.payroll.preview(
                "ACME-001", "2026-01", "ACME-PAYROLL",
            )
            self.assertTrue(preview["ready"])
            self.assertEqual(preview["total_due_minor"], 3000)
            self.assertEqual(preview["total_net_payable_minor"], 2700)
            self.assertEqual(preview["total_withheld_minor"], 300)
            self.assertEqual(preview["payments"][0]["net_payable_minor"], 1125)
            self.assertEqual(preview["payments"][0]["withheld_minor"], 125)

            result = self.payroll.run(
                "ACME-001", "2026-01", "ACME-PAYROLL", self.owner_secret,
            )
            self.assertEqual(result["total_paid_minor"], 3000)
            self.assertEqual(result["total_net_paid_minor"], 2700)
            self.assertEqual(result["total_withheld_minor"], 300)
            self.assertTrue(all(item["tax_transaction_id"] for item in result["payments"]))

            report = self.economy.report()
            balances = {
                item["account_id"]: item["balance_minor"]
                for item in report["accounts"]
            }
            self.assertEqual(balances["ACME-PAYROLL"], 2000)
            self.assertEqual(balances["PUBLIC-PAYROLL-TAX"], 300)
            self.assertEqual(balances[self.payroll._payee_account_id("ACME-001", "AGENT-001")], 1125)
            self.assertEqual(
                sum(
                    item["balance_minor"] for item in report["accounts"]
                    if item["owner_type"] == "AGENT" and item["account_type"] == "ASSET"
                ),
                2700,
            )
            company_finance = CompanyFinanceSimulator(self.engine).report("ACME-001")["organization"]
            self.assertEqual(company_finance["income_statement"]["recorded_expenses_minor"], 3000)
            self.assertEqual(company_finance["balance_sheet"]["liabilities_minor"], 0)
            agent_financial_accounts = [
                item for item in report["accounts"] if item["owner_type"] == "AGENT"
            ]
            self.assertEqual(
                sum(item["balance_minor"] for item in agent_financial_accounts if item["account_type"] == "REVENUE"),
                3000,
            )
            self.assertEqual(
                sum(item["balance_minor"] for item in agent_financial_accounts if item["account_type"] == "EXPENSE"),
                300,
            )
            government_revenue = sum(
                item["balance_minor"] for item in report["accounts"]
                if item["owner_type"] == "GOVERNMENT" and item["account_type"] == "REVENUE"
            )
            self.assertEqual(government_revenue, 300)
            payroll_report = self.payroll.report()
            self.assertEqual(payroll_report["total_payroll_withheld_minor"], 300)
            self.assertEqual(
                payroll_report["payroll_tax_withholding"]["status"],
                "CONFIGURED",
            )
            reversal = self._reverse_transaction(
                result["payments"][0]["tax_transaction_id"],
            )
            self.assertTrue(reversal["reversed"])
            after_tax_reversal = self.economy.report()
            employer_tax_liability = sum(
                item["balance_minor"] for item in after_tax_reversal["accounts"]
                if item["owner_type"] == "ORGANIZATION"
                and item["owner_id"] == "ACME-001"
                and item["account_type"] == "LIABILITY"
            )
            self.assertEqual(employer_tax_liability, 125)
            government_revenue_after_reversal = sum(
                item["balance_minor"] for item in after_tax_reversal["accounts"]
                if item["owner_type"] == "GOVERNMENT" and item["account_type"] == "REVENUE"
            )
            self.assertEqual(government_revenue_after_reversal, 175)
            repeated_reversal = self.economy.reverse_payroll_withholding(
                result["payments"][0]["tax_transaction_id"],
                "Test correction of payroll tax transfer",
                self.owner_secret,
            )
            self.assertTrue(repeated_reversal["idempotent_replay"])
            with self.assertRaisesRegex(EconomyError, "different details"):
                self.economy.reverse_payroll_withholding(
                    result["payments"][0]["tax_transaction_id"],
                    "Different correction reason",
                    self.owner_secret,
                )
            integrated_report = WorldReportSimulator(self.engine).report()
            self.assertEqual(integrated_report["summary"]["payroll_paid_minor"], 3000)
            self.assertEqual(integrated_report["summary"]["payroll_gross_paid_minor"], 3000)
            self.assertEqual(integrated_report["summary"]["payroll_net_paid_minor"], 2700)
            self.assertEqual(integrated_report["summary"]["payroll_withheld_minor"], 300)
            self.assertEqual(integrated_report["summary"]["payroll_withholding_gross_minor"], 300)
            self.assertEqual(integrated_report["summary"]["payroll_withholding_reversed_minor"], 125)
            self.assertEqual(integrated_report["summary"]["payroll_withholding_net_collected_minor"], 175)
            self.assertEqual(
                integrated_report["summary"]["public_budget_payroll_withholding_gross_minor"],
                300,
            )
            self.assertEqual(
                integrated_report["summary"]["public_budget_payroll_withholding_reversed_minor"],
                125,
            )
            self.assertEqual(
                integrated_report["summary"]["public_budget_payroll_withholding_collected_minor"],
                175,
            )
            self.assertEqual(
                integrated_report["domains"]["public_budget"]["totals"]["payroll_withholding_collected_minor"],
                175,
            )
            tax_transaction = next(
                item for item in report["transactions"]
                if item["operation_id"].startswith("PAYROLLTAX-")
            )
            tax_event_sequence = next(
                sequence
                for sequence, event in enumerate(self.engine.state["domain_events"], start=1)
                if event["event_type"] == "economy.transaction_posted"
                and event["payload"]["transaction"]["transaction_id"]
                == tax_transaction["transaction_id"]
            )
            budget_report = self.economy.public_budget_report()
            active_law_check.assert_any_call(
                "LAW-PAYROLL-TAX-001",
                tax_transaction["timestamp"],
                tax_event_sequence,
            )
            self.assertEqual(budget_report["totals"]["payroll_withholding_gross_minor"], 300)
            self.assertEqual(budget_report["totals"]["payroll_withholding_reversed_minor"], 125)
            self.assertEqual(budget_report["totals"]["payroll_withholding_collected_minor"], 175)
            self.assertEqual(
                budget_report["totals"]["payroll_withholding_transaction_count"],
                1,
            )
            self.assertEqual(
                budget_report["totals"]["payroll_withholding_reversal_count"],
                1,
            )
            budget_tax_account = next(
                item for item in budget_report["government_budget_accounts"]
                if item["account_id"] == "PUBLIC-PAYROLL-TAX"
            )
            self.assertEqual(
                budget_tax_account["payroll_withholding_collected_minor"],
                175,
            )
            self.assertEqual(
                budget_tax_account["payroll_withholding_reversed_minor"],
                125,
            )
            self.assertEqual(budget_tax_account["balance_minor"], 175)
            with self.assertRaisesRegex(SimulationError, "already completed"):
                self.payroll.run(
                    "ACME-001", "2026-01", "ACME-PAYROLL", self.owner_secret,
                )

            replay = SimulationEngine(
                self.root, self.root / "sandbox/payroll.sqlite3", sandbox=True,
            )
            replay_report = PayrollSimulator(replay).report()
            self.assertEqual(replay_report["completed_batch_count"], 1)
            self.assertEqual(replay_report["total_payroll_paid_minor"], 3000)
            self.assertEqual(replay_report["total_payroll_withheld_minor"], 300)
            self.assertEqual(replay_report["total_payroll_withholding_gross_minor"], 300)
            self.assertEqual(replay_report["total_payroll_withholding_reversed_minor"], 125)
            self.assertEqual(replay_report["total_payroll_withholding_net_collected_minor"], 175)
            self.assertTrue(replay.audit()["ok"])

    def test_withholding_batch_resumes_after_net_payment_without_double_pay(self):
        self.economy.open_account(
            "PUBLIC-PAYROLL-TAX", "GOVERNMENT", "GOVERNMENT", "OWNER",
        )
        with patch.object(
            EconomySimulator,
            "_require_active_tax_law",
            return_value={"publication_reference": "GAZETTE-PAYROLL-TAX-002"},
        ):
            self.payroll.set_withholding_policy(
                "PAYROLL-TAX-ACME-2026-01",
                "ACME-001",
                1000,
                "2026-01",
                "PUBLIC-PAYROLL-TAX",
                "LAW-PAYROLL-TAX-002",
                "OWNER-PAYROLL-TAX-APPROVAL-002",
                self.owner_secret,
            )
            self._set_standard_salaries()
            original_transfer = self.payroll.economy.transfer
            calls = {"count": 0}

            def interrupt_before_second_employee_payment(*args, **kwargs):
                calls["count"] += 1
                if calls["count"] == 3:
                    raise SimulationError("simulated interruption before second employee payment")
                return original_transfer(*args, **kwargs)

            self.payroll.economy.transfer = interrupt_before_second_employee_payment
            with self.assertRaisesRegex(SimulationError, "before second employee"):
                self.payroll.run(
                    "ACME-001", "2026-01", "ACME-PAYROLL", self.owner_secret,
                )

            partial = self.payroll.preview(
                "ACME-001", "2026-01", "ACME-PAYROLL",
            )
            self.assertEqual(partial["already_paid_minor"], 1250)
            self.assertEqual(partial["remaining_payable_minor"], 1750)
            self.assertEqual(partial["payments"][0]["already_paid_minor"], 1250)
            partial_budget = self.economy.public_budget_report()
            self.assertEqual(
                partial_budget["totals"]["payroll_withholding_collected_minor"],
                125,
            )
            self.assertEqual(
                partial_budget["totals"]["payroll_withholding_transaction_count"],
                1,
            )

            self.payroll.economy.transfer = original_transfer
            resumed = self.payroll.run(
                "ACME-001", "2026-01", "ACME-PAYROLL", self.owner_secret,
            )
            self.assertEqual(resumed["total_paid_minor"], 3000)
            self.assertTrue(resumed["payments"][0]["idempotent_replay"])
            self.assertTrue(resumed["payments"][0]["tax_idempotent_replay"])
            self.assertEqual(self.economy.report()["transaction_count"], 5)
            self.assertEqual(self.payroll.report()["total_payroll_withheld_minor"], 300)

    def test_withholding_requires_active_tax_law_and_cannot_be_retroactive(self):
        self.economy.open_account(
            "PUBLIC-PAYROLL-TAX", "GOVERNMENT", "GOVERNMENT", "OWNER",
        )
        with patch.object(
            EconomySimulator,
            "_require_active_tax_law",
            side_effect=EconomyError("No active promulgated TAXATION law."),
        ):
            with self.assertRaisesRegex(SimulationError, "active TAXATION law"):
                self.payroll.set_withholding_policy(
                    "PAYROLL-TAX-NO-LAW",
                    "ACME-001",
                    1000,
                    "2026-01",
                    "PUBLIC-PAYROLL-TAX",
                    "LAW-NOT-ACTIVE",
                    "OWNER-PAYROLL-TAX-NO-LAW",
                    self.owner_secret,
                )
        with patch.object(
            EconomySimulator,
            "_require_active_tax_law",
            return_value={"publication_reference": "GAZETTE-PAYROLL-TAX-003"},
        ):
            with self.assertRaisesRegex(SimulationError, "cannot take effect retroactively"):
                self.payroll.set_withholding_policy(
                    "PAYROLL-TAX-RETROACTIVE",
                    "ACME-001",
                    1000,
                    "2025-12",
                    "PUBLIC-PAYROLL-TAX",
                    "LAW-PAYROLL-TAX-003",
                    "OWNER-PAYROLL-TAX-RETROACTIVE",
                    self.owner_secret,
                )
        self.assertEqual(self.payroll.report()["payroll_tax_policy_count"], 0)

    def test_payroll_is_not_available_on_the_official_world_engine(self):
        official = SimulationEngine(self.root, self.root / "official.sqlite3", sandbox=False)
        with self.assertRaisesRegex(SimulationError, "isolated sandbox"):
            PayrollSimulator(official)


if __name__ == "__main__":
    unittest.main()
