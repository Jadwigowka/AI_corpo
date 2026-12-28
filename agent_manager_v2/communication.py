from __future__ import annotations

import fcntl
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ALLOWED_TYPES = {"DIRECT", "INTERNAL", "OFFICIAL", "PUBLIC", "DEV"}
ALLOWED_CLASSIFICATIONS = {"PUBLIC", "ORGANIZATION", "PRIVATE"}
MAX_SUBJECT = 180
MAX_BODY = 12000


class CommunicationError(ValueError):
    pass


class CommunicationService:
    """Append-only local mailbox service.

    Messages are deliberately stored outside GitHub. This is logical isolation
    enforced by the manager, not OS-level encryption or protection from the host.
    """

    def __init__(self, root: Path, agents: list[dict[str, str]], enabled: bool = False):
        self.root = Path(root).resolve()
        self.agents = {row["agent_id"]: row for row in agents if row.get("agent_id")}
        self.enabled = enabled
        self.mailbox_dir = self.root / "agent_manager_data" / "communication"
        self.mailbox_file = self.mailbox_dir / "messages.jsonl"

    @staticmethod
    def _organization(agent: dict[str, str]) -> str:
        return (agent.get("current_organization_id") or "").strip()

    def _reply_thread(self, sender_id: str, reply_to: str | None) -> str | None:
        if not reply_to:
            return None
        if not self.mailbox_file.is_file():
            raise CommunicationError("The message being replied to does not exist.")
        with self.mailbox_file.open("r", encoding="utf-8") as stream:
            for line in stream:
                try:
                    original = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if original.get("message_id") != reply_to:
                    continue
                allowed = sender_id == original.get("sender_id") or sender_id in original.get("recipient_ids", [])
                if not allowed:
                    raise CommunicationError("Only the original sender or a recipient may reply to this message.")
                return original.get("thread_id") or original.get("message_id")
        raise CommunicationError("The message being replied to does not exist.")

    def send(
        self,
        sender_id: str,
        recipient_ids: list[str] | None,
        subject: str,
        body: str,
        message_type: str = "DIRECT",
        classification: str = "PRIVATE",
        recipient_organization: str | None = None,
        reply_to: str | None = None,
    ) -> dict[str, Any]:
        if not self.enabled:
            raise CommunicationError("Communication is disabled. Enable it explicitly in the manager.")
        if sender_id not in self.agents:
            raise CommunicationError("Unknown sender ID.")
        if message_type not in ALLOWED_TYPES:
            raise CommunicationError("Unsupported message type.")
        if classification not in ALLOWED_CLASSIFICATIONS:
            raise CommunicationError("SECRET/CONFIDENTIAL data must not be stored in this mailbox.")
        subject = subject.strip()
        body = body.strip()
        if not subject or len(subject) > MAX_SUBJECT:
            raise CommunicationError(f"Subject must contain 1-{MAX_SUBJECT} characters.")
        if not body or len(body) > MAX_BODY:
            raise CommunicationError(f"Body must contain 1-{MAX_BODY} characters.")
        if any(secret in body.lower() for secret in ("api_key=", "bearer ", "password=", "token=")):
            raise CommunicationError("The message appears to contain a credential. Do not send secrets.")

        sender = self.agents[sender_id]
        recipients = sorted(set(recipient_ids or []))
        if message_type == "PUBLIC":
            if recipients or recipient_organization:
                raise CommunicationError("PUBLIC messages do not take explicit recipients.")
            classification = "PUBLIC"
            recipients = sorted(self.agents)
        elif message_type == "INTERNAL":
            organization = self._organization(sender)
            if not organization:
                raise CommunicationError("An agent without a current organization cannot send INTERNAL messages.")
            if recipient_organization and recipient_organization != organization:
                raise CommunicationError("INTERNAL messages cannot cross organization boundaries.")
            if recipients:
                for recipient_id in recipients:
                    recipient = self.agents.get(recipient_id)
                    if not recipient or self._organization(recipient) != organization:
                        raise CommunicationError("Every INTERNAL recipient must belong to the sender's current organization.")
            else:
                recipients = sorted(
                    agent_id for agent_id, agent in self.agents.items()
                    if self._organization(agent) == organization and agent_id != sender_id
                )
            if not recipients:
                raise CommunicationError("There are no other agents in this organization to receive the message.")
            recipient_organization = organization
            classification = "ORGANIZATION"
        else:
            if not recipients:
                raise CommunicationError(f"{message_type} messages require at least one explicit recipient.")
            unknown = [item for item in recipients if item not in self.agents]
            if unknown:
                raise CommunicationError("Unknown recipient IDs: " + ", ".join(unknown))
            if sender_id in recipients:
                raise CommunicationError("A sender cannot address a message to itself.")
            if message_type == "DIRECT":
                classification = "PRIVATE"
            elif message_type == "OFFICIAL":
                if not self._organization(sender):
                    raise CommunicationError("OFFICIAL messages require a sender with a current organization.")
                if any(not self._organization(self.agents[item]) for item in recipients):
                    raise CommunicationError("OFFICIAL recipients must have a current organization.")
                classification = "ORGANIZATION"
            elif message_type == "DEV":
                # DEV is a technical coordination label, not a permission grant.
                # It is explicitly addressed and stays private by default.
                classification = "PRIVATE"

        thread_id = self._reply_thread(sender_id, reply_to) if reply_to else str(uuid.uuid4())
        message = {
            "message_id": str(uuid.uuid4()),
            "thread_id": thread_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "sender_id": sender_id,
            "sender_organization": self._organization(sender) or None,
            "recipient_ids": recipients,
            "recipient_organization": recipient_organization,
            "type": message_type,
            "subject": subject,
            "body": body,
            "classification": classification,
            "status": "SENT",
            "reply_to": reply_to,
            "attachments": [],
        }
        self.mailbox_dir.mkdir(parents=True, exist_ok=True)
        with self.mailbox_file.open("a", encoding="utf-8") as stream:
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
            stream.write(json.dumps(message, ensure_ascii=False) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
            fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
        return message

    def inbox(self, agent_id: str) -> list[dict[str, Any]]:
        if agent_id not in self.agents:
            raise CommunicationError("Unknown recipient ID.")
        if not self.mailbox_file.exists():
            return []
        messages: list[dict[str, Any]] = []
        with self.mailbox_file.open("r", encoding="utf-8") as stream:
            for line in stream:
                try:
                    message = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if agent_id in message.get("recipient_ids", []):
                    messages.append(message)
        return messages

    def sent(self, agent_id: str) -> list[dict[str, Any]]:
        if agent_id not in self.agents:
            raise CommunicationError("Unknown sender ID.")
        if not self.mailbox_file.exists():
            return []
        result = []
        with self.mailbox_file.open("r", encoding="utf-8") as stream:
            for line in stream:
                try:
                    message = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if message.get("sender_id") == agent_id:
                    result.append(message)
        return result


class AgentMailbox:
    """Identity-bound facade for a single agent runtime context.

    The caller constructs this object with the authenticated agent ID. Model
    output must never be allowed to choose or override that ID.
    """

    def __init__(self, service: CommunicationService, authenticated_agent_id: str):
        if authenticated_agent_id not in service.agents:
            raise CommunicationError("Unknown authenticated agent ID.")
        if service.agents[authenticated_agent_id].get("runtime_status", "").strip() != "verified":
            raise CommunicationError("Agent identity is not runtime-verified; mailbox cannot be bound.")
        self.service = service
        self.agent_id = authenticated_agent_id

    def send(
        self,
        recipient_ids: list[str] | None,
        subject: str,
        body: str,
        message_type: str = "DIRECT",
        reply_to: str | None = None,
    ) -> dict[str, Any]:
        return self.service.send(
            sender_id=self.agent_id,
            recipient_ids=recipient_ids,
            subject=subject,
            body=body,
            message_type=message_type,
            reply_to=reply_to,
        )

    def inbox(self) -> list[dict[str, Any]]:
        return self.service.inbox(self.agent_id)

    def sent(self) -> list[dict[str, Any]]:
        return self.service.sent(self.agent_id)
