import json
import tempfile
import unittest
import uuid
from pathlib import Path

from agent_manager_v2.sessions import ManualChatStore, SessionError
from agent_manager_v2.data_access import (
    DataAccessDenied,
    DataAccessPolicy,
    DataResource,
    load_data_access_grants,
    AuditedDataAccess,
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

    def test_audited_access_records_allowed_and_denied_without_content(self):
        with tempfile.TemporaryDirectory() as temporary:
            access = AuditedDataAccess(temporary, self.policy)
            resource = DataResource("memory:A-1", "PRIVATE", owner_id="A-1")
            access.authorize(
                actor_id="A-1", actor_organization_id="CORP-A",
                action="read", resource=resource,
            )
            with self.assertRaises(DataAccessDenied):
                access.authorize(
                    actor_id="A-2", actor_organization_id="CORP-A",
                    action="read", resource=resource,
                )
            audit = Path(temporary) / "agent_manager_data" / "data_access_audit.jsonl"
            rows = [json.loads(line) for line in audit.read_text(encoding="utf-8").splitlines()]
            self.assertEqual([row["decision"] for row in rows], ["ALLOWED", "DENIED"])
            self.assertNotIn("content", rows[0])
            self.assertEqual(audit.stat().st_mode & 0o777, 0o600)

    def test_audit_symlink_fails_closed(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            data_dir = root / "agent_manager_data"
            data_dir.mkdir()
            outside = root / "outside.jsonl"
            outside.write_text("", encoding="utf-8")
            (data_dir / "data_access_audit.jsonl").symlink_to(outside)
            access = AuditedDataAccess(root, self.policy)
            with self.assertRaises(DataAccessDenied):
                access.authorize(
                    actor_id="A-1", actor_organization_id="CORP-A",
                    action="read",
                    resource=DataResource("memory:A-1", "PRIVATE", owner_id="A-1"),
                )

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


class ManualChatStorageIsolationTests(unittest.TestCase):
    def test_chat_files_and_directories_are_owner_only(self):
        import os
        if os.name != "posix":
            self.skipTest("POSIX permission bits are not available.")
        with tempfile.TemporaryDirectory() as temporary:
            store = ManualChatStore(Path(temporary))
            chat_id = str(uuid.uuid4())
            store.save("AGENT-001", chat_id, [{"role": "user", "content": "private"}])
            data_dir = Path(temporary) / "agent_manager_data"
            agent_dir = data_dir / "AGENT-001"
            chats_dir = agent_dir / "chats"
            chat_file = chats_dir / f"{chat_id}.json"
            self.assertEqual(data_dir.stat().st_mode & 0o777, 0o700)
            self.assertEqual(agent_dir.stat().st_mode & 0o777, 0o700)
            self.assertEqual(chats_dir.stat().st_mode & 0o777, 0o700)
            self.assertEqual(chat_file.stat().st_mode & 0o777, 0o600)
            self.assertEqual(store.load("AGENT-001", chat_id)[0]["content"], "private")

    def test_existing_chat_permissions_are_restricted_when_read(self):
        import os
        if os.name != "posix":
            self.skipTest("POSIX permission bits are not available.")
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            store = ManualChatStore(root)
            chat_id = str(uuid.uuid4())
            folder = root / "agent_manager_data" / "AGENT-001" / "chats"
            folder.mkdir(parents=True)
            chat_file = folder / f"{chat_id}.json"
            chat_file.write_text(json.dumps({
                "agent_id": "AGENT-001",
                "chat_id": chat_id,
                "messages": [{"role": "user", "content": "legacy"}],
            }), encoding="utf-8")
            os.chmod(root / "agent_manager_data", 0o755)
            os.chmod(folder.parent, 0o755)
            os.chmod(folder, 0o755)
            os.chmod(chat_file, 0o644)
            store.load("AGENT-001", chat_id)
            self.assertEqual((root / "agent_manager_data").stat().st_mode & 0o777, 0o700)
            self.assertEqual(folder.stat().st_mode & 0o777, 0o700)
            self.assertEqual(chat_file.stat().st_mode & 0o777, 0o600)

    def test_chat_storage_rejects_agent_directory_symlink_escape(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            outside = root / "outside"
            outside.mkdir()
            data_dir = root / "agent_manager_data"
            data_dir.mkdir()
            (data_dir / "AGENT-001").symlink_to(outside, target_is_directory=True)
            store = ManualChatStore(root)
            with self.assertRaises(SessionError):
                store.list("AGENT-001")

    def test_chat_storage_rejects_chat_file_symlink(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            store = ManualChatStore(root)
            chat_id = str(uuid.uuid4())
            folder = store._prepare_folder("AGENT-001")
            outside = root / "outside.json"
            outside.write_text('{"agent_id":"AGENT-001","chat_id":"' + chat_id + '","messages":[]}', encoding="utf-8")
            (folder / f"{chat_id}.json").symlink_to(outside)
            with self.assertRaises(SessionError):
                store.load("AGENT-001", chat_id)


if __name__ == "__main__":
    unittest.main()
