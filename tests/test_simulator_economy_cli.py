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

    def run_cli(self, *arguments):
        output = io.StringIO()
        with patch(
            "sys.argv",
            ["simulator", "--root", str(self.root), *arguments],
        ), redirect_stdout(output):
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


if __name__ == "__main__":
    unittest.main()
