from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from agent_manager_v2.platform_audit import PlatformAuditor


class PlatformAuditorTests(unittest.TestCase):
    def make_root(self, root: Path) -> None:
        files = {
            "core/WORLD_CONFIG.json": {
                "runtime_status": "STOPPED",
                "currency_status": "INACTIVE",
                "government_status": "INACTIVE",
                "banking_status": "INACTIVE",
                "society_status": "INACTIVE",
                "politics_status": "INACTIVE",
                "financial_operations_enabled": False,
                "currency_issuance_enabled": False,
                "owner_approval_required_for_issuance": True,
                "agent_autostart_enabled": False,
                "organizations": {
                    "AI-CORPO-000": "EXISTING_ORGANIZATION",
                    "CORP-001": "INACTIVE",
                    "CORP-002": "INACTIVE",
                },
            },
            "society/registry/agents.csv": "agent_id,employment_status\n",
            "organizations/REGISTRY.csv": "organization_id,name\n",
            "society/applications/APPLICATIONS.csv": (
                "application_id,agent_id,organization_id,opening_id,position_id,position_title_snapshot,"
                "submitted_at,status,status_updated_at,applicant_note,decision_by,decision_note,offer_reference,expires_at,source_reference\n"
            ),
            "society/applications/RECRUITMENT_OPENINGS.csv": (
                "opening_id,organization_id,position_id,position_title_snapshot,status,opened_at,closes_at,"
                "approved_by,approval_reference,max_applications,source_reference\n"
            ),
            "government/LAWS/FOUNDATIONAL_LAW.md": "draft",
            "government/LAWS/OWNER_APPROVAL_POLICY.md": "owner only",
            "economy/LABOR_AND_COST_OF_LIVING.md": "design only",
            "economy/issuance/README.md": "inactive",
            "economy/ledger/README.md": "inactive",
            "economy/ledger/ACCOUNTS.csv": "account_id,owner_type,owner_id,currency,account_type,normal_side,status,closed_at\n",
            "economy/ledger/TRANSACTIONS.csv": "transaction_id,operation_id,actor_id,timestamp,transaction_type,status,reference,description,reverses_transaction_id\n",
            "economy/ledger/JOURNAL.csv": "entry_id,transaction_id,account_id,side,amount_minor\n",
            "simulator_development/REWARD_POLICY.md": "reward policy design only",
            "simulator_development/REWARDS.csv": "reward_id,proposal_id,agent_id,feature_name,accepted_at,accepted_by,amount_minor,currency,budget_account_id,payout_status,transaction_id\n",
            "shared_memory/README.md": "design only",
        }
        for relative, value in files.items():
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            content = json.dumps(value) if isinstance(value, dict) else value
            path.write_text(content, encoding="utf-8")
        hr = root / "organizations/corporations/AI-CORPO-000/HR/pracownicy.csv"
        hr.parent.mkdir(parents=True, exist_ok=True)
        hr.write_text("employee_id,status\n", encoding="utf-8")

    def test_valid_platform_is_read_only_and_reports_modules(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.make_root(root)
            report = PlatformAuditor(root).run()
            self.assertTrue(report.ok, report.errors)
            self.assertEqual(report.counts["agents"], 0)
            self.assertEqual(report.counts["organizations"], 0)
            self.assertEqual(report.counts["applications"], 0)
            self.assertEqual(report.counts["recruitment_openings"], 0)
            self.assertEqual(report.counts["economy_accounts"], 0)
            self.assertEqual(report.counts["economy_transactions"], 0)
            self.assertEqual(report.counts["economy_journal_entries"], 0)
            self.assertEqual(report.counts["simulator_development_rewards"], 0)
            economy_module = next(module for module in report.modules if module.module_id == "economy")
            self.assertEqual(economy_module.status, "LEDGER_SCHEMA_READY_INACTIVE")
            self.assertEqual(len(report.modules), 11)
            self.assertEqual(
                json.loads((root / "core/WORLD_CONFIG.json").read_text())["runtime_status"],
                "STOPPED",
            )

    def test_detects_unsafe_world_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.make_root(root)
            config_path = root / "core/WORLD_CONFIG.json"
            config = json.loads(config_path.read_text())
            config["currency_issuance_enabled"] = True
            config_path.write_text(json.dumps(config), encoding="utf-8")
            report = PlatformAuditor(root).run()
            self.assertFalse(report.ok)
            self.assertTrue(any("currency_issuance_enabled" in error for error in report.errors))

    def test_detects_invalid_recruitment_registry(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.make_root(root)
            path = root / "society/applications/RECRUITMENT_OPENINGS.csv"
            path.write_text("wrong,header\n", encoding="utf-8")
            report = PlatformAuditor(root).run()
            self.assertFalse(report.ok)
            self.assertTrue(any("Recruitment registries" in error for error in report.errors))

    def test_invalid_economy_ledger_fails_platform_audit(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.make_root(root)
            path = root / "economy/ledger/JOURNAL.csv"
            path.write_text("invalid,header\n", encoding="utf-8")
            report = PlatformAuditor(root).run()
            self.assertFalse(report.ok)
            self.assertTrue(any("Economy ledger validation" in error for error in report.errors))

    def test_rejects_unsafe_organization_id_before_reading_hr_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.make_root(root)
            path = root / "organizations/REGISTRY.csv"
            path.write_text(
                "organization_id,name,type,status,industry,profile_path,agents_enabled,financial_operations_enabled\n"
                "../../outside,Unsafe,CORPORATION,EXISTING,TEST,profile.md,false,false\n",
                encoding="utf-8",
            )
            report = PlatformAuditor(root).run()
            self.assertFalse(report.ok)
            self.assertTrue(any("unsafe organization_id" in error for error in report.errors))

    def test_missing_policy_file_fails_audit(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.make_root(root)
            (root / "government/LAWS/OWNER_APPROVAL_POLICY.md").unlink()
            report = PlatformAuditor(root).run()
            self.assertFalse(report.ok)
            self.assertTrue(any("owner_approval" in error for error in report.errors))


if __name__ == "__main__":
    unittest.main()
