from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from agent_manager_v2.cycles import CycleError, CycleRunner, extract_agent_mail_action


class AgentMailActionTests(unittest.TestCase):
    def test_extracts_one_direct_message_and_removes_action_block(self):
        answer = (
            "I finished the analysis.\n"
            "<AI_CORPO_MAIL>\n"
            '{"to":["AGENT-B"],"subject":"Review","body":"Please review section 2.","type":"DIRECT"}\n'
            "</AI_CORPO_MAIL>"
        )
        cleaned, action = extract_agent_mail_action(answer)
        self.assertEqual(cleaned, "I finished the analysis.")
        self.assertEqual(action, {
            "to": ["AGENT-B"],
            "subject": "Review",
            "body": "Please review section 2.",
            "type": "DIRECT",
        })

    def test_extracts_reply_action_without_explicit_recipients(self):
        answer = (
            "<AI_CORPO_MAIL>"
            '{"reply_to":"MESSAGE-1","subject":"Re: Review","body":"I will review it."}'
            "</AI_CORPO_MAIL>"
        )
        cleaned, action = extract_agent_mail_action(answer)
        self.assertEqual(cleaned, "")
        self.assertEqual(action, {
            "reply_to": "MESSAGE-1",
            "subject": "Re: Review",
            "body": "I will review it.",
        })

    def test_no_action_leaves_answer_unchanged(self):
        answer = "No message needs to be sent."
        self.assertEqual(extract_agent_mail_action(answer), (answer, None))

    def test_malformed_or_unsafe_actions_are_rejected(self):
        invalid = [
            "<AI_CORPO_MAIL>{bad json}</AI_CORPO_MAIL>",
            '<AI_CORPO_MAIL>{"to":["AGENT-B"],"subject":"x","body":"y","type":"PUBLIC"}</AI_CORPO_MAIL>',
            '<AI_CORPO_MAIL>{"to":["AGENT-B"],"subject":"x","body":"y","extra":"no"}</AI_CORPO_MAIL>',
            '<AI_CORPO_MAIL>{"to":[],"subject":"x","body":"y"}</AI_CORPO_MAIL>',
            '<AI_CORPO_MAIL>{"to":["AGENT-B"],"subject":"x","body":"y"}</AI_CORPO_MAIL>'
            '<AI_CORPO_MAIL>{"to":["AGENT-C"],"subject":"z","body":"q"}</AI_CORPO_MAIL>',
        ]
        for answer in invalid:
            with self.subTest(answer=answer):
                with self.assertRaises(CycleError):
                    extract_agent_mail_action(answer)

    def test_cycle_runner_dispatches_new_messages_through_identity_bound_mailbox(self):
        mailbox = SimpleNamespace(send=Mock(return_value={"message_id": "M-1"}), reply=Mock())
        runner = CycleRunner.__new__(CycleRunner)
        runner.gateway = SimpleNamespace(mailbox_for=Mock(return_value=mailbox))
        action = {
            "to": ["AGENT-B"],
            "subject": "Coordination",
            "body": "Please take task B.",
            "type": "DIRECT",
        }
        result = runner._execute_mail_action("AGENT-A", action)
        self.assertEqual(result["message_id"], "M-1")
        runner.gateway.mailbox_for.assert_called_once_with("AGENT-A")
        mailbox.send.assert_called_once_with(
            ["AGENT-B"], "Coordination", "Please take task B.", message_type="DIRECT"
        )
        mailbox.reply.assert_not_called()

    def test_cycle_runner_dispatches_replies_through_thread_reply_api(self):
        mailbox = SimpleNamespace(send=Mock(), reply=Mock(return_value={"message_id": "M-2"}))
        runner = CycleRunner.__new__(CycleRunner)
        runner.gateway = SimpleNamespace(mailbox_for=Mock(return_value=mailbox))
        action = {
            "reply_to": "M-1",
            "subject": "Re: Coordination",
            "body": "I will do that.",
        }
        result = runner._execute_mail_action("AGENT-A", action)
        self.assertEqual(result["message_id"], "M-2")
        mailbox.reply.assert_called_once_with("M-1", "Re: Coordination", "I will do that.")
        mailbox.send.assert_not_called()


if __name__ == "__main__":
    unittest.main()
