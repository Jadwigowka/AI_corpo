import unittest
from unittest.mock import patch

from agent_manager_v2 import workspace as workspace_module
from agent_manager_v2.workspace import AgentManagerWorkspace


class AgentMailWindowTests(unittest.TestCase):
    def test_open_mail_creates_separate_communication_window(self):
        workspace = AgentManagerWorkspace.__new__(AgentManagerWorkspace)
        workspace.root = object()
        workspace.communication = object()
        workspace.domain_admin_actor = object()
        workspace.domain_admin_policy = type(
            "Policy", (), {"authorize_read": lambda self, actor, role: None}
        )()
        mail_window = object()

        with (
            patch.object(workspace_module.tk, "Toplevel", return_value=mail_window) as toplevel,
            patch.object(workspace_module, "CommunicationWindow") as communication_window,
        ):
            workspace._open_mail()

        toplevel.assert_called_once_with(workspace.root)
        communication_window.assert_called_once_with(mail_window, workspace.communication, workspace.domain_admin_actor)


if __name__ == "__main__":
    unittest.main()
