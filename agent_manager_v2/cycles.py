from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from .providers import ChatCompletionClient, ProviderError
from .github_adapter import CHANGE_MARKER, GitHubAdapter, GitHubAdapterError
from .registry import AuditReport
from .runtime import AgentRuntimeGateway, RuntimeGateError
from .development import DevelopmentProposalError, DevelopmentProposalStore

MAX_CYCLE_HISTORY = 24


class CycleError(RuntimeError):
    pass


class CycleRunner:
    """Explicitly started sequential runner. It never autostarts.

    The world and organization gates are checked again immediately before every
    model call. STOP prevents the next call; an in-flight HTTP request may finish.
    """

    def __init__(
        self,
        root: Path,
        report: AuditReport,
        gateway: AgentRuntimeGateway,
        client: ChatCompletionClient,
        on_event: Callable[[str, str, str], None] | None = None,
    ):
        self.root = Path(root).resolve()
        self.report = report
        self.gateway = gateway
        self.client = client
        self.github = GitHubAdapter(root)
        self.development_proposals = DevelopmentProposalStore(root)
        self.on_event = on_event or (lambda _kind, _agent, _message: None)
        self.stop_event = threading.Event()
        self.worker: threading.Thread | None = None
        self.interval_minutes = 60

    @property
    def running(self) -> bool:
        return self.worker is not None and self.worker.is_alive()

    def _world_config(self) -> dict:
        path = self.root / "core/WORLD_CONFIG.json"
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise CycleError(f"Cannot read world configuration: {exc}") from exc

    def validate_targets(self, agent_ids: list[str]) -> list[dict[str, str]]:
        if not self.report.ok:
            raise CycleError("Registry audit must pass before starting cycles.")
        world = self._world_config()
        if world.get("runtime_status") != "RUNNING":
            raise CycleError("World runtime is STOPPED. No agent can be launched.")
        if world.get("agent_autostart_enabled") is not False:
            raise CycleError("Autostart must remain explicitly disabled.")
        allowed = set(self.report.launchable_agents)
        if not agent_ids:
            raise CycleError("No agents were selected.")
        unknown = sorted(set(agent_ids) - {row.get("agent_id") for row in self.report.agents})
        if unknown:
            raise CycleError("Unknown agent IDs: " + ", ".join(unknown))
        blocked = sorted(set(agent_ids) - allowed)
        if blocked:
            raise CycleError("Agents are not launchable under current HR/runtime/organization gates: " + ", ".join(blocked))
        return [row for row in self.report.agents if row.get("agent_id") in set(agent_ids)]

    def start(self, agent_ids: list[str], interval_minutes: int = 60, once: bool = False) -> None:
        if self.running:
            raise CycleError("A cycle runner is already active.")
        if not 1 <= interval_minutes <= 1440:
            raise CycleError("Cycle interval must be between 1 and 1440 minutes.")
        targets = self.validate_targets(agent_ids)
        self.interval_minutes = interval_minutes
        self.stop_event.clear()
        self.worker = threading.Thread(target=self._run, args=(targets, once), daemon=True)
        self.worker.start()

    def stop(self) -> None:
        self.stop_event.set()

    def _run(self, targets: list[dict[str, str]], once: bool) -> None:
        cycle = 0
        while not self.stop_event.is_set():
            cycle += 1
            self.on_event("cycle", "", f"Starting cycle {cycle}.")
            for agent in targets:
                if self.stop_event.is_set():
                    break
                agent_id = agent["agent_id"]
                self.on_event("working", agent_id, "Cycle started.")
                try:
                    # Re-read world configuration and re-check the full allowlist before every API call.
                    self.validate_targets([agent_id])
                    context = self.gateway.build_context(agent_id)
                    shared = self._shared_context(agent)
                    repository_head_sha = None
                    try:
                        repository_context, repository_head_sha = self.github.read_context()
                    except GitHubAdapterError as exc:
                        repository_context = "GitHub context unavailable: " + str(exc)
                    board = self._board_read()
                    system = (
                        "You are one distinct employee in a simulated organization. "
                        "Do not invent completed work, authority, communications or external actions. "
                        "Do not expose private memories or secrets. Do not change HR, personal memory, "
                        "world configuration, laws, financial records or currency. "
                        "Report useful work, blockers, and proposals honestly.\n\n"
                        f"AGENT ID: {agent_id}\nPROFILE: {json.dumps(context.profile, ensure_ascii=False)}\n"
                        f"PERSONALITY:\n{context.memory['osobowosc.md']}\n"
                        f"PERSONAL MEMORY:\n{context.memory['pamiec.md']}\n"
                        f"SHARED CONTEXT:\n{shared}\n"
                        f"INBOX:\n{json.dumps(list(context.inbox), ensure_ascii=False)}\n"
                        "SIMULATOR DEVELOPMENT PROJECT: AI-SOCIETY-SIMULATOR. You may help design and improve "
                        "the AI Society simulator described in simulator/README.md. You may analyse, identify defects, "
                        "write plans and prepare source proposals. You must not edit or commit code directly. "
                        "Any source proposal must target simulator/ only and must include project_id, title, summary "
                        "and complete file contents. The manager stores it in a local pending queue. Only the human "
                        "owner can approve that exact proposal in the Control Center. No approval means no GitHub write. "
                        "Do not touch the user's Orzeł game, Agent Manager, HR/Society data, personal memories, "
                        "world configuration, laws, economy, government, banking, secrets, workflows or deployment. "
                        "If you have a justified implementation proposal, append GITHUB_CHANGES_JSON: followed by valid JSON "
                        '{"project_id":"AI-SOCIETY-SIMULATOR","title":"short proposal title","summary":"reason and expected effect","files":[{"path":"simulator/relative/path.py","content":"complete file content"}]}. '
                        "The proposal is not an approval and is never committed automatically. Maximum 5 files and 250 KB total.\n"
                        f"BOARD:\n{board}\nREPOSITORY CONTEXT:\n{repository_context}"
                    )
                    hr = self.report.hr_records.get(agent.get("hr_employee_id", ""), {})
                    history = self._load_history(agent_id)
                    task = {
                        "role": "user",
                        "content": "Perform one work cycle appropriate to your role. If no actionable work is available, state that clearly. Do not claim repository changes unless they are actually committed by an available tool.",
                    }
                    answer, model = self.client.complete(
                        [{"role": "system", "content": system}, *history[-MAX_CYCLE_HISTORY:], task],
                        employee_id=agent_id,
                        department=hr.get("department"),
                    )
                    status_text = answer
                    if CHANGE_MARKER in answer:
                        try:
                            proposal = self.development_proposals.submit_from_answer(
                                answer, agent_id, repository_head_sha
                            )
                            status_text = answer.split(CHANGE_MARKER, 1)[0].rstrip()
                            status_text += (
                                f"\\n\\n[Simulator proposal {proposal.proposal_id} queued for owner review. "
                                "No repository changes were made.]"
                            )
                            self.on_event(
                                "proposal", agent_id,
                                f"Simulator proposal {proposal.proposal_id} awaits owner approval."
                            )
                        except DevelopmentProposalError as exc:
                            status_text = answer.split(CHANGE_MARKER, 1)[0].rstrip()
                            status_text += f"\\n\\n[Simulator proposal rejected: {exc}]"
                    history.extend([task, {"role": "assistant", "content": status_text}])
                    self._save_history(agent_id, history)
                    self._write_report(agent_id, status_text, model)
                    self._board_append(agent_id, hr.get("role", ""), status_text)
                    self.on_event("agent", agent_id, f"Cycle complete ({model}).")
                except (CycleError, RuntimeGateError, ProviderError, GitHubAdapterError, DevelopmentProposalError, OSError, ValueError) as exc:
                    self.on_event("error", agent_id, str(exc))
            if once or self.stop_event.is_set():
                break
            self.on_event("wait", "", f"Next cycle in {self.interval_minutes} minutes.")
            if self.stop_event.wait(self.interval_minutes * 60):
                break
        self.on_event("stopped", "", "Runner stopped.")

    def _shared_context(self, agent: dict[str, str]) -> str:
        organization_id = agent.get("current_organization_id", "").strip()
        org = self.report.organizations.get(organization_id, {})
        paths = [
            self.root / "organizations/corporations/AI-CORPO-000/Structure",
            self.root / "organizations/corporations/AI-CORPO-000/Regulations.md",
            self.root / "organizations/corporations/AI-CORPO-000/Procedures.md",
        ]
        if org.get("profile_path"):
            paths.append(self.root / org.get("profile_path", ""))
        parts = []
        for path in paths:
            if path.is_file() and self.root in path.resolve().parents:
                parts.append(path.read_text(encoding="utf-8")[:12000])
        return "\n\n".join(parts)

    def _board_path(self) -> Path:
        return self.root / "agent_manager_data" / "cycle_board.md"

    def _board_read(self) -> str:
        path = self._board_path()
        if not path.is_file():
            return "(No previous cycle reports.)"
        return path.read_text(encoding="utf-8")[-50000:]

    def _board_append(self, agent_id: str, role: str, report: str) -> None:
        path = self._board_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        old = path.read_text(encoding="utf-8") if path.is_file() else ""
        entry = (
            f"\\n\\n## {datetime.now(timezone.utc).isoformat(timespec='minutes')} — "
            f"{agent_id} / {role}\\n\\n{report.strip()}\\n"
        )
        path.write_text((old + entry)[-200000:], encoding="utf-8")

    def _history_path(self, agent_id: str) -> Path:
        return self.root / "agent_manager_data" / agent_id / "cycle_history.json"

    def _load_history(self, agent_id: str) -> list[dict[str, str]]:
        path = self._history_path(agent_id)
        if not path.is_file():
            return []
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except (OSError, json.JSONDecodeError):
            return []

    def _save_history(self, agent_id: str, history: list[dict[str, str]]) -> None:
        path = self._history_path(agent_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(history[-MAX_CYCLE_HISTORY:], ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(path)

    def _write_report(self, agent_id: str, answer: str, model: str) -> None:
        folder = self.root / "agent_manager_data" / "cycle_reports"
        folder.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
        path = folder / f"{stamp}_{agent_id}.md"
        path.write_text(
            f"# Work cycle — {agent_id}\n\n- Timestamp: {datetime.now(timezone.utc).isoformat()}\n- Model: {model}\n\n{answer}\n",
            encoding="utf-8",
        )
