from __future__ import annotations

import io
import json
import tempfile
import unittest
from datetime import timedelta
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from simulator.__main__ import main
from simulator.companies import CompanySimulator
from simulator.engine import SimulationEngine
from simulator.economy import EconomySimulator
from simulator.legislation import LegislationSimulator
from simulator.parliament import ParliamentSimulator
from simulator.politics import PoliticsSimulator
from simulator.store import utc_iso


class EconomyCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "core").mkdir()
        self.config_path = self.root / "core/WORLD_CONFIG.json"
        self.config_path.write_text(json.dumps({
            "world_id": "AI-SOCIETY-ECONOMY-CLI-TEST",
            "name": "Economy CLI Test World",
            "runtime_status": "STOPPED",
            "simulation_time": "2026-01-01T00:00:00Z",
        }), encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def run_cli(self, *arguments, owner_passwords=None):
        output = io.StringIO()
        passwords = iter(owner_passwords or ["test-owner-secret-with-adequate-length"])
        with patch(
            "sys.argv",
            ["simulator", "--root", str(self.root), *arguments],
        ), patch("simulator.__main__.getpass", side_effect=lambda prompt: next(passwords)), redirect_stdout(output):
            code = main()
        return code, output.getvalue()

    def test_economy_report_uses_isolated_sandbox(self):
        code, output = self.run_cli("--sandbox-economy-report")
        result = json.loads(output)
        self.assertEqual(code, 0)
        self.assertEqual(result["mode"], "SANDBOX")
        self.assertEqual(result["currency"], "SRT")
        self.assertEqual(result["account_count"], 0)
        self.assertTrue(
            (self.root / "agent_manager_data/simulator/sandbox.sqlite3").is_file()
        )
        self.assertFalse(
            (self.root / "agent_manager_data/simulator/world.sqlite3").exists()
        )

    def test_open_account_cli_command_persists_zero_balance(self):
        code, output = self.run_cli(
            "--sandbox-economy-open-account",
            "AGENT-001-SRT", "AGENT", "AGENT-001", "OWNER",
        )
        result = json.loads(output)
        self.assertEqual(code, 0)
        self.assertTrue(result["created"])
        self.assertEqual(result["balance_srt"], "0.00")

        report_code, report_output = self.run_cli("--sandbox-economy-report")
        report = json.loads(report_output)
        self.assertEqual(report_code, 0)
        self.assertEqual(report["account_count"], 1)
        self.assertEqual(report["accounts"][0]["account_id"], "AGENT-001-SRT")

    def test_sandbox_economy_commands_do_not_change_world_configuration(self):
        before = self.config_path.read_text(encoding="utf-8")
        code, _ = self.run_cli(
            "--sandbox-economy-open-account",
            "AGENT-001-SRT", "AGENT", "AGENT-001", "OWNER",
        )
        after = self.config_path.read_text(encoding="utf-8")
        self.assertEqual(code, 0)
        self.assertEqual(after, before)



    def test_issuance_cli_separates_proposal_approval_and_execution(self):
        owner_secret = "cli-test-owner-secret-with-enough-length"
        code, _ = self.run_cli(
            "--sandbox-configure-owner-auth",
            owner_passwords=[owner_secret, owner_secret],
        )
        self.assertEqual(code, 0)
        code, _ = self.run_cli(
            "--sandbox-economy-open-account",
            "PUBLIC-TREASURY", "GOVERNMENT", "TREASURY", "OWNER",
        )
        self.assertEqual(code, 0)
        code, _ = self.run_cli(
            "--sandbox-economy-init-circulation-account",
            owner_passwords=[owner_secret],
        )
        self.assertEqual(code, 0)

        code, proposal_output = self.run_cli(
            "--sandbox-economy-request-issuance",
            "ISSUANCE-CLI-001",
            "FINANCE-AGENT-001",
            "PUBLIC-TREASURY",
            "2500",
            "Infrastructure",
            "Sandbox owner approval workflow test.",
            "POLICY-CLI-001",
        )
        proposal = json.loads(proposal_output)
        self.assertEqual(code, 0)
        self.assertEqual(proposal["status"], "PROPOSED")

        code, report_output = self.run_cli("--sandbox-economy-report")
        report = json.loads(report_output)
        balances = {item["account_id"]: item["balance_minor"] for item in report["accounts"]}
        self.assertEqual(code, 0)
        self.assertEqual(report["issuance_requests"][0]["status"], "PROPOSED")
        self.assertEqual(balances["PUBLIC-TREASURY"], 0)
        self.assertEqual(balances["SRT-CIRCULATION"], 0)

        code, approval_output = self.run_cli(
            "--sandbox-economy-approve-issuance",
            "ISSUANCE-CLI-001",
            proposal["owner_approval_phrase"],
            "OWNER-APPROVAL-CLI-001",
            owner_passwords=[owner_secret],
        )
        approval = json.loads(approval_output)
        self.assertEqual(code, 0)
        self.assertTrue(approval["approved"])
        self.assertFalse(approval["balance_changed"])

        code, report_output = self.run_cli("--sandbox-economy-report")
        report = json.loads(report_output)
        balances = {item["account_id"]: item["balance_minor"] for item in report["accounts"]}
        self.assertEqual(code, 0)
        self.assertEqual(report["issuance_requests"][0]["status"], "APPROVED")
        self.assertEqual(balances["PUBLIC-TREASURY"], 0)
        self.assertEqual(balances["SRT-CIRCULATION"], 0)
        self.assertEqual(report["transaction_count"], 0)

        execution_phrase = "EXECUTE APPROVED SRT ISSUANCE ISSUANCE-CLI-001"
        code, execution_output = self.run_cli(
            "--sandbox-economy-execute-issuance",
            "ISSUANCE-CLI-001",
            execution_phrase,
            owner_passwords=[owner_secret],
        )
        execution = json.loads(execution_output)
        self.assertEqual(code, 0)
        self.assertTrue(execution["executed"])

        code, report_output = self.run_cli("--sandbox-economy-report")
        report = json.loads(report_output)
        balances = {item["account_id"]: item["balance_minor"] for item in report["accounts"]}
        self.assertEqual(code, 0)
        self.assertEqual(balances["PUBLIC-TREASURY"], 2500)
        self.assertEqual(balances["SRT-CIRCULATION"], 2500)
        self.assertEqual(report["issuance_requests"][0]["status"], "EXECUTED")

    def test_issuance_execution_cli_rejects_proposal_without_approval(self):
        owner_secret = "cli-test-owner-secret-with-enough-length"
        self.run_cli(
            "--sandbox-configure-owner-auth",
            owner_passwords=[owner_secret, owner_secret],
        )
        self.run_cli(
            "--sandbox-economy-open-account",
            "PUBLIC-TREASURY", "GOVERNMENT", "TREASURY", "OWNER",
        )
        self.run_cli(
            "--sandbox-economy-init-circulation-account",
            owner_passwords=[owner_secret],
        )
        self.run_cli(
            "--sandbox-economy-request-issuance",
            "ISSUANCE-CLI-002",
            "FINANCE-AGENT-001",
            "PUBLIC-TREASURY",
            "100",
            "Test",
            "Must remain unapproved.",
            "POLICY-CLI-002",
        )
        code, output = self.run_cli(
            "--sandbox-economy-execute-issuance",
            "ISSUANCE-CLI-002",
            "EXECUTE APPROVED SRT ISSUANCE ISSUANCE-CLI-002",
            owner_passwords=[owner_secret],
        )
        self.assertEqual(code, 2)
        self.assertIn("APPROVED request", output)


    def test_cli_reward_contract_pays_only_after_owner_acceptance(self):
        owner_secret = "cli-reward-owner-secret-long-enough"
        code, _ = self.run_cli(
            "--sandbox-configure-owner-auth",
            owner_passwords=[owner_secret, owner_secret],
        )
        self.assertEqual(code, 0)

        engine = SimulationEngine(
            self.root,
            self.root / "agent_manager_data/simulator/sandbox.sqlite3",
            sandbox=True,
        )
        economy = EconomySimulator(engine)
        budget = {
            "account_id": "DEV-BUDGET",
            "owner_type": "ORGANIZATION",
            "owner_id": "ACME-CLI",
            "currency": "SRT",
            "account_type": "ASSET",
            "normal_side": "DEBIT",
            "status": "ACTIVE",
            "closed_at": "",
        }
        agent_account = {
            "account_id": "AGENT-CLI-SRT",
            "owner_type": "AGENT",
            "owner_id": "AGENT-CLI",
            "currency": "SRT",
            "account_type": "ASSET",
            "normal_side": "DEBIT",
            "status": "ACTIVE",
            "closed_at": "",
        }
        equity = {
            "account_id": "EQUITY-CLI-001",
            "owner_type": "SYSTEM",
            "owner_id": "TREASURY-EQUITY",
            "currency": "SRT",
            "account_type": "EQUITY",
            "normal_side": "CREDIT",
            "status": "ACTIVE",
            "closed_at": "",
        }
        for account in (budget, agent_account, equity):
            engine.record_domain_event(
                "economy.account_opened",
                {"account": account, "actor_id": "OWNER"},
            )
        transaction = {
            "transaction_id": "TXN-CLI-FUND-001",
            "operation_id": "OP-CLI-FUND-001",
            "actor_id": "OWNER",
            "timestamp": "2026-01-01T00:00:00.000000Z",
            "transaction_type": "INTERNAL_TRANSFER",
            "status": "POSTED",
            "reference": "CLI-TEST-FUNDING",
            "description": "Test-only funded reward budget.",
            "reverses_transaction_id": "",
        }
        entries = [
            {
                "entry_id": "ENT-CLI-FUND-001",
                "transaction_id": transaction["transaction_id"],
                "account_id": "DEV-BUDGET",
                "side": "DEBIT",
                "amount_minor": "1000",
            },
            {
                "entry_id": "ENT-CLI-FUND-002",
                "transaction_id": transaction["transaction_id"],
                "account_id": "EQUITY-CLI-001",
                "side": "CREDIT",
                "amount_minor": "1000",
            },
        ]
        posting_payload = {"transaction": transaction, "entries": entries}
        posting_payload["owner_signature"] = economy._sign_owner_payload(
            "economy.transaction_posted",
            posting_payload,
            owner_secret,
        )
        engine.record_domain_event(
            "economy.transaction_posted",
            posting_payload,
        )
        engine.create_entity("org-ACME-CLI", "organization", {
            "organization_id": "ACME-CLI",
            "name": "CLI Reward Test",
            "type": "CORPORATION",
            "status": "EXISTING",
            "agents_enabled": "true",
            "financial_operations_enabled": "false",
        }, status="EXISTING")
        engine.create_entity("agent-AGENT-CLI", "person", {
            "agent_id": "AGENT-CLI",
            "runtime_status": "verified",
        }, status="REGISTERED")
        engine.create_entity("employment-ACME-CLI-AGENT-CLI", "employment", {
            "employee_id": "AGENT-CLI",
            "employment_status": "active_working_assignment",
            "department": "Technical",
            "role": "Programmer",
        }, status="active_working_assignment")
        company = CompanySimulator(engine)
        item = company.create_work_item(
            "ACME-CLI",
            "Deliver CLI feature",
            "Implement and test the requested CLI feature.",
            "Technical",
            created_by="OWNER",
        )
        company.assign_work_item(item["work_item_id"], "AGENT-CLI")

        code, contract_output = self.run_cli(
            "--sandbox-economy-create-reward-contract",
            item["work_item_id"],
            "AGENT-CLI",
            "AGENT-CLI-SRT",
            "DEV-BUDGET",
            "600",
            "Owner verifies the feature and its test evidence.",
            "CLI-OWNER-REWARD-001",
            owner_passwords=[owner_secret],
        )
        contract = json.loads(contract_output)
        self.assertEqual(code, 0)
        self.assertEqual(contract["status"], "CONTRACT_APPROVED")
        self.assertTrue(contract["funds_reserved"])

        code, _ = self.run_cli("--sandbox-start-work-item", item["work_item_id"])
        self.assertEqual(code, 0)
        code, _ = self.run_cli(
            "--sandbox-complete-work-item",
            item["work_item_id"],
            "AGENT-CLI",
        )
        self.assertEqual(code, 0)

        code, review_output = self.run_cli(
            "--sandbox-review-work-item",
            item["work_item_id"],
            "ACCEPTED",
            owner_passwords=[owner_secret],
        )
        self.assertEqual(code, 0, review_output)
        reviewed = json.loads(review_output)
        self.assertEqual(reviewed["status"], "ACCEPTED")
        self.assertEqual(reviewed["development_reward"]["status"], "PAID")
        self.assertEqual(reviewed["development_reward"]["amount_minor"], 600)

        code, report_output = self.run_cli("--sandbox-economy-report")
        self.assertEqual(code, 0, report_output)
        report = json.loads(report_output)
        self.assertEqual(report["development_reward_contracts"][0]["status"], "PAID")
        balances = {item["account_id"]: item["balance_minor"] for item in report["accounts"]}
        self.assertEqual(balances["AGENT-CLI-SRT"], 600)
        self.assertEqual(balances["DEV-BUDGET"], 400)
        self.assertFalse(report["official_world_modified"])


    def test_cli_srt_customer_order_price_delivery_and_sale_report(self):
        owner_secret = "cli-market-owner-secret-long-enough"
        code, configure_output = self.run_cli(
            "--sandbox-configure-owner-auth",
            owner_passwords=[owner_secret, owner_secret],
        )
        self.assertEqual(code, 0, configure_output)

        engine = SimulationEngine(
            self.root,
            self.root / "agent_manager_data/simulator/sandbox.sqlite3",
            sandbox=True,
        )
        economy = EconomySimulator(engine)
        reserve = {
            "account_id": "MARKET-RESERVE",
            "owner_type": "SYSTEM",
            "owner_id": "TREASURY",
            "currency": "SRT",
            "account_type": "ASSET",
            "normal_side": "DEBIT",
            "status": "ACTIVE",
            "closed_at": "",
        }
        seller = {
            "account_id": "SELLER-CLI",
            "owner_type": "ORGANIZATION",
            "owner_id": "ACME-CLI",
            "currency": "SRT",
            "account_type": "ASSET",
            "normal_side": "DEBIT",
            "status": "ACTIVE",
            "closed_at": "",
        }
        buyer = {
            "account_id": "BUYER-CLI",
            "owner_type": "AGENT",
            "owner_id": "BUYER-CLI",
            "currency": "SRT",
            "account_type": "ASSET",
            "normal_side": "DEBIT",
            "status": "ACTIVE",
            "closed_at": "",
        }
        equity = {
            "account_id": "MARKET-EQUITY",
            "owner_type": "SYSTEM",
            "owner_id": "TREASURY-EQUITY",
            "currency": "SRT",
            "account_type": "EQUITY",
            "normal_side": "CREDIT",
            "status": "ACTIVE",
            "closed_at": "",
        }
        public_tax = {
            "account_id": "PUBLIC-TAX-CLI",
            "owner_type": "GOVERNMENT",
            "owner_id": "GOVERNMENT",
            "currency": "SRT",
            "account_type": "ASSET",
            "normal_side": "DEBIT",
            "status": "ACTIVE",
            "closed_at": "",
        }
        for account in (reserve, seller, buyer, equity, public_tax):
            engine.record_domain_event(
                "economy.account_opened",
                {"account": account, "actor_id": "OWNER"},
            )
        opening_transaction = {
            "transaction_id": "TXN-MARKET-FUND-001",
            "operation_id": "OP-MARKET-FUND-001",
            "actor_id": "OWNER",
            "timestamp": "2026-01-01T00:00:00.000000Z",
            "transaction_type": "INTERNAL_TRANSFER",
            "status": "POSTED",
            "reference": "MARKET-TEST-OPENING",
            "description": "Test-only SRT market opening funds.",
            "reverses_transaction_id": "",
        }
        opening_entries = [
            {
                "entry_id": "ENT-MARKET-FUND-001",
                "transaction_id": opening_transaction["transaction_id"],
                "account_id": "MARKET-RESERVE",
                "side": "DEBIT",
                "amount_minor": "5000",
            },
            {
                "entry_id": "ENT-MARKET-FUND-002",
                "transaction_id": opening_transaction["transaction_id"],
                "account_id": "MARKET-EQUITY",
                "side": "CREDIT",
                "amount_minor": "5000",
            },
        ]
        opening_payload = {
            "transaction": opening_transaction,
            "entries": opening_entries,
        }
        opening_payload["owner_signature"] = economy._sign_owner_payload(
            "economy.transaction_posted",
            opening_payload,
            owner_secret,
        )
        engine.record_domain_event(
            "economy.transaction_posted",
            opening_payload,
        )
        economy = EconomySimulator(engine)
        economy.transfer(
            "MARKET-RESERVE",
            "BUYER-CLI",
            2000,
            "OWNER",
            "OP-MARKET-BUYER-FUND-001",
            "MARKET-TEST-BUYER-FUND",
            owner_secret=owner_secret,
        )
        engine.create_entity("org-ACME-CLI", "organization", {
            "organization_id": "ACME-CLI",
            "name": "CLI Market Company",
            "type": "CORPORATION",
            "status": "EXISTING",
            "agents_enabled": "true",
            "financial_operations_enabled": "false",
        }, status="EXISTING")

        company = CompanySimulator(engine)
        product = company.create_product(
            "ACME-CLI",
            "CLI Physical Widget",
            "PHYSICAL_PRODUCT",
            "Physical widget created for the SRT market CLI integration test.",
        )
        company.change_product_status(product["product_id"], "PLANNING")
        company.change_product_status(product["product_id"], "DEVELOPMENT")
        company.change_product_status(product["product_id"], "PROTOTYPE")
        material = company.create_resource(
            "ACME-CLI",
            "Widget material",
            "MATERIAL",
            "pcs",
            quantity=2,
        )
        company.set_product_recipe(product["product_id"], [{
            "resource_id": material["resource_id"],
            "quantity_per_unit": 1,
        }])
        production = company.create_production_order(product["product_id"], 2)
        company.start_production_order(production["production_order_id"])
        company.complete_production_order(production["production_order_id"])
        company.change_product_status(
            product["product_id"],
            "AVAILABLE",
            release_note="Released for the CLI market settlement test.",
        )

        code, price_output = self.run_cli(
            "--sandbox-economy-set-product-price",
            product["product_id"],
            "SELLER-CLI",
            "350",
            "PRICE-CLI-APPROVAL-001",
            owner_passwords=[owner_secret],
        )
        self.assertEqual(code, 0, price_output)
        self.assertEqual(json.loads(price_output)["unit_price_minor"], 350)

        engine = SimulationEngine(
            self.root,
            self.root / "agent_manager_data/simulator/sandbox.sqlite3",
            sandbox=True,
        )
        politics = PoliticsSimulator(engine)
        opening = engine.simulation_time
        closing = opening + timedelta(days=1)
        politics.create_party(
            "TAX-PARTY-CLI",
            "Public Finance Group",
            "A political platform for transparent public budgets, accountable taxation and reliable services.",
            "TAX-PARTY-CLI-APPROVAL",
            owner_secret,
        )
        politics.create_election(
            "TAX-ELECTION-CLI",
            "Sandbox taxation authority election",
            1,
            0,
            utc_iso(opening),
            utc_iso(closing),
            "TAX-ELECTION-CLI-APPROVAL",
            owner_secret,
        )
        politics.register_candidate(
            "TAX-ELECTION-CLI",
            "TAX-CANDIDATE-CLI",
            "TAX-PARTY-CLI",
            "Public Finance Representative",
            "A candidate programme for transparent taxation, public budgets and accountable services.",
            owner_secret,
        )
        voter_token = politics.register_voter(
            "TAX-ELECTION-CLI",
            "TAX-CLI-VOTER",
            owner_secret,
        )["voter_token"]
        politics.open_election("TAX-ELECTION-CLI", owner_secret)
        politics.cast_ballot("TAX-ELECTION-CLI", voter_token, "TAX-CANDIDATE-CLI")
        engine.advance_time(days=1)
        politics.close_election("TAX-ELECTION-CLI", owner_secret)
        politics.certify_election("TAX-ELECTION-CLI", owner_secret)

        parliament = ParliamentSimulator(engine)
        term_start = engine.simulation_time
        parliament.create_parliament(
            "TAX-PARLIAMENT-CLI",
            "TAX-ELECTION-CLI",
            utc_iso(term_start),
            utc_iso(term_start + timedelta(days=3)),
            owner_secret,
        )
        member_token = parliament.register_member_token(
            "TAX-PARLIAMENT-CLI",
            "TAX-CANDIDATE-CLI",
            owner_secret,
        )["member_token"]
        parliament.introduce_bill(
            "TAX-PARLIAMENT-CLI",
            "TAX-BILL-CLI",
            "Sales taxation authority act",
            "This act authorizes the simulated government to assess sales tax under a published rate and an auditable SRT ledger.",
            "TAXATION",
            member_token,
        )
        vote_closes = term_start + timedelta(days=1)
        parliament.open_bill_vote(
            "TAX-BILL-CLI",
            utc_iso(term_start),
            utc_iso(vote_closes),
            10000,
            5000,
            owner_secret,
        )
        parliament.cast_bill_vote("TAX-BILL-CLI", member_token, "FOR")
        engine.advance_time(days=1)
        parliament.close_bill_vote("TAX-BILL-CLI", owner_secret)
        parliament.certify_bill_vote("TAX-BILL-CLI", owner_secret)
        legal_basis = LegislationSimulator(engine).promulgate_bill(
            "TAX-BILL-CLI",
            "LAW-TAX-CLI",
            "TAXATION",
            "GAZETTE-TAX-CLI-001",
            utc_iso(engine.simulation_time),
            owner_secret,
        )
        self.assertEqual(legal_basis["status"], "ACTIVE")

        code, tax_policy_output = self.run_cli(
            "--sandbox-economy-set-sales-tax-policy",
            "SALES-TAX-CLI-001",
            "500",
            "PUBLIC-TAX-CLI",
            "LAW-TAX-CLI",
            "CLI-TAX-APPROVAL-001",
            owner_passwords=[owner_secret],
        )
        self.assertEqual(code, 0, tax_policy_output)
        self.assertEqual(json.loads(tax_policy_output)["rate_bps"], 500)

        code, order_output = self.run_cli(
            "--sandbox-create-priced-customer-order",
            product["product_id"],
            "2",
            "CLI Buyer",
            "BUYER-CLI",
        )
        self.assertEqual(code, 0, order_output)
        order = json.loads(order_output)
        self.assertEqual(order["total_price_minor"], 700)
        self.assertEqual(order["unit_price_minor"], 350)

        code, accept_output = self.run_cli(
            "--sandbox-accept-customer-order",
            order["order_id"],
        )
        self.assertEqual(code, 0, accept_output)

        code, deliver_output = self.run_cli(
            "--sandbox-deliver-customer-order",
            order["order_id"],
            owner_passwords=[owner_secret],
        )
        self.assertEqual(code, 0, deliver_output)
        delivered = json.loads(deliver_output)
        self.assertEqual(delivered["status"], "DELIVERED")
        self.assertEqual(delivered["settlement"]["total_price_minor"], 700)

        code, report_output = self.run_cli("--sandbox-economy-report")
        self.assertEqual(code, 0, report_output)
        report = json.loads(report_output)
        self.assertEqual(report["sales_tax_due_minor"], 35)
        self.assertEqual(report["sales_tax_collected_minor"], 0)
        sale_event_id = report["market_sales"][0]["event_id"]

        code, tax_output = self.run_cli(
            "--sandbox-economy-collect-sales-tax",
            sale_event_id,
            owner_passwords=[owner_secret],
        )
        self.assertEqual(code, 0, tax_output)
        tax = json.loads(tax_output)
        self.assertTrue(tax["paid"])
        self.assertEqual(tax["amount_minor"], 35)

        code, report_output = self.run_cli("--sandbox-economy-report")
        self.assertEqual(code, 0, report_output)
        report = json.loads(report_output)
        balances = {item["account_id"]: item["balance_minor"] for item in report["accounts"]}
        self.assertEqual(balances["BUYER-CLI"], 1300)
        self.assertEqual(balances["SELLER-CLI"], 665)
        self.assertEqual(balances["PUBLIC-TAX-CLI"], 35)
        self.assertEqual(report["market_sales_count"], 1)
        self.assertEqual(report["market_sales_total_minor"], 700)
        self.assertEqual(report["sales_tax_due_minor"], 0)
        self.assertEqual(report["sales_tax_collected_minor"], 35)
        self.assertEqual(report["sales_tax_assessments"][0]["status"], "PAID")
        self.assertFalse(report["official_world_modified"])


    def test_cli_public_expenditure_contract_reserves_and_pays_government_budget(self):
        owner_secret = "cli-public-budget-owner-secret-long"
        code, configure_output = self.run_cli(
            "--sandbox-configure-owner-auth",
            owner_passwords=[owner_secret, owner_secret],
        )
        self.assertEqual(code, 0, configure_output)

        engine = SimulationEngine(
            self.root,
            self.root / "agent_manager_data/simulator/sandbox.sqlite3",
            sandbox=True,
        )
        economy = EconomySimulator(engine)
        account_specs = (
            ("PUBLIC-RESERVE", "SYSTEM", "TREASURY", "ASSET", "DEBIT"),
            ("MINISTRY-BUDGET", "GOVERNMENT", "MINISTRY-EDUCATION", "ASSET", "DEBIT"),
            ("PUBLIC-SUPPLIER", "ORGANIZATION", "PUBLIC-SUPPLIER-ORG", "ASSET", "DEBIT"),
            ("PUBLIC-EQUITY", "SYSTEM", "TREASURY-EQUITY", "EQUITY", "CREDIT"),
        )
        for account_id, owner_type, owner_id, account_type, normal_side in account_specs:
            if account_type == "ASSET":
                economy.open_account(
                    account_id,
                    owner_type,
                    owner_id,
                    "OWNER",
                )
            else:
                engine.record_domain_event(
                    "economy.account_opened",
                    {
                        "account": {
                            "account_id": account_id,
                            "owner_type": owner_type,
                            "owner_id": owner_id,
                            "currency": "SRT",
                            "account_type": account_type,
                            "normal_side": normal_side,
                            "status": "ACTIVE",
                            "closed_at": "",
                        },
                        "actor_id": "OWNER",
                    },
                )

        opening_transaction = {
            "transaction_id": "TXN-PUBLIC-OPENING-001",
            "operation_id": "OP-PUBLIC-OPENING-001",
            "actor_id": "OWNER",
            "timestamp": "2026-01-01T00:00:00.000000Z",
            "transaction_type": "INTERNAL_TRANSFER",
            "status": "POSTED",
            "reference": "PUBLIC-EXPENDITURE-CLI-FIXTURE",
            "description": "Test-only initial public treasury funding.",
            "reverses_transaction_id": "",
        }
        opening_entries = [
            {
                "entry_id": "ENT-PUBLIC-OPENING-001",
                "transaction_id": opening_transaction["transaction_id"],
                "account_id": "PUBLIC-RESERVE",
                "side": "DEBIT",
                "amount_minor": "5000",
            },
            {
                "entry_id": "ENT-PUBLIC-OPENING-002",
                "transaction_id": opening_transaction["transaction_id"],
                "account_id": "PUBLIC-EQUITY",
                "side": "CREDIT",
                "amount_minor": "5000",
            },
        ]
        opening_payload = {
            "transaction": opening_transaction,
            "entries": opening_entries,
        }
        opening_payload["owner_signature"] = economy._sign_owner_payload(
            "economy.transaction_posted",
            opening_payload,
            owner_secret,
        )
        engine.record_domain_event(
            "economy.transaction_posted",
            opening_payload,
        )

        code, transfer_output = self.run_cli(
            "--sandbox-economy-transfer",
            "PUBLIC-RESERVE",
            "MINISTRY-BUDGET",
            "4000",
            "OWNER",
            "OP-FUND-MINISTRY-CLI-001",
            owner_passwords=[owner_secret],
        )
        self.assertEqual(code, 0, transfer_output)

        engine = SimulationEngine(
            self.root,
            self.root / "agent_manager_data/simulator/sandbox.sqlite3",
            sandbox=True,
        )
        politics = PoliticsSimulator(engine)
        opening = engine.simulation_time
        closing = opening + timedelta(days=1)
        politics.create_party(
            "PUBLIC-PARTY-CLI",
            "Public Finance Group",
            "A political platform for transparent public budgets, accountable expenditure and reliable public services.",
            "PUBLIC-PARTY-CLI-APPROVAL",
            owner_secret,
        )
        politics.create_election(
            "PUBLIC-ELECTION-CLI",
            "Public finance authority election",
            1,
            0,
            utc_iso(opening),
            utc_iso(closing),
            "PUBLIC-ELECTION-CLI-APPROVAL",
            owner_secret,
        )
        politics.register_candidate(
            "PUBLIC-ELECTION-CLI",
            "PUBLIC-CANDIDATE-CLI",
            "PUBLIC-PARTY-CLI",
            "Public Finance Representative",
            "A candidate programme for transparent public budgets and accountable expenditure.",
            owner_secret,
        )
        voter_token = politics.register_voter(
            "PUBLIC-ELECTION-CLI",
            "PUBLIC-FINANCE-CLI-VOTER",
            owner_secret,
        )["voter_token"]
        politics.open_election("PUBLIC-ELECTION-CLI", owner_secret)
        politics.cast_ballot("PUBLIC-ELECTION-CLI", voter_token, "PUBLIC-CANDIDATE-CLI")
        engine.advance_time(days=1)
        politics.close_election("PUBLIC-ELECTION-CLI", owner_secret)
        politics.certify_election("PUBLIC-ELECTION-CLI", owner_secret)

        parliament = ParliamentSimulator(engine)
        term_start = engine.simulation_time
        parliament.create_parliament(
            "PUBLIC-PARLIAMENT-CLI",
            "PUBLIC-ELECTION-CLI",
            utc_iso(term_start),
            utc_iso(term_start + timedelta(days=3)),
            owner_secret,
        )
        member_token = parliament.register_member_token(
            "PUBLIC-PARLIAMENT-CLI",
            "PUBLIC-CANDIDATE-CLI",
            owner_secret,
        )["member_token"]
        parliament.introduce_bill(
            "PUBLIC-PARLIAMENT-CLI",
            "PUBLIC-FINANCE-BILL-CLI",
            "Public finance and expenditure authority act",
            "This act establishes the legal authority for public budget commitments, procurement, contract acceptance, transparent expenditure and auditable SRT payments.",
            "PUBLIC_FINANCE",
            member_token,
        )
        vote_closes = term_start + timedelta(days=1)
        parliament.open_bill_vote(
            "PUBLIC-FINANCE-BILL-CLI",
            utc_iso(term_start),
            utc_iso(vote_closes),
            10000,
            5000,
            owner_secret,
        )
        parliament.cast_bill_vote("PUBLIC-FINANCE-BILL-CLI", member_token, "FOR")
        engine.advance_time(days=1)
        parliament.close_bill_vote("PUBLIC-FINANCE-BILL-CLI", owner_secret)
        parliament.certify_bill_vote("PUBLIC-FINANCE-BILL-CLI", owner_secret)
        public_finance_law = LegislationSimulator(engine).promulgate_bill(
            "PUBLIC-FINANCE-BILL-CLI",
            "LAW-PUBLIC-FINANCE-CLI",
            "PUBLIC_FINANCE",
            "GAZETTE-PUBLIC-FINANCE-CLI-001",
            utc_iso(engine.simulation_time),
            owner_secret,
        )
        self.assertEqual(public_finance_law["status"], "ACTIVE")

        code, contract_output = self.run_cli(
            "--sandbox-economy-create-public-expenditure",
            "PUBLIC-EXP-CLI-001",
            "MINISTRY-BUDGET",
            "PUBLIC-SUPPLIER",
            "2500",
            "EDUCATION",
            "School laboratory equipment",
            "Deliver and install the approved laboratory equipment at the school.",
            "LAW-PUBLIC-FINANCE-CLI",
            "PUBLIC-APPROVAL-CLI-001",
            owner_passwords=[owner_secret],
        )
        self.assertEqual(code, 0, contract_output)
        contract = json.loads(contract_output)
        self.assertEqual(contract["status"], "APPROVED")
        self.assertTrue(contract["funds_reserved"])

        code, report_output = self.run_cli("--sandbox-economy-report")
        self.assertEqual(code, 0, report_output)
        report = json.loads(report_output)
        self.assertEqual(report["public_expenditure_committed_minor"], 2500)
        self.assertEqual(report["public_expenditure_paid_minor"], 0)
        ministry_reservation = next(
            item for item in report["reserved_funds_by_budget"]
            if item["budget_account_id"] == "MINISTRY-BUDGET"
        )
        self.assertEqual(ministry_reservation["public_expenditure_reserved_minor"], 2500)
        self.assertEqual(ministry_reservation["available_minor"], 1500)

        code, payment_output = self.run_cli(
            "--sandbox-economy-pay-public-expenditure",
            "PUBLIC-EXP-CLI-001",
            "ACCEPTANCE-REFERENCE-CLI-001",
            owner_passwords=[owner_secret],
        )
        self.assertEqual(code, 0, payment_output)
        payment = json.loads(payment_output)
        self.assertTrue(payment["paid"])
        self.assertEqual(payment["amount_minor"], 2500)

        code, final_output = self.run_cli("--sandbox-economy-report")
        self.assertEqual(code, 0, final_output)
        final_report = json.loads(final_output)
        balances = {
            item["account_id"]: item["balance_minor"]
            for item in final_report["accounts"]
        }
        self.assertEqual(balances["MINISTRY-BUDGET"], 1500)
        self.assertEqual(balances["PUBLIC-SUPPLIER"], 2500)
        self.assertEqual(final_report["public_expenditure_contracts"][0]["status"], "PAID")
        self.assertEqual(final_report["public_expenditure_paid_minor"], 2500)
        self.assertEqual(final_report["public_expenditure_committed_minor"], 0)
        self.assertFalse(final_report["official_world_modified"])

        code, budget_output = self.run_cli("--sandbox-public-budget-report")
        self.assertEqual(code, 0, budget_output)
        public_budget = json.loads(budget_output)
        self.assertEqual(public_budget["government_budget_account_count"], 1)
        ministry = public_budget["government_budget_accounts"][0]
        self.assertEqual(ministry["account_id"], "MINISTRY-BUDGET")
        self.assertEqual(ministry["balance_minor"], 1500)
        self.assertEqual(ministry["available_minor"], 1500)
        self.assertEqual(ministry["public_expenditure_paid_minor"], 2500)
        self.assertFalse(public_budget["official_world_modified"])


    def test_cli_can_open_typed_liability_and_revenue_accounts(self):
        code, liability_output = self.run_cli(
            "--sandbox-economy-open-account-typed",
            "BANK-DEPOSITS-CLI",
            "BANK",
            "BANK-CLI",
            "LIABILITY",
            "OWNER",
        )
        self.assertEqual(code, 0, liability_output)
        liability = json.loads(liability_output)
        self.assertEqual(liability["account"]["account_type"], "LIABILITY")
        self.assertEqual(liability["account"]["normal_side"], "CREDIT")

        code, revenue_output = self.run_cli(
            "--sandbox-economy-open-account-typed",
            "BANK-INTEREST-CLI",
            "BANK",
            "BANK-CLI",
            "REVENUE",
            "OWNER",
        )
        self.assertEqual(code, 0, revenue_output)
        revenue = json.loads(revenue_output)
        self.assertEqual(revenue["account"]["account_type"], "REVENUE")
        self.assertEqual(revenue["account"]["normal_side"], "CREDIT")


    def test_cli_bank_loan_approval_disbursement_repayment_and_report(self):
        owner_secret = "cli-bank-loan-owner-secret-long"
        code, configure_output = self.run_cli(
            "--sandbox-configure-owner-auth",
            owner_passwords=[owner_secret, owner_secret],
        )
        self.assertEqual(code, 0, configure_output)

        engine = SimulationEngine(
            self.root,
            self.root / "agent_manager_data/simulator/sandbox.sqlite3",
            sandbox=True,
        )
        economy = EconomySimulator(engine)
        account_specs = (
            ("PUBLIC-RESERVE", "SYSTEM", "TREASURY", "ASSET", "DEBIT"),
            ("BANK-CASH-CLI", "BANK", "BANK-CLI", "ASSET", "DEBIT"),
            ("BANK-LOAN-CLI", "BANK", "BANK-CLI", "ASSET", "DEBIT"),
            ("BANK-INTEREST-CLI", "BANK", "BANK-CLI", "REVENUE", "CREDIT"),
            ("BORROWER-CASH-CLI", "AGENT", "BORROWER-CLI", "ASSET", "DEBIT"),
            ("BORROWER-PAYABLE-CLI", "AGENT", "BORROWER-CLI", "LIABILITY", "CREDIT"),
            ("BORROWER-EXPENSE-CLI", "AGENT", "BORROWER-CLI", "EXPENSE", "DEBIT"),
            ("BANK-EQUITY-CLI", "SYSTEM", "TREASURY-EQUITY", "EQUITY", "CREDIT"),
        )
        for account_id, owner_type, owner_id, account_type, normal_side in account_specs:
            if account_type == "ASSET":
                economy.open_account(account_id, owner_type, owner_id, "OWNER")
            else:
                engine.record_domain_event(
                    "economy.account_opened",
                    {
                        "account": {
                            "account_id": account_id,
                            "owner_type": owner_type,
                            "owner_id": owner_id,
                            "currency": "SRT",
                            "account_type": account_type,
                            "normal_side": normal_side,
                            "status": "ACTIVE",
                            "closed_at": "",
                        },
                        "actor_id": "OWNER",
                    },
                )

        opening_transaction = {
            "transaction_id": "TXN-BANK-OPENING-001",
            "operation_id": "OP-BANK-OPENING-001",
            "actor_id": "OWNER",
            "timestamp": "2026-01-01T00:00:00.000000Z",
            "transaction_type": "INTERNAL_TRANSFER",
            "status": "POSTED",
            "reference": "BANK-CLI-OPENING-FUNDS",
            "description": "Test-only SRT bank reserve funding.",
            "reverses_transaction_id": "",
        }
        opening_entries = [
            {
                "entry_id": "ENT-BANK-OPENING-001",
                "transaction_id": opening_transaction["transaction_id"],
                "account_id": "PUBLIC-RESERVE",
                "side": "DEBIT",
                "amount_minor": "5000",
            },
            {
                "entry_id": "ENT-BANK-OPENING-002",
                "transaction_id": opening_transaction["transaction_id"],
                "account_id": "BANK-EQUITY-CLI",
                "side": "CREDIT",
                "amount_minor": "5000",
            },
        ]
        opening_payload = {
            "transaction": opening_transaction,
            "entries": opening_entries,
        }
        opening_payload["owner_signature"] = economy._sign_owner_payload(
            "economy.transaction_posted",
            opening_payload,
            owner_secret,
        )
        engine.record_domain_event(
            "economy.transaction_posted",
            opening_payload,
        )

        code, fund_output = self.run_cli(
            "--sandbox-economy-transfer",
            "PUBLIC-RESERVE",
            "BANK-CASH-CLI",
            "3000",
            "OWNER",
            "OP-FUND-BANK-CLI-001",
            owner_passwords=[owner_secret],
        )
        self.assertEqual(code, 0, fund_output)

        code, contract_output = self.run_cli(
            "--sandbox-economy-create-loan-contract",
            "BANK-LOAN-CLI-001",
            "BANK-CLI",
            "BANK-CASH-CLI",
            "BANK-LOAN-CLI",
            "BANK-INTEREST-CLI",
            "AGENT",
            "BORROWER-CLI",
            "BORROWER-CASH-CLI",
            "BORROWER-PAYABLE-CLI",
            "BORROWER-EXPENSE-CLI",
            "2000",
            "1000",
            "365",
            "BANK-LOAN-CLI-APPROVAL-001",
            owner_passwords=[owner_secret],
        )
        self.assertEqual(code, 0, contract_output)
        contract = json.loads(contract_output)
        self.assertEqual(contract["status"], "APPROVED")
        self.assertTrue(contract["funds_reserved"])

        code, disbursement_output = self.run_cli(
            "--sandbox-economy-disburse-loan",
            "BANK-LOAN-CLI-001",
            owner_passwords=[owner_secret],
        )
        self.assertEqual(code, 0, disbursement_output)
        disbursement = json.loads(disbursement_output)
        self.assertEqual(disbursement["status"], "ACTIVE")

        code, repayment_output = self.run_cli(
            "--sandbox-economy-repay-loan",
            "BANK-LOAN-CLI-001",
            "2000",
            "PAYMENT-BANK-CLI-001",
            owner_passwords=[owner_secret],
        )
        self.assertEqual(code, 0, repayment_output)
        repayment = json.loads(repayment_output)
        self.assertEqual(repayment["principal_paid_minor"], 2000)
        self.assertEqual(repayment["interest_paid_minor"], 0)

        code, bank_report_output = self.run_cli("--sandbox-banking-report")
        self.assertEqual(code, 0, bank_report_output)
        bank_report = json.loads(bank_report_output)
        self.assertEqual(bank_report["bank_count"], 1)
        self.assertEqual(bank_report["loan_count"], 1)
        self.assertEqual(bank_report["banks"][0]["bank_id"], "BANK-CLI")
        self.assertEqual(bank_report["banks"][0]["outstanding_loan_principal_minor"], 0)
        self.assertEqual(bank_report["banks"][0]["loan_count"], 1)
        self.assertFalse(bank_report["official_world_modified"])

        code, economy_report_output = self.run_cli("--sandbox-economy-report")
        self.assertEqual(code, 0, economy_report_output)
        economy_report = json.loads(economy_report_output)
        self.assertEqual(economy_report["bank_loans"][0]["status"], "PAID")
        balances = {
            item["account_id"]: item["balance_minor"]
            for item in economy_report["accounts"]
        }
        self.assertEqual(balances["BANK-CASH-CLI"], 3000)
        self.assertEqual(balances["BANK-LOAN-CLI"], 0)
        self.assertEqual(balances["BORROWER-CASH-CLI"], 0)
        self.assertEqual(balances["BORROWER-PAYABLE-CLI"], 0)


    def test_cli_bank_deposit_account_deposit_withdrawal_and_report(self):
        owner_secret = "cli-bank-deposit-owner-secret-long"
        code, configure_output = self.run_cli(
            "--sandbox-configure-owner-auth",
            owner_passwords=[owner_secret, owner_secret],
        )
        self.assertEqual(code, 0, configure_output)

        engine = SimulationEngine(
            self.root,
            self.root / "agent_manager_data/simulator/sandbox.sqlite3",
            sandbox=True,
        )
        economy = EconomySimulator(engine)
        account_specs = (
            ("PUBLIC-RESERVE", "SYSTEM", "TREASURY", "ASSET", "DEBIT"),
            ("BANK-CASH", "BANK", "BANK-001", "ASSET", "DEBIT"),
            ("BANK-DEPOSITS", "BANK", "BANK-001", "LIABILITY", "CREDIT"),
            ("CUSTOMER-CASH", "AGENT", "CUSTOMER-001", "ASSET", "DEBIT"),
            ("CUSTOMER-DEPOSIT", "AGENT", "CUSTOMER-001", "ASSET", "DEBIT"),
            ("PUBLIC-EQUITY", "SYSTEM", "TREASURY-EQUITY", "EQUITY", "CREDIT"),
        )
        for account_id, owner_type, owner_id, account_type, normal_side in account_specs:
            if account_type == "ASSET":
                economy.open_account(account_id, owner_type, owner_id, "OWNER")
            else:
                engine.record_domain_event(
                    "economy.account_opened",
                    {
                        "account": {
                            "account_id": account_id,
                            "owner_type": owner_type,
                            "owner_id": owner_id,
                            "currency": "SRT",
                            "account_type": account_type,
                            "normal_side": normal_side,
                            "status": "ACTIVE",
                            "closed_at": "",
                        },
                        "actor_id": "OWNER",
                    },
                )

        opening_transaction = {
            "transaction_id": "TXN-BANK-DEPOSIT-OPENING-001",
            "operation_id": "OP-BANK-DEPOSIT-OPENING-001",
            "actor_id": "OWNER",
            "timestamp": "2026-01-01T00:00:00.000000Z",
            "transaction_type": "INTERNAL_TRANSFER",
            "status": "POSTED",
            "reference": "BANK-DEPOSIT-CLI-FIXTURE",
            "description": "Test-only funding for bank deposit CLI test.",
            "reverses_transaction_id": "",
        }
        opening_entries = [
            {
                "entry_id": "ENT-BANK-DEPOSIT-OPENING-001",
                "transaction_id": opening_transaction["transaction_id"],
                "account_id": "PUBLIC-RESERVE",
                "side": "DEBIT",
                "amount_minor": "5000",
            },
            {
                "entry_id": "ENT-BANK-DEPOSIT-OPENING-002",
                "transaction_id": opening_transaction["transaction_id"],
                "account_id": "PUBLIC-EQUITY",
                "side": "CREDIT",
                "amount_minor": "5000",
            },
        ]
        opening_payload = {
            "transaction": opening_transaction,
            "entries": opening_entries,
        }
        opening_payload["owner_signature"] = economy._sign_owner_payload(
            "economy.transaction_posted",
            opening_payload,
            owner_secret,
        )
        engine.record_domain_event(
            "economy.transaction_posted",
            opening_payload,
        )
        economy = EconomySimulator(engine)
        economy.transfer(
            "PUBLIC-RESERVE",
            "BANK-CASH",
            3000,
            "OWNER",
            "OP-FUND-DEPOSIT-BANK-CLI-001",
            "TEST-FUND-DEPOSIT-BANK-CLI",
            owner_secret=owner_secret,
        )
        economy.transfer(
            "PUBLIC-RESERVE",
            "CUSTOMER-CASH",
            1000,
            "OWNER",
            "OP-FUND-DEPOSIT-CUSTOMER-CLI-001",
            "TEST-FUND-DEPOSIT-CUSTOMER-CLI",
            owner_secret=owner_secret,
        )

        code, open_output = self.run_cli(
            "--sandbox-economy-open-bank-deposit-account",
            "CUSTOMER-DEPOSIT-CLI-001",
            "BANK-001",
            "BANK-CASH",
            "BANK-DEPOSITS",
            "AGENT",
            "CUSTOMER-001",
            "CUSTOMER-CASH",
            "CUSTOMER-DEPOSIT",
            "DEPOSIT-CLI-APPROVAL-001",
            owner_passwords=[owner_secret],
        )
        self.assertEqual(code, 0, open_output)
        self.assertTrue(json.loads(open_output)["created"])

        code, deposit_output = self.run_cli(
            "--sandbox-economy-deposit",
            "CUSTOMER-DEPOSIT-CLI-001",
            "400",
            "DEPOSIT-CLI-PAYMENT-001",
            owner_passwords=[owner_secret],
        )
        self.assertEqual(code, 0, deposit_output)
        self.assertEqual(json.loads(deposit_output)["balance_minor"], 400)

        code, withdrawal_output = self.run_cli(
            "--sandbox-economy-withdraw",
            "CUSTOMER-DEPOSIT-CLI-001",
            "150",
            "WITHDRAW-CLI-PAYMENT-001",
            owner_passwords=[owner_secret],
        )
        self.assertEqual(code, 0, withdrawal_output)
        self.assertEqual(json.loads(withdrawal_output)["balance_minor"], 250)

        code, report_output = self.run_cli("--sandbox-banking-report")
        self.assertEqual(code, 0, report_output)
        bank_report = json.loads(report_output)
        self.assertEqual(bank_report["bank_count"], 1)
        self.assertEqual(bank_report["deposit_account_count"], 1)
        bank = bank_report["banks"][0]
        self.assertEqual(bank["bank_id"], "BANK-001")
        self.assertEqual(bank["deposit_account_count"], 1)
        self.assertEqual(bank["customer_deposit_claims_minor"], 250)
        self.assertEqual(bank["deposit_liability_minor"], 250)
        deposit_account = bank["deposit_accounts"][0]
        self.assertEqual(deposit_account["balance_minor"], 250)
        self.assertEqual(deposit_account["payment_count"], 2)
        self.assertFalse(bank_report["official_world_modified"])

        code, economy_report_output = self.run_cli("--sandbox-economy-report")
        self.assertEqual(code, 0, economy_report_output)
        economy_report = json.loads(economy_report_output)
        balances = {
            item["account_id"]: item["balance_minor"]
            for item in economy_report["accounts"]
        }
        self.assertEqual(balances["BANK-CASH"], 3250)
        self.assertEqual(balances["BANK-DEPOSITS"], 250)
        self.assertEqual(balances["CUSTOMER-CASH"], 750)
        self.assertEqual(balances["CUSTOMER-DEPOSIT"], 250)


    def test_cli_bank_capital_contribution_updates_bank_equity_and_investor_asset(self):
        owner_secret = "cli-bank-capital-owner-secret-long"
        code, configure_output = self.run_cli(
            "--sandbox-configure-owner-auth",
            owner_passwords=[owner_secret, owner_secret],
        )
        self.assertEqual(code, 0, configure_output)

        engine = SimulationEngine(
            self.root,
            self.root / "agent_manager_data/simulator/sandbox.sqlite3",
            sandbox=True,
        )
        economy = EconomySimulator(engine)
        account_specs = (
            ("PUBLIC-RESERVE-CAPITAL", "SYSTEM", "TREASURY", "ASSET", "DEBIT"),
            ("BANK-CASH-CAPITAL", "BANK", "BANK-CAPITAL-CLI", "ASSET", "DEBIT"),
            ("BANK-EQUITY-CAPITAL", "BANK", "BANK-CAPITAL-CLI", "EQUITY", "CREDIT"),
            ("INVESTOR-CASH-CAPITAL", "ORGANIZATION", "INVESTOR-CAPITAL-ORG", "ASSET", "DEBIT"),
            ("INVESTOR-BANK-ASSET", "ORGANIZATION", "INVESTOR-CAPITAL-ORG", "ASSET", "DEBIT"),
            ("CAPITAL-TEST-EQUITY", "SYSTEM", "TREASURY-EQUITY", "EQUITY", "CREDIT"),
        )
        for account_id, owner_type, owner_id, account_type, normal_side in account_specs:
            if account_type == "ASSET":
                economy.open_account(account_id, owner_type, owner_id, "OWNER")
            else:
                engine.record_domain_event(
                    "economy.account_opened",
                    {
                        "account": {
                            "account_id": account_id,
                            "owner_type": owner_type,
                            "owner_id": owner_id,
                            "currency": "SRT",
                            "account_type": account_type,
                            "normal_side": normal_side,
                            "status": "ACTIVE",
                            "closed_at": "",
                        },
                        "actor_id": "OWNER",
                    },
                )

        opening_transaction = {
            "transaction_id": "TXN-CAPITAL-OPENING-001",
            "operation_id": "OP-CAPITAL-OPENING-001",
            "actor_id": "OWNER",
            "timestamp": "2026-01-01T00:00:00.000000Z",
            "transaction_type": "INTERNAL_TRANSFER",
            "status": "POSTED",
            "reference": "BANK-CAPITAL-CLI-OPENING",
            "description": "Test-only investor capital funding.",
            "reverses_transaction_id": "",
        }
        opening_entries = [
            {
                "entry_id": "ENT-CAPITAL-OPENING-001",
                "transaction_id": opening_transaction["transaction_id"],
                "account_id": "PUBLIC-RESERVE-CAPITAL",
                "side": "DEBIT",
                "amount_minor": "5000",
            },
            {
                "entry_id": "ENT-CAPITAL-OPENING-002",
                "transaction_id": opening_transaction["transaction_id"],
                "account_id": "CAPITAL-TEST-EQUITY",
                "side": "CREDIT",
                "amount_minor": "5000",
            },
        ]
        opening_payload = {
            "transaction": opening_transaction,
            "entries": opening_entries,
        }
        opening_payload["owner_signature"] = economy._sign_owner_payload(
            "economy.transaction_posted",
            opening_payload,
            owner_secret,
        )
        engine.record_domain_event(
            "economy.transaction_posted",
            opening_payload,
        )
        economy = EconomySimulator(engine)
        economy.transfer(
            "PUBLIC-RESERVE-CAPITAL",
            "INVESTOR-CASH-CAPITAL",
            3000,
            "OWNER",
            "OP-FUND-INVESTOR-CAPITAL-CLI-001",
            "TEST-FUND-INVESTOR-CAPITAL-CLI",
            owner_secret=owner_secret,
        )

        code, relation_output = self.run_cli(
            "--sandbox-economy-open-bank-capital-account",
            "BANK-CAPITAL-LINK-CLI-001",
            "BANK-CAPITAL-CLI",
            "BANK-CASH-CAPITAL",
            "BANK-EQUITY-CAPITAL",
            "ORGANIZATION",
            "INVESTOR-CAPITAL-ORG",
            "INVESTOR-CASH-CAPITAL",
            "INVESTOR-BANK-ASSET",
            "BANK-CAPITAL-CLI-APPROVAL-001",
            owner_passwords=[owner_secret],
        )
        self.assertEqual(code, 0, relation_output)
        self.assertTrue(json.loads(relation_output)["created"])

        code, contribution_output = self.run_cli(
            "--sandbox-economy-contribute-bank-capital",
            "BANK-CAPITAL-LINK-CLI-001",
            "2000",
            "CAPITAL-CONTRIBUTION-CLI-001",
            owner_passwords=[owner_secret],
        )
        self.assertEqual(code, 0, contribution_output)
        contribution = json.loads(contribution_output)
        self.assertTrue(contribution["paid"])
        self.assertEqual(contribution["capital_contributed_minor"], 2000)

        code, report_output = self.run_cli("--sandbox-banking-report")
        self.assertEqual(code, 0, report_output)
        bank_report = json.loads(report_output)
        self.assertEqual(bank_report["bank_count"], 1)
        bank = bank_report["banks"][0]
        self.assertEqual(bank["bank_id"], "BANK-CAPITAL-CLI")
        self.assertEqual(bank["equity_minor"], 2000)
        self.assertEqual(bank["capital_contributed_minor"], 2000)
        self.assertEqual(bank["investor_capital_assets_minor"], 2000)
        self.assertEqual(bank["capital_account_count"], 1)
        self.assertFalse(bank_report["official_world_modified"])

        code, economy_report_output = self.run_cli("--sandbox-economy-report")
        self.assertEqual(code, 0, economy_report_output)
        economy_report = json.loads(economy_report_output)
        balances = {
            item["account_id"]: item["balance_minor"]
            for item in economy_report["accounts"]
        }
        self.assertEqual(balances["BANK-CASH-CAPITAL"], 2000)
        self.assertEqual(balances["BANK-EQUITY-CAPITAL"], 2000)
        self.assertEqual(balances["INVESTOR-CASH-CAPITAL"], 1000)
        self.assertEqual(balances["INVESTOR-BANK-ASSET"], 2000)

if __name__ == "__main__":
    unittest.main()
