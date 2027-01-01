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
ALLOWED_STATUS_EVENTS = {"DELIVERED", "READ", "REPLIED"}
MAX_SUBJECT = 180
MAX_BODY = 12000


class CommunicationError(ValueError):
    pass


class CommunicationService:
    """Append-only local mailbox with recipient-scoped delivery/read receipts.

    This is a local sandbox mailbox. File permissions and application-level
    identity checks do not protect message contents from the host OS owner,
    administrator-operated tooling, backups, or a compromised manager process.
    It is not end-to-end encrypted and must not be used for confidential,
    secret, or otherwise sensitive correspondence.
    """

    def __init__(self, root: Path, agents: list[dict[str, str]], enabled: bool = False):
        self.root = Path(root).resolve()
        self.agents = {row["agent_id"]: row for row in agents if row.get("agent_id")}
        self.enabled = enabled
        self._admin_policy = None
        self.mailbox_dir = self.root / "agent_manager_data" / "communication"
        self.mailbox_file = self.mailbox_dir / "messages.jsonl"
        self.events_file = self.mailbox_dir / "events.jsonl"

    @staticmethod
    def _organization(agent: dict[str, str]) -> str:
        return (agent.get("current_organization_id") or "").strip()

    def _ensure_storage(self) -> None:
        self.mailbox_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        resolved = self.mailbox_dir.resolve()
        if self.root not in resolved.parents:
            raise CommunicationError("Mailbox storage path escapes the configured root.")
        try:
            os.chmod(resolved, 0o700)
            for path in (self.mailbox_file, self.events_file):
                if path.exists():
                    if path.is_symlink() or not path.is_file():
                        raise CommunicationError("Mailbox storage must use regular files, not links or special files.")
                    os.chmod(path, 0o600)
        except OSError as exc:
            raise CommunicationError(f"Unable to secure local mailbox permissions: {exc}") from exc

    @staticmethod
    def _timestamp() -> str:
        return datetime.now(timezone.utc).isoformat()

    def _record_access_audit(
        self, actor_id: str, message: dict[str, Any], decision: str,
        action: str = "read_mailbox_message", organization_id: str | None = None,
    ) -> None:
        data_dir = self.root / "agent_manager_data"
        audit_file = data_dir / "data_access_audit.jsonl"
        try:
            if data_dir.is_symlink() or audit_file.is_symlink():
                raise OSError("Mailbox access audit paths must not be symlinks.")
            data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            os.chmod(data_dir, 0o700)
            flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT
            if hasattr(os, "O_NOFOLLOW"):
                flags |= os.O_NOFOLLOW
            descriptor = os.open(audit_file, flags, 0o600)
            with os.fdopen(descriptor, "a", encoding="utf-8") as stream:
                os.fchmod(stream.fileno(), 0o600)
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
                actor = self.agents.get(actor_id, {})
                event = {
                    "event_id": uuid.uuid4().hex,
                    "timestamp": self._timestamp(),
                    "actor_id": actor_id,
                    "actor_organization_id": organization_id or self._organization(actor) or None,
                    "action": action,
                    "resource_id": f"mailbox/{message.get('message_id', 'unknown')}",
                    "classification": message.get("classification", "UNKNOWN"),
                    "decision": decision,
                }
                stream.write(json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n")
                stream.flush()
                os.fsync(stream.fileno())
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
        except OSError as exc:
            raise CommunicationError(f"Mailbox access blocked because audit logging failed: {exc}") from exc

    def set_admin_authorization(self, policy) -> None:
        """Install the trusted manager policy used for privileged mailbox reads."""
        self._admin_policy = policy

    def _authorize_admin_read(self, agent_id: str, actor) -> None:
        if self._admin_policy is None or actor is None:
            raise CommunicationError("Administrator authentication is required to read agent mailboxes.")
        try:
            self._admin_policy.authorize_read(actor, "communications_admin")
        except (AttributeError, PermissionError, TypeError) as exc:
            raise CommunicationError("Administrator is not authorized to read agent mailboxes.") from exc
        target = self.agents.get(agent_id)
        if target is None:
            raise CommunicationError("Unknown mailbox agent ID.")
        if actor.organization_id != "GLOBAL" and self._organization(target) != actor.organization_id:
            raise CommunicationError("Administrator cannot access an agent outside their organization.")

    def admin_inbox(self, agent_id: str, actor=None) -> list[dict[str, Any]]:
        """Read a mailbox only for a verified, organization-scoped administrator."""
        if not isinstance(agent_id, str) or agent_id not in self.agents:
            raise CommunicationError("Unknown recipient ID.")
        try:
            self._authorize_admin_read(agent_id, actor)
        except CommunicationError:
            claimed_id = getattr(actor, "actor_id", "UNKNOWN")
            claimed_org = getattr(actor, "organization_id", "")
            self._record_access_audit(str(claimed_id), {
                "message_id": f"mailbox/{agent_id}",
                "classification": "ORGANIZATION",
            }, "DENIED", action="admin_read_mailbox", organization_id=str(claimed_org))
            raise
        messages = [
            item for item in self._messages().values()
            if agent_id in item["recipient_ids"]
        ]
        if not messages:
            self._record_access_audit(actor.actor_id, {
                "message_id": f"mailbox/{agent_id}",
                "classification": "ORGANIZATION",
            }, "ALLOWED", action="admin_read_mailbox", organization_id=actor.organization_id)
        for message in messages:
            self._record_access_audit(actor.actor_id, message, "ALLOWED",
                                      action="admin_read_mailbox", organization_id=actor.organization_id)
        status_index = self._status_index()
        return [self._with_status(item, status_index) for item in messages]

    def admin_sent(self, agent_id: str, actor=None) -> list[dict[str, Any]]:
        """Read an agent's sent folder only for a verified, organization-scoped administrator."""
        if not isinstance(agent_id, str) or agent_id not in self.agents:
            raise CommunicationError("Unknown sender ID.")
        try:
            self._authorize_admin_read(agent_id, actor)
        except CommunicationError:
            claimed_id = getattr(actor, "actor_id", "UNKNOWN")
            claimed_org = getattr(actor, "organization_id", "")
            self._record_access_audit(str(claimed_id), {
                "message_id": f"sent/{agent_id}",
                "classification": "ORGANIZATION",
            }, "DENIED", action="admin_read_sent_mailbox", organization_id=str(claimed_org))
            raise
        messages = [
            item for item in self._messages().values()
            if item["sender_id"] == agent_id
        ]
        if not messages:
            self._record_access_audit(actor.actor_id, {
                "message_id": f"sent/{agent_id}",
                "classification": "ORGANIZATION",
            }, "ALLOWED", action="admin_read_sent_mailbox", organization_id=actor.organization_id)
        for message in messages:
            self._record_access_audit(actor.actor_id, message, "ALLOWED",
                                      action="admin_read_sent_mailbox", organization_id=actor.organization_id)
        status_index = self._status_index()
        return [self._with_status(item, status_index) for item in messages]



    @staticmethod
    def _is_thread_participant(message: dict[str, Any], agent_id: str) -> bool:
        return agent_id == message.get("sender_id") or agent_id in message.get("recipient_ids", [])

    def _thread_messages(self, thread_id: str) -> list[dict[str, Any]]:
        messages = [
            message for message in self._messages().values()
            if message.get("thread_id", message.get("message_id")) == thread_id
        ]
        return sorted(messages, key=lambda message: message.get("timestamp", ""))

    def _thread_summaries_for_agent(self, agent_id: str) -> list[dict[str, Any]]:
        statuses = self._status_index()
        grouped: dict[str, dict[str, Any]] = {}
        for message in self._messages().values():
            if not self._is_thread_participant(message, agent_id):
                continue
            thread_id = message.get("thread_id", message.get("message_id"))
            summary = grouped.setdefault(thread_id, {
                "thread_id": thread_id,
                "message_count": 0,
                "unread_count": 0,
                "latest_timestamp": "",
                "latest_message_id": "",
                "latest_subject": "",
                "latest_sender_id": "",
                "latest_type": "",
                "participants": set(),
            })
            summary["message_count"] += 1
            summary["participants"].update(
                [message.get("sender_id", ""), *message.get("recipient_ids", [])]
            )
            recipient_events = statuses.get(message["message_id"], {}).get("recipients", {}).get(agent_id, {})
            recipient_status = (
                "READ" if recipient_events.get("read_at")
                else "DELIVERED" if recipient_events.get("delivered_at")
                else "SENT"
            )
            if agent_id in message.get("recipient_ids", []) and recipient_status != "READ":
                summary["unread_count"] += 1
            if message.get("timestamp", "") >= summary["latest_timestamp"]:
                summary["latest_timestamp"] = message.get("timestamp", "")
                summary["latest_message_id"] = message["message_id"]
                summary["latest_subject"] = message.get("subject", "")
                summary["latest_sender_id"] = message.get("sender_id", "")
                summary["latest_type"] = message.get("message_type", "")
        result = []
        for summary in grouped.values():
            summary["participants"] = sorted(item for item in summary["participants"] if item)
            result.append(summary)
        return sorted(
            result,
            key=lambda item: (item["latest_timestamp"], item["thread_id"]),
            reverse=True,
        )

    def list_threads(self, agent_id: str) -> list[dict[str, Any]]:
        if agent_id not in self.agents:
            raise CommunicationError(f"Unknown mailbox agent ID: {agent_id}")
        self._record_access_audit(
            agent_id,
            {"message_id": f"threads/{agent_id}", "classification": "PRIVATE"},
            "ALLOWED",
            action="list_mailbox_threads",
        )
        return self._thread_summaries_for_agent(agent_id)

    def read_thread(self, thread_id: str, agent_id: str) -> list[dict[str, Any]]:
        if agent_id not in self.agents:
            raise CommunicationError(f"Unknown mailbox agent ID: {agent_id}")
        messages = self._thread_messages(thread_id)
        visible = [
            message for message in messages
            if self._is_thread_participant(message, agent_id)
        ]
        if not visible:
            self._record_access_audit(
                agent_id,
                {"message_id": f"thread/{thread_id}", "classification": "PRIVATE"},
                "DENIED",
                action="read_mailbox_thread",
            )
            raise CommunicationError("Thread is unavailable to this mailbox.")
        statuses = self._status_index()
        for message in visible:
            self._record_access_audit(
                agent_id, message, "ALLOWED", action="read_mailbox_thread_message"
            )
        return [self._with_status(message, statuses) for message in visible]

    def admin_threads(self, agent_id: str, actor) -> list[dict[str, Any]]:
        try:
            self._authorize_admin_read(agent_id, actor)
        except CommunicationError:
            self._record_access_audit(
                str(getattr(actor, "actor_id", "UNKNOWN")),
                {"message_id": f"threads/{agent_id}", "classification": "PRIVATE"},
                "DENIED",
                action="admin_list_mailbox_threads",
                organization_id=str(getattr(actor, "organization_id", "")),
            )
            raise
        self._record_access_audit(
            actor.actor_id,
            {"message_id": f"threads/{agent_id}", "classification": "PRIVATE"},
            "ALLOWED",
            action="admin_list_mailbox_threads",
            organization_id=actor.organization_id,
        )
        return self._thread_summaries_for_agent(agent_id)

    def admin_thread(self, agent_id: str, thread_id: str, actor) -> list[dict[str, Any]]:
        try:
            self._authorize_admin_read(agent_id, actor)
        except CommunicationError:
            self._record_access_audit(
                str(getattr(actor, "actor_id", "UNKNOWN")),
                {"message_id": f"thread/{thread_id}", "classification": "PRIVATE"},
                "DENIED",
                action="admin_read_mailbox_thread",
                organization_id=str(getattr(actor, "organization_id", "")),
            )
            raise
        messages = self._thread_messages(thread_id)
        visible = [
            message for message in messages
            if self._is_thread_participant(message, agent_id)
        ]
        if not visible:
            self._record_access_audit(
                actor.actor_id,
                {"message_id": f"thread/{thread_id}", "classification": "PRIVATE"},
                "DENIED",
                action="admin_read_mailbox_thread",
                organization_id=actor.organization_id,
            )
            raise CommunicationError("Thread is unavailable to this mailbox.")
        statuses = self._status_index()
        for message in visible:
            self._record_access_audit(
                actor.actor_id,
                message,
                "ALLOWED",
                action="admin_read_mailbox_thread_message",
                organization_id=actor.organization_id,
            )
        return [self._with_status(message, statuses) for message in visible]

    def admin_send(
        self,
        sender_id: str,
        recipient_ids: list[str] | None,
        subject: str,
        body: str,
        message_type: str = "DIRECT",
        reply_to: str | None = None,
        actor=None,
    ) -> dict[str, Any]:
        """Send as an agent only for a verified administrator in that agent's organization."""
        resource = {"message_id": f"send/{sender_id}", "classification": "ORGANIZATION"}
        try:
            self._authorize_admin_read(sender_id, actor)
        except CommunicationError:
            claimed_id = getattr(actor, "actor_id", "UNKNOWN")
            claimed_org = getattr(actor, "organization_id", "")
            self._record_access_audit(
                str(claimed_id), resource, "DENIED",
                action="admin_send_as_agent", organization_id=str(claimed_org),
            )
            raise
        self._record_access_audit(
            actor.actor_id, resource, "ALLOWED",
            action="admin_send_as_agent", organization_id=actor.organization_id,
        )
        return self.send(
            sender_id=sender_id,
            recipient_ids=recipient_ids,
            subject=subject,
            body=body,
            message_type=message_type,
            reply_to=reply_to,
        )

    def _read_jsonl(self, path: Path) -> list[dict[str, Any]]:
        if not path.exists():
            return []
        try:
            if path.is_symlink() or not path.is_file():
                raise CommunicationError("Mailbox storage must use regular files.")
            with path.open("r", encoding="utf-8") as stream:
                fcntl.flock(stream.fileno(), fcntl.LOCK_SH)
                records = []
                for line_number, line in enumerate(stream, start=1):
                    if not line.strip():
                        continue
                    try:
                        record = json.loads(line)
                    except json.JSONDecodeError as exc:
                        raise CommunicationError(
                            f"Mailbox log is corrupted at {path.name}:{line_number}."
                        ) from exc
                    if not isinstance(record, dict):
                        raise CommunicationError(
                            f"Mailbox log contains a non-object record at {path.name}:{line_number}."
                        )
                    records.append(record)
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
                return records
        except OSError as exc:
            raise CommunicationError(f"Unable to read mailbox storage: {exc}") from exc

    def _messages(self) -> dict[str, dict[str, Any]]:
        messages: dict[str, dict[str, Any]] = {}
        for record in self._read_jsonl(self.mailbox_file):
            message_id = record.get("message_id")
            sender_id = record.get("sender_id")
            recipient_ids = record.get("recipient_ids")
            if (
                not isinstance(message_id, str)
                or not message_id
                or not isinstance(sender_id, str)
                or not sender_id
                or not isinstance(recipient_ids, list)
                or any(not isinstance(item, str) or not item for item in recipient_ids)
                or len(recipient_ids) != len(set(recipient_ids))
                or not isinstance(record.get("timestamp"), str)
                or not isinstance(record.get("subject"), str)
                or not isinstance(record.get("body"), str)
            ):
                raise CommunicationError("Mailbox log contains an invalid message record.")
            if message_id in messages:
                raise CommunicationError("Mailbox log contains a duplicate message ID.")
            messages[message_id] = record
        return messages

    def _append_jsonl(self, path: Path, payload: dict[str, Any]) -> None:
        self._ensure_storage()
        flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        try:
            descriptor = os.open(path, flags, 0o600)
            with os.fdopen(descriptor, "a", encoding="utf-8") as stream:
                os.fchmod(stream.fileno(), 0o600)
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
                stream.write(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n")
                stream.flush()
                os.fsync(stream.fileno())
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
        except OSError as exc:
            raise CommunicationError(f"Unable to write mailbox storage: {exc}") from exc

    def _record_status_event(
        self,
        message_id: str,
        event_type: str,
        actor_id: str,
    ) -> dict[str, Any]:
        if not isinstance(message_id, str) or not message_id:
            raise CommunicationError("message_id must be non-empty text.")
        if not isinstance(event_type, str) or event_type not in ALLOWED_STATUS_EVENTS:
            raise CommunicationError("Unsupported mailbox status event.")
        if not isinstance(actor_id, str) or actor_id not in self.agents:
            raise CommunicationError("Unknown mailbox event actor.")
        message = self._messages().get(message_id)
        if message is None:
            raise CommunicationError("The message does not exist.")

        recipients = message.get("recipient_ids", [])
        if event_type in {"DELIVERED", "READ"} and actor_id not in recipients:
            raise CommunicationError("Only a message recipient may record delivery or read status.")
        if event_type == "REPLIED":
            if actor_id != message.get("sender_id") and actor_id not in recipients:
                raise CommunicationError("Only a conversation participant may record a reply.")
        event_id = f"{message_id}:{event_type}:{actor_id}"

        self._ensure_storage()
        flags = os.O_RDWR | os.O_APPEND | os.O_CREAT
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        try:
            descriptor = os.open(self.events_file, flags, 0o600)
            with os.fdopen(descriptor, "a+", encoding="utf-8") as stream:
                os.fchmod(stream.fileno(), 0o600)
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
                stream.seek(0)
                for line_number, line in enumerate(stream, start=1):
                    if not line.strip():
                        continue
                    try:
                        existing = json.loads(line)
                    except json.JSONDecodeError as exc:
                        raise CommunicationError(
                            f"Mailbox event log is corrupted at events.jsonl:{line_number}."
                        ) from exc
                    if not isinstance(existing, dict):
                        raise CommunicationError(
                            f"Mailbox event log contains a non-object record at events.jsonl:{line_number}."
                        )
                    if existing.get("event_id") == event_id:
                        if (
                            existing.get("message_id") != message_id
                            or existing.get("event_type") != event_type
                            or existing.get("actor_id") != actor_id
                        ):
                            raise CommunicationError(
                                "Mailbox event log contains a conflicting idempotency record."
                            )
                        fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
                        return existing
                event = {
                    "event_id": event_id,
                    "message_id": message_id,
                    "event_type": event_type,
                    "actor_id": actor_id,
                    "timestamp": self._timestamp(),
                }
                stream.seek(0, os.SEEK_END)
                stream.write(json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n")
                stream.flush()
                os.fsync(stream.fileno())
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
                return event
        except OSError as exc:
            raise CommunicationError(f"Unable to update mailbox status: {exc}") from exc

    def _status_index(self) -> dict[str, dict[str, Any]]:
        index: dict[str, dict[str, Any]] = {}
        messages = self._messages()
        for event in self._read_jsonl(self.events_file):
            message_id = event.get("message_id")
            event_type = event.get("event_type")
            actor_id = event.get("actor_id")
            timestamp = event.get("timestamp")
            if (
                not isinstance(message_id, str)
                or not message_id
                or not isinstance(event_type, str)
                or event_type not in ALLOWED_STATUS_EVENTS
                or not isinstance(actor_id, str)
                or not isinstance(timestamp, str)
                or event.get("event_id") != f"{message_id}:{event_type}:{actor_id}"
            ):
                raise CommunicationError("Mailbox event log contains an invalid status record.")
            message = messages.get(message_id)
            if message is None:
                raise CommunicationError("Mailbox event log contains an event for an unknown message.")
            if event_type in {"DELIVERED", "READ"} and actor_id not in message.get("recipient_ids", []):
                raise CommunicationError("Mailbox event log contains a status event from a non-recipient.")
            if event_type == "REPLIED" and (
                actor_id != message.get("sender_id")
                and actor_id not in message.get("recipient_ids", [])
            ):
                raise CommunicationError("Mailbox event log contains a reply event from a non-participant.")
            entry = index.setdefault(message_id, {"recipients": {}, "replies": []})
            if event_type in {"DELIVERED", "READ"}:
                recipient = entry["recipients"].setdefault(actor_id, {})
                key = "delivered_at" if event_type == "DELIVERED" else "read_at"
                recipient.setdefault(key, timestamp)
                if event_type == "READ":
                    recipient.setdefault("delivered_at", timestamp)
            else:
                entry["replies"].append({
                    "actor_id": actor_id,
                    "timestamp": timestamp,
                })
        return index

    @staticmethod
    def _with_status(
        message: dict[str, Any],
        status_index: dict[str, dict[str, Any]],
    ) -> dict[str, Any]:
        view = dict(message)
        entry = status_index.get(
            message["message_id"],
            {"recipients": {}, "replies": []},
        )
        recipient_status = {}
        statuses = []
        for recipient_id in message.get("recipient_ids", []):
            events = entry["recipients"].get(recipient_id, {})
            if events.get("read_at"):
                status = "READ"
            elif events.get("delivered_at"):
                status = "DELIVERED"
            else:
                status = "SENT"
            statuses.append(status)
            recipient_status[recipient_id] = {
                "status": status,
                "delivered_at": events.get("delivered_at"),
                "read_at": events.get("read_at"),
            }

        replies = entry["replies"]
        if replies:
            status = "REPLIED"
        elif statuses and all(item == "READ" for item in statuses):
            status = "READ"
        elif any(item == "READ" for item in statuses):
            status = "PARTIALLY_READ"
        elif statuses and all(item == "DELIVERED" for item in statuses):
            status = "DELIVERED"
        elif any(item == "DELIVERED" for item in statuses):
            status = "PARTIALLY_DELIVERED"
        else:
            status = "SENT"

        view["status"] = status
        view["recipient_status"] = recipient_status
        view["replied_at"] = replies[-1]["timestamp"] if replies else None
        view["replied_by"] = replies[-1]["actor_id"] if replies else None
        return view

    def _reply_thread(self, sender_id: str, reply_to: str | None) -> str | None:
        if not reply_to:
            return None
        original = self._messages().get(reply_to)
        if original is None:
            raise CommunicationError("The message being replied to does not exist.")
        allowed = (
            sender_id == original.get("sender_id")
            or sender_id in original.get("recipient_ids", [])
        )
        if not allowed:
            raise CommunicationError("Only the original sender or a recipient may reply to this message.")
        return original.get("thread_id") or original.get("message_id")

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
        if not isinstance(sender_id, str) or sender_id not in self.agents:
            raise CommunicationError("Unknown sender ID.")
        if reply_to is not None and (not isinstance(reply_to, str) or not reply_to):
            raise CommunicationError("reply_to must be a non-empty message ID or None.")
        if not isinstance(message_type, str) or message_type not in ALLOWED_TYPES:
            raise CommunicationError("Unsupported message type.")
        if not isinstance(classification, str) or classification not in ALLOWED_CLASSIFICATIONS:
            raise CommunicationError("SECRET/CONFIDENTIAL data must not be stored in this mailbox.")
        if recipient_ids is not None and (
            not isinstance(recipient_ids, list)
            or any(not isinstance(item, str) or not item for item in recipient_ids)
        ):
            raise CommunicationError("recipient_ids must be a list of non-empty agent IDs.")
        if not isinstance(subject, str) or not isinstance(body, str):
            raise CommunicationError("Subject and body must be text.")
        subject = subject.strip()
        body = body.strip()
        if not subject or len(subject) > MAX_SUBJECT:
            raise CommunicationError(f"Subject must contain 1-{MAX_SUBJECT} characters.")
        if not body or len(body) > MAX_BODY:
            raise CommunicationError(f"Body must contain 1-{MAX_BODY} characters.")
        searchable_content = f"{subject}\\n{body}".lower()
        if any(secret in searchable_content for secret in ("api_key=", "bearer ", "password=", "token=")):
            raise CommunicationError("The message appears to contain a credential. Do not send secrets.")

        sender = self.agents[sender_id]
        recipients = sorted(set(recipient_ids or []))
        reply_target = None
        if reply_to:
            if message_type != "DIRECT":
                raise CommunicationError("Replies must use the DIRECT message type.")
            reply_target = self._messages().get(reply_to)
            if reply_target is None:
                raise CommunicationError("The message being replied to does not exist.")
            if sender_id == reply_target.get("sender_id"):
                permitted_recipients = {
                    item for item in reply_target.get("recipient_ids", [])
                    if item != sender_id
                }
            elif sender_id in reply_target.get("recipient_ids", []):
                permitted_recipients = {reply_target.get("sender_id")}
            else:
                raise CommunicationError("Only the original sender or a recipient may reply to this message.")
            if not recipients or not set(recipients).issubset(permitted_recipients):
                raise CommunicationError(
                    "A reply may only be addressed to participants in the original conversation."
                )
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
                classification = "PRIVATE"

        thread_id = (reply_target.get("thread_id") or reply_target["message_id"]) if reply_target else str(uuid.uuid4())
        message = {
            "message_id": str(uuid.uuid4()),
            "thread_id": thread_id,
            "timestamp": self._timestamp(),
            "sender_id": sender_id,
            "sender_organization": self._organization(sender) or None,
            "recipient_ids": recipients,
            "recipient_organization": recipient_organization,
            "type": message_type,
            "subject": subject,
            "body": body,
            "classification": classification,
            "status": "SENT",
            "recipient_status": {},
            "replied_at": None,
            "replied_by": None,
            "reply_to": reply_to,
            "attachments": [],
        }
        self._record_access_audit(
            sender_id,
            message,
            "ALLOWED",
            action="send_mailbox_message",
            organization_id=self._organization(sender) or None,
        )
        self._append_jsonl(self.mailbox_file, message)

        # Delivery is recorded when the recipient actually retrieves the inbox,
        # not merely when the sender persists the message.
        if reply_to:
            original = self._messages()[reply_to]
            if sender_id != original.get("sender_id"):
                self._record_status_event(reply_to, "REPLIED", sender_id)
        return self.get_message(message["message_id"], sender_id)

    def inbox(self, agent_id: str) -> list[dict[str, Any]]:
        if not isinstance(agent_id, str) or agent_id not in self.agents:
            raise CommunicationError("Unknown recipient ID.")
        messages = [
            item for item in self._messages().values()
            if agent_id in item["recipient_ids"]
        ]
        for message in messages:
            self._record_access_audit(agent_id, message, "ALLOWED")
            self._record_status_event(message["message_id"], "DELIVERED", agent_id)
        status_index = self._status_index()
        return [self._with_status(item, status_index) for item in messages]

    def sent(self, agent_id: str) -> list[dict[str, Any]]:
        if not isinstance(agent_id, str) or agent_id not in self.agents:
            raise CommunicationError("Unknown sender ID.")
        status_index = self._status_index()
        return [
            self._with_status(item, status_index)
            for item in self._messages().values()
            if item["sender_id"] == agent_id
        ]

    def get_message(self, message_id: str, actor_id: str) -> dict[str, Any]:
        if not isinstance(message_id, str) or not message_id:
            raise CommunicationError("message_id must be non-empty text.")
        if not isinstance(actor_id, str) or actor_id not in self.agents:
            raise CommunicationError("Unknown message reader ID.")
        message = self._messages().get(message_id)
        if message is None:
            raise CommunicationError("The message does not exist.")
        if actor_id != message.get("sender_id") and actor_id not in message.get("recipient_ids", []):
            self._record_access_audit(actor_id, message, "DENIED")
            raise CommunicationError("Only the original sender or a recipient may read this message.")
        self._record_access_audit(actor_id, message, "ALLOWED")
        status_index = self._status_index()
        return self._with_status(message, status_index)

    def mark_read(self, message_id: str, recipient_id: str) -> dict[str, Any]:
        if not isinstance(message_id, str) or not message_id:
            raise CommunicationError("message_id must be non-empty text.")
        if not isinstance(recipient_id, str) or recipient_id not in self.agents:
            raise CommunicationError("Unknown recipient ID.")
        message = self._messages().get(message_id)
        if message is None:
            raise CommunicationError("The message does not exist.")
        if recipient_id not in message.get("recipient_ids", []):
            raise CommunicationError("Only a message recipient may mark it as read.")
        self._record_status_event(message_id, "DELIVERED", recipient_id)
        self._record_status_event(message_id, "READ", recipient_id)
        return self.get_message(message_id, recipient_id)


class AgentMailbox:
    """Identity-bound mailbox facade for a single verified agent runtime.

    The manager runtime must bind the facade to its already authenticated agent
    identity. Agent/model output must never be allowed to choose or override it.
    """

    def __init__(self, service: CommunicationService, authenticated_agent_id: str):
        if not service.enabled:
            raise CommunicationError("Communication is disabled.")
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
        if message_type not in {"DIRECT", "INTERNAL"}:
            raise CommunicationError("Agents may send only DIRECT or INTERNAL messages.")
        if not isinstance(recipient_ids, list) or not recipient_ids:
            raise CommunicationError("Agent messages require an explicit recipient list.")
        if any(not isinstance(item, str) or not item for item in recipient_ids):
            raise CommunicationError("Recipient IDs must be non-empty text.")
        if len(recipient_ids) > 10 or len(set(recipient_ids)) != len(recipient_ids):
            raise CommunicationError("Agent messages allow 1–10 unique recipients.")
        sender = self.service.agents[self.agent_id]
        sender_org = self.service._organization(sender)
        if not sender_org:
            raise CommunicationError("An agent without a current organization cannot send new agent messages.")
        for recipient_id in recipient_ids:
            recipient = self.service.agents.get(recipient_id)
            if (
                not recipient
                or not isinstance(recipient.get("runtime_status"), str)
                or recipient["runtime_status"].strip().casefold() != "verified"
            ):
                raise CommunicationError(f"Recipient is not a verified agent: {recipient_id}")
            if not reply_to and self.service._organization(recipient) != sender_org:
                raise CommunicationError("Recipients must belong to the same organization as the sender.")
            if recipient_id == self.agent_id:
                raise CommunicationError("An agent cannot send a message to itself.")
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

    def threads(self) -> list[dict[str, Any]]:
        return self.service.list_threads(self.agent_id)

    def thread(self, thread_id: str) -> list[dict[str, Any]]:
        messages = self.service.read_thread(thread_id, self.agent_id)
        result = []
        for message in messages:
            recipient_status = message.get("recipient_status", {}).get(self.agent_id, {}).get("status")
            if (
                self.agent_id in message.get("recipient_ids", [])
                and recipient_status not in {"READ", "REPLIED"}
            ):
                result.append(self.service.mark_read(message["message_id"], self.agent_id))
            else:
                result.append(message)
        return result

    def read(self, message_id: str) -> dict[str, Any]:
        return self.service.mark_read(message_id, self.agent_id)

    def get(self, message_id: str) -> dict[str, Any]:
        return self.service.get_message(message_id, self.agent_id)

    def reply(
        self,
        original_message_id: str,
        subject: str,
        body: str,
    ) -> dict[str, Any]:
        original = self.service.get_message(original_message_id, self.agent_id)
        if self.agent_id in original.get("recipient_ids", []):
            original = self.service.mark_read(original_message_id, self.agent_id)
        recipients = (
            [original["sender_id"]]
            if self.agent_id in original.get("recipient_ids", [])
            else [
                recipient for recipient in original.get("recipient_ids", [])
                if recipient != self.agent_id
            ]
        )
        if not recipients or self.agent_id in recipients:
            raise CommunicationError("The original message has no eligible reply recipient.")
        return self.service.send(
            sender_id=self.agent_id,
            recipient_ids=recipients,
            subject=subject,
            body=body,
            message_type="DIRECT",
            reply_to=original_message_id,
        )
