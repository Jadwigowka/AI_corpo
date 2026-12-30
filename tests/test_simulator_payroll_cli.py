from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from simulator.__main__ import main


class PayrollCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "core").mkdir()
        (self.root / "core/WORLD_CONFIG.json").write_text(json.dumps({
            "world_id": "AI-SOCIETY-PAYROLL-CLI-TEST",
            "name": "Payroll CLI Test World",
            "runtime_status": "STOPPED",
            "simulation_time": "2026-01-01T00:00:00Z",
        }), encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def test_set_tax_policy_command_passes_owner_approved_terms(self):
        output = io.StringIO()
        with (
            patch(
                "sys.argv",
                [
                    "simulator", "--root", str(self.root),
                    "--sandbox-payroll-set-tax-policy",
                    "POLICY-001", "ACME-001", "1000", "2026-01",
                    "PUBLIC-TAX", "LAW-TAX-001", "OWNER-TAX-APPROVAL-001",
                ],
            ),
            patch("simulator.__main__.getpass", return_value="owner-secret"),
            patch(
                "simulator.__main__.PayrollSimulator.set_withholding_policy",
                return_value={"created": True, "owner_approved": True},
            ) as set_policy,
            redirect_stdout(output),
        ):
            code = main()

        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output.getvalue())["owner_approved"], True)
        set_policy.assert_called_once_with(
            "POLICY-001", "ACME-001", 1000, "2026-01",
            "PUBLIC-TAX", "LAW-TAX-001", "OWNER-TAX-APPROVAL-001",
            "owner-secret",
        )

    def test_reverse_withholding_command_requires_owner_secret(self):
        output = io.StringIO()
        with (
            patch(
                "sys.argv",
                [
                    "simulator", "--root", str(self.root),
                    "--sandbox-payroll-reverse-withholding",
                    "TXN-00000001", "correct a mistaken withholding",
                ],
            ),
            patch("simulator.__main__.getpass", return_value="owner-secret"),
            patch(
                "simulator.__main__.EconomySimulator.reverse_payroll_withholding",
                return_value={"reversed": True, "created": True},
            ) as reverse,
            redirect_stdout(output),
        ):
            code = main()

        self.assertEqual(code, 0)
        self.assertTrue(json.loads(output.getvalue())["reversed"])
        reverse.assert_called_once_with(
            "TXN-00000001",
            "correct a mistaken withholding",
            "owner-secret",
        )

    def test_payroll_report_command_uses_isolated_sandbox(self):
        output = io.StringIO()
        with patch(
            "sys.argv",
            ["simulator", "--root", str(self.root), "--sandbox-payroll-report"],
        ), redirect_stdout(output):
            code = main()

        report = json.loads(output.getvalue())
        self.assertEqual(code, 0)
        self.assertEqual(report["mode"], "SANDBOX")
        self.assertEqual(report["salary_policy_count"], 0)
        self.assertEqual(report["completed_batch_count"], 0)
        self.assertTrue(report["official_world_modified"] is False)
        self.assertTrue(
            (self.root / "agent_manager_data/simulator/sandbox.sqlite3").is_file()
        )
        self.assertFalse(
            (self.root / "agent_manager_data/simulator/world.sqlite3").exists()
        )


if __name__ == "__main__":
    unittest.main()
