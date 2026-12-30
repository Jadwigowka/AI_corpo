from __future__ import annotations

import io
import sys
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import Mock, patch


class AgentManagerCliAccessTests(unittest.TestCase):
    def setUp(self):
        self.actor = SimpleNamespace(actor_id="ADMIN-A", organization_id="ORG-A")
        self.policy = object()
        self.report = SimpleNamespace(
            ok=True,
            errors=[],
            agents=[
                {"agent_id": "AGENT-A", "current_organization_id": "ORG-A"},
                {"agent_id": "AGENT-B", "current_organization_id": "ORG-B"},
                {
                    "agent_id": "AGENT-CONFLICT",
                    "current_organization_id": "ORG-A",
                    "hr_employee_id": "HR-B",
                },
            ],
            hr_records={"HR-B": {"_organization_id": "ORG-B"}},
            launchable_agents=["AGENT-A", "AGENT-B", "AGENT-CONFLICT"],
        )

    def _run_registry_command(self, command):
        from agent_manager_v2.__main__ import main

        output = io.StringIO()
        with (
            patch.object(sys, "argv", ["agent-manager", "--root", "/tmp/ai-corpo-cli-test", command]),
            patch("agent_manager_v2.__main__._authenticate_cli_admin", return_value=(self.actor, self.policy)),
            patch("agent_manager_v2.__main__.authorize_audited_read"),
            patch("agent_manager_v2.__main__.RegistryLoader") as loader,
            redirect_stdout(output),
        ):
            loader.return_value.load.return_value = self.report
            code = main()
        return code, output.getvalue()

    def test_list_only_prints_agents_in_administrator_organization(self):
        code, output = self._run_registry_command("--list")
        self.assertEqual(code, 0)
        self.assertIn("AGENT-A", output)
        self.assertNotIn("AGENT-B", output)
        self.assertNotIn("AGENT-CONFLICT", output)

    def test_dry_run_counts_only_agents_in_administrator_organization(self):
        code, output = self._run_registry_command("--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("Agents loaded: 1", output)
        self.assertIn("Eligible for runtime: 1", output)

    def _run_mail_command(self, args, configure_service):
        from agent_manager_v2.__main__ import main

        service = SimpleNamespace(
            set_admin_authorization=Mock(),
            admin_inbox=unittest.mock.Mock(return_value=[{"message_id": "M-IN"}]),
            admin_sent=unittest.mock.Mock(return_value=[{"message_id": "M-SENT"}]),
            admin_threads=unittest.mock.Mock(return_value=[{"thread_id": "T-1"}]),
            admin_thread=unittest.mock.Mock(return_value=[{"message_id": "M-THREAD"}]),
            admin_send=unittest.mock.Mock(return_value={"message_id": "M-SEND"}),
            inbox=unittest.mock.Mock(),
            sent=unittest.mock.Mock(),
            send=unittest.mock.Mock(),
        )
        configure_service(service)
        output = io.StringIO()
        argv = ["agent-manager", "--root", "/tmp/ai-corpo-cli-test", *args, "--enable-communication"]
        with (
            patch.object(sys, "argv", argv),
            patch("agent_manager_v2.__main__._authenticate_cli_admin", return_value=(self.actor, self.policy)),
            patch("agent_manager_v2.__main__.RegistryLoader") as loader,
            patch("agent_manager_v2.__main__.CommunicationService", return_value=service),
            redirect_stdout(output),
        ):
            loader.return_value.load.return_value = self.report
            code = main()
        return code, output.getvalue(), service

    def test_inbox_uses_authorized_admin_mailbox_api(self):
        code, _output, service = self._run_mail_command(
            ["--inbox", "AGENT-A"], lambda _service: None
        )
        self.assertEqual(code, 0)
        service.set_admin_authorization.assert_called_once_with(self.policy)
        service.admin_inbox.assert_called_once_with("AGENT-A", self.actor)
        service.inbox.assert_not_called()

    def test_sent_uses_authorized_admin_mailbox_api(self):
        code, _output, service = self._run_mail_command(
            ["--sent", "AGENT-A"], lambda _service: None
        )
        self.assertEqual(code, 0)
        service.admin_sent.assert_called_once_with("AGENT-A", self.actor)
        service.sent.assert_not_called()


    def test_threads_command_uses_authorized_admin_thread_list(self):
        code, _output, service = self._run_mail_command(
            ["--threads", "AGENT-A"], lambda _service: None
        )
        self.assertEqual(code, 0)
        service.admin_threads.assert_called_once_with("AGENT-A", self.actor)

    def test_thread_command_requires_and_uses_mailbox_agent(self):
        code, _output, service = self._run_mail_command(
            ["--thread", "T-1", "--mailbox-agent", "AGENT-A"],
            lambda _service: None,
        )
        self.assertEqual(code, 0)
        service.admin_thread.assert_called_once_with("AGENT-A", "T-1", self.actor)

    def test_send_uses_audited_admin_send_api(self):
        code, _output, service = self._run_mail_command(
            [
                "--send", "--from-agent", "AGENT-A", "--to", "AGENT-B",
                "--subject", "CLI test", "--body", "No direct send bypass",
            ],
            lambda _service: None,
        )
        self.assertEqual(code, 0)
        service.admin_send.assert_called_once_with(
            sender_id="AGENT-A",
            recipient_ids=["AGENT-B"],
            subject="CLI test",
            body="No direct send bypass",
            message_type="DIRECT",
            reply_to=None,
            actor=self.actor,
        )
        service.send.assert_not_called()


if __name__ == "__main__":
    unittest.main()
