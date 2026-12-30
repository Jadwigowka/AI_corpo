from __future__ import annotations

import json
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

from simulator.companies import CompanySimulator
from simulator.company_finance import CompanyFinanceSimulator
from simulator.intercompany import IntercompanySimulator
from simulator.logistics import LogisticsSimulator
from simulator.economy import EconomyError, EconomySimulator
from simulator.engine import SimulationEngine, SimulationError
from simulator.legislation import LegislationSimulator
from simulator.parliament import ParliamentSimulator
from simulator.politics import PoliticsSimulator
from simulator.store import utc_iso
from simulator.transport import TransportSimulator


class EconomySimulatorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "core").mkdir()
        (self.root / "core/WORLD_CONFIG.json").write_text(json.dumps({
            "world_id": "AI-SOCIETY-ECONOMY-TEST",
            "name": "Economy Test World",
            "runtime_status": "STOPPED",
            "simulation_time": "2026-01-01T00:00:00Z",
        }), encoding="utf-8")
        self.database = self.root / "sandbox/economy.sqlite3"
        self.engine = SimulationEngine(
            self.root,
            self.database,
            sandbox=True,
        )
        self.economy = EconomySimulator(self.engine)
        self.owner_secret = "test-only-owner-secret-with-adequate-length"
        self.economy.configure_owner_auth(self.owner_secret, self.owner_secret)

    def tearDown(self):
        self.temp.cleanup()

    def _account(self, account_id, owner_type, owner_id, account_type="ASSET"):
        normal_side = "CREDIT" if account_type in {"LIABILITY", "EQUITY", "REVENUE"} else "DEBIT"
        return {
            "account_id": account_id,
            "owner_type": owner_type,
            "owner_id": owner_id,
            "currency": "SRT",
            "account_type": account_type,
            "normal_side": normal_side,
            "status": "ACTIVE",
            "closed_at": "",
        }

    def _seed_test_capital(self, amount_minor=5000):
        reserve = self._account("RESERVE-001", "SYSTEM", "TREASURY")
        equity = self._account(
            "EQUITY-001", "SYSTEM", "TREASURY-EQUITY", account_type="EQUITY"
        )
        self.engine.record_domain_event(
            "economy.account_opened", {"account": reserve, "actor_id": "OWNER"}
        )
        self.engine.record_domain_event(
            "economy.account_opened", {"account": equity, "actor_id": "OWNER"}
        )
        transaction = {
            "transaction_id": "TXN-00000001",
            "operation_id": "OP-SEED-CAPITAL-001",
            "actor_id": "OWNER",
            "timestamp": "2026-01-01T00:00:00.000000Z",
            "transaction_type": "INTERNAL_TRANSFER",
            "status": "POSTED",
            "reference": "TEST-FIXTURE-CAPITAL",
            "description": "Test-only funded opening balance.",
            "reverses_transaction_id": "",
        }
        entries = [
            {
                "entry_id": "ENT-00000001",
                "transaction_id": transaction["transaction_id"],
                "account_id": "RESERVE-001",
                "side": "DEBIT",
                "amount_minor": str(amount_minor),
            },
            {
                "entry_id": "ENT-00000002",
                "transaction_id": transaction["transaction_id"],
                "account_id": "EQUITY-001",
                "side": "CREDIT",
                "amount_minor": str(amount_minor),
            },
        ]
        posting_payload = {"transaction": transaction, "entries": entries}
        posting_payload["owner_signature"] = self.economy._sign_owner_payload(
            "economy.transaction_posted",
            posting_payload,
            self.owner_secret,
        )
        self.engine.record_domain_event(
            "economy.transaction_posted",
            posting_payload,
        )
        self.economy = EconomySimulator(self.engine)


    def _prepare_reward_work_item(self, reward_amount=2000, budget_amount=3000):
        self._seed_test_capital(10000)
        self.economy.open_account(
            "DEV-BUDGET", "ORGANIZATION", "ACME-001", "OWNER"
        )
        self.economy.open_account(
            "AGENT-001-SRT", "AGENT", "AGENT-001", "OWNER"
        )
        self.economy.transfer(
            "RESERVE-001",
            "DEV-BUDGET",
            budget_amount,
            "OWNER",
            "OP-FUND-DEV-BUDGET-001",
            "TEST-FUND-DEV-BUDGET",
            owner_secret=self.owner_secret,
        )
        self.engine.create_entity("org-ACME-001", "organization", {
            "organization_id": "ACME-001",
            "name": "Acme",
            "type": "CORPORATION",
            "status": "EXISTING",
            "agents_enabled": "true",
            "financial_operations_enabled": "false",
        }, status="EXISTING")
        self.engine.create_entity("agent-AGENT-001", "person", {
            "agent_id": "AGENT-001",
            "runtime_status": "verified",
        }, status="REGISTERED")
        self.engine.create_entity("employment-ACME-001-AGENT-001", "employment", {
            "employee_id": "AGENT-001",
            "employment_status": "active_working_assignment",
            "department": "Technical",
            "role": "Programmer",
        }, status="active_working_assignment")
        company = CompanySimulator(self.engine)
        item = company.create_work_item(
            "ACME-001",
            "Build tested feature",
            "Implement and test the agreed development feature.",
            "Technical",
            created_by="OWNER",
        )
        company.assign_work_item(item["work_item_id"], "AGENT-001")
        contract = self.economy.create_development_reward_contract(
            item["work_item_id"],
            "AGENT-001",
            "AGENT-001-SRT",
            "DEV-BUDGET",
            reward_amount,
            "Owner verifies the feature and its tests against the agreed criteria.",
            "OWNER-REWARD-APPROVAL-001",
            self.owner_secret,
        )
        return company, item["work_item_id"], contract

    def _complete_reward_task(self, company, work_item_id):
        company.start_work_item(work_item_id, actor_id="AGENT-001")
        company.submit_work_item(
            work_item_id,
            "AGENT-001",
            "The feature was implemented and the test suite passed.",
        )


    def _prepare_priced_market(self, buyer_funding_minor=1000):
        self._seed_test_capital(10000)
        self.economy.open_account(
            "ACME-SELLER", "ORGANIZATION", "ACME-001", "OWNER"
        )
        self.economy.open_account(
            "BUYER-001", "AGENT", "BUYER-001", "OWNER"
        )
        if buyer_funding_minor:
            self.economy.transfer(
                "RESERVE-001",
                "BUYER-001",
                buyer_funding_minor,
                "OWNER",
                "OP-FUND-BUYER-001",
                "TEST-FUND-BUYER-001",
                owner_secret=self.owner_secret,
            )
        self.engine.create_entity("org-ACME-001", "organization", {
            "organization_id": "ACME-001",
            "name": "Acme Market",
            "type": "CORPORATION",
            "status": "EXISTING",
            "agents_enabled": "true",
            "financial_operations_enabled": "false",
        }, status="EXISTING")
        company = CompanySimulator(self.engine)
        product = company.create_product(
            "ACME-001",
            "SRT Widget",
            "PHYSICAL_PRODUCT",
            "A physical product sold for SRT.",
        )
        product_id = product["product_id"]
        company.change_product_status(product_id, "PLANNING")
        company.change_product_status(product_id, "DEVELOPMENT")
        company.change_product_status(product_id, "PROTOTYPE")
        resource = company.create_resource(
            "ACME-001", "Widget material", "MATERIAL", "pcs", quantity=4
        )
        company.set_product_recipe(product_id, [
            {"resource_id": resource["resource_id"], "quantity_per_unit": 1},
        ])
        production = company.create_production_order(product_id, 4)
        company.start_production_order(production["production_order_id"])
        company.complete_production_order(production["production_order_id"])
        company.change_product_status(
            product_id,
            "AVAILABLE",
            release_note="The product is ready for SRT customer sales.",
        )
        price = self.economy.set_product_price(
            product_id,
            "ACME-SELLER",
            250,
            "PRICE-APPROVAL-001",
            self.owner_secret,
        )
        return company, product_id, price

    def test_account_creation_is_sandbox_only_and_starts_at_zero(self):
        created = self.economy.open_account(
            "AGENT-001-SRT", "AGENT", "AGENT-001", "OWNER"
        )
        report = self.economy.report()
        self.assertTrue(created["created"])
        self.assertEqual(created["balance_minor"], 0)
        self.assertEqual(report["account_count"], 1)
        self.assertEqual(report["transaction_count"], 0)
        self.assertEqual(report["accounts"][0]["balance_srt"], "0.00")
        self.assertFalse(report["money_issuance_enabled"])
        self.assertEqual(self.engine.store.count(), 2)

    def test_account_owner_can_open_account_but_other_agent_cannot(self):
        with self.assertRaisesRegex(EconomyError, "Only the account owner"):
            self.economy.open_account(
                "AGENT-002-SRT", "AGENT", "AGENT-002", "AGENT-001"
            )
        opened = self.economy.open_account(
            "AGENT-001-SRT", "AGENT", "AGENT-001", "AGENT-001"
        )
        self.assertTrue(opened["created"])

    def test_duplicate_account_id_is_rejected_without_new_event(self):
        self.economy.open_account("AGENT-001-SRT", "AGENT", "AGENT-001", "OWNER")
        before = self.engine.store.count()
        with self.assertRaisesRegex(EconomyError, "Account already exists"):
            self.economy.open_account(
                "AGENT-001-SRT", "AGENT", "AGENT-001", "OWNER"
            )
        self.assertEqual(self.engine.store.count(), before)

    def test_internal_transfer_posts_balanced_entries_and_replays(self):
        self._seed_test_capital()
        self.economy.open_account(
            "AGENT-001-SRT", "AGENT", "AGENT-001", "OWNER"
        )
        result = self.economy.transfer(
            "RESERVE-001",
            "AGENT-001-SRT",
            1250,
            "OWNER",
            "OP-TRANSFER-0001",
            "APPROVAL-TEST-001",
            "Sandbox transfer test.",
            owner_secret=self.owner_secret,
        )
        self.assertTrue(result["created"])
        self.assertEqual(result["amount_srt"], "12.50")

        report = self.economy.report()
        balances = {item["account_id"]: item["balance_minor"] for item in report["accounts"]}
        self.assertEqual(balances["RESERVE-001"], 3750)
        self.assertEqual(balances["AGENT-001-SRT"], 1250)
        self.assertEqual(report["total_asset_balances_minor"], 5000)
        self.assertEqual(report["transaction_count"], 2)

        replayed = SimulationEngine(
            self.root,
            self.database,
            sandbox=True,
        )
        replayed_report = EconomySimulator(replayed).report()
        replayed_balances = {
            item["account_id"]: item["balance_minor"]
            for item in replayed_report["accounts"]
        }
        self.assertEqual(replayed_balances, balances)
        self.assertTrue(replayed.audit()["ok"])

    def test_transfer_is_idempotent_for_the_same_operation_id(self):
        self._seed_test_capital()
        self.economy.open_account("AGENT-001-SRT", "AGENT", "AGENT-001", "OWNER")
        args = (
            "RESERVE-001", "AGENT-001-SRT", 500, "OWNER",
            "OP-TRANSFER-IDEMPOTENT", "APPROVAL-TEST-002", "One transfer.", self.owner_secret,
        )
        first = self.economy.transfer(*args)
        before = self.engine.store.count()
        second = self.economy.transfer(*args)
        self.assertTrue(first["created"])
        self.assertFalse(second["created"])
        self.assertTrue(second["idempotent_replay"])
        self.assertEqual(first["transaction_id"], second["transaction_id"])
        self.assertEqual(self.engine.store.count(), before)

    def test_reused_operation_id_with_different_amount_is_rejected(self):
        self._seed_test_capital()
        self.economy.open_account("AGENT-001-SRT", "AGENT", "AGENT-001", "OWNER")
        self.economy.transfer(
            "RESERVE-001", "AGENT-001-SRT", 500, "OWNER",
            "OP-TRANSFER-REUSE", "APPROVAL-TEST-003", "Original.", self.owner_secret,
        )
        with self.assertRaisesRegex(EconomyError, "different transfer"):
            self.economy.transfer(
                "RESERVE-001", "AGENT-001-SRT", 600, "OWNER",
                "OP-TRANSFER-REUSE", "APPROVAL-TEST-003", "Original.", self.owner_secret,
            )

    def test_insufficient_funds_do_not_append_any_event(self):
        self.economy.open_account("SOURCE-001", "SYSTEM", "TREASURY", "OWNER")
        self.economy.open_account("DEST-001", "AGENT", "AGENT-001", "OWNER")
        before = self.engine.store.count()
        with self.assertRaisesRegex(EconomyError, "overdraw"):
            self.economy.transfer(
                "SOURCE-001", "DEST-001", 1, "OWNER",
                "OP-INSUFFICIENT-001", "APPROVAL-TEST-004", owner_secret=self.owner_secret,
            )
        self.assertEqual(self.engine.store.count(), before)

    def test_only_source_owner_or_sandbox_owner_can_transfer(self):
        self._seed_test_capital()
        self.economy.open_account("AGENT-001-SRT", "AGENT", "AGENT-001", "OWNER")
        before = self.engine.store.count()
        with self.assertRaisesRegex(EconomyError, "Only the source account owner"):
            self.economy.transfer(
                "RESERVE-001", "AGENT-001-SRT", 100, "AGENT-002",
                "OP-UNAUTHORIZED-001", "APPROVAL-TEST-005",
                owner_secret=self.owner_secret,
            )
        self.assertEqual(self.engine.store.count(), before)

    def test_invalid_amount_and_same_account_are_rejected(self):
        self.economy.open_account("SOURCE-001", "SYSTEM", "TREASURY", "OWNER")
        with self.assertRaisesRegex(EconomyError, "positive whole number"):
            self.economy.transfer(
                "SOURCE-001", "DEST-001", 0, "OWNER",
                "OP-BAD-AMOUNT-001", "APPROVAL-TEST-006",
            )
        with self.assertRaisesRegex(EconomyError, "must be different"):
            self.economy.transfer(
                "SOURCE-001", "SOURCE-001", 100, "OWNER",
                "OP-SAME-ACCOUNT-001", "APPROVAL-TEST-007",
            )

    def test_live_engine_is_rejected_even_when_runtime_is_stopped(self):
        live_engine = SimulationEngine(
            self.root,
            self.root / "world/world.sqlite3",
            sandbox=False,
        )
        with self.assertRaisesRegex(EconomyError, "isolated sandbox"):
            EconomySimulator(live_engine)

    def test_event_history_contains_one_atomic_posting_event_per_transfer(self):
        self._seed_test_capital()
        self.economy.open_account("AGENT-001-SRT", "AGENT", "AGENT-001", "OWNER")
        before = self.engine.store.count()
        self.economy.transfer(
            "RESERVE-001", "AGENT-001-SRT", 100, "OWNER",
            "OP-ATOMIC-001", "APPROVAL-TEST-008", owner_secret=self.owner_secret,
        )
        events = self.engine.store.read_events(after_sequence=before)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].event_type, "economy.transaction_posted")
        self.assertEqual(len(events[0].payload["entries"]), 2)



    def _prepare_issuance(self, amount_minor=12345):
        self.economy.open_account(
            "BENEFICIARY-001", "GOVERNMENT", "TREASURY", "OWNER"
        )
        self.economy.open_circulation_account("OWNER", self.owner_secret)
        return self.economy.request_issuance(
            "ISSUANCE-REQ-001",
            "FINANCE-AGENT-001",
            "BENEFICIARY-001",
            amount_minor,
            "Fund public infrastructure",
            "A controlled sandbox test of the monetary issuance process.",
            "POLICY-PROPOSAL-001",
        )

    def test_issuance_request_does_not_change_any_balance(self):
        proposal = self._prepare_issuance()
        report = self.economy.report()
        balances = {item["account_id"]: item["balance_minor"] for item in report["accounts"]}
        self.assertEqual(proposal["status"], "PROPOSED")
        self.assertTrue(proposal["approval_changes_no_balance"])
        self.assertTrue(proposal["execution_is_separate"])
        self.assertEqual(balances["BENEFICIARY-001"], 0)
        self.assertEqual(balances["SRT-CIRCULATION"], 0)
        self.assertEqual(report["transaction_count"], 0)
        self.assertEqual(report["issuance_requests"][0]["status"], "PROPOSED")

    def test_issuance_cannot_be_approved_by_an_agent(self):
        proposal = self._prepare_issuance()
        with self.assertRaisesRegex(EconomyError, "Owner authorization failed"):
            self.economy.approve_issuance(
                "ISSUANCE-REQ-001",
                "agent-does-not-have-owner-secret",
                proposal["owner_approval_phrase"],
                "OWNER-APPROVAL-001",
            )
        report = self.economy.report()
        self.assertEqual(report["issuance_requests"][0]["status"], "PROPOSED")
        self.assertEqual(report["transaction_count"], 0)

    def test_issuance_approval_requires_exact_request_confirmation(self):
        proposal = self._prepare_issuance()
        with self.assertRaisesRegex(EconomyError, "exactly match"):
            self.economy.approve_issuance(
                "ISSUANCE-REQ-001",
                self.owner_secret,
                proposal["owner_approval_phrase"] + " 1",
                "OWNER-APPROVAL-001",
            )
        self.assertEqual(self.economy.report()["issuance_requests"][0]["status"], "PROPOSED")

    def test_owner_approval_does_not_execute_or_create_money(self):
        proposal = self._prepare_issuance()
        approved = self.economy.approve_issuance(
            "ISSUANCE-REQ-001",
            self.owner_secret,
            proposal["owner_approval_phrase"],
            "OWNER-APPROVAL-001",
        )
        report = self.economy.report()
        balances = {item["account_id"]: item["balance_minor"] for item in report["accounts"]}
        self.assertTrue(approved["approved"])
        self.assertFalse(approved["balance_changed"])
        self.assertEqual(report["issuance_requests"][0]["status"], "APPROVED")
        self.assertEqual(balances["BENEFICIARY-001"], 0)
        self.assertEqual(balances["SRT-CIRCULATION"], 0)
        self.assertEqual(report["transaction_count"], 0)

    def test_issuance_execution_requires_approval_and_separate_confirmation(self):
        proposal = self._prepare_issuance()
        with self.assertRaisesRegex(EconomyError, "APPROVED request"):
            self.economy.execute_issuance(
                "ISSUANCE-REQ-001",
                self.owner_secret,
                "EXECUTE APPROVED SRT ISSUANCE ISSUANCE-REQ-001",
            )
        self.economy.approve_issuance(
            "ISSUANCE-REQ-001",
            self.owner_secret,
            proposal["owner_approval_phrase"],
            "OWNER-APPROVAL-001",
        )
        with self.assertRaisesRegex(EconomyError, "exactly match"):
            self.economy.execute_issuance(
                "ISSUANCE-REQ-001",
                self.owner_secret,
                "EXECUTE APPROVED SRT ISSUANCE ISSUANCE-REQ-OTHER",
            )
        self.assertEqual(self.economy.report()["transaction_count"], 0)

    def test_owner_approved_issuance_updates_beneficiary_and_circulation_liability(self):
        amount = 12345
        proposal = self._prepare_issuance(amount)
        self.economy.approve_issuance(
            "ISSUANCE-REQ-001",
            self.owner_secret,
            proposal["owner_approval_phrase"],
            "OWNER-APPROVAL-001",
        )
        executed = self.economy.execute_issuance(
            "ISSUANCE-REQ-001",
            self.owner_secret,
            "EXECUTE APPROVED SRT ISSUANCE ISSUANCE-REQ-001",
        )
        report = self.economy.report()
        balances = {item["account_id"]: item["balance_minor"] for item in report["accounts"]}
        self.assertTrue(executed["executed"])
        self.assertEqual(executed["amount_srt"], "123.45")
        self.assertEqual(balances["BENEFICIARY-001"], amount)
        self.assertEqual(balances["SRT-CIRCULATION"], amount)
        self.assertEqual(report["circulation_liability_minor"], amount)
        self.assertEqual(report["transaction_count"], 1)
        self.assertEqual(report["transactions"][0]["transaction_type"], "OWNER_APPROVED_ISSUANCE")
        self.assertEqual(report["issuance_requests"][0]["status"], "EXECUTED")

    def test_issuance_execution_is_not_repeatable(self):
        proposal = self._prepare_issuance(500)
        self.economy.approve_issuance(
            "ISSUANCE-REQ-001",
            self.owner_secret,
            proposal["owner_approval_phrase"],
            "OWNER-APPROVAL-001",
        )
        confirmation = "EXECUTE APPROVED SRT ISSUANCE ISSUANCE-REQ-001"
        self.economy.execute_issuance("ISSUANCE-REQ-001", self.owner_secret, confirmation)
        before = self.engine.store.count()
        with self.assertRaisesRegex(EconomyError, "already executed"):
            self.economy.execute_issuance("ISSUANCE-REQ-001", self.owner_secret, confirmation)
        self.assertEqual(self.engine.store.count(), before)

    def test_issuance_requires_central_bank_circulation_account(self):
        self.economy.open_account("BENEFICIARY-001", "GOVERNMENT", "TREASURY", "OWNER")
        proposal = self.economy.request_issuance(
            "ISSUANCE-REQ-001",
            "FINANCE-AGENT-001",
            "BENEFICIARY-001",
            100,
            "Test",
            "Test issuance account prerequisites.",
            "POLICY-001",
        )
        self.economy.approve_issuance(
            "ISSUANCE-REQ-001",
            self.owner_secret,
            proposal["owner_approval_phrase"],
            "OWNER-APPROVAL-001",
        )
        with self.assertRaisesRegex(EconomyError, "Initialize the canonical"):
            self.economy.execute_issuance(
                "ISSUANCE-REQ-001",
                self.owner_secret,
                "EXECUTE APPROVED SRT ISSUANCE ISSUANCE-REQ-001",
            )

    def test_issuance_state_and_balances_replay_from_event_log(self):
        proposal = self._prepare_issuance(777)
        self.economy.approve_issuance(
            "ISSUANCE-REQ-001",
            self.owner_secret,
            proposal["owner_approval_phrase"],
            "OWNER-APPROVAL-001",
        )
        self.economy.execute_issuance(
            "ISSUANCE-REQ-001",
            self.owner_secret,
            "EXECUTE APPROVED SRT ISSUANCE ISSUANCE-REQ-001",
        )
        replayed = SimulationEngine(self.root, self.database, sandbox=True)
        report = EconomySimulator(replayed).report()
        balances = {item["account_id"]: item["balance_minor"] for item in report["accounts"]}
        self.assertEqual(balances["BENEFICIARY-001"], 777)
        self.assertEqual(balances["SRT-CIRCULATION"], 777)
        self.assertEqual(report["issuance_requests"][0]["status"], "EXECUTED")
        self.assertTrue(replayed.audit()["ok"])


    def test_owner_auth_credential_is_hashed_and_not_stored_as_plaintext(self):
        content = self.economy.owner_auth_path.read_text(encoding="utf-8")
        self.assertNotIn(self.owner_secret, content)
        credential = json.loads(content)
        self.assertEqual(credential["algorithm"], "scrypt")
        self.assertEqual(credential["version"], 1)

    def test_srt_transfer_fails_without_owner_secret_even_for_a_named_account_owner(self):
        source = self.economy.open_account(
            "SOURCE-OWNER-001", "AGENT", "AGENT-001", "AGENT-001"
        )
        self.economy.open_account(
            "DESTINATION-001", "AGENT", "AGENT-002", "OWNER"
        )
        with self.assertRaisesRegex(EconomyError, "Owner authorization secret is required"):
            self.economy.transfer(
                "SOURCE-OWNER-001",
                "DESTINATION-001",
                1,
                "AGENT-001",
                "OP-TRANSFER-NO-OWNER-SECRET",
                "APPROVAL-TEST-OWNER-SECRET",
            )

    def test_wrong_owner_secret_cannot_approve_or_execute_issuance(self):
        proposal = self._prepare_issuance(250)
        with self.assertRaisesRegex(EconomyError, "Owner authorization failed"):
            self.economy.approve_issuance(
                "ISSUANCE-REQ-001",
                "incorrect-owner-secret-value",
                proposal["owner_approval_phrase"],
                "OWNER-APPROVAL-001",
            )
        self.assertEqual(self.economy.report()["issuance_requests"][0]["status"], "PROPOSED")
        self.economy.approve_issuance(
            "ISSUANCE-REQ-001",
            self.owner_secret,
            proposal["owner_approval_phrase"],
            "OWNER-APPROVAL-001",
        )
        with self.assertRaisesRegex(EconomyError, "Owner authorization failed"):
            self.economy.execute_issuance(
                "ISSUANCE-REQ-001",
                "incorrect-owner-secret-value",
                "EXECUTE APPROVED SRT ISSUANCE ISSUANCE-REQ-001",
            )
        self.assertEqual(self.economy.report()["issuance_requests"][0]["status"], "APPROVED")


    def test_reward_contract_requires_assigned_agent_and_must_precede_start(self):
        company, work_item_id, contract = self._prepare_reward_work_item()
        self.assertEqual(contract["status"], "CONTRACT_APPROVED")
        self.assertTrue(contract["funds_reserved"])
        self.assertEqual(contract["agent_id"], "AGENT-001")
        with self.assertRaisesRegex(EconomyError, "already exists"):
            self.economy.create_development_reward_contract(
                work_item_id,
                "AGENT-001",
                "AGENT-001-SRT",
                "DEV-BUDGET",
                1000,
                "Owner verifies the feature and its tests against the agreed criteria.",
                "OWNER-REWARD-APPROVAL-002",
                self.owner_secret,
            )

    def test_reward_contract_requires_owner_secret(self):
        company, work_item_id, contract = self._prepare_reward_work_item()
        item = company.create_work_item(
            "ACME-001",
            "Prepare second feature",
            "Prepare a second task to verify owner authentication.",
            "Technical",
            created_by="OWNER",
        )
        company.assign_work_item(item["work_item_id"], "AGENT-001")
        with self.assertRaisesRegex(EconomyError, "Owner authorization failed"):
            self.economy.create_development_reward_contract(
                item["work_item_id"],
                "AGENT-001",
                "AGENT-001-SRT",
                "DEV-BUDGET",
                100,
                "Owner verifies the feature and its tests against the agreed criteria.",
                "OWNER-REWARD-APPROVAL-003",
                "not-the-owner-secret-at-all",
            )

    def test_reward_contract_cannot_be_created_after_work_starts(self):
        company, work_item_id, contract = self._prepare_reward_work_item()
        company.start_work_item(work_item_id, actor_id="AGENT-001")
        another = company.create_work_item(
            "ACME-001",
            "Prepare uncontracted feature",
            "Prepare another feature without a reward contract.",
            "Technical",
            created_by="OWNER",
        )
        company.assign_work_item(another["work_item_id"], "AGENT-001")
        company.start_work_item(another["work_item_id"], actor_id="AGENT-001")
        with self.assertRaisesRegex(EconomyError, "before work starts"):
            self.economy.create_development_reward_contract(
                another["work_item_id"],
                "AGENT-001",
                "AGENT-001-SRT",
                "DEV-BUDGET",
                100,
                "Owner verifies the feature and its tests against the agreed criteria.",
                "OWNER-REWARD-APPROVAL-004",
                self.owner_secret,
            )

    def test_reward_contract_rejects_mismatched_agent_and_unfunded_budget(self):
        company, work_item_id, contract = self._prepare_reward_work_item()
        another = company.create_work_item(
            "ACME-001",
            "Prepare another feature",
            "Prepare another task for a different assigned worker.",
            "Technical",
            created_by="OWNER",
        )
        company.assign_work_item(another["work_item_id"], "AGENT-001")
        with self.assertRaisesRegex(EconomyError, "match the assigned agent"):
            self.economy.create_development_reward_contract(
                another["work_item_id"],
                "AGENT-002",
                "AGENT-001-SRT",
                "DEV-BUDGET",
                100,
                "Owner verifies the feature and its tests against the agreed criteria.",
                "OWNER-REWARD-APPROVAL-005",
                self.owner_secret,
            )
        with self.assertRaisesRegex(EconomyError, "Insufficient unreserved"):
            self.economy.create_development_reward_contract(
                another["work_item_id"],
                "AGENT-001",
                "AGENT-001-SRT",
                "DEV-BUDGET",
                999999,
                "Owner verifies the feature and its tests against the agreed criteria.",
                "OWNER-REWARD-APPROVAL-006",
                self.owner_secret,
            )

    def test_reward_reservation_prevents_budget_from_being_spent_twice(self):
        company, work_item_id, contract = self._prepare_reward_work_item(
            reward_amount=2500,
            budget_amount=3000,
        )
        report = self.economy.report()
        reserved = report["reserved_funds_by_budget"][0]
        self.assertEqual(reserved["budget_account_id"], "DEV-BUDGET")
        self.assertEqual(reserved["reserved_minor"], 2500)
        self.assertEqual(reserved["available_minor"], 500)
        with self.assertRaisesRegex(EconomyError, "reserved budget funds"):
            self.economy.transfer(
                "DEV-BUDGET",
                "RESERVE-001",
                501,
                "OWNER",
                "OP-SPEND-RESERVED-001",
                "TEST-SPEND-RESERVED",
                owner_secret=self.owner_secret,
            )

    def test_accepted_contracted_work_item_is_paid_once_from_funded_budget(self):
        company, work_item_id, contract = self._prepare_reward_work_item(
            reward_amount=2000,
            budget_amount=3000,
        )
        self._complete_reward_task(company, work_item_id)
        with self.assertRaisesRegex(SimulationError, "Owner authorization secret is required"):
            company.review_work_item(work_item_id, "ACCEPTED")
        reviewed = company.review_work_item(
            work_item_id,
            "ACCEPTED",
            reviewer_id="OWNER",
            owner_secret=self.owner_secret,
        )
        self.assertEqual(reviewed["status"], "ACCEPTED")
        self.assertTrue(reviewed["development_reward"]["paid"])
        self.assertEqual(reviewed["development_reward"]["status"], "PAID")
        report = self.economy.report()
        balances = {item["account_id"]: item["balance_minor"] for item in report["accounts"]}
        self.assertEqual(balances["AGENT-001-SRT"], 2000)
        self.assertEqual(balances["DEV-BUDGET"], 1000)
        self.assertEqual(report["development_reward_contracts"][0]["status"], "PAID")
        self.assertEqual(report["transactions"][-1]["transaction_type"], "DEVELOPMENT_REWARD")
        self.assertEqual(report["transactions"][-1]["reference"], work_item_id)

        repeated = self.economy.pay_development_reward(work_item_id, self.owner_secret)
        self.assertTrue(repeated["paid"])
        self.assertTrue(repeated["idempotent_replay"])
        report_after = self.economy.report()
        balances_after = {item["account_id"]: item["balance_minor"] for item in report_after["accounts"]}
        self.assertEqual(balances_after, balances)
        self.assertTrue(self.engine.audit()["ok"])

    def test_reward_cannot_be_paid_before_owner_acceptance(self):
        company, work_item_id, contract = self._prepare_reward_work_item()
        with self.assertRaisesRegex(EconomyError, "only after the work item is accepted"):
            self.economy.pay_development_reward(work_item_id, self.owner_secret)
        self.assertEqual(self.economy.report()["development_reward_contracts"][0]["status"], "CONTRACT_APPROVED")

    def test_only_owner_can_accept_contracted_work_item(self):
        company, work_item_id, contract = self._prepare_reward_work_item()
        self._complete_reward_task(company, work_item_id)
        with self.assertRaisesRegex(SimulationError, "Only OWNER may accept"):
            company.review_work_item(
                work_item_id,
                "ACCEPTED",
                reviewer_id="AGENT-001",
                owner_secret=self.owner_secret,
            )
        self.assertEqual(company._get_work_item(work_item_id)["status"], "SUBMITTED_FOR_REVIEW")

    def test_reward_payment_replays_with_balances_and_contract_status(self):
        company, work_item_id, contract = self._prepare_reward_work_item(777, 2000)
        self._complete_reward_task(company, work_item_id)
        company.review_work_item(
            work_item_id,
            "ACCEPTED",
            reviewer_id="OWNER",
            owner_secret=self.owner_secret,
        )
        replayed = SimulationEngine(self.root, self.database, sandbox=True)
        reward_report = EconomySimulator(replayed).report()
        balances = {item["account_id"]: item["balance_minor"] for item in reward_report["accounts"]}
        self.assertEqual(balances["AGENT-001-SRT"], 777)
        self.assertEqual(balances["DEV-BUDGET"], 1223)
        self.assertEqual(reward_report["development_reward_contracts"][0]["status"], "PAID")
        self.assertTrue(replayed.audit()["ok"])

    def test_accepted_reward_waits_for_funds_then_can_be_retried(self):
        company, work_item_id, contract = self._prepare_reward_work_item(
            reward_amount=2000,
            budget_amount=3000,
        )
        self.economy.open_account(
            "OTHER-ORG-ASSET", "ORGANIZATION", "ACME-001", "OWNER"
        )
        external_tx = {
            "transaction_id": "TXN-00000003",
            "operation_id": "OP-EXTERNAL-OVERRIDE-001",
            "actor_id": "OWNER",
            "timestamp": "2026-01-01T00:00:00.000002Z",
            "transaction_type": "INTERNAL_TRANSFER",
            "status": "POSTED",
            "reference": "TEST-EXTERNAL-OVERRIDE",
            "description": "Test fixture simulating an out-of-band budget debit.",
            "reverses_transaction_id": "",
        }
        external_entries = [
            {
                "entry_id": "ENT-00000005",
                "transaction_id": external_tx["transaction_id"],
                "account_id": "DEV-BUDGET",
                "side": "CREDIT",
                "amount_minor": "2500",
            },
            {
                "entry_id": "ENT-00000006",
                "transaction_id": external_tx["transaction_id"],
                "account_id": "OTHER-ORG-ASSET",
                "side": "DEBIT",
                "amount_minor": "2500",
            },
        ]
        external_payload = {"transaction": external_tx, "entries": external_entries}
        external_payload["owner_signature"] = self.economy._sign_owner_payload(
            "economy.transaction_posted",
            external_payload,
            self.owner_secret,
        )
        self.engine.record_domain_event(
            "economy.transaction_posted",
            external_payload,
            occurred_at=external_tx["timestamp"],
        )
        self._complete_reward_task(company, work_item_id)
        reviewed = company.review_work_item(
            work_item_id,
            "ACCEPTED",
            reviewer_id="OWNER",
            owner_secret=self.owner_secret,
        )
        self.assertEqual(
            reviewed["development_reward"]["status"],
            "ACCEPTED_AWAITING_FUNDS",
        )
        report = self.economy.report()
        self.assertEqual(report["development_reward_contracts"][0]["status"], "ACCEPTED_AWAITING_FUNDS")
        budget_row = next(item for item in report["accounts"] if item["account_id"] == "DEV-BUDGET")
        self.assertEqual(budget_row["balance_minor"], 500)

        self.economy.transfer(
            "RESERVE-001",
            "DEV-BUDGET",
            1500,
            "OWNER",
            "OP-RESTORE-DEV-BUDGET-001",
            "TEST-RESTORE-DEV-BUDGET",
            owner_secret=self.owner_secret,
        )
        paid = self.economy.pay_development_reward(work_item_id, self.owner_secret)
        self.assertTrue(paid["paid"])
        final_report = self.economy.report()
        self.assertEqual(final_report["development_reward_contracts"][0]["status"], "PAID")
        balances = {item["account_id"]: item["balance_minor"] for item in final_report["accounts"]}
        self.assertEqual(balances["AGENT-001-SRT"], 2000)


    def test_reward_contract_blocks_reassignment_and_work_cancellation(self):
        company, work_item_id, contract = self._prepare_reward_work_item()
        with self.assertRaisesRegex(SimulationError, "cannot be reassigned"):
            company.assign_work_item(work_item_id, "AGENT-002")
        with self.assertRaisesRegex(SimulationError, "Cancel the unpaid development reward contract"):
            company.cancel_work_item(work_item_id, "Cancel this task.")
        self.assertEqual(company._get_work_item(work_item_id)["assignee_id"], "AGENT-001")

    def test_cancelling_reward_contract_releases_reserved_funds_and_allows_reassignment(self):
        company, work_item_id, contract = self._prepare_reward_work_item(
            reward_amount=2500,
            budget_amount=3000,
        )
        self.engine.create_entity("agent-AGENT-002", "person", {
            "agent_id": "AGENT-002",
            "runtime_status": "verified",
        }, status="REGISTERED")
        self.engine.create_entity("employment-ACME-001-AGENT-002", "employment", {
            "employee_id": "AGENT-002",
            "employment_status": "active_working_assignment",
            "department": "Technical",
            "role": "Programmer",
        }, status="active_working_assignment")
        cancelled = self.economy.cancel_development_reward_contract(
            work_item_id,
            self.owner_secret,
            "The work item is no longer required.",
        )
        self.assertTrue(cancelled["cancelled"])
        self.assertEqual(cancelled["status"], "CANCELLED")
        report = self.economy.report()
        self.assertEqual(report["reserved_funds_by_budget"], [])
        self.assertEqual(report["development_reward_contracts"][0]["status"], "CANCELLED")

        repeated = self.economy.cancel_development_reward_contract(
            work_item_id,
            self.owner_secret,
            "The work item is no longer required.",
        )
        self.assertTrue(repeated["idempotent_replay"])
        reassigned = company.assign_work_item(work_item_id, "AGENT-002")
        self.assertEqual(reassigned["assignee_id"], "AGENT-002")
        cancelled_task = company.cancel_work_item(
            work_item_id,
            "The contracted development task was cancelled.",
        )
        self.assertEqual(cancelled_task["status"], "CANCELLED")
        with self.assertRaisesRegex(EconomyError, "cancelled development reward contract cannot be paid"):
            self.economy.pay_development_reward(work_item_id, self.owner_secret)

    def test_accepted_reward_contract_cannot_be_cancelled(self):
        company, work_item_id, contract = self._prepare_reward_work_item()
        self._complete_reward_task(company, work_item_id)
        company.review_work_item(
            work_item_id,
            "ACCEPTED",
            reviewer_id="OWNER",
            owner_secret=self.owner_secret,
        )
        with self.assertRaisesRegex(EconomyError, "cannot be cancelled"):
            self.economy.cancel_development_reward_contract(
                work_item_id,
                self.owner_secret,
                "This should not cancel an owed reward.",
            )


    def test_direct_unsigned_transfer_event_is_rejected(self):
        self.economy.open_account("SOURCE-UNSIGNED", "AGENT", "AGENT-001", "OWNER")
        self.economy.open_account("DEST-UNSIGNED", "AGENT", "AGENT-002", "OWNER")
        transaction = {
            "transaction_id": "TXN-UNSIGNED-001",
            "operation_id": "OP-UNSIGNED-001",
            "actor_id": "OWNER",
            "timestamp": "2026-01-01T00:00:00.000000Z",
            "transaction_type": "INTERNAL_TRANSFER",
            "status": "POSTED",
            "reference": "FORGED-TRANSFER",
            "description": "Unsigned forged transfer.",
            "reverses_transaction_id": "",
        }
        entries = [
            {
                "entry_id": "ENT-UNSIGNED-001",
                "transaction_id": transaction["transaction_id"],
                "account_id": "SOURCE-UNSIGNED",
                "side": "CREDIT",
                "amount_minor": "1",
            },
            {
                "entry_id": "ENT-UNSIGNED-002",
                "transaction_id": transaction["transaction_id"],
                "account_id": "DEST-UNSIGNED",
                "side": "DEBIT",
                "amount_minor": "1",
            },
        ]
        self.engine.record_domain_event(
            "economy.transaction_posted",
            {"transaction": transaction, "entries": entries},
        )
        with self.assertRaisesRegex(EconomyError, "missing or invalid local owner HMAC signature"):
            EconomySimulator(self.engine)

    def test_tampering_with_signed_transfer_payload_invalidates_owner_hmac(self):
        self.economy.open_account("SOURCE-TAMPER", "AGENT", "AGENT-001", "OWNER")
        self.economy.open_account("DEST-TAMPER", "AGENT", "AGENT-002", "OWNER")
        transaction = {
            "transaction_id": "TXN-TAMPER-001",
            "operation_id": "OP-TAMPER-001",
            "actor_id": "OWNER",
            "timestamp": "2026-01-01T00:00:00.000001Z",
            "transaction_type": "INTERNAL_TRANSFER",
            "status": "POSTED",
            "reference": "SIGNED-THEN-TAMPERED",
            "description": "Tamper test.",
            "reverses_transaction_id": "",
        }
        entries = [
            {
                "entry_id": "ENT-TAMPER-001",
                "transaction_id": transaction["transaction_id"],
                "account_id": "SOURCE-TAMPER",
                "side": "CREDIT",
                "amount_minor": "1",
            },
            {
                "entry_id": "ENT-TAMPER-002",
                "transaction_id": transaction["transaction_id"],
                "account_id": "DEST-TAMPER",
                "side": "DEBIT",
                "amount_minor": "1",
            },
        ]
        payload = {"transaction": transaction, "entries": entries}
        payload["owner_signature"] = self.economy._sign_owner_payload(
            "economy.transaction_posted",
            payload,
            self.owner_secret,
        )
        payload["entries"][1]["amount_minor"] = "2"
        self.engine.record_domain_event(
            "economy.transaction_posted",
            payload,
            occurred_at=transaction["timestamp"],
        )
        with self.assertRaisesRegex(EconomyError, "HMAC signature verification failed"):
            EconomySimulator(self.engine)

    def test_unsigned_issuance_approval_event_is_rejected(self):
        proposal = self._prepare_issuance(250)
        request = proposal["request"]
        approval = {
            "request_id": request["request_id"],
            "approver_id": "OWNER",
            "request_event_id": proposal["request_event_id"],
            "beneficiary_account_id": request["beneficiary_account_id"],
            "amount_minor": request["amount_minor"],
            "purpose": request["purpose"],
            "justification": request["justification"],
            "reference": request["reference"],
            "approval_reference": "FORGED-APPROVAL-001",
            "owner_confirmation": proposal["owner_approval_phrase"],
        }
        self.engine.record_domain_event(
            "economy.issuance_approved",
            {"approval": approval},
        )
        with self.assertRaisesRegex(EconomyError, "missing or invalid local owner HMAC signature"):
            EconomySimulator(self.engine)

    def test_unsigned_reward_contract_approval_event_is_rejected(self):
        self.engine.record_domain_event(
            "economy.development_reward_contract_approved",
            {"contract": {}},
        )
        with self.assertRaisesRegex(EconomyError, "missing or invalid local owner HMAC signature"):
            EconomySimulator(self.engine)

    def test_unsigned_owner_acceptance_of_paid_work_item_is_rejected(self):
        company, work_item_id, contract = self._prepare_reward_work_item()
        self.engine.record_domain_event(
            "company.work_item_reviewed",
            {
                "work_item_id": work_item_id,
                "decision": "ACCEPTED",
                "feedback": "",
                "reviewer_id": "OWNER",
            },
        )
        with self.assertRaisesRegex(EconomyError, "missing or invalid local owner HMAC signature"):
            EconomySimulator(self.engine)


    def test_priced_customer_order_freezes_price_and_settles_with_atomic_delivery(self):
        company, product_id, price = self._prepare_priced_market(1000)
        order = company.create_customer_order(
            "ACME-001",
            product_id,
            2,
            "Buyer One",
            buyer_account_id="BUYER-001",
        )
        self.assertEqual(order["unit_price_minor"], 250)
        self.assertEqual(order["total_price_minor"], 500)
        self.assertEqual(order["currency"], "SRT")
        self.assertEqual(order["seller_account_id"], "ACME-SELLER")

        self.economy.set_product_price(
            product_id,
            "ACME-SELLER",
            400,
            "PRICE-APPROVAL-002",
            self.owner_secret,
        )
        frozen = company._get_customer_order(order["order_id"])
        self.assertEqual(frozen["unit_price_minor"], 250)
        self.assertEqual(frozen["total_price_minor"], 500)

        company.accept_customer_order(order["order_id"])
        before = self.economy.report()
        before_balances = {
            item["account_id"]: item["balance_minor"] for item in before["accounts"]
        }
        with self.assertRaisesRegex(SimulationError, "Owner authorization secret is required"):
            company.deliver_customer_order(order["order_id"])
        self.assertEqual(company._get_customer_order(order["order_id"])["status"], "ACCEPTED")
        self.assertEqual(
            {item["account_id"]: item["balance_minor"] for item in self.economy.report()["accounts"]},
            before_balances,
        )

        delivered = company.deliver_customer_order(
            order["order_id"],
            delivery_note="Shipment handed to buyer.",
            owner_secret=self.owner_secret,
        )
        self.assertEqual(delivered["status"], "DELIVERED")
        self.assertEqual(delivered["settlement"]["total_price_minor"], 500)
        report = self.economy.report()
        balances = {item["account_id"]: item["balance_minor"] for item in report["accounts"]}
        self.assertEqual(balances["BUYER-001"], 500)
        self.assertEqual(balances["ACME-SELLER"], 500)
        self.assertEqual(report["market_sales_count"], 1)
        self.assertEqual(report["market_sales_total_minor"], 500)
        seller_statement = CompanyFinanceSimulator(self.engine).report("ACME-001")["organization"]
        self.assertEqual(
            seller_statement["income_statement"]["recorded_revenue_minor"],
            500,
        )
        self.assertTrue(
            seller_statement["ledger_reconciliation"]["accounting_identity_balanced"]
        )
        self.assertTrue(delivered["seller_revenue_account_id"])
        self.assertTrue(delivered["buyer_expense_account_id"])
        settled_sale = next(
            item for item in report["market_sales"]
            if item["order_id"] == order["order_id"]
        )
        sale_entries = [
            entry for entry in self.economy._load_snapshot()[2]
            if entry["transaction_id"] == settled_sale["transaction_id"]
        ]
        self.assertEqual(len(sale_entries), 4)
        self.assertEqual(
            sum(int(entry["amount_minor"]) for entry in sale_entries if entry["side"] == "DEBIT"),
            1000,
        )
        self.assertEqual(
            sum(int(entry["amount_minor"]) for entry in sale_entries if entry["side"] == "CREDIT"),
            1000,
        )
        self.assertEqual(report["transactions"][-1]["transaction_type"], "INTERNAL_TRANSFER")
        self.assertEqual(report["transactions"][-1]["reference"], order["order_id"])
        product = company._get_product(product_id)
        self.assertEqual(product["stock_quantity"], 2)
        self.assertEqual(product["stock_reserved"], 0)

        replayed = SimulationEngine(self.root, self.database, sandbox=True)
        replay_company = CompanySimulator(replayed)
        replay_economy = EconomySimulator(replayed)
        self.assertEqual(
            replay_company._get_customer_order(order["order_id"])["status"],
            "DELIVERED",
        )
        replay_report = replay_economy.report()
        replay_balances = {
            item["account_id"]: item["balance_minor"] for item in replay_report["accounts"]
        }
        self.assertEqual(replay_balances, balances)
        self.assertEqual(replay_report["market_sales_count"], 1)
        self.assertTrue(replayed.audit()["ok"])

    def test_priced_order_with_insufficient_buyer_funds_does_not_deliver_or_charge(self):
        company, product_id, price = self._prepare_priced_market(100)
        order = company.create_customer_order(
            "ACME-001",
            product_id,
            1,
            "Buyer One",
            buyer_account_id="BUYER-001",
        )
        company.accept_customer_order(order["order_id"])
        before_sequence = self.engine.state["sequence"]
        with self.assertRaisesRegex(SimulationError, "Customer lacks available SRT funds"):
            company.deliver_customer_order(
                order["order_id"],
                owner_secret=self.owner_secret,
            )
        self.assertEqual(self.engine.state["sequence"], before_sequence)
        self.assertEqual(company._get_customer_order(order["order_id"])["status"], "ACCEPTED")
        report = self.economy.report()
        balances = {item["account_id"]: item["balance_minor"] for item in report["accounts"]}
        self.assertEqual(balances["BUYER-001"], 100)
        self.assertEqual(balances["ACME-SELLER"], 0)
        self.assertEqual(report["market_sales_count"], 0)
        product = company._get_product(product_id)
        self.assertEqual(product["stock_quantity"], 4)
        self.assertEqual(product["stock_reserved"], 1)

    def test_priced_order_cancellation_releases_stock_without_creating_sale(self):
        company, product_id, price = self._prepare_priced_market(1000)
        order = company.create_customer_order(
            "ACME-001",
            product_id,
            2,
            "Buyer One",
            buyer_account_id="BUYER-001",
        )
        company.accept_customer_order(order["order_id"])
        company.cancel_customer_order(
            order["order_id"],
            "Buyer cancelled the priced order.",
        )
        report = self.economy.report()
        self.assertEqual(report["market_sales_count"], 0)
        product = company._get_product(product_id)
        self.assertEqual(product["stock_quantity"], 4)
        self.assertEqual(product["stock_reserved"], 0)
        self.assertEqual(company._get_customer_order(order["order_id"])["status"], "CANCELLED")

    def test_unsigned_sale_settlement_event_is_rejected(self):
        company, product_id, price = self._prepare_priced_market(1000)
        order = company.create_customer_order(
            "ACME-001",
            product_id,
            1,
            "Buyer One",
            buyer_account_id="BUYER-001",
        )
        company.accept_customer_order(order["order_id"])
        forged = {
            "settlement": {
                "order_id": order["order_id"],
                "product_id": product_id,
                "organization_id": "ACME-001",
                "buyer_account_id": "BUYER-001",
                "buyer_owner_type": "AGENT",
                "buyer_owner_id": "BUYER-001",
                "seller_account_id": "ACME-SELLER",
                "quantity": 1,
                "unit_price_minor": 250,
                "total_price_minor": 250,
                "currency": "SRT",
            },
            "transaction": {
                "transaction_id": "TXN-FORGED-SALE-001",
                "operation_id": "SALE-FORGED-SALE-001",
                "actor_id": "OWNER",
                "timestamp": "2026-01-01T00:00:00.000001Z",
                "transaction_type": "INTERNAL_TRANSFER",
                "status": "POSTED",
                "reference": order["order_id"],
                "description": f"Customer sale settlement for {order['order_id']}",
                "reverses_transaction_id": "",
            },
            "entries": [
                {
                    "entry_id": "ENT-FORGED-SALE-001",
                    "transaction_id": "TXN-FORGED-SALE-001",
                    "account_id": "BUYER-001",
                    "side": "CREDIT",
                    "amount_minor": "250",
                },
                {
                    "entry_id": "ENT-FORGED-SALE-002",
                    "transaction_id": "TXN-FORGED-SALE-001",
                    "account_id": "ACME-SELLER",
                    "side": "DEBIT",
                    "amount_minor": "250",
                },
            ],
        }
        self.engine.record_domain_event(
            "company.customer_order_settled",
            forged,
            occurred_at="2026-01-01T00:00:00.000001Z",
        )
        with self.assertRaisesRegex(EconomyError, "missing or invalid local owner HMAC signature"):
            EconomySimulator(self.engine)


    def _prepare_intercompany_market(self, buyer_funding_minor=1000):
        company, product_id, price = self._prepare_priced_market(0)
        self.economy.open_account(
            "BUYER-ORG-SRT", "ORGANIZATION", "BUYER-ORG-001", "OWNER"
        )
        if buyer_funding_minor:
            self.economy.transfer(
                "RESERVE-001",
                "BUYER-ORG-SRT",
                buyer_funding_minor,
                "OWNER",
                "OP-FUND-BUYER-ORG-001",
                "TEST-FUND-BUYER-ORG-001",
                owner_secret=self.owner_secret,
            )
        self.engine.create_entity("org-BUYER-ORG-001", "organization", {
            "organization_id": "BUYER-ORG-001",
            "name": "Buyer Corporation",
            "type": "CORPORATION",
            "status": "EXISTING",
            "agents_enabled": "true",
            "financial_operations_enabled": "false",
        }, status="EXISTING")
        warehouse = LogisticsSimulator(self.engine).create_warehouse(
            "BUYER-ORG-001",
            "Receiving warehouse",
            "Buyer logistics hub",
        )
        trade = IntercompanySimulator(self.engine)
        return trade, company, product_id, warehouse

    def test_intercompany_shipment_settles_srt_only_on_signed_delivery(self):
        trade, company, product_id, warehouse = self._prepare_intercompany_market(1000)
        order = trade.create_order(
            "BUYER-ORG-001",
            "ACME-001",
            product_id,
            2,
            buyer_account_id="BUYER-ORG-SRT",
        )
        self.assertEqual(order["status"], "REQUESTED")
        self.assertEqual(order["unit_price_minor"], 250)
        self.assertEqual(order["total_price_minor"], 500)
        self.assertEqual(self.economy.report()["market_sales_count"], 0)

        accepted = trade.accept_order(order["order_id"])
        self.assertEqual(accepted["status"], "ACCEPTED")
        self.assertEqual(self.economy.report()["market_sales_count"], 0)

        shipment = trade.create_shipment(order["order_id"])
        dispatched = trade.dispatch_shipment(shipment["shipment_id"])
        self.assertEqual(dispatched["status"], "IN_TRANSIT")
        before_report = self.economy.report()
        before_balances = {
            item["account_id"]: item["balance_minor"]
            for item in before_report["accounts"]
        }

        delivered = trade.deliver_shipment(
            shipment["shipment_id"],
            note="Physical goods arrived at buyer warehouse.",
            owner_secret=self.owner_secret,
        )
        self.assertEqual(delivered["status"], "DELIVERED")

        after_report = self.economy.report()
        balances = {
            item["account_id"]: item["balance_minor"]
            for item in after_report["accounts"]
        }
        self.assertEqual(
            before_balances["BUYER-ORG-SRT"] - balances["BUYER-ORG-SRT"],
            500,
        )
        self.assertEqual(balances["ACME-SELLER"], 500)
        self.assertEqual(after_report["market_sales_count"], 1)
        self.assertEqual(after_report["market_sales_total_minor"], 500)
        self.assertEqual(after_report["market_sales"][0]["sale_channel"], "INTERCOMPANY")
        self.assertEqual(
            after_report["market_sales"][0]["buyer_organization_id"],
            "BUYER-ORG-001",
        )
        company_statements = {
            item["organization_id"]: item
            for item in CompanyFinanceSimulator(self.engine).report()["organizations"]
        }
        self.assertEqual(
            company_statements["ACME-001"]["income_statement"]["recorded_revenue_minor"],
            500,
        )
        self.assertEqual(
            company_statements["BUYER-ORG-001"]["income_statement"]["recorded_expenses_minor"],
            500,
        )

        self.assertEqual(
            trade._get_order(order["order_id"])["status"],
            "DELIVERED",
        )
        replayed = SimulationEngine(self.root, self.database, sandbox=True)
        replay_trade = IntercompanySimulator(replayed)
        replay_economy = EconomySimulator(replayed)
        self.assertEqual(
            replay_trade._get_shipment(shipment["shipment_id"])["status"],
            "DELIVERED",
        )
        self.assertEqual(replay_economy.report()["market_sales_count"], 1)
        self.assertTrue(replayed.audit()["ok"])

    def test_intercompany_shipment_without_buyer_funds_stays_in_transit_and_unpaid(self):
        trade, company, product_id, warehouse = self._prepare_intercompany_market(100)
        order = trade.create_order(
            "BUYER-ORG-001",
            "ACME-001",
            product_id,
            1,
            buyer_account_id="BUYER-ORG-SRT",
        )
        trade.accept_order(order["order_id"])
        shipment = trade.create_shipment(order["order_id"])
        trade.dispatch_shipment(shipment["shipment_id"])

        before_report = self.economy.report()
        before_balances = {
            item["account_id"]: item["balance_minor"]
            for item in before_report["accounts"]
        }
        before_sequence = self.engine.state["sequence"]
        with self.assertRaisesRegex(SimulationError, "Customer lacks available SRT funds"):
            trade.deliver_shipment(
                shipment["shipment_id"],
                owner_secret=self.owner_secret,
            )

        self.assertEqual(self.engine.state["sequence"], before_sequence)
        self.assertEqual(
            trade._get_shipment(shipment["shipment_id"])["status"],
            "IN_TRANSIT",
        )
        self.assertEqual(
            trade._get_order(order["order_id"])["status"],
            "ACCEPTED",
        )
        self.assertEqual(
            company._get_customer_order(order["supplier_order_id"])["status"],
            "ACCEPTED",
        )
        report = self.economy.report()
        after_balances = {
            item["account_id"]: item["balance_minor"]
            for item in report["accounts"]
        }
        self.assertEqual(after_balances, before_balances)
        self.assertEqual(report["market_sales_count"], 0)
        product = company._get_product(product_id)
        self.assertEqual(product["stock_quantity"], 4)
        self.assertEqual(product["stock_reserved"], 1)
        self.assertTrue(self.engine.audit()["ok"])


    def _prepare_carrier_intercompany_order(self, buyer_funding_minor=1000):
        trade, company, product_id, buyer_warehouse = self._prepare_intercompany_market(
            buyer_funding_minor
        )
        logistics = LogisticsSimulator(self.engine)
        supplier_warehouse = logistics.create_warehouse(
            "ACME-001",
            "Supplier shipping warehouse",
            "Warsaw supplier hub",
        )
        logistics.initialize_stock(
            supplier_warehouse["warehouse_id"],
            product_id,
            4,
        )
        order = trade.create_order(
            "BUYER-ORG-001",
            "ACME-001",
            product_id,
            2,
            buyer_account_id="BUYER-ORG-SRT",
        )
        trade.accept_order(order["order_id"])
        trade_shipment = trade.create_shipment(order["order_id"])
        transport = TransportSimulator(self.engine)
        carrier = transport.create_carrier(
            "BUYER-ORG-001",
            "Buyer logistics carrier",
        )
        vehicle = transport.create_vehicle(
            carrier["carrier_id"],
            "Delivery truck",
            "TRUCK",
            10,
        )
        route = transport.create_route(
            carrier["carrier_id"],
            "Warsaw supplier hub",
            "Buyer logistics hub",
            300,
            2,
        )
        freight = transport.create_intercompany_freight_shipment(
            trade_shipment["shipment_id"],
            carrier["carrier_id"],
            vehicle["vehicle_id"],
            route["route_id"],
        )
        return trade, company, transport, order, trade_shipment, freight

    def test_external_carrier_arrival_settles_srt_atomically_and_replays(self):
        trade, company, transport, order, trade_shipment, freight = (
            self._prepare_carrier_intercompany_order(1000)
        )
        transport.dispatch_shipment(freight["shipment_id"])
        self.engine.advance_time(hours=2)

        before = self.economy.report()
        before_balances = {
            item["account_id"]: item["balance_minor"] for item in before["accounts"]
        }
        with self.assertRaisesRegex(SimulationError, "Owner authorization secret is required"):
            transport.arrive_shipment(freight["shipment_id"])
        self.assertEqual(
            transport._shipment(freight["shipment_id"])["status"],
            "IN_TRANSIT",
        )
        self.assertEqual(
            {item["account_id"]: item["balance_minor"] for item in self.economy.report()["accounts"]},
            before_balances,
        )

        arrived = transport.arrive_shipment(
            freight["shipment_id"],
            note="Carrier confirmed full delivery at buyer warehouse.",
            owner_secret=self.owner_secret,
        )
        self.assertEqual(arrived["status"], "DELIVERED")
        report = self.economy.report()
        balances = {
            item["account_id"]: item["balance_minor"] for item in report["accounts"]
        }
        self.assertEqual(balances["BUYER-ORG-SRT"], 500)
        self.assertEqual(balances["ACME-SELLER"], 500)
        self.assertEqual(report["market_sales_count"], 1)
        self.assertEqual(report["market_sales"][0]["sale_channel"], "INTERCOMPANY")
        self.assertEqual(report["market_sales"][0]["total_price_minor"], 500)

        self.assertEqual(
            trade._get_order(order["order_id"])["status"],
            "DELIVERED",
        )
        self.assertEqual(
            company._get_customer_order(order["supplier_order_id"])["payment_status"],
            "SETTLED",
        )
        replayed = SimulationEngine(self.root, self.database, sandbox=True)
        replay_transport = TransportSimulator(replayed)
        replay_trade = IntercompanySimulator(replayed)
        replay_economy = EconomySimulator(replayed)
        self.assertEqual(
            replay_transport._shipment(freight["shipment_id"])["status"],
            "DELIVERED",
        )
        self.assertEqual(
            replay_trade._get_order(order["order_id"])["status"],
            "DELIVERED",
        )
        self.assertEqual(replay_economy.report()["market_sales_count"], 1)
        self.assertTrue(replayed.audit()["ok"])

    def test_external_carrier_damage_holds_intercompany_payment_without_overcharging(self):
        trade, company, transport, order, trade_shipment, freight = (
            self._prepare_carrier_intercompany_order(1000)
        )
        transport.dispatch_shipment(freight["shipment_id"])
        self.engine.advance_time(hours=2)
        transport.report_incident(
            freight["shipment_id"],
            damaged_quantity=1,
            lost_quantity=0,
            note="One unit arrived damaged and requires a carrier claim.",
        )
        before = self.economy.report()
        before_balances = {
            item["account_id"]: item["balance_minor"] for item in before["accounts"]
        }

        arrived = transport.arrive_shipment(freight["shipment_id"])
        self.assertEqual(arrived["status"], "DELIVERED_WITH_ISSUE")
        self.assertEqual(
            trade._get_order(order["order_id"])["status"],
            "DELIVERED_WITH_ISSUE",
        )
        supplier_order = company._get_customer_order(order["supplier_order_id"])
        self.assertEqual(supplier_order["status"], "DELIVERED_WITH_ISSUE")
        self.assertEqual(supplier_order["payment_status"], "HELD_FREIGHT_ISSUE")
        after = self.economy.report()
        after_balances = {
            item["account_id"]: item["balance_minor"] for item in after["accounts"]
        }
        self.assertEqual(after_balances, before_balances)
        self.assertEqual(after["market_sales_count"], 0)

        replayed = SimulationEngine(self.root, self.database, sandbox=True)
        replay_trade = IntercompanySimulator(replayed)
        replay_company = CompanySimulator(replayed)
        replay_economy = EconomySimulator(replayed)
        self.assertEqual(
            replay_trade._get_order(order["order_id"])["status"],
            "DELIVERED_WITH_ISSUE",
        )
        replayed_supplier_order = replay_company._get_customer_order(order["supplier_order_id"])
        self.assertEqual(replayed_supplier_order["payment_status"], "HELD_FREIGHT_ISSUE")
        self.assertEqual(replay_economy.report()["market_sales_count"], 0)
        self.assertTrue(replayed.audit()["ok"])


    def test_external_carrier_arrival_with_insufficient_funds_is_atomic(self):
        trade, company, transport, order, trade_shipment, freight = (
            self._prepare_carrier_intercompany_order(100)
        )
        transport.dispatch_shipment(freight["shipment_id"])
        self.engine.advance_time(hours=2)
        before_sequence = self.engine.state["sequence"]
        before_balances = {
            item["account_id"]: item["balance_minor"]
            for item in self.economy.report()["accounts"]
        }

        with self.assertRaisesRegex(SimulationError, "Customer lacks available SRT funds"):
            transport.arrive_shipment(
                freight["shipment_id"],
                owner_secret=self.owner_secret,
            )

        self.assertEqual(self.engine.state["sequence"], before_sequence)
        self.assertEqual(
            transport._shipment(freight["shipment_id"])["status"],
            "IN_TRANSIT",
        )
        self.assertEqual(
            trade._get_order(order["order_id"])["status"],
            "ACCEPTED",
        )
        after_report = self.economy.report()
        after_balances = {
            item["account_id"]: item["balance_minor"]
            for item in after_report["accounts"]
        }
        self.assertEqual(after_balances, before_balances)
        self.assertEqual(after_report["market_sales_count"], 0)
        self.assertTrue(self.engine.audit()["ok"])


    def _create_active_law(self, prefix, category, bill_title, bill_text):
        politics = PoliticsSimulator(self.engine)
        opening = self.engine.simulation_time
        closing = opening + timedelta(days=1)
        party_id = f"{prefix}-PARTY-001"
        election_id = f"{prefix}-ELECTION-001"
        candidate_id = f"{prefix}-CANDIDATE-001"
        parliament_id = f"{prefix}-PARLIAMENT-001"
        bill_id = f"{prefix}-BILL-001"
        law_id = f"LAW-{prefix}-001"
        politics.create_party(
            party_id,
            f"{prefix} Public Policy Group",
            "A political platform for transparent public budgets, accountable taxation and reliable services.",
            f"{prefix}-PARTY-APPROVAL-001",
            self.owner_secret,
        )
        politics.create_election(
            election_id,
            f"Sandbox {category} authority election",
            1,
            0,
            utc_iso(opening),
            utc_iso(closing),
            f"{prefix}-ELECTION-APPROVAL-001",
            self.owner_secret,
        )
        politics.register_candidate(
            election_id,
            candidate_id,
            party_id,
            f"{prefix} Public Finance Representative",
            "The candidate supports transparent public budgets, accountable administration and auditable public services.",
            self.owner_secret,
        )
        voter_token = politics.register_voter(
            election_id,
            f"{prefix}-LAW-VOTER-001",
            self.owner_secret,
        )["voter_token"]
        politics.open_election(election_id, self.owner_secret)
        politics.cast_ballot(election_id, voter_token, candidate_id)
        self.engine.advance_time(days=1)
        politics.close_election(election_id, self.owner_secret)
        politics.certify_election(election_id, self.owner_secret)

        parliament = ParliamentSimulator(self.engine)
        term_start = self.engine.simulation_time
        term_end = term_start + timedelta(days=3)
        parliament.create_parliament(
            parliament_id,
            election_id,
            utc_iso(term_start),
            utc_iso(term_end),
            self.owner_secret,
        )
        member_token = parliament.register_member_token(
            parliament_id,
            candidate_id,
            self.owner_secret,
        )["member_token"]
        parliament.introduce_bill(
            parliament_id,
            bill_id,
            bill_title,
            bill_text,
            category,
            member_token,
        )
        vote_closes = term_start + timedelta(days=1)
        parliament.open_bill_vote(
            bill_id,
            utc_iso(term_start),
            utc_iso(vote_closes),
            10000,
            5000,
            self.owner_secret,
        )
        parliament.cast_bill_vote(bill_id, member_token, "FOR")
        self.engine.advance_time(days=1)
        parliament.close_bill_vote(bill_id, self.owner_secret)
        parliament.certify_bill_vote(bill_id, self.owner_secret)
        law = LegislationSimulator(self.engine).promulgate_bill(
            bill_id,
            law_id,
            category,
            f"GAZETTE-{prefix}-001",
            utc_iso(self.engine.simulation_time),
            self.owner_secret,
        )
        self.assertEqual(law["status"], "ACTIVE")
        return law_id

    def _create_active_tax_law(self):
        return self._create_active_law(
            "TAX",
            "TAXATION",
            "Sales taxation authority act",
            "This act authorizes the simulated government to assess sales tax under a published rate and an auditable SRT ledger.",
        )

    def _create_active_public_finance_law(self):
        return self._create_active_law(
            "PUBLIC-FINANCE",
            "PUBLIC_FINANCE",
            "Public expenditure authority act",
            "This act establishes the legal authority for public budget commitments, procurement, contract acceptance, transparent expenditure and auditable SRT payments.",
        )

    def _create_sales_tax_policy(self, rate_bps=500):
        self.economy.open_account(
            "PUBLIC-TAX",
            "GOVERNMENT",
            "GOVERNMENT",
            "OWNER",
        )
        legal_basis_law_id = self._create_active_tax_law()
        return self.economy.set_sales_tax_policy(
            "SALES-TAX-001",
            rate_bps,
            "PUBLIC-TAX",
            legal_basis_law_id,
            "OWNER-SALES-TAX-APPROVAL-001",
            self.owner_secret,
        )

    def _complete_priced_sale(self, buyer_funding_minor=1000):
        company, product_id, price = self._prepare_priced_market(buyer_funding_minor)
        order = company.create_customer_order(
            "ACME-001",
            product_id,
            2,
            "Buyer One",
            buyer_account_id="BUYER-001",
        )
        company.accept_customer_order(order["order_id"])
        delivered = company.deliver_customer_order(
            order["order_id"],
            owner_secret=self.owner_secret,
            delivery_note="Sale delivered for tax tests.",
        )
        report = self.economy.report()
        sale = next(
            item for item in report["market_sales"]
            if item["order_id"] == order["order_id"]
        )
        return company, order, delivered, sale

    def test_sales_tax_is_assessed_and_collected_from_seller_to_public_treasury(self):
        policy = self._create_sales_tax_policy(500)
        self.assertTrue(policy["owner_approved"])
        self.assertEqual(policy["rate_bps"], 500)
        self.assertEqual(policy["rate_percent"], 5.0)

        # The sale is created only after the policy event.
        company, order, delivered, sale = self._complete_priced_sale(1000)
        report = self.economy.report()
        assessment = next(
            item for item in report["sales_tax_assessments"]
            if item["sale_event_id"] == sale["event_id"]
        )
        self.assertEqual(assessment["tax_base_minor"], 500)
        self.assertEqual(assessment["amount_minor"], 25)
        self.assertEqual(assessment["status"], "DUE")
        self.assertEqual(report["sales_tax_due_minor"], 25)
        self.assertEqual(report["sales_tax_collected_minor"], 0)

        balances = {item["account_id"]: item["balance_minor"] for item in report["accounts"]}
        self.assertEqual(balances["ACME-SELLER"], 500)
        self.assertEqual(balances["PUBLIC-TAX"], 0)

        collected = self.economy.collect_sales_tax(
            sale["event_id"],
            self.owner_secret,
        )
        self.assertTrue(collected["paid"])
        self.assertEqual(collected["amount_minor"], 25)
        report_after = self.economy.report()
        after_balances = {
            item["account_id"]: item["balance_minor"]
            for item in report_after["accounts"]
        }
        self.assertEqual(after_balances["ACME-SELLER"], 475)
        self.assertEqual(after_balances["PUBLIC-TAX"], 25)
        self.assertEqual(report_after["sales_tax_due_minor"], 0)
        self.assertEqual(report_after["sales_tax_collected_minor"], 25)
        self.assertEqual(report_after["sales_tax_assessments"][0]["status"], "PAID")
        self.assertEqual(report_after["transactions"][-1]["transaction_type"], "TAX")
        self.assertEqual(report_after["transactions"][-1]["reference"], sale["event_id"])

        repeated = self.economy.collect_sales_tax(
            sale["event_id"],
            self.owner_secret,
        )
        self.assertTrue(repeated["paid"])
        self.assertTrue(repeated["idempotent_replay"])
        self.assertEqual(
            self.economy.report()["sales_tax_collected_minor"],
            25,
        )

        replayed = SimulationEngine(self.root, self.database, sandbox=True)
        replay_report = EconomySimulator(replayed).report()
        replay_balances = {
            item["account_id"]: item["balance_minor"]
            for item in replay_report["accounts"]
        }
        self.assertEqual(replay_balances["ACME-SELLER"], 475)
        self.assertEqual(replay_balances["PUBLIC-TAX"], 25)
        self.assertEqual(replay_report["sales_tax_collected_minor"], 25)
        self.assertTrue(replayed.audit()["ok"])

    def test_sales_tax_policy_is_not_retroactive(self):
        company, order, delivered, sale = self._complete_priced_sale(1000)
        self._create_sales_tax_policy(500)
        report = self.economy.report()
        self.assertEqual(report["sales_tax_assessments"], [])
        self.assertEqual(report["sales_tax_due_minor"], 0)
        self.assertEqual(report["sales_tax_collected_minor"], 0)

    def test_sales_tax_collection_cannot_overdraw_seller_account(self):
        self._create_sales_tax_policy(500)
        company, order, delivered, sale = self._complete_priced_sale(1000)
        self.economy.open_account(
            "TAX-DRAIN-ACCOUNT",
            "SYSTEM",
            "TREASURY",
            "OWNER",
        )
        self.economy.transfer(
            "ACME-SELLER",
            "TAX-DRAIN-ACCOUNT",
            500,
            "OWNER",
            "OP-DRAIN-SELLER-001",
            "TEST-DRAIN-BEFORE-TAX",
            owner_secret=self.owner_secret,
        )
        before = self.engine.state["sequence"]
        with self.assertRaisesRegex(EconomyError, "Insufficient unreserved SRT funds for sales tax"):
            self.economy.collect_sales_tax(sale["event_id"], self.owner_secret)
        self.assertEqual(self.engine.state["sequence"], before)
        report = self.economy.report()
        self.assertEqual(report["sales_tax_due_minor"], 25)
        self.assertEqual(report["sales_tax_collected_minor"], 0)
        self.assertEqual(
            next(item for item in report["accounts"] if item["account_id"] == "PUBLIC-TAX")["balance_minor"],
            0,
        )

    def test_sales_tax_policy_requires_a_government_asset_account(self):
        self.economy.open_account(
            "NOT-GOVERNMENT",
            "ORGANIZATION",
            "ACME-001",
            "OWNER",
        )
        legal_basis_law_id = self._create_active_tax_law()
        with self.assertRaisesRegex(EconomyError, "ACTIVE GOVERNMENT SRT asset account"):
            self.economy.set_sales_tax_policy(
                "SALES-TAX-INVALID",
                500,
                "NOT-GOVERNMENT",
                legal_basis_law_id,
                "OWNER-SALES-TAX-INVALID",
                self.owner_secret,
            )
        self.assertEqual(self.economy.report()["sales_tax_policies"], [])

    def test_sales_tax_policy_requires_owner_authentication(self):
        self.economy.open_account(
            "PUBLIC-TAX",
            "GOVERNMENT",
            "GOVERNMENT",
            "OWNER",
        )
        with self.assertRaisesRegex(EconomyError, "Owner authorization failed"):
            self.economy.set_sales_tax_policy(
                "SALES-TAX-UNAUTHORIZED",
                500,
                "PUBLIC-TAX",
                "LAW-TAX-001",
                "OWNER-SALES-TAX-UNAUTHORIZED",
                "incorrect-owner-secret-for-tax",
            )
        self.assertEqual(self.economy.report()["sales_tax_policies"], [])





    def _prepare_bank_capital(self, investor_funding_minor=5000):
        self._seed_test_capital(10000)
        self.economy.open_account(
            "CAPITAL-BANK-CASH",
            "BANK",
            "CAPITAL-BANK-001",
            "OWNER",
        )
        self.economy.open_account(
            "CAPITAL-BANK-EQUITY",
            "BANK",
            "CAPITAL-BANK-001",
            "OWNER",
            account_type="EQUITY",
        )
        self.economy.open_account(
            "CAPITAL-INVESTOR-CASH",
            "ORGANIZATION",
            "CAPITAL-INVESTOR-ORG",
            "OWNER",
        )
        self.economy.open_account(
            "CAPITAL-INVESTMENT-ASSET",
            "ORGANIZATION",
            "CAPITAL-INVESTOR-ORG",
            "OWNER",
        )
        if investor_funding_minor:
            self.economy.transfer(
                "RESERVE-001",
                "CAPITAL-INVESTOR-CASH",
                investor_funding_minor,
                "OWNER",
                "OP-FUND-CAPITAL-INVESTOR-001",
                "TEST-FUND-CAPITAL-INVESTOR",
                owner_secret=self.owner_secret,
            )
        return self.economy.create_bank_capital_account(
            "BANK-CAPITAL-REL-001",
            "CAPITAL-BANK-001",
            "CAPITAL-BANK-CASH",
            "CAPITAL-BANK-EQUITY",
            "ORGANIZATION",
            "CAPITAL-INVESTOR-ORG",
            "CAPITAL-INVESTOR-CASH",
            "CAPITAL-INVESTMENT-ASSET",
            "BANK-CAPITAL-APPROVAL-001",
            self.owner_secret,
        )

    def _prepare_bank_deposit_account(self, bank_cash_minor=3000, customer_cash_minor=1000):
        self._seed_test_capital(10000)
        self.economy.open_account(
            "DEPOSIT-BANK-CASH",
            "BANK",
            "DEPOSIT-BANK-001",
            "OWNER",
        )
        self.economy.open_account(
            "DEPOSIT-BANK-LIABILITY",
            "BANK",
            "DEPOSIT-BANK-001",
            "OWNER",
            account_type="LIABILITY",
        )
        self.economy.open_account(
            "DEPOSIT-CUSTOMER-CASH",
            "AGENT",
            "DEPOSIT-CUSTOMER-001",
            "OWNER",
        )
        self.economy.open_account(
            "DEPOSIT-CUSTOMER-CLAIM",
            "AGENT",
            "DEPOSIT-CUSTOMER-001",
            "OWNER",
        )
        if bank_cash_minor:
            self.economy.transfer(
                "RESERVE-001",
                "DEPOSIT-BANK-CASH",
                bank_cash_minor,
                "OWNER",
                "OP-FUND-DEPOSIT-BANK-001",
                "TEST-FUND-DEPOSIT-BANK",
                owner_secret=self.owner_secret,
            )
        if customer_cash_minor:
            self.economy.transfer(
                "RESERVE-001",
                "DEPOSIT-CUSTOMER-CASH",
                customer_cash_minor,
                "OWNER",
                "OP-FUND-DEPOSIT-CUSTOMER-001",
                "TEST-FUND-DEPOSIT-CUSTOMER",
                owner_secret=self.owner_secret,
            )
        return self.economy.create_bank_deposit_account(
            "DEPOSIT-ACCOUNT-001",
            "DEPOSIT-BANK-001",
            "DEPOSIT-BANK-CASH",
            "DEPOSIT-BANK-LIABILITY",
            "AGENT",
            "DEPOSIT-CUSTOMER-001",
            "DEPOSIT-CUSTOMER-CASH",
            "DEPOSIT-CUSTOMER-CLAIM",
            "DEPOSIT-OWNER-APPROVAL-001",
            self.owner_secret,
        )

    def _prepare_bank_loan(self, bank_cash_minor=5000, principal_minor=2000):
        self._seed_test_capital(10000)
        self.economy.open_account("BANK-CASH", "BANK", "BANK-001", "OWNER")
        self.economy.open_account(
            "BANK-LOAN-PORTFOLIO", "BANK", "BANK-001", "OWNER"
        )
        self.economy.open_account(
            "BANK-INTEREST-REVENUE",
            "BANK",
            "BANK-001",
            "OWNER",
            account_type="REVENUE",
        )
        self.economy.open_account("BORROWER-CASH", "AGENT", "AGENT-001", "OWNER")
        self.economy.open_account(
            "BORROWER-LOAN-PAYABLE",
            "AGENT",
            "AGENT-001",
            "OWNER",
            account_type="LIABILITY",
        )
        self.economy.open_account(
            "BORROWER-INTEREST-EXPENSE",
            "AGENT",
            "AGENT-001",
            "OWNER",
            account_type="EXPENSE",
        )
        if bank_cash_minor:
            self.economy.transfer(
                "RESERVE-001",
                "BANK-CASH",
                bank_cash_minor,
                "OWNER",
                "OP-FUND-BANK-CASH-001",
                "TEST-FUND-BANK-CASH",
                owner_secret=self.owner_secret,
            )
        return self.economy.create_bank_loan_contract(
            "BANK-LOAN-001",
            "BANK-001",
            "BANK-CASH",
            "BANK-LOAN-PORTFOLIO",
            "BANK-INTEREST-REVENUE",
            "AGENT",
            "AGENT-001",
            "BORROWER-CASH",
            "BORROWER-LOAN-PAYABLE",
            "BORROWER-INTEREST-EXPENSE",
            principal_minor,
            1000,
            365,
            "BANK-LOAN-APPROVAL-001",
            self.owner_secret,
        )

    def _prepare_public_expenditure(self, budget_amount_minor=5000):
        self._seed_test_capital(10000)
        self.economy.open_account(
            "MINISTRY-BUDGET",
            "GOVERNMENT",
            "MINISTRY-EDUCATION",
            "OWNER",
        )
        self.economy.open_account(
            "PUBLIC-SUPPLIER",
            "ORGANIZATION",
            "PUBLIC-SUPPLIER-ORG",
            "OWNER",
        )
        self.economy.transfer(
            "RESERVE-001",
            "MINISTRY-BUDGET",
            budget_amount_minor,
            "OWNER",
            "OP-FUND-MINISTRY-001",
            "TEST-FUND-MINISTRY-BUDGET",
            owner_secret=self.owner_secret,
        )
        self.public_finance_law_id = self._create_active_public_finance_law()
        return self.economy

    def _create_public_expenditure(self, amount_minor=3000):
        return self.economy.create_public_expenditure_contract(
            "PUBLIC-EXP-001",
            "MINISTRY-BUDGET",
            "PUBLIC-SUPPLIER",
            amount_minor,
            "EDUCATION",
            "Provide classroom equipment",
            "Deliver and install the approved classroom equipment at the named school.",
            self.public_finance_law_id,
            "PUBLIC-BUDGET-APPROVAL-001",
            self.owner_secret,
        )

    def test_public_expenditure_reserves_budget_and_pays_after_acceptance(self):
        self._prepare_public_expenditure(5000)
        contract = self._create_public_expenditure(3000)
        self.assertEqual(contract["status"], "APPROVED")
        self.assertTrue(contract["funds_reserved"])
        self.assertTrue(contract["payment_is_separate"])

        report = self.economy.report()
        balances = {
            item["account_id"]: item["balance_minor"] for item in report["accounts"]
        }
        self.assertEqual(balances["MINISTRY-BUDGET"], 5000)
        self.assertEqual(balances["PUBLIC-SUPPLIER"], 0)
        self.assertEqual(report["public_expenditure_committed_minor"], 3000)
        self.assertEqual(report["public_expenditure_paid_minor"], 0)
        reservation = next(
            item for item in report["reserved_funds_by_budget"]
            if item["budget_account_id"] == "MINISTRY-BUDGET"
        )
        self.assertEqual(reservation["public_expenditure_reserved_minor"], 3000)
        self.assertEqual(reservation["available_minor"], 2000)
        self.assertEqual(report["public_expenditure_contracts"][0]["status"], "APPROVED")

        before = self.engine.store.count()
        with self.assertRaisesRegex(EconomyError, "reserved budget funds"):
            self.economy.transfer(
                "MINISTRY-BUDGET",
                "RESERVE-001",
                2001,
                "OWNER",
                "OP-SPEND-PUBLIC-RESERVATION-001",
                "TRY-TO-SPEND-COMMITTED-PUBLIC-FUNDS",
                owner_secret=self.owner_secret,
            )
        self.assertEqual(self.engine.store.count(), before)
        self.assertEqual(self.economy.report()["public_expenditure_paid_minor"], 0)

        paid = self.economy.pay_public_expenditure_contract(
            "PUBLIC-EXP-001",
            self.owner_secret,
            "ACCEPTANCE-SCHOOL-DELIVERY-001",
        )
        self.assertTrue(paid["paid"])
        self.assertFalse(paid["idempotent_replay"])
        self.assertEqual(paid["status"], "PAID")
        self.assertEqual(paid["amount_minor"], 3000)

        report_after = self.economy.report()
        balances_after = {
            item["account_id"]: item["balance_minor"]
            for item in report_after["accounts"]
        }
        self.assertEqual(balances_after["MINISTRY-BUDGET"], 2000)
        self.assertEqual(balances_after["PUBLIC-SUPPLIER"], 3000)
        self.assertEqual(report_after["public_expenditure_committed_minor"], 0)
        self.assertEqual(report_after["public_expenditure_paid_minor"], 3000)
        self.assertEqual(report_after["public_expenditure_contracts"][0]["status"], "PAID")
        self.assertEqual(report_after["public_expenditure_contracts"][0]["acceptance_reference"], "ACCEPTANCE-SCHOOL-DELIVERY-001")
        self.assertEqual(report_after["transactions"][-1]["transaction_type"], "PUBLIC_EXPENDITURE")
        self.assertEqual(report_after["transactions"][-1]["reference"], "PUBLIC-EXP-001")
        reservation_after = next(
            item for item in report_after["reserved_funds_by_budget"]
            if item["budget_account_id"] == "MINISTRY-BUDGET"
        ) if report_after["reserved_funds_by_budget"] else None
        self.assertIsNone(reservation_after)

        repeated = self.economy.pay_public_expenditure_contract(
            "PUBLIC-EXP-001",
            self.owner_secret,
            "ACCEPTANCE-SCHOOL-DELIVERY-001",
        )
        self.assertTrue(repeated["paid"])
        self.assertTrue(repeated["idempotent_replay"])
        self.assertEqual(
            {
                item["account_id"]: item["balance_minor"]
                for item in self.economy.report()["accounts"]
            },
            balances_after,
        )

        replayed = SimulationEngine(self.root, self.database, sandbox=True)
        replay_report = EconomySimulator(replayed).report()
        replay_balances = {
            item["account_id"]: item["balance_minor"]
            for item in replay_report["accounts"]
        }
        self.assertEqual(replay_balances, balances_after)
        self.assertEqual(replay_report["public_expenditure_contracts"][0]["status"], "PAID")
        self.assertEqual(replay_report["public_expenditure_paid_minor"], 3000)
        self.assertTrue(replayed.audit()["ok"])

    def test_public_expenditure_cancellation_releases_reserved_budget(self):
        self._prepare_public_expenditure(5000)
        self._create_public_expenditure(3000)
        before = self.economy.report()
        self.assertEqual(before["public_expenditure_committed_minor"], 3000)

        cancelled = self.economy.cancel_public_expenditure_contract(
            "PUBLIC-EXP-001",
            self.owner_secret,
            "The procurement was cancelled before delivery.",
        )
        self.assertTrue(cancelled["cancelled"])
        self.assertEqual(cancelled["status"], "CANCELLED")
        self.assertEqual(cancelled["released_minor"], 3000)
        report = self.economy.report()
        self.assertEqual(report["public_expenditure_committed_minor"], 0)
        self.assertEqual(report["public_expenditure_paid_minor"], 0)
        self.assertEqual(report["public_expenditure_contracts"][0]["status"], "CANCELLED")
        self.assertEqual(report["reserved_funds_by_budget"], [])

        repeated = self.economy.cancel_public_expenditure_contract(
            "PUBLIC-EXP-001",
            self.owner_secret,
            "The procurement was cancelled before delivery.",
        )
        self.assertTrue(repeated["idempotent_replay"])

        # Released funds are once again available to the public budget owner.
        transferred = self.economy.transfer(
            "MINISTRY-BUDGET",
            "RESERVE-001",
            5000,
            "OWNER",
            "OP-REUSE-RELEASED-PUBLIC-BUDGET-001",
            "REUSE-RELEASED-PUBLIC-BUDGET",
            owner_secret=self.owner_secret,
        )
        self.assertTrue(transferred["created"])
        self.assertEqual(self.economy.report()["accounts"][
            next(i for i, item in enumerate(self.economy.report()["accounts"])
                 if item["account_id"] == "MINISTRY-BUDGET")
        ]["balance_minor"], 0)
        with self.assertRaisesRegex(EconomyError, "Only an approved unpaid public expenditure"):
            self.economy.pay_public_expenditure_contract(
                "PUBLIC-EXP-001",
                self.owner_secret,
                "ACCEPTANCE-SHOULD-NOT-PAY",
            )

    def test_public_expenditure_contract_requires_funded_government_budget(self):
        self.economy.open_account(
            "MINISTRY-BUDGET",
            "GOVERNMENT",
            "MINISTRY-EDUCATION",
            "OWNER",
        )
        self.economy.open_account(
            "PUBLIC-SUPPLIER",
            "ORGANIZATION",
            "PUBLIC-SUPPLIER-ORG",
            "OWNER",
        )
        legal_basis_law_id = self._create_active_public_finance_law()
        with self.assertRaisesRegex(EconomyError, "Insufficient unreserved public budget"):
            self.economy.create_public_expenditure_contract(
                "PUBLIC-EXP-EMPTY",
                "MINISTRY-BUDGET",
                "PUBLIC-SUPPLIER",
                100,
                "EDUCATION",
                "Empty budget expenditure",
                "Deliver a measurable public service under the stated contract.",
                legal_basis_law_id,
                "PUBLIC-BUDGET-APPROVAL-EMPTY",
                self.owner_secret,
            )
        self.assertEqual(self.economy.report()["public_expenditure_contracts"], [])

    def test_public_expenditure_contract_rejects_non_government_budget(self):
        self.economy.open_account(
            "CORPORATE-BUDGET",
            "ORGANIZATION",
            "PUBLIC-SUPPLIER-ORG",
            "OWNER",
        )
        self.economy.open_account(
            "PUBLIC-SUPPLIER",
            "ORGANIZATION",
            "PUBLIC-SUPPLIER-ORG",
            "OWNER",
        )
        legal_basis_law_id = self._create_active_public_finance_law()
        with self.assertRaisesRegex(EconomyError, "ACTIVE GOVERNMENT SRT asset account"):
            self.economy.create_public_expenditure_contract(
                "PUBLIC-EXP-WRONG-BUDGET",
                "CORPORATE-BUDGET",
                "PUBLIC-SUPPLIER",
                100,
                "PROCUREMENT",
                "Wrong source account",
                "Deliver a measurable public service under the stated contract.",
                legal_basis_law_id,
                "PUBLIC-BUDGET-APPROVAL-WRONG",
                self.owner_secret,
            )

    def test_public_expenditure_contract_rejects_wrong_payee_type(self):
        self.economy.open_account(
            "MINISTRY-BUDGET",
            "GOVERNMENT",
            "MINISTRY-EDUCATION",
            "OWNER",
        )
        self.economy.open_account(
            "SYSTEM-PAYEE",
            "SYSTEM",
            "TREASURY",
            "OWNER",
        )
        legal_basis_law_id = self._create_active_public_finance_law()
        with self.assertRaisesRegex(EconomyError, "ACTIVE AGENT or ORGANIZATION SRT asset account"):
            self.economy.create_public_expenditure_contract(
                "PUBLIC-EXP-WRONG-PAYEE",
                "MINISTRY-BUDGET",
                "SYSTEM-PAYEE",
                100,
                "PROCUREMENT",
                "Wrong payee account",
                "Deliver a measurable public service under the stated contract.",
                legal_basis_law_id,
                "PUBLIC-BUDGET-APPROVAL-PAYEE",
                self.owner_secret,
            )

    def test_public_expenditure_contract_requires_owner_authentication(self):
        self._prepare_public_expenditure(5000)
        with self.assertRaisesRegex(EconomyError, "Owner authorization failed"):
            self.economy.create_public_expenditure_contract(
                "PUBLIC-EXP-UNAUTHORIZED",
                "MINISTRY-BUDGET",
                "PUBLIC-SUPPLIER",
                100,
                "EDUCATION",
                "Unauthorized public expenditure",
                "Deliver a measurable public service under the stated contract.",
                self.public_finance_law_id,
                "PUBLIC-BUDGET-APPROVAL-UNAUTHORIZED",
                "incorrect-owner-secret-for-public-spending",
            )
        self.assertEqual(self.economy.report()["public_expenditure_contracts"], [])

    def test_paid_public_expenditure_contract_cannot_be_cancelled(self):
        self._prepare_public_expenditure(5000)
        self._create_public_expenditure(1000)
        self.economy.pay_public_expenditure_contract(
            "PUBLIC-EXP-001",
            self.owner_secret,
            "ACCEPTANCE-APPROVED-PUBLIC-SERVICE-001",
        )
        with self.assertRaisesRegex(EconomyError, "cannot be cancelled"):
            self.economy.cancel_public_expenditure_contract(
                "PUBLIC-EXP-001",
                self.owner_secret,
                "Attempt to cancel already paid public spending.",
            )


    def test_public_budget_report_shows_committed_and_available_ministry_funds(self):
        self._prepare_public_expenditure(5000)
        self._create_public_expenditure(3000)
        budget = self.economy.public_budget_report()
        self.assertEqual(budget["mode"], "SANDBOX")
        self.assertFalse(budget["official_world_modified"])
        self.assertEqual(budget["government_budget_account_count"], 1)
        ministry = budget["government_budget_accounts"][0]
        self.assertEqual(ministry["account_id"], "MINISTRY-BUDGET")
        self.assertEqual(ministry["balance_minor"], 5000)
        self.assertEqual(ministry["total_reserved_minor"], 3000)
        self.assertEqual(ministry["available_minor"], 2000)
        self.assertEqual(ministry["public_expenditure_committed_minor"], 3000)
        self.assertEqual(budget["totals"]["balance_minor"], 5000)
        self.assertEqual(budget["totals"]["reserved_minor"], 3000)
        self.assertEqual(budget["totals"]["available_minor"], 2000)
        self.assertEqual(
            budget["expenditure_by_category"][0]["category"],
            "EDUCATION",
        )
        self.assertEqual(
            budget["expenditure_by_category"][0]["committed_minor"],
            3000,
        )

        self.economy.pay_public_expenditure_contract(
            "PUBLIC-EXP-001",
            self.owner_secret,
            "ACCEPTANCE-EDUCATION-REPORT-001",
        )
        paid_budget = self.economy.public_budget_report()
        paid_ministry = paid_budget["government_budget_accounts"][0]
        self.assertEqual(paid_ministry["balance_minor"], 2000)
        self.assertEqual(paid_ministry["total_reserved_minor"], 0)
        self.assertEqual(paid_ministry["available_minor"], 2000)
        self.assertEqual(paid_ministry["public_expenditure_committed_minor"], 0)
        self.assertEqual(paid_ministry["public_expenditure_paid_minor"], 3000)
        self.assertEqual(paid_budget["totals"]["public_expenditure_paid_minor"], 3000)

    def test_public_budget_report_includes_sales_tax_receipts(self):
        self._create_sales_tax_policy(500)
        company, order, delivered, sale = self._complete_priced_sale(1000)
        report_before = self.economy.public_budget_report()
        self.assertEqual(report_before["government_budget_account_count"], 1)
        tax_account = report_before["government_budget_accounts"][0]
        self.assertEqual(tax_account["account_id"], "PUBLIC-TAX")
        self.assertEqual(tax_account["sales_tax_due_minor"], 25)
        self.assertEqual(tax_account["sales_tax_collected_minor"], 0)

        self.economy.collect_sales_tax(sale["event_id"], self.owner_secret)
        report_after = self.economy.public_budget_report()
        tax_account_after = report_after["government_budget_accounts"][0]
        self.assertEqual(tax_account_after["sales_tax_due_minor"], 0)
        self.assertEqual(tax_account_after["sales_tax_collected_minor"], 25)
        self.assertEqual(report_after["totals"]["sales_tax_collected_minor"], 25)
        self.assertEqual(report_after["totals_srt"]["sales_tax_collected"], "0.25")


    def test_typed_account_creation_sets_normal_debit_or_credit_side(self):
        liability = self.economy.open_account(
            "BANK-CUSTOMER-DEPOSITS",
            "BANK",
            "BANK-001",
            "OWNER",
            account_type="LIABILITY",
        )
        revenue = self.economy.open_account(
            "BANK-INTEREST-REVENUE",
            "BANK",
            "BANK-001",
            "OWNER",
            account_type="REVENUE",
        )
        expense = self.economy.open_account(
            "BORROWER-INTEREST-EXPENSE",
            "AGENT",
            "AGENT-001",
            "OWNER",
            account_type="EXPENSE",
        )
        accounts = {
            item["account_id"]: item for item in self.economy.report()["accounts"]
        }
        self.assertEqual(liability["account"]["normal_side"], "CREDIT")
        self.assertEqual(accounts["BANK-CUSTOMER-DEPOSITS"]["account_type"], "LIABILITY")
        self.assertEqual(accounts["BANK-CUSTOMER-DEPOSITS"]["balance_minor"], 0)
        self.assertEqual(revenue["account"]["normal_side"], "CREDIT")
        self.assertEqual(expense["account"]["normal_side"], "DEBIT")
        with self.assertRaisesRegex(EconomyError, "Unsupported account_type"):
            self.economy.open_account(
                "BANK-INVALID-ACCOUNT",
                "BANK",
                "BANK-001",
                "OWNER",
                account_type="UNSUPPORTED",
            )


    def test_bank_loan_reserves_cash_and_disburses_using_four_balanced_entries(self):
        contract = self._prepare_bank_loan(bank_cash_minor=3000, principal_minor=2000)
        self.assertEqual(contract["status"], "APPROVED")
        self.assertTrue(contract["funds_reserved"])
        report = self.economy.report()
        balances = {item["account_id"]: item["balance_minor"] for item in report["accounts"]}
        self.assertEqual(balances["BANK-CASH"], 3000)
        self.assertEqual(balances["BANK-LOAN-PORTFOLIO"], 0)
        self.assertEqual(balances["BORROWER-CASH"], 0)
        self.assertEqual(balances["BORROWER-LOAN-PAYABLE"], 0)
        reservation = next(
            item for item in report["reserved_funds_by_budget"]
            if item["budget_account_id"] == "BANK-CASH"
        )
        self.assertEqual(reservation["reserved_minor"], 2000)
        self.assertEqual(reservation["available_minor"], 1000)
        with self.assertRaisesRegex(EconomyError, "reserved budget funds"):
            self.economy.transfer(
                "BANK-CASH", "RESERVE-001", 1001, "OWNER",
                "OP-SPEND-LOAN-RESERVE-001",
                "TRY-TO-SPEND-COMMITTED-LOAN-CASH",
                owner_secret=self.owner_secret,
            )

        disbursed = self.economy.disburse_bank_loan("BANK-LOAN-001", self.owner_secret)
        self.assertTrue(disbursed["disbursed"])
        self.assertEqual(disbursed["status"], "ACTIVE")
        report_after = self.economy.report()
        balances_after = {
            item["account_id"]: item["balance_minor"] for item in report_after["accounts"]
        }
        self.assertEqual(balances_after["BANK-CASH"], 1000)
        self.assertEqual(balances_after["BANK-LOAN-PORTFOLIO"], 2000)
        self.assertEqual(balances_after["BORROWER-CASH"], 2000)
        self.assertEqual(balances_after["BORROWER-LOAN-PAYABLE"], 2000)
        self.assertEqual(report_after["bank_loans"][0]["status"], "ACTIVE")
        self.assertEqual(report_after["bank_loan_committed_minor"], 0)
        self.assertEqual(report_after["bank_loan_outstanding_principal_minor"], 2000)
        self.assertEqual(report_after["transactions"][-1]["transaction_type"], "LOAN_DISBURSEMENT")
        repeated = self.economy.disburse_bank_loan("BANK-LOAN-001", self.owner_secret)
        self.assertTrue(repeated["disbursed"])
        self.assertTrue(repeated["idempotent_replay"])
        self.assertEqual(
            {item["account_id"]: item["balance_minor"] for item in self.economy.report()["accounts"]},
            balances_after,
        )
        replayed = SimulationEngine(self.root, self.database, sandbox=True)
        replay_report = EconomySimulator(replayed).report()
        self.assertEqual(replay_report["bank_loans"][0]["status"], "ACTIVE")
        self.assertEqual(replay_report["bank_loan_outstanding_principal_minor"], 2000)
        self.assertTrue(replayed.audit()["ok"])

    def test_bank_loan_repayment_splits_principal_and_interest_and_replays(self):
        self._prepare_bank_loan(bank_cash_minor=5000, principal_minor=2000)
        self.economy.disburse_bank_loan("BANK-LOAN-001", self.owner_secret)
        self.economy.transfer(
            "RESERVE-001", "BORROWER-CASH", 500, "OWNER",
            "OP-FUND-BORROWER-REPAYMENT-001",
            "TEST-FUND-BORROWER-REPAYMENT",
            owner_secret=self.owner_secret,
        )
        self.engine.advance_time(hours=365 * 24)
        paid = self.economy.repay_bank_loan(
            "BANK-LOAN-001", 2200, "PAYMENT-FULL-001", self.owner_secret
        )
        self.assertTrue(paid["paid"])
        self.assertEqual(paid["principal_paid_minor"], 2000)
        self.assertEqual(paid["interest_paid_minor"], 200)
        report = self.economy.report()
        balances = {item["account_id"]: item["balance_minor"] for item in report["accounts"]}
        self.assertEqual(balances["BANK-CASH"], 5200)
        self.assertEqual(balances["BANK-LOAN-PORTFOLIO"], 0)
        self.assertEqual(balances["BANK-INTEREST-REVENUE"], 200)
        self.assertEqual(balances["BORROWER-CASH"], 300)
        self.assertEqual(balances["BORROWER-LOAN-PAYABLE"], 0)
        self.assertEqual(balances["BORROWER-INTEREST-EXPENSE"], 200)
        self.assertEqual(report["bank_loans"][0]["status"], "PAID")
        self.assertEqual(report["bank_loan_outstanding_principal_minor"], 0)
        self.assertEqual(report["transactions"][-1]["transaction_type"], "LOAN_REPAYMENT")
        repeated = self.economy.repay_bank_loan(
            "BANK-LOAN-001", 2200, "PAYMENT-FULL-001", self.owner_secret
        )
        self.assertTrue(repeated["paid"])
        self.assertTrue(repeated["idempotent_replay"])
        self.assertEqual(
            {item["account_id"]: item["balance_minor"] for item in self.economy.report()["accounts"]},
            balances,
        )
        replayed = SimulationEngine(self.root, self.database, sandbox=True)
        replay_report = EconomySimulator(replayed).report()
        replay_balances = {
            item["account_id"]: item["balance_minor"] for item in replay_report["accounts"]
        }
        self.assertEqual(replay_balances, balances)
        self.assertEqual(replay_report["bank_loans"][0]["status"], "PAID")
        self.assertTrue(replayed.audit()["ok"])

    def test_bank_loan_partial_interest_payment_keeps_principal_outstanding(self):
        self._prepare_bank_loan(bank_cash_minor=5000, principal_minor=2000)
        self.economy.disburse_bank_loan("BANK-LOAN-001", self.owner_secret)
        self.economy.transfer(
            "RESERVE-001", "BORROWER-CASH", 150, "OWNER",
            "OP-FUND-PARTIAL-REPAYMENT-001",
            "TEST-FUND-PARTIAL-REPAYMENT",
            owner_secret=self.owner_secret,
        )
        self.engine.advance_time(hours=365 * 24)
        partial = self.economy.repay_bank_loan(
            "BANK-LOAN-001", 150, "PAYMENT-INTEREST-ONLY-001", self.owner_secret
        )
        self.assertEqual(partial["interest_paid_minor"], 150)
        self.assertEqual(partial["principal_paid_minor"], 0)
        loan = self.economy.report()["bank_loans"][0]
        self.assertEqual(loan["status"], "ACTIVE")
        self.assertEqual(loan["principal_outstanding_minor"], 2000)
        self.assertEqual(loan["accrued_interest_minor"], 50)

    def test_bank_loan_contract_rejects_insufficient_bank_cash(self):
        self.economy.open_account("BANK-CASH", "BANK", "BANK-001", "OWNER")
        self.economy.open_account(
            "BANK-LOAN-PORTFOLIO", "BANK", "BANK-001", "OWNER"
        )
        self.economy.open_account(
            "BANK-INTEREST-REVENUE", "BANK", "BANK-001", "OWNER",
            account_type="REVENUE",
        )
        self.economy.open_account("BORROWER-CASH", "AGENT", "AGENT-001", "OWNER")
        self.economy.open_account(
            "BORROWER-LOAN-PAYABLE", "AGENT", "AGENT-001", "OWNER",
            account_type="LIABILITY",
        )
        self.economy.open_account(
            "BORROWER-INTEREST-EXPENSE", "AGENT", "AGENT-001", "OWNER",
            account_type="EXPENSE",
        )
        with self.assertRaisesRegex(EconomyError, "Insufficient unreserved bank cash"):
            self.economy.create_bank_loan_contract(
                "BANK-LOAN-EMPTY", "BANK-001", "BANK-CASH",
                "BANK-LOAN-PORTFOLIO", "BANK-INTEREST-REVENUE",
                "AGENT", "AGENT-001", "BORROWER-CASH",
                "BORROWER-LOAN-PAYABLE", "BORROWER-INTEREST-EXPENSE",
                1000, 500, 365, "BANK-LOAN-EMPTY-APPROVAL", self.owner_secret,
            )

    def test_bank_loan_cancellation_releases_cash_reservation(self):
        self._prepare_bank_loan(bank_cash_minor=5000, principal_minor=3000)
        bank_reserve = next(
            item for item in self.economy.report()["reserved_funds_by_budget"]
            if item["budget_account_id"] == "BANK-CASH"
        )
        self.assertEqual(bank_reserve["reserved_minor"], 3000)
        cancelled = self.economy.cancel_bank_loan_contract(
            "BANK-LOAN-001",
            self.owner_secret,
            "Borrower withdrew the loan request.",
        )
        self.assertTrue(cancelled["cancelled"])
        self.assertEqual(cancelled["status"], "CANCELLED")
        self.assertEqual(self.economy.report()["bank_loan_committed_minor"], 0)
        self.assertEqual(self.economy.report()["reserved_funds_by_budget"], [])
        repeated = self.economy.cancel_bank_loan_contract(
            "BANK-LOAN-001",
            self.owner_secret,
            "Borrower withdrew the loan request.",
        )
        self.assertTrue(repeated["idempotent_replay"])
        with self.assertRaisesRegex(EconomyError, "Only an approved bank loan contract can be disbursed"):
            self.economy.disburse_bank_loan("BANK-LOAN-001", self.owner_secret)

    def test_bank_loan_requires_owner_authentication_for_contract_and_disbursement(self):
        self._prepare_bank_loan(bank_cash_minor=5000, principal_minor=1000)
        with self.assertRaisesRegex(EconomyError, "Owner authorization failed"):
            self.economy.create_bank_loan_contract(
                "BANK-LOAN-UNAUTHORIZED",
                "BANK-001",
                "BANK-CASH",
                "BANK-LOAN-PORTFOLIO",
                "BANK-INTEREST-REVENUE",
                "AGENT",
                "AGENT-001",
                "BORROWER-CASH",
                "BORROWER-LOAN-PAYABLE",
                "BORROWER-INTEREST-EXPENSE",
                100,
                500,
                365,
                "BANK-LOAN-UNAUTHORIZED-APPROVAL",
                "invalid-bank-owner-secret-value",
            )
        with self.assertRaisesRegex(EconomyError, "Owner authorization failed"):
            self.economy.disburse_bank_loan(
                "BANK-LOAN-001",
                "invalid-bank-owner-secret-value",
            )
        self.assertEqual(self.economy.report()["bank_loans"][0]["status"], "APPROVED")


    def test_bank_deposit_and_withdrawal_post_four_balanced_entries_and_replay(self):
        opened = self._prepare_bank_deposit_account(
            bank_cash_minor=3000,
            customer_cash_minor=1000,
        )
        self.assertTrue(opened["created"])
        self.assertEqual(opened["balance_minor"], 0)

        deposited = self.economy.deposit_to_bank(
            "DEPOSIT-ACCOUNT-001",
            400,
            "DEPOSIT-PAYMENT-001",
            self.owner_secret,
        )
        self.assertTrue(deposited["paid"])
        self.assertEqual(deposited["action"], "DEPOSIT")
        self.assertEqual(deposited["balance_minor"], 400)
        report = self.economy.report()
        balances = {
            item["account_id"]: item["balance_minor"] for item in report["accounts"]
        }
        self.assertEqual(balances["DEPOSIT-BANK-CASH"], 3400)
        self.assertEqual(balances["DEPOSIT-BANK-LIABILITY"], 400)
        self.assertEqual(balances["DEPOSIT-CUSTOMER-CASH"], 600)
        self.assertEqual(balances["DEPOSIT-CUSTOMER-CLAIM"], 400)
        self.assertEqual(report["bank_deposit_balance_total_minor"], 400)
        self.assertEqual(report["transactions"][-1]["transaction_type"], "BANK_DEPOSIT")

        repeated_deposit = self.economy.deposit_to_bank(
            "DEPOSIT-ACCOUNT-001",
            400,
            "DEPOSIT-PAYMENT-001",
            self.owner_secret,
        )
        self.assertTrue(repeated_deposit["idempotent_replay"])
        self.assertEqual(
            self.economy.report()["bank_deposit_balance_total_minor"],
            400,
        )

        withdrawn = self.economy.withdraw_from_bank(
            "DEPOSIT-ACCOUNT-001",
            150,
            "WITHDRAWAL-PAYMENT-001",
            self.owner_secret,
        )
        self.assertTrue(withdrawn["paid"])
        self.assertEqual(withdrawn["action"], "WITHDRAWAL")
        self.assertEqual(withdrawn["balance_minor"], 250)
        report_after = self.economy.report()
        balances_after = {
            item["account_id"]: item["balance_minor"]
            for item in report_after["accounts"]
        }
        self.assertEqual(balances_after["DEPOSIT-BANK-CASH"], 3250)
        self.assertEqual(balances_after["DEPOSIT-BANK-LIABILITY"], 250)
        self.assertEqual(balances_after["DEPOSIT-CUSTOMER-CASH"], 750)
        self.assertEqual(balances_after["DEPOSIT-CUSTOMER-CLAIM"], 250)
        self.assertEqual(report_after["bank_deposit_balance_total_minor"], 250)
        self.assertEqual(report_after["transactions"][-1]["transaction_type"], "BANK_WITHDRAWAL")

        repeated_withdrawal = self.economy.withdraw_from_bank(
            "DEPOSIT-ACCOUNT-001",
            150,
            "WITHDRAWAL-PAYMENT-001",
            self.owner_secret,
        )
        self.assertTrue(repeated_withdrawal["idempotent_replay"])
        self.assertEqual(
            {
                item["account_id"]: item["balance_minor"]
                for item in self.economy.report()["accounts"]
            },
            balances_after,
        )

        replayed = SimulationEngine(self.root, self.database, sandbox=True)
        replay_economy = EconomySimulator(replayed)
        replay_report = replay_economy.report()
        self.assertEqual(replay_report["bank_deposit_accounts"][0]["balance_minor"], 250)
        self.assertEqual(replay_report["bank_deposit_balance_total_minor"], 250)
        self.assertEqual(
            {
                item["account_id"]: item["balance_minor"]
                for item in replay_report["accounts"]
            },
            balances_after,
        )
        self.assertTrue(replayed.audit()["ok"])

    def test_bank_deposit_withdrawal_cannot_overdraw_customer_or_bank(self):
        self._prepare_bank_deposit_account(
            bank_cash_minor=100,
            customer_cash_minor=300,
        )
        self.economy.deposit_to_bank(
            "DEPOSIT-ACCOUNT-001",
            200,
            "DEPOSIT-OVERDRAW-001",
            self.owner_secret,
        )
        self.economy.transfer(
            "DEPOSIT-BANK-CASH",
            "RESERVE-001",
            250,
            "OWNER",
            "OP-DRAIN-BANK-DEPOSIT-CASH-001",
            "TEST-DRAIN-BANK-CASH-BEFORE-WITHDRAWAL",
            owner_secret=self.owner_secret,
        )
        before_sequence = self.engine.state["sequence"]
        with self.assertRaisesRegex(EconomyError, "exceeds the customer's deposit balance"):
            self.economy.withdraw_from_bank(
                "DEPOSIT-ACCOUNT-001",
                201,
                "WITHDRAW-OVER-CUSTOMER-001",
                self.owner_secret,
            )
        self.assertEqual(self.engine.state["sequence"], before_sequence)

        with self.assertRaisesRegex(EconomyError, "does not have enough SRT cash"):
            self.economy.withdraw_from_bank(
                "DEPOSIT-ACCOUNT-001",
                150,
                "WITHDRAW-OVER-BANK-CASH-001",
                self.owner_secret,
            )
        self.assertEqual(self.engine.state["sequence"], before_sequence)
        report = self.economy.report()
        self.assertEqual(report["bank_deposit_balance_total_minor"], 200)
        self.assertEqual(
            len([
                item for item in report["transactions"]
                if item["transaction_type"] == "BANK_DEPOSIT"
            ]),
            1,
        )
        self.assertEqual(
            len([
                item for item in report["transactions"]
                if item["transaction_type"] == "BANK_WITHDRAWAL"
            ]),
            0,
        )

    def test_bank_deposit_insufficient_customer_cash_does_not_change_ledger(self):
        self._prepare_bank_deposit_account(
            bank_cash_minor=1000,
            customer_cash_minor=100,
        )
        before_sequence = self.engine.state["sequence"]
        with self.assertRaisesRegex(EconomyError, "Customer does not have enough SRT cash"):
            self.economy.deposit_to_bank(
                "DEPOSIT-ACCOUNT-001",
                101,
                "DEPOSIT-OVER-CASH-001",
                self.owner_secret,
            )
        self.assertEqual(self.engine.state["sequence"], before_sequence)
        report = self.economy.report()
        self.assertEqual(report["bank_deposit_balance_total_minor"], 0)
        self.assertEqual(
            next(
                item for item in report["accounts"]
                if item["account_id"] == "DEPOSIT-CUSTOMER-CASH"
            )["balance_minor"],
            100,
        )

    def test_bank_deposit_asset_and_liability_cannot_be_changed_by_generic_transfer(self):
        self._prepare_bank_deposit_account()
        with self.assertRaisesRegex(EconomyError, "only through bank deposit/withdrawal"):
            self.economy.transfer(
                "DEPOSIT-CUSTOMER-CLAIM",
                "RESERVE-001",
                1,
                "OWNER",
                "OP-BYPASS-DEPOSIT-CLAIM-001",
                "TRY-TO-BYPASS-DEPOSIT-WITHDRAWAL",
                owner_secret=self.owner_secret,
            )
        with self.assertRaisesRegex(EconomyError, "only through bank deposit/withdrawal"):
            self.economy.transfer(
                "RESERVE-001",
                "DEPOSIT-BANK-LIABILITY",
                1,
                "OWNER",
                "OP-BYPASS-BANK-DEPOSIT-LIABILITY-001",
                "TRY-TO-CREATE-DEPOSIT-LIABILITY-MANUALLY",
                owner_secret=self.owner_secret,
            )
        self.assertEqual(self.economy.report()["bank_deposit_balance_total_minor"], 0)

    def test_bank_deposit_requires_owner_authentication_for_account_opening_and_withdrawal(self):
        self._prepare_bank_deposit_account()
        with self.assertRaisesRegex(EconomyError, "Owner authorization failed"):
            self.economy.withdraw_from_bank(
                "DEPOSIT-ACCOUNT-001",
                1,
                "UNAUTHORIZED-WITHDRAWAL-001",
                "incorrect-bank-deposit-owner-secret",
            )
        self.assertEqual(self.economy.report()["bank_deposit_balance_total_minor"], 0)


    def test_banking_report_flags_bank_deposit_liquidity_shortfall(self):
        self._prepare_bank_deposit_account(
            bank_cash_minor=3000,
            customer_cash_minor=1000,
        )
        self.economy.deposit_to_bank(
            "DEPOSIT-ACCOUNT-001",
            400,
            "LIQUIDITY-DEPOSIT-001",
            self.owner_secret,
        )
        report_covered = self.economy.banking_report()
        bank_covered = report_covered["banks"][0]
        self.assertEqual(bank_covered["deposit_liquidity_status"], "COVERED")
        self.assertEqual(bank_covered["cash_balance_minor"], 3400)
        self.assertEqual(bank_covered["deposit_liability_minor"], 400)
        self.assertEqual(bank_covered["cash_to_deposits_coverage_bps"], 85000)
        self.assertEqual(bank_covered["deposit_liquidity_shortfall_minor"], 0)

        self.economy.transfer(
            "DEPOSIT-BANK-CASH",
            "RESERVE-001",
            3200,
            "OWNER",
            "OP-DRAIN-DEPOSIT-BANK-LIQUIDITY-001",
            "TEST-CREATE-DEPOSIT-LIQUIDITY-SHORTFALL",
            owner_secret=self.owner_secret,
        )
        report_short = self.economy.banking_report()
        bank_short = report_short["banks"][0]
        self.assertEqual(bank_short["deposit_liquidity_status"], "SHORTFALL")
        self.assertEqual(bank_short["cash_balance_minor"], 200)
        self.assertEqual(bank_short["deposit_liability_minor"], 400)
        self.assertEqual(bank_short["deposit_liquidity_shortfall_minor"], 200)
        self.assertEqual(bank_short["cash_to_deposits_coverage_bps"], 5000)
        self.assertTrue(report_short["official_world_modified"] is False)


    def test_bank_capital_contribution_funds_cash_and_equity_with_balanced_entries(self):
        relationship = self._prepare_bank_capital(5000)
        self.assertTrue(relationship["created"])
        self.assertTrue(relationship["owner_approved"])
        self.assertEqual(relationship["capital_contributed_minor"], 0)

        contribution = self.economy.contribute_bank_capital(
            "BANK-CAPITAL-REL-001",
            2000,
            "CAPITAL-CONTRIBUTION-001",
            self.owner_secret,
        )
        self.assertTrue(contribution["paid"])
        self.assertEqual(contribution["amount_minor"], 2000)
        report = self.economy.report()
        balances = {
            item["account_id"]: item["balance_minor"] for item in report["accounts"]
        }
        self.assertEqual(balances["CAPITAL-BANK-CASH"], 2000)
        self.assertEqual(balances["CAPITAL-BANK-EQUITY"], 2000)
        self.assertEqual(balances["CAPITAL-INVESTOR-CASH"], 3000)
        self.assertEqual(balances["CAPITAL-INVESTMENT-ASSET"], 2000)
        self.assertEqual(report["bank_capital_accounts"][0]["capital_contributed_minor"], 2000)
        self.assertEqual(report["transactions"][-1]["transaction_type"], "BANK_CAPITAL_CONTRIBUTION")

        bank_report = self.economy.banking_report()
        bank = next(
            item for item in bank_report["banks"]
            if item["bank_id"] == "CAPITAL-BANK-001"
        )
        self.assertEqual(bank["equity_minor"], 2000)
        self.assertEqual(bank["capital_contributed_minor"], 2000)
        self.assertEqual(bank["investor_capital_assets_minor"], 2000)

        repeated = self.economy.contribute_bank_capital(
            "BANK-CAPITAL-REL-001",
            2000,
            "CAPITAL-CONTRIBUTION-001",
            self.owner_secret,
        )
        self.assertTrue(repeated["paid"])
        self.assertTrue(repeated["idempotent_replay"])
        self.assertEqual(
            {
                item["account_id"]: item["balance_minor"]
                for item in self.economy.report()["accounts"]
            },
            balances,
        )

        replayed = SimulationEngine(self.root, self.database, sandbox=True)
        replay_economy = EconomySimulator(replayed)
        replay_report = replay_economy.report()
        replay_balances = {
            item["account_id"]: item["balance_minor"]
            for item in replay_report["accounts"]
        }
        self.assertEqual(replay_balances, balances)
        self.assertEqual(
            replay_report["bank_capital_accounts"][0]["capital_contributed_minor"],
            2000,
        )
        self.assertTrue(replayed.audit()["ok"])

    def test_bank_capital_accounts_cannot_be_changed_by_generic_transfer(self):
        self._prepare_bank_capital(1000)
        with self.assertRaisesRegex(EconomyError, "only through signed capital contribution"):
            self.economy.transfer(
                "CAPITAL-BANK-EQUITY",
                "RESERVE-001",
                1,
                "OWNER",
                "OP-BYPASS-BANK-EQUITY-001",
                "TRY-TO-CHANGE-BANK-EQUITY",
                owner_secret=self.owner_secret,
            )
        with self.assertRaisesRegex(EconomyError, "only through signed capital contribution"):
            self.economy.transfer(
                "CAPITAL-INVESTMENT-ASSET",
                "RESERVE-001",
                1,
                "OWNER",
                "OP-BYPASS-INVESTOR-CAPITAL-ASSET-001",
                "TRY-TO-CHANGE-INVESTOR-CAPITAL-ASSET",
                owner_secret=self.owner_secret,
            )

    def test_bank_capital_contribution_rejects_insufficient_investor_cash(self):
        self._prepare_bank_capital(100)
        before = self.engine.state["sequence"]
        with self.assertRaisesRegex(EconomyError, "Investor does not have enough SRT cash"):
            self.economy.contribute_bank_capital(
                "BANK-CAPITAL-REL-001",
                101,
                "CAPITAL-CONTRIBUTION-TOO-LARGE",
                self.owner_secret,
            )
        self.assertEqual(self.engine.state["sequence"], before)
        self.assertEqual(self.economy.banking_report()["banks"][0]["equity_minor"], 0)

    def test_bank_capital_relationship_requires_owner_authentication(self):
        self._prepare_bank_capital(500)
        with self.assertRaisesRegex(EconomyError, "Owner authorization failed"):
            self.economy.contribute_bank_capital(
                "BANK-CAPITAL-REL-001",
                100,
                "CAPITAL-CONTRIBUTION-UNAUTHORIZED",
                "incorrect-bank-capital-owner-secret",
            )
        self.assertEqual(self.economy.banking_report()["banks"][0]["equity_minor"], 0)


    def test_sales_tax_policy_requires_an_active_promulgated_taxation_law(self):
        self.economy.open_account(
            "PUBLIC-TAX",
            "GOVERNMENT",
            "GOVERNMENT",
            "OWNER",
        )
        with self.assertRaisesRegex(EconomyError, "active promulgated TAXATION law"):
            self.economy.set_sales_tax_policy(
                "SALES-TAX-NO-LAW",
                500,
                "PUBLIC-TAX",
                "LAW-NOT-PROMULGATED",
                "OWNER-SALES-TAX-NO-LAW",
                self.owner_secret,
            )
        self.assertEqual(self.economy.report()["sales_tax_policies"], [])

    def test_repealed_tax_law_stops_new_assessments_but_preserves_accrued_tax(self):
        self._create_sales_tax_policy(500)
        company, first_order, first_delivery, first_sale = self._complete_priced_sale(1000)
        first_report = self.economy.report()
        self.assertEqual(first_report["sales_tax_due_minor"], 25)
        self.assertEqual(len(first_report["sales_tax_assessments"]), 1)

        legislation = LegislationSimulator(self.engine)
        legislation.repeal_law(
            "LAW-TAX-001",
            "The simulated taxation authority was withdrawn after review.",
            "REPEAL-TAX-001",
            self.owner_secret,
        )

        second_order = company.create_customer_order(
            "ACME-001",
            first_order["product_id"],
            1,
            "Buyer One",
            buyer_account_id="BUYER-001",
        )
        company.accept_customer_order(second_order["order_id"])
        second_delivery = company.deliver_customer_order(
            second_order["order_id"],
            owner_secret=self.owner_secret,
            delivery_note="Second sale after the taxation act was repealed.",
        )
        self.assertEqual(second_delivery["status"], "DELIVERED")

        report_after_second_sale = self.economy.report()
        self.assertEqual(report_after_second_sale["market_sales_count"], 2)
        self.assertEqual(len(report_after_second_sale["sales_tax_assessments"]), 1)
        self.assertEqual(
            report_after_second_sale["sales_tax_assessments"][0]["sale_event_id"],
            first_sale["event_id"],
        )
        self.assertEqual(report_after_second_sale["sales_tax_due_minor"], 25)
        self.assertEqual(report_after_second_sale["sales_tax_collected_minor"], 0)

        collected = self.economy.collect_sales_tax(
            first_sale["event_id"],
            self.owner_secret,
        )
        self.assertTrue(collected["paid"])
        self.assertEqual(collected["amount_minor"], 25)
        final_report = self.economy.report()
        self.assertEqual(final_report["sales_tax_due_minor"], 0)
        self.assertEqual(final_report["sales_tax_collected_minor"], 25)
        self.assertEqual(len(final_report["sales_tax_assessments"]), 1)
        self.assertEqual(
            LegislationSimulator(self.engine).get_law("LAW-TAX-001")["status"],
            "REPEALED",
        )
        self.assertTrue(self.engine.audit()["ok"])


    def test_public_expenditure_contract_requires_active_public_finance_law(self):
        self._prepare_public_expenditure(5000)
        with self.assertRaisesRegex(EconomyError, "active promulgated PUBLIC_FINANCE law"):
            self.economy.create_public_expenditure_contract(
                "PUBLIC-EXP-NO-LAW",
                "MINISTRY-BUDGET",
                "PUBLIC-SUPPLIER",
                100,
                "EDUCATION",
                "No legal authority",
                "Deliver a measurable public service under the stated contract.",
                "LAW-NOT-PROMULGATED",
                "PUBLIC-BUDGET-APPROVAL-NO-LAW",
                self.owner_secret,
            )
        wrong_category_law = self._create_active_tax_law()
        with self.assertRaisesRegex(EconomyError, "PUBLIC_FINANCE"):
            self.economy.create_public_expenditure_contract(
                "PUBLIC-EXP-WRONG-LAW-CATEGORY",
                "MINISTRY-BUDGET",
                "PUBLIC-SUPPLIER",
                100,
                "EDUCATION",
                "Wrong legal category",
                "Deliver a measurable public service under the stated contract.",
                wrong_category_law,
                "PUBLIC-BUDGET-APPROVAL-WRONG-LAW",
                self.owner_secret,
            )
        self.assertEqual(self.economy.report()["public_expenditure_contracts"], [])

    def test_repealed_public_finance_law_blocks_new_contracts_but_preserves_approved_commitments(self):
        self._prepare_public_expenditure(5000)
        contract = self._create_public_expenditure(3000)
        self.assertEqual(contract["legal_basis_law_id"], self.public_finance_law_id)

        LegislationSimulator(self.engine).repeal_law(
            self.public_finance_law_id,
            "The public finance act was repealed after the contract was approved.",
            "REPEAL-PUBLIC-FINANCE-001",
            self.owner_secret,
        )

        with self.assertRaisesRegex(EconomyError, "PUBLIC_FINANCE"):
            self.economy.create_public_expenditure_contract(
                "PUBLIC-EXP-AFTER-REPEAL",
                "MINISTRY-BUDGET",
                "PUBLIC-SUPPLIER",
                100,
                "EDUCATION",
                "New contract after repeal",
                "Deliver a measurable public service under the stated contract.",
                self.public_finance_law_id,
                "PUBLIC-BUDGET-APPROVAL-AFTER-REPEAL",
                self.owner_secret,
            )

        report = self.economy.report()
        approved = next(
            item for item in report["public_expenditure_contracts"]
            if item["contract_id"] == "PUBLIC-EXP-001"
        )
        self.assertEqual(approved["status"], "APPROVED")
        self.assertEqual(approved["legal_basis_law_id"], self.public_finance_law_id)
        self.assertEqual(report["public_expenditure_committed_minor"], 3000)

        paid = self.economy.pay_public_expenditure_contract(
            "PUBLIC-EXP-001",
            self.owner_secret,
            "ACCEPTANCE-PUBLIC-FINANCE-001",
        )
        self.assertTrue(paid["paid"])
        final_report = self.economy.report()
        self.assertEqual(final_report["public_expenditure_paid_minor"], 3000)
        self.assertEqual(final_report["public_expenditure_committed_minor"], 0)
        self.assertEqual(
            LegislationSimulator(self.engine).get_law(self.public_finance_law_id)["status"],
            "REPEALED",
        )
        self.assertTrue(self.engine.audit()["ok"])

if __name__ == "__main__":
    unittest.main()
