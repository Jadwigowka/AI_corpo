import json
import tempfile
import unittest
from pathlib import Path

from agent_manager_v2.data_access import (
    DataAccessDenied,
    DataAccessPolicy,
    DataResource,
    load_data_access_grants,
)


class DataAccessPolicyTests(unittest.TestCase):
    def setUp(self):
        self.policy = DataAccessPolicy({
            ("CORP-A", "organization_member", "read"): frozenset({"A-1", "A-2"}),
            ("CORP-A", "hr_reader", "read"): frozenset({"A-HR"}),
            ("CORP-A", "hr_writer", "write"): frozenset({"A-HR"}),
        })

    def authorize(self, actor, actor_org, action, resource):
        return self.policy.authorize(
            actor_id=actor,
            actor_organization_id=actor_org,
            action=action,
            resource=resource,
        )

    def test_public_read_is_available_without_organization_grant(self):
        self.authorize("A-1", None, "read", DataResource("world", "PUBLIC"))

    def test_private_data_is_owner_only(self):
        resource = DataResource("memory:A-1", "PRIVATE", owner_id="A-1")
        self.authorize("A-1", "CORP-A", "read", resource)
        with self.assertRaises(DataAccessDenied):
            self.authorize("A-2", "CORP-A", "read", resource)

    def test_private_owner_can_write_but_other_agent_cannot(self):
        resource = DataResource("memory:A-1", "PRIVATE", owner_id="A-1")
        self.authorize("A-1", "CORP-A", "write", resource)
        with self.assertRaises(DataAccessDenied):
            self.authorize("A-2", "CORP-A", "write", resource)

    def test_organization_data_requires_membership_grant(self):
        resource = DataResource("docs:CORP-A", "ORGANIZATION", organization_id="CORP-A")
        self.authorize("A-1", "CORP-A", "read", resource)
        with self.assertRaises(DataAccessDenied):
            self.authorize("A-9", "CORP-A", "read", resource)

    def test_cross_organization_access_is_denied_even_with_matching_actor_id(self):
        resource = DataResource("docs:CORP-A", "ORGANIZATION", organization_id="CORP-A")
        with self.assertRaises(DataAccessDenied):
            self.authorize("A-1", "CORP-B", "read", resource)

    def test_confidential_data_requires_specific_role_and_action(self):
        resource = DataResource(
            "hr:CORP-A", "CONFIDENTIAL",
            organization_id="CORP-A", required_role="hr_reader",
        )
        self.authorize("A-HR", "CORP-A", "read", resource)
        with self.assertRaises(DataAccessDenied):
            self.authorize("A-1", "CORP-A", "read", resource)
        with self.assertRaises(DataAccessDenied):
            self.authorize("A-HR", "CORP-A", "write", resource)

    def test_secret_data_is_never_available_through_local_acl(self):
        with self.assertRaises(DataAccessDenied):
            self.authorize("A-1", None, "read", DataResource("secret", "SECRET"))

    def test_missing_acl_file_means_no_grants(self):
        with tempfile.TemporaryDirectory() as temporary:
            self.assertEqual(load_data_access_grants(temporary), {})

    def test_acl_loader_rejects_duplicate_and_unknown_grants(self):
        with tempfile.TemporaryDirectory() as temporary:
            data_dir = Path(temporary) / "agent_manager_data"
            data_dir.mkdir()
            path = data_dir / "data_access_permissions.json"
            payload = {
                "version": 1,
                "grants": [
                    {"organization_id": "CORP-A", "role": "hr_reader",
                     "action": "read", "actor_ids": ["A-HR"]},
                    {"organization_id": "CORP-A", "role": "hr_reader",
                     "action": "read", "actor_ids": ["A-OTHER"]},
                ],
            }
            path.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_data_access_grants(temporary)
            payload["grants"][0]["role"] = "superuser"
            payload["grants"].pop()
            path.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_data_access_grants(temporary)


if __name__ == "__main__":
    unittest.main()
