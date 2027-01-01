from __future__ import annotations

import json
import os
import stat
import tempfile
import unittest
from types import SimpleNamespace
from pathlib import Path

from agent_manager_v2.runtime import AgentRuntimeGateway, RuntimeGateError
from agent_manager_v2.authorization import ActorAuthenticator, AuthorizationPolicy, AuthenticatedActor
from agent_manager_v2.desktop import visible_mailbox_agent_ids
from agent_manager_v2.communication import (
    AgentMailbox,
    CommunicationError,
    CommunicationService,
)


class CommunicationServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.agents = [
            {
                "agent_id": "AGENT-A",
                "runtime_status": "verified",
                "current_organization_id": "ORG-1",
            },
            {
                "agent_id": "AGENT-B",
                "runtime_status": "verified",
                "current_organization_id": "ORG-1",
            },
            {
                "agent_id": "AGENT-C",
                "runtime_status": "verified",
                "current_organization_id": "ORG-2",
            },
            {
                "agent_id": "CANDIDATE-D",
                "runtime_status": "unverified",
                "current_organization_id": "",
            },
        ]
        self.service = CommunicationService(self.root, self.agents, enabled=True)
        self.authenticator = ActorAuthenticator("a" * 32)
        self.admin_actor = self.authenticator.authenticate("ADMIN-1", "ORG-1")
        self.admin_policy = AuthorizationPolicy(
            {("ORG-1", "communications_admin"): frozenset({"ADMIN-1"})},
            self.authenticator,
        )
        self.service.set_admin_authorization(self.admin_policy)
        self.mailbox_a = AgentMailbox(self.service, "AGENT-A")
        self.mailbox_b = AgentMailbox(self.service, "AGENT-B")
        self.mailbox_c = AgentMailbox(self.service, "AGENT-C")

    def tearDown(self):
        self.temp.cleanup()

    def _send(self, recipients=None):
        return self.mailbox_a.send(
            recipients or ["AGENT-B"],
            "Quarterly report",
            "Please prepare the first draft of the quarterly report.",
        )

    def _events(self):
        path = self.root / "agent_manager_data" / "communication" / "events.jsonl"
        return [
            json.loads(line)
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]

    def test_sent_message_is_delivered_and_status_is_derived_from_receipts(self):
        message = self._send()
        self.assertEqual(message["status"], "SENT")
        self.assertEqual(message["recipient_status"]["AGENT-B"]["status"], "SENT")

        inbox = self.mailbox_b.inbox()
        self.assertEqual(len(inbox), 1)
        self.assertEqual(inbox[0]["status"], "DELIVERED")

        read = self.mailbox_b.read(message["message_id"])
        self.assertEqual(read["status"], "READ")
        self.assertEqual(read["recipient_status"]["AGENT-B"]["status"], "READ")
        self.assertIsNotNone(read["recipient_status"]["AGENT-B"]["read_at"])

        sent = self.mailbox_a.sent()
        self.assertEqual(sent[0]["status"], "READ")
        self.assertEqual(sent[0]["recipient_status"]["AGENT-B"]["status"], "READ")

    def test_administrator_inbox_view_does_not_impersonate_agent_delivery(self):
        message = self._send()
        admin_view = self.service.admin_inbox("AGENT-B", self.admin_actor)
        self.assertEqual(len(admin_view), 1)
        self.assertEqual(admin_view[0]["status"], "SENT")
        self.assertEqual(self.mailbox_a.sent()[0]["status"], "SENT")

        agent_view = self.mailbox_b.inbox()
        self.assertEqual(agent_view[0]["status"], "DELIVERED")
        self.assertEqual(self.mailbox_a.sent()[0]["status"], "DELIVERED")


    def test_agent_message_sends_are_audited_without_content(self):
        message = self._send()
        audit_path = self.root / "agent_manager_data" / "data_access_audit.jsonl"
        rows = [json.loads(line) for line in audit_path.read_text(encoding="utf-8").splitlines()]
        send_event = next(row for row in rows if row["action"] == "send_mailbox_message")
        self.assertEqual(send_event["actor_id"], "AGENT-A")
        self.assertEqual(send_event["resource_id"], f"mailbox/{message['message_id']}")
        self.assertEqual(send_event["decision"], "ALLOWED")
        self.assertNotIn("subject", send_event)
        self.assertNotIn("body", send_event)

    def test_agent_message_send_fails_closed_when_access_audit_is_a_symlink(self):
        data_dir = self.root / "agent_manager_data"
        data_dir.mkdir(exist_ok=True)
        outside = self.root / "outside-send-audit.jsonl"
        outside.write_text("", encoding="utf-8")
        audit_path = data_dir / "data_access_audit.jsonl"
        audit_path.symlink_to(outside)
        with self.assertRaisesRegex(CommunicationError, "audit logging failed"):
            self._send()
        self.assertFalse(self.service.mailbox_file.exists())
        self.assertEqual(outside.read_text(encoding="utf-8"), "")

    def test_participant_mailbox_reads_are_audited_without_message_content(self):
        message = self._send()
        audit_path = self.root / "agent_manager_data" / "data_access_audit.jsonl"
        audit_path.write_text("", encoding="utf-8")
        self.mailbox_b.get(message["message_id"])
        with self.assertRaisesRegex(CommunicationError, "Only the original sender or a recipient"):
            self.service.get_message(message["message_id"], "AGENT-C")
        rows = [json.loads(line) for line in audit_path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([row["decision"] for row in rows], ["ALLOWED", "DENIED"])
        self.assertEqual(rows[0]["action"], "read_mailbox_message")
        self.assertEqual(rows[1]["actor_id"], "AGENT-C")
        self.assertEqual(rows[0]["resource_id"], f"mailbox/{message['message_id']}")
        self.assertNotIn("subject", rows[0])
        self.assertNotIn("body", rows[0])

    def test_mailbox_read_fails_closed_when_access_audit_is_a_symlink(self):
        message = self._send()
        data_dir = self.root / "agent_manager_data"
        outside = self.root / "outside-audit.jsonl"
        outside.write_text("", encoding="utf-8")
        audit_path = data_dir / "data_access_audit.jsonl"
        if audit_path.exists():
            audit_path.unlink()
        audit_path.symlink_to(outside)
        with self.assertRaisesRegex(CommunicationError, "audit logging failed"):
            self.mailbox_b.get(message["message_id"])
        self.assertEqual(outside.read_text(encoding="utf-8"), "")

    def test_admin_mailbox_reads_require_verified_org_scoped_grant_and_are_audited(self):
        message = self._send()
        with self.assertRaisesRegex(CommunicationError, "Administrator authentication"):
            self.service.admin_inbox("AGENT-B")
        with self.assertRaisesRegex(CommunicationError, "outside their organization"):
            self.service.admin_inbox(
                "AGENT-C",
                self.authenticator.authenticate("ADMIN-1", "ORG-1"),
            )
        forged = type("ForgedActor", (), {
            "actor_id": "ADMIN-1", "organization_id": "ORG-1", "proof": "invalid"
        })()
        with self.assertRaisesRegex(CommunicationError, "not authorized"):
            self.service.admin_inbox("AGENT-B", forged)
        rows = [
            json.loads(line)
            for line in (self.root / "agent_manager_data" / "data_access_audit.jsonl")
            .read_text(encoding="utf-8").splitlines()
        ]
        self.assertIn("DENIED", [row["decision"] for row in rows])
        self.assertTrue(any(row["action"] == "admin_read_mailbox" for row in rows))
        self.assertNotIn("body", rows[-1])


    def test_mailbox_agent_selector_is_scoped_to_admin_organization(self):
        self.assertEqual(
            visible_mailbox_agent_ids(self.service, self.admin_actor),
            ["AGENT-A", "AGENT-B"],
        )
        global_actor = self.authenticator.authenticate("GLOBAL-ADMIN", "GLOBAL")
        self.assertEqual(
            visible_mailbox_agent_ids(self.service, global_actor),
            ["AGENT-A", "AGENT-B", "AGENT-C", "CANDIDATE-D"],
        )

    def test_global_communications_admin_can_read_any_organization_mailbox(self):
        message = self._send()
        global_actor = self.authenticator.authenticate("GLOBAL-ADMIN", "GLOBAL")
        global_policy = AuthorizationPolicy(
            {("GLOBAL", "communications_admin"): frozenset({"GLOBAL-ADMIN"})},
            self.authenticator,
        )
        self.service.set_admin_authorization(global_policy)
        self.assertEqual(len(self.service.admin_inbox("AGENT-C", global_actor)), 0)
        self.assertEqual(len(self.service.admin_inbox("AGENT-B", global_actor)), 1)
        self.assertEqual(self.service.admin_inbox("AGENT-B", global_actor)[0]["message_id"], message["message_id"])
        global_send = self.service.admin_send(
            sender_id="AGENT-C",
            recipient_ids=["AGENT-A"],
            subject="Global administrator send",
            body="Authorized global send.",
            actor=global_actor,
        )
        self.assertEqual(global_send["sender_id"], "AGENT-C")




    def test_new_agent_messages_are_limited_to_verified_same_organization_peers(self):
        with self.assertRaisesRegex(CommunicationError, "same organization"):
            self.mailbox_a.send(
                ["AGENT-C"], "Cross-org", "This should be blocked."
            )
        with self.assertRaisesRegex(CommunicationError, "verified agent"):
            self.mailbox_a.send(
                ["CANDIDATE-D"], "Candidate", "Unverified recipients are blocked."
            )
        with self.assertRaisesRegex(CommunicationError, "only DIRECT or INTERNAL"):
            self.mailbox_a.send(
                ["AGENT-B"], "Public", "Agent broadcast is not allowed.",
                message_type="PUBLIC",
            )

    def test_agent_can_reply_to_an_existing_cross_organization_candidate_message(self):
        application = self.service.send(
            sender_id="CANDIDATE-D",
            recipient_ids=["AGENT-A"],
            subject="Application",
            body="I would like to apply.",
        )
        reply = self.mailbox_a.reply(
            application["message_id"],
            "Re: Application",
            "Please provide more details.",
        )
        self.assertEqual(reply["sender_id"], "AGENT-A")
        self.assertEqual(reply["recipient_ids"], ["CANDIDATE-D"])
        self.assertEqual(reply["thread_id"], application["thread_id"])

    def test_agent_threads_are_scoped_to_messages_the_agent_participates_in(self):
        original = self.service.send(
            sender_id="AGENT-A",
            recipient_ids=["AGENT-B", "AGENT-C"],
            subject="Group discussion",
            body="Initial message.",
        )
        reply = self.service.send(
            sender_id="AGENT-B",
            recipient_ids=["AGENT-A"],
            subject="Re: Group discussion",
            body="Private reply to sender.",
            reply_to=original["message_id"],
        )
        self.assertEqual(original["thread_id"], reply["thread_id"])

        agent_b_threads = self.service.list_threads("AGENT-B")
        self.assertEqual(len(agent_b_threads), 1)
        self.assertEqual(agent_b_threads[0]["message_count"], 2)
        self.assertEqual(agent_b_threads[0]["thread_id"], original["thread_id"])

        b_messages = self.service.read_thread(original["thread_id"], "AGENT-B")
        c_messages = self.service.read_thread(original["thread_id"], "AGENT-C")
        self.assertEqual([item["message_id"] for item in b_messages], [
            original["message_id"], reply["message_id"],
        ])
        self.assertEqual([item["message_id"] for item in c_messages], [
            original["message_id"],
        ])
        with self.assertRaisesRegex(CommunicationError, "unavailable"):
            self.service.read_thread(original["thread_id"], "CANDIDATE-D")

    def test_agent_mailbox_exposes_thread_list_and_thread_read(self):
        original = self._send()
        mailbox = AgentMailbox(self.service, "AGENT-B")
        threads = mailbox.threads()
        self.assertEqual(threads[0]["thread_id"], original["thread_id"])
        self.assertEqual(threads[0]["unread_count"], 1)
        messages = mailbox.thread(original["thread_id"])
        self.assertEqual(messages[0]["message_id"], original["message_id"])
        self.assertEqual(messages[0]["recipient_status"]["AGENT-B"]["status"], "READ")
        self.assertEqual(mailbox.threads()[0]["unread_count"], 0)

    def test_admin_thread_reads_are_scoped_to_selected_mailbox_and_global_grant(self):
        original = self.service.send(
            sender_id="AGENT-A",
            recipient_ids=["AGENT-B", "AGENT-C"],
            subject="Cross-org thread",
            body="Initial cross-org message.",
        )
        org_threads = self.service.admin_threads("AGENT-B", self.admin_actor)
        self.assertEqual(org_threads[0]["thread_id"], original["thread_id"])
        org_messages = self.service.admin_thread(
            "AGENT-B", original["thread_id"], self.admin_actor
        )
        self.assertEqual(len(org_messages), 1)
        with self.assertRaisesRegex(CommunicationError, "outside their organization"):
            self.service.admin_threads("AGENT-C", self.admin_actor)

        global_actor = self.authenticator.authenticate("GLOBAL-ADMIN", "GLOBAL")
        global_policy = AuthorizationPolicy(
            {("GLOBAL", "communications_admin"): frozenset({"GLOBAL-ADMIN"})},
            self.authenticator,
        )
        self.service.set_admin_authorization(global_policy)
        global_threads = self.service.admin_threads("AGENT-C", global_actor)
        self.assertEqual(global_threads[0]["thread_id"], original["thread_id"])
        global_messages = self.service.admin_thread(
            "AGENT-C", original["thread_id"], global_actor
        )
        self.assertEqual(len(global_messages), 1)
        self.assertEqual(global_messages[0]["message_id"], original["message_id"])

    def test_admin_send_requires_org_scoped_grant_and_audits_without_content(self):
        message = self.service.admin_send(
            sender_id="AGENT-A",
            recipient_ids=["AGENT-B"],
            subject="Admin send",
            body="This message body must not enter access audit records.",
            actor=self.admin_actor,
        )
        self.assertEqual(message["sender_id"], "AGENT-A")
        audit_path = self.root / "agent_manager_data" / "data_access_audit.jsonl"
        rows = [json.loads(line) for line in audit_path.read_text(encoding="utf-8").splitlines()]
        allowed_send = next(
            row for row in rows
            if row["action"] == "admin_send_as_agent" and row["decision"] == "ALLOWED"
        )
        self.assertNotIn("subject", allowed_send)
        self.assertNotIn("body", allowed_send)

        with self.assertRaisesRegex(CommunicationError, "outside their organization"):
            self.service.admin_send(
                sender_id="AGENT-C",
                recipient_ids=["AGENT-A"],
                subject="Denied",
                body="Must not be sent.",
                actor=self.admin_actor,
            )
        rows = [json.loads(line) for line in audit_path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(rows[-1]["decision"], "DENIED")

    def test_admin_mailbox_reads_are_audited_and_fail_closed(self):
        message = self._send()
        self.service.admin_inbox("AGENT-B", self.admin_actor)
        audit_path = self.root / "agent_manager_data" / "data_access_audit.jsonl"
        rows = [json.loads(line) for line in audit_path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(rows[-1]["actor_id"], "ADMIN-1")
        self.assertEqual(rows[-1]["action"], "admin_read_mailbox")
        self.assertEqual(rows[-1]["decision"], "ALLOWED")
        self.assertNotIn("subject", rows[-1])
        self.assertNotIn("body", rows[-1])

        outside = self.root / "outside-admin-audit.jsonl"
        outside.write_text("", encoding="utf-8")
        audit_path.unlink()
        audit_path.symlink_to(outside)
        with self.assertRaisesRegex(CommunicationError, "audit logging failed"):
            self.service.admin_inbox("AGENT-B", self.admin_actor)
        self.assertEqual(outside.read_text(encoding="utf-8"), "")

    def test_read_receipt_is_idempotent(self):
        message = self._send()
        first = self.mailbox_b.read(message["message_id"])
        count_after_first = len(self._events())
        second = self.mailbox_b.read(message["message_id"])
        self.assertEqual(len(self._events()), count_after_first)
        self.assertEqual(
            first["recipient_status"]["AGENT-B"]["read_at"],
            second["recipient_status"]["AGENT-B"]["read_at"],
        )

    def test_other_agent_cannot_read_or_mark_private_message_as_read(self):
        message = self._send()
        self.assertEqual(self.mailbox_c.inbox(), [])
        with self.assertRaisesRegex(CommunicationError, "Only the original sender or a recipient"):
            self.mailbox_c.get(message["message_id"])
        with self.assertRaisesRegex(CommunicationError, "Only a message recipient"):
            self.mailbox_c.read(message["message_id"])
        self.assertEqual(self.mailbox_b.get(message["message_id"])["status"], "SENT")

    def test_multi_recipient_status_tracks_each_recipient_independently(self):
        self.service.agents["AGENT-C"]["current_organization_id"] = "ORG-1"
        message = self._send(["AGENT-B", "AGENT-C"])
        self.assertEqual(message["status"], "SENT")
        self.mailbox_c.inbox()
        self.mailbox_b.read(message["message_id"])
        status = self.mailbox_a.sent()[0]
        self.assertEqual(status["status"], "PARTIALLY_READ")
        self.assertEqual(status["recipient_status"]["AGENT-B"]["status"], "READ")
        self.assertEqual(status["recipient_status"]["AGENT-C"]["status"], "DELIVERED")

        self.mailbox_c.read(message["message_id"])
        status = self.mailbox_a.sent()[0]
        self.assertEqual(status["status"], "READ")

    def test_reply_marks_original_as_replied_and_preserves_thread(self):
        original = self._send()
        reply = self.mailbox_b.reply(
            original["message_id"],
            "Re: Quarterly report",
            "I will send the draft tomorrow.",
        )
        self.assertEqual(reply["sender_id"], "AGENT-B")
        self.assertEqual(reply["recipient_ids"], ["AGENT-A"])
        self.assertEqual(reply["reply_to"], original["message_id"])
        self.assertEqual(reply["thread_id"], original["thread_id"])

        updated_original = self.mailbox_a.get(original["message_id"])
        self.assertEqual(updated_original["status"], "REPLIED")
        self.assertEqual(updated_original["replied_by"], "AGENT-B")
        self.assertEqual(self.mailbox_b.get(original["message_id"])["status"], "REPLIED")

    def test_reply_cannot_add_a_nonparticipant_to_the_original_thread(self):
        original = self._send()
        with self.assertRaisesRegex(CommunicationError, "participants in the original conversation"):
            self.mailbox_b.send(
                ["AGENT-C"],
                "Thread hijack attempt",
                "A third party must not be added to this thread.",
                reply_to=original["message_id"],
            )
        self.assertEqual(self.mailbox_c.inbox(), [])
        self.assertEqual(self.mailbox_a.get(original["message_id"])["status"], "SENT")

    def test_original_sender_follow_up_can_only_target_original_recipients(self):
        original = self._send()
        with self.assertRaisesRegex(CommunicationError, "participants in the original conversation"):
            self.mailbox_a.send(
                ["AGENT-C"],
                "Follow-up",
                "This recipient was not in the original conversation.",
                reply_to=original["message_id"],
            )
        follow_up = self.mailbox_a.send(
            ["AGENT-B"],
            "Follow-up",
            "A follow-up to the original recipient is allowed.",
            reply_to=original["message_id"],
        )
        self.assertEqual(follow_up["thread_id"], original["thread_id"])
        self.assertEqual(self.mailbox_a.get(original["message_id"])["status"], "SENT")

    def test_agent_mailbox_cannot_choose_sender_identity(self):
        sent = self.mailbox_b.send(
            ["AGENT-A"],
            "Identity test",
            "This message is sent as the bound mailbox identity.",
        )
        self.assertEqual(sent["sender_id"], "AGENT-B")
        self.assertEqual(self.mailbox_a.inbox()[-1]["sender_id"], "AGENT-B")

    def test_runtime_gateway_marks_only_its_authenticated_agents_inbox_as_read(self):
        message = self._send()
        gateway = AgentRuntimeGateway.__new__(AgentRuntimeGateway)
        gateway.root = self.root
        gateway.report = SimpleNamespace(ok=True, agents=self.agents)
        gateway.agents = {item["agent_id"]: item for item in self.agents}
        gateway.communication = self.service

        updated = gateway.mark_inbox_read(
            "AGENT-B",
            [message["message_id"]],
        )
        self.assertEqual(updated[0]["recipient_status"]["AGENT-B"]["status"], "READ")
        self.assertEqual(self.mailbox_a.sent()[0]["status"], "READ")

        with self.assertRaisesRegex(RuntimeGateError, "Unknown agent ID"):
            gateway.mark_inbox_read("UNKNOWN-AGENT", [message["message_id"]])

    def test_unverified_agent_cannot_bind_runtime_mailbox(self):
        with self.assertRaisesRegex(CommunicationError, "not runtime-verified"):
            AgentMailbox(self.service, "CANDIDATE-D")

    def test_common_credentials_are_rejected_in_subject_and_body(self):
        with self.assertRaisesRegex(CommunicationError, "appears to contain a credential"):
            self.mailbox_a.send(
                ["AGENT-B"],
                "password=not-for-mail",
                "Please review the report.",
            )
        with self.assertRaisesRegex(CommunicationError, "appears to contain a credential"):
            self.mailbox_a.send(
                ["AGENT-B"],
                "Credential reminder",
                "Authorization header: Bearer abc123",
            )

    def test_internal_messages_cannot_cross_organization_boundaries(self):
        with self.assertRaisesRegex(CommunicationError, "must belong"):
            self.service.send(
                sender_id="AGENT-A",
                recipient_ids=["AGENT-C"],
                subject="Internal",
                body="This must stay inside one organization.",
                message_type="INTERNAL",
            )

    def test_permissions_are_restricted_for_local_mailbox_files(self):
        message = self._send()
        self.mailbox_b.inbox()
        self.assertTrue(message["message_id"])
        base = self.root / "agent_manager_data" / "communication"
        self.assertEqual(stat.S_IMODE(base.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE((base / "messages.jsonl").stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE((base / "events.jsonl").stat().st_mode), 0o600)

    def test_disabled_service_does_not_create_storage_or_allow_send(self):
        disabled_root = self.root / "disabled"
        disabled = CommunicationService(disabled_root, self.agents, enabled=False)
        self.assertFalse((disabled_root / "agent_manager_data").exists())
        with self.assertRaisesRegex(CommunicationError, "disabled"):
            disabled.send(
                "AGENT-A", ["AGENT-B"], "Disabled", "No message should be written."
            )
        self.assertFalse((disabled_root / "agent_manager_data").exists())

    def test_corrupted_event_log_fails_closed(self):
        self._send()
        events = self.root / "agent_manager_data" / "communication" / "events.jsonl"
        with events.open("a", encoding="utf-8") as stream:
            stream.write("{broken json}\n")
        with self.assertRaisesRegex(CommunicationError, "corrupted"):
            self.mailbox_a.sent()

    def test_status_event_log_contains_no_message_content(self):
        message = self._send()
        self.mailbox_b.inbox()
        events_path = self.root / "agent_manager_data" / "communication" / "events.jsonl"
        events_text = events_path.read_text(encoding="utf-8")
        self.assertNotIn(message["subject"], events_text)
        self.assertNotIn(message["body"], events_text)
        self.assertIn("DELIVERED", events_text)

    def test_symlinked_mailbox_storage_cannot_escape_configured_root(self):
        external = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(external, ignore_errors=True))
        data_dir = self.root / "agent_manager_data"
        data_dir.mkdir()
        (data_dir / "communication").symlink_to(external, target_is_directory=True)
        service = CommunicationService(self.root, self.agents, enabled=True)
        with self.assertRaisesRegex(CommunicationError, "escapes"):
            service.send(
                "AGENT-A",
                ["AGENT-B"],
                "Path traversal",
                "This should not be written outside the configured root.",
            )
        self.assertEqual(list(external.iterdir()), [])

    def test_tampered_status_event_from_non_recipient_fails_closed(self):
        message = self._send()
        self.mailbox_b.inbox()
        events_path = self.root / "agent_manager_data" / "communication" / "events.jsonl"
        events = [
            json.loads(line)
            for line in events_path.read_text(encoding="utf-8").splitlines()
        ]
        events[0]["actor_id"] = "AGENT-C"
        events[0]["event_id"] = (
            f"{message['message_id']}:{events[0]['event_type']}:AGENT-C"
        )
        events_path.write_text(
            "".join(json.dumps(item) + "\n" for item in events),
            encoding="utf-8",
        )
        with self.assertRaisesRegex(CommunicationError, "non-recipient"):
            self.mailbox_a.sent()

    def test_sender_and_nonparticipant_cannot_mark_message_read(self):
        message = self._send()
        self.mailbox_b.inbox()
        with self.assertRaisesRegex(CommunicationError, "Only a message recipient"):
            self.mailbox_a.read(message["message_id"])
        with self.assertRaisesRegex(CommunicationError, "Only a conversation participant"):
            self.service._record_status_event(
                message["message_id"], "REPLIED", "AGENT-C"
            )


if __name__ == "__main__":
    unittest.main()
