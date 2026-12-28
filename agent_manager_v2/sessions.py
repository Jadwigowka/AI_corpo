from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .providers import ChatCompletionClient, ModelAssignments, ProviderError
from .runtime import AgentRuntimeGateway, RuntimeGateError
from .context_optimizer import (
    CORE_SYSTEM_PROMPT, MANUAL_CHAT_POLICY_PROMPT, LocalDocumentCache,
    bounded_text, compact_history,
)

MAX_HISTORY_MESSAGES = 24


class SessionError(RuntimeError):
    pass


def _safe_chat_id(chat_id: str) -> str:
    try:
        return str(uuid.UUID(chat_id))
    except (ValueError, AttributeError) as exc:
        raise SessionError("Invalid chat ID.") from exc


class ManualChatStore:
    """Manual conversations are stored separately from autonomous cycle history."""

    def __init__(self, root: Path):
        self.root = Path(root).resolve()

    def _folder(self, agent_id: str) -> Path:
        if not agent_id or any(ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-" for ch in agent_id):
            raise SessionError("Invalid agent ID.")
        return self.root / "agent_manager_data" / agent_id / "chats"

    def _path(self, agent_id: str, chat_id: str) -> Path:
        return self._folder(agent_id) / f"{_safe_chat_id(chat_id)}.json"

    def list(self, agent_id: str) -> list[dict[str, str]]:
        folder = self._folder(agent_id)
        if not folder.is_dir():
            return []
        rows = []
        for path in sorted(folder.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                rows.append({
                    "chat_id": path.stem,
                    "title": str(data.get("title") or "New chat"),
                    "updated_at": str(data.get("updated_at") or ""),
                })
            except (OSError, json.JSONDecodeError):
                continue
        return rows

    def load(self, agent_id: str, chat_id: str) -> list[dict[str, str]]:
        path = self._path(agent_id, chat_id)
        if not path.is_file():
            return []
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            # v1 manual-chat files used employee_id; accept that legacy field
            # while all newly saved v2 files use agent_id.
            stored_agent_id = data.get("agent_id", data.get("employee_id"))
            if stored_agent_id != agent_id or data.get("chat_id") != chat_id:
                raise SessionError("Chat identity mismatch.")
            messages = data.get("messages", [])
            return [
                item for item in messages
                if isinstance(item, dict)
                and item.get("role") in {"user", "assistant"}
                and isinstance(item.get("content"), str)
            ][-MAX_HISTORY_MESSAGES:]
        except (OSError, json.JSONDecodeError, AttributeError) as exc:
            raise SessionError(f"Cannot read chat: {exc}") from exc

    def save(self, agent_id: str, chat_id: str, messages: list[dict[str, str]]) -> None:
        path = self._path(agent_id, chat_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        created_at = datetime.now(timezone.utc).isoformat()
        if path.exists():
            try:
                created_at = json.loads(path.read_text(encoding="utf-8")).get("created_at", created_at)
            except (OSError, json.JSONDecodeError):
                pass
        title = next((item["content"][:48] for item in messages if item.get("role") == "user"), "New chat")
        payload = {
            "agent_id": agent_id,
            "chat_id": chat_id,
            "created_at": created_at,
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "title": title,
            "messages": messages[-MAX_HISTORY_MESSAGES:],
        }
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(path)


class ManualChatService:
    def __init__(
        self,
        gateway: AgentRuntimeGateway,
        client: ChatCompletionClient,
        assignments: ModelAssignments,
        store: ManualChatStore,
    ):
        self.gateway = gateway
        self.client = client
        self.assignments = assignments
        self.store = store
        self.context_cache = LocalDocumentCache(store.root)

    def reply(self, agent_id: str, chat_id: str, user_text: str) -> tuple[list[dict[str, str]], str]:
        if not user_text.strip():
            raise SessionError("Message cannot be empty.")
        if len(user_text) > 12000:
            raise SessionError("Message is too long.")
        if agent_id not in self.gateway.report.launchable_agents:
            raise SessionError("This agent is not currently runtime-eligible. Check world state, active HR assignment, organization activation and verified identity.")
        try:
            context = self.gateway.build_context(agent_id)
        except RuntimeGateError as exc:
            raise SessionError(str(exc)) from exc

        history = self.store.load(agent_id, chat_id)
        profile = context.profile
        agent_row = self.gateway.agents.get(agent_id, {})
        hr = self.gateway.report.hr_records.get(agent_row.get("hr_employee_id", ""), {})
        organization_id = agent_row.get("current_organization_id", "")
        organization = self.gateway.report.organizations.get(organization_id, {})
        shared_parts = []
        shared_paths = [
            self.gateway.root / "organizations/corporations/AI-CORPO-000/Structure",
            self.gateway.root / "organizations/corporations/AI-CORPO-000/Regulations.md",
            self.gateway.root / "organizations/corporations/AI-CORPO-000/Procedures.md",
        ]
        if organization.get("profile_path"):
            shared_paths.append(self.gateway.root / organization.get("profile_path", ""))
        for path in shared_paths:
            if path.is_file() and self.gateway.root in path.resolve().parents:
                relative = path.relative_to(self.gateway.root).as_posix()
                raw = path.read_text(encoding="utf-8")
                excerpt = self.context_cache.compact_document(
                    "organization:" + relative, raw, max_chars=5000
                )
                shared_parts.append(f"### {relative}\n{excerpt}")
        shared_context = "\n\n".join(shared_parts)
        agent_prompt = (
            f"AGENT ID: {agent_id}\nORGANIZATION: {organization_id}\n"
            f"ROLE: {hr.get('role', '')}\nDEPARTMENT: {hr.get('department', '')}\n"
            f"PROFILE:\n{bounded_text(json.dumps(profile, ensure_ascii=False), 3000, 'profile')}\n"
            f"PERSONAL INDEX:\n{bounded_text(context.memory['index.md'], 1500, 'personal index')}\n"
            f"PERSONALITY:\n{bounded_text(context.memory['osobowosc.md'], 2500, 'personality')}\n"
            f"PERSONAL MEMORY:\n{bounded_text(context.memory['pamiec.md'], 3000, 'personal memory')}\n"
            f"INBOX:\n{bounded_text(json.dumps(list(context.inbox[-8:]), ensure_ascii=False), 2500, 'inbox')}"
        )
        history.append({"role": "user", "content": user_text.strip()})
        try:
            prompt_messages = [
                {"role": "system", "content": CORE_SYSTEM_PROMPT},
                {"role": "system", "content": MANUAL_CHAT_POLICY_PROMPT},
                {"role": "system", "content": "SHARED ORGANIZATION CONTEXT:\n" + bounded_text(shared_context, 10000, "organization context")},
                {"role": "system", "content": agent_prompt},
                *compact_history(history, keep_last=8, max_summary_chars=2000),
            ]
            answer, model = self.client.complete(
                prompt_messages,
                employee_id=agent_id,
                department=hr.get("department"),
            )
        except ProviderError as exc:
            history.pop()
            raise SessionError(str(exc)) from exc
        history.append({"role": "assistant", "content": answer})
        self.store.save(agent_id, chat_id, history)
        return history, model

    def new_chat_id(self) -> str:
        return str(uuid.uuid4())
