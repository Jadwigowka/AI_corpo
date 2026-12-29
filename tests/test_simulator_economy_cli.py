from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from simulator.__main__ import main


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

if __name__ == "__main__":
    unittest.main()
