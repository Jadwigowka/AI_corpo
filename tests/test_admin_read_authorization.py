import json
import tempfile
import unittest
from pathlib import Path

from agent_manager_v2.authorization import (
    ActorAuthenticator,
    AuthorizationError,
    AuthorizationPolicy,
    authorize_audited_capability,
    authorize_audited_read,
    load_domain_permission_grants,
)


class AuditedAdminReadTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.authenticator = ActorAuthenticator("admin-report-auth-secret-at-least-32-bytes")
        self.actor = self.authenticator.authenticate("ADMIN-001", "CORP-A")
        self.policy = AuthorizationPolicy(
            {
                ("GLOBAL", "platform_audit_reader"): frozenset({"ADMIN-001"}),
                ("GLOBAL", "domain_report_reader"): frozenset({"ADMIN-001"}),
                ("CORP-A", "agent_runtime_operator"): frozenset({"ADMIN-001"}),
            },
            self.authenticator,
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_allowed_report_read_is_audited_without_report_content(self):
        authorize_audited_read(
            self.root, self.policy, self.actor,
            "platform_audit_reader", "read_platform_audit", "reports/platform_audit",
        )
        audit = self.root / "agent_manager_data" / "data_access_audit.jsonl"
        rows = [json.loads(line) for line in audit.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["decision"], "ALLOWED")
        self.assertEqual(rows[0]["actor_id"], "ADMIN-001")
        self.assertEqual(rows[0]["actor_organization_id"], "CORP-A")
        self.assertEqual(rows[0]["classification"], "CONFIDENTIAL")
        self.assertNotIn("content", rows[0])
        self.assertNotIn("report", rows[0])

    def test_agent_registry_role_is_organization_scoped(self):
        other_org_actor = self.authenticator.authenticate("ADMIN-001", "CORP-B")
        org_policy = AuthorizationPolicy(
            {("CORP-A", "agent_registry_reader"): frozenset({"ADMIN-001"})},
            self.authenticator,
        )
        with self.assertRaises(AuthorizationError):
            authorize_audited_read(
                self.root, org_policy, other_org_actor,
                "agent_registry_reader", "read_agent_registry_view", "agent_registry",
            )

    def test_global_report_role_cannot_be_granted_by_an_ordinary_org_scoped_entry(self):
        org_only_policy = AuthorizationPolicy(
            {("CORP-A", "platform_audit_reader"): frozenset({"ADMIN-001"})},
            self.authenticator,
        )
        with self.assertRaises(AuthorizationError):
            authorize_audited_read(
                self.root, org_only_policy, self.actor,
                "platform_audit_reader", "read_platform_audit", "reports/platform_audit",
            )

    def test_missing_role_is_denied_and_audited(self):
        with self.assertRaises(AuthorizationError):
            authorize_audited_read(
                self.root, AuthorizationPolicy({}, self.authenticator), self.actor,
                "domain_report_reader", "read_domain_hr_snapshot", "reports/domain_hr_snapshot",
            )
        audit = self.root / "agent_manager_data" / "data_access_audit.jsonl"
        rows = [json.loads(line) for line in audit.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(rows[-1]["decision"], "DENIED")

    def test_forged_actor_is_denied_and_audited(self):
        from dataclasses import replace
        forged = replace(self.actor, proof="invalid")
        with self.assertRaises(AuthorizationError):
            authorize_audited_read(
                self.root, self.policy, forged,
                "platform_audit_reader", "read_platform_audit", "reports/platform_audit",
            )
        audit = self.root / "agent_manager_data" / "data_access_audit.jsonl"
        rows = [json.loads(line) for line in audit.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(rows[-1]["decision"], "DENIED")

    def test_audit_symlink_blocks_authorized_report_read(self):
        data_dir = self.root / "agent_manager_data"
        data_dir.mkdir()
        outside = self.root / "outside.jsonl"
        outside.write_text("", encoding="utf-8")
        (data_dir / "data_access_audit.jsonl").symlink_to(outside)
        with self.assertRaises(AuthorizationError):
            authorize_audited_read(
                self.root, self.policy, self.actor,
                "platform_audit_reader", "read_platform_audit", "reports/platform_audit",
            )
        self.assertEqual(outside.read_text(encoding="utf-8"), "")

    def test_runtime_operator_capability_is_audited(self):
        authorize_audited_capability(
            self.root, self.policy, self.actor,
            "agent_runtime_operator", "start_agent_runtime", "agent_runtime/cycles",
        )
        audit = self.root / "agent_manager_data" / "data_access_audit.jsonl"
        rows = [json.loads(line) for line in audit.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(rows[-1]["action"], "start_agent_runtime")
        self.assertEqual(rows[-1]["decision"], "ALLOWED")

    def test_domain_permission_loader_rejects_symlink_configuration(self):
        data_dir = self.root / "agent_manager_data"
        data_dir.mkdir()
        outside = self.root / "outside-permissions.json"
        outside.write_text(json.dumps({"version": 1, "grants": []}), encoding="utf-8")
        (data_dir / "domain_permissions.json").symlink_to(outside)
        with self.assertRaises(ValueError):
            load_domain_permission_grants(self.root)

    def test_domain_grant_loader_accepts_report_reader_roles(self):
        data_dir = self.root / "agent_manager_data"
        data_dir.mkdir()
        path = data_dir / "domain_permissions.json"
        path.write_text(json.dumps({
            "version": 1,
            "grants": [
                {"organization_id": "GLOBAL", "role": "platform_audit_reader", "actor_ids": ["ADMIN-001"]},
                {"organization_id": "GLOBAL", "role": "domain_report_reader", "actor_ids": ["ADMIN-001"]},
                {"organization_id": "CORP-A", "role": "agent_registry_reader", "actor_ids": ["ADMIN-001"]},
                {"organization_id": "CORP-A", "role": "agent_runtime_operator", "actor_ids": ["ADMIN-001"]},
                {"organization_id": "GLOBAL", "role": "company_simulator_operator", "actor_ids": ["ADMIN-001"]},
                {"organization_id": "GLOBAL", "role": "shared_memory_admin", "actor_ids": ["ADMIN-001"]},
                {"organization_id": "GLOBAL", "role": "simulator_proposal_reviewer", "actor_ids": ["ADMIN-001"]},
                {"organization_id": "GLOBAL", "role": "usage_report_reader", "actor_ids": ["ADMIN-001"]},
            ],
        }), encoding="utf-8")
        grants = load_domain_permission_grants(self.root)
        self.assertIn(("GLOBAL", "platform_audit_reader"), grants)
        self.assertIn(("GLOBAL", "domain_report_reader"), grants)
        self.assertIn(("CORP-A", "agent_registry_reader"), grants)
        self.assertIn(("CORP-A", "agent_runtime_operator"), grants)
        self.assertIn(("GLOBAL", "company_simulator_operator"), grants)
        self.assertIn(("GLOBAL", "shared_memory_admin"), grants)
        self.assertIn(("GLOBAL", "simulator_proposal_reviewer"), grants)
        self.assertIn(("GLOBAL", "usage_report_reader"), grants)


if __name__ == "__main__":
    unittest.main()
