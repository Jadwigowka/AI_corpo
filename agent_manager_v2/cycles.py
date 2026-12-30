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
from .communication import CommunicationError
from .development import DevelopmentProposalError, DevelopmentProposalStore
from .usage import is_peak_utc
from .context_optimizer import (
    CORE_SYSTEM_PROMPT, CYCLE_POLICY_PROMPT, LocalDocumentCache,
    bounded_text, compact_history, load_shared_document_sources,
)
from simulator import CompanySimulator, SimulationEngine, SimulationError
from simulator.bootstrap import seed_registry_snapshot

MAX_CYCLE_HISTORY = 24


class CycleError(RuntimeError):
    pass


MAIL_ACTION_START = "<AI_CORPO_MAIL>"
MAIL_ACTION_END = "</AI_CORPO_MAIL>"


def extract_agent_mail_action(answer: str) -> tuple[str, dict | None]:
    start = answer.find(MAIL_ACTION_START)
    end = answer.find(MAIL_ACTION_END)
    if start == -1 and end == -1:
        return answer, None
    if start == -1 or end == -1 or end < start:
        raise CycleError("Malformed AI_CORPO_MAIL action block.")
    if answer.find(MAIL_ACTION_START, start + len(MAIL_ACTION_START)) != -1:
        raise CycleError("Only one AI_CORPO_MAIL action is allowed per cycle.")
    if answer.find(MAIL_ACTION_END, end + len(MAIL_ACTION_END)) != -1:
        raise CycleError("Only one AI_CORPO_MAIL action is allowed per cycle.")
    raw = answer[start + len(MAIL_ACTION_START):end].strip()
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise CycleError(f"Invalid AI_CORPO_MAIL JSON: {exc.msg}") from exc
    if not isinstance(payload, dict):
        raise CycleError("AI_CORPO_MAIL must contain one JSON object.")
    allowed = {"to", "subject", "body", "type", "reply_to"}
    if set(payload) - allowed:
        raise CycleError("AI_CORPO_MAIL contains unsupported fields.")
    subject = payload.get("subject")
    body = payload.get("body")
    if not isinstance(subject, str) or not subject.strip() or len(subject) > 200:
        raise CycleError("Mail subject must contain 1–200 characters.")
    if not isinstance(body, str) or not body.strip() or len(body) > 5000:
        raise CycleError("Mail body must contain 1–5000 characters.")
    message_type = payload.get("type", "DIRECT")
    if not isinstance(message_type, str):
        raise CycleError("Mail type must be text.")
    message_type = message_type.strip().upper()
    if message_type not in {"DIRECT", "INTERNAL"}:
        raise CycleError("Agents may request only DIRECT or INTERNAL messages.")
    reply_to = payload.get("reply_to")
    if reply_to is not None:
        if not isinstance(reply_to, str) or not reply_to.strip():
            raise CycleError("reply_to must be a non-empty message ID.")
        if payload.get("to") not in (None, []):
            raise CycleError("Replies must use reply_to without an explicit recipient list.")
        if message_type != "DIRECT":
            raise CycleError("Replies must use the DIRECT message type.")
        action = {"reply_to": reply_to.strip(), "subject": subject.strip(), "body": body.strip()}
    else:
        recipients = payload.get("to")
        if not isinstance(recipients, list) or not 1 <= len(recipients) <= 10:
            raise CycleError("Agent messages require 1–10 explicit recipients.")
        if any(not isinstance(item, str) or not item.strip() for item in recipients):
            raise CycleError("Recipient IDs must be non-empty text.")
        recipients = [item.strip() for item in recipients]
        if len(set(recipients)) != len(recipients):
            raise CycleError("Recipient IDs must be unique.")
        action = {
            "to": recipients,
            "subject": subject.strip(),
            "body": body.strip(),
            "type": message_type,
        }
    cleaned = (answer[:start] + answer[end + len(MAIL_ACTION_END):]).strip()
    return cleaned, action


def partition_selected_agents(
    agent_ids: list[str],
    agents: dict[str, dict[str, str]],
    launchable_agent_ids: list[str],
) -> tuple[list[str], list[str], list[str]]:
    """Separate ready employees, unemployed candidates and blocked employee records."""
    launchable = set(launchable_agent_ids)
    employees: list[str] = []
    candidates: list[str] = []
    blocked: list[str] = []
    seen: set[str] = set()

    for agent_id in agent_ids:
        if agent_id in seen or agent_id not in agents:
            continue
        seen.add(agent_id)
        if agents[agent_id].get("employment_status", "").strip() == "unemployed":
            candidates.append(agent_id)
        elif agent_id in launchable:
            employees.append(agent_id)
        else:
            blocked.append(agent_id)

    return employees, candidates, blocked


def candidate_job_interest(row: dict[str, str]) -> tuple[str, str]:
    """Resolve candidate target department and role from current and legacy CSV fields."""
    preferred_department = (row.get("preferred_department") or "").strip()
    preferred_role = (row.get("preferred_role") or "").strip()
    interest_department = (row.get("career_interest_department") or "").strip()
    interest_role = (row.get("career_interest_role") or "").strip()
    legacy_department = (row.get("manager_id") or "").strip()

    if preferred_department or preferred_role:
        department = preferred_department or interest_department or legacy_department
        role = preferred_role or interest_role or "Stanowisko nieokreślone"
    elif legacy_department and interest_department and not interest_role:
        department, role = legacy_department, interest_department
    else:
        department = interest_department or legacy_department
        role = interest_role or "Stanowisko nieokreślone"
    return department or "Dział nieokreślony", role or "Stanowisko nieokreślone"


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
        self.context_cache = LocalDocumentCache(root)
        self.on_event = on_event or (lambda _kind, _agent, _message: None)
        self.stop_event = threading.Event()
        self.worker: threading.Thread | None = None
        self.interval_minutes = 60

    @property
    def running(self) -> bool:
        return self.worker is not None and self.worker.is_alive()

    def _execute_mail_action(self, agent_id: str, action: dict):
        mailbox = self.gateway.mailbox_for(agent_id)
        if action.get("reply_to"):
            return mailbox.reply(
                action["reply_to"], action["subject"], action["body"]
            )
        return mailbox.send(
            action["to"],
            action["subject"],
            action["body"],
            message_type=action["type"],
        )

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
        # Agent work cycles are a separate local service; world simulation may stay STOPPED.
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
            details = []
            for agent_id in blocked:
                reasons = self.report.launchability_reasons.get(agent_id, [])
                details.append(
                    f"{agent_id}: " + (
                        "; ".join(reasons) if reasons else "brak na zweryfikowanej liście agentów uruchamialnych"
                    )
                )
            raise CycleError(
                "Agents are not launchable under current HR/runtime/organization gates:\n"
                + "\n".join(details)
            )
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


    def start_mixed(self, employee_ids: list[str], candidate_ids: list[str], interval_minutes: int = 60) -> None:
        """Run one explicitly selected mix: recurring employee cycles and one candidate round."""
        if self.running:
            raise CycleError("A cycle runner is already active.")
        if not employee_ids and not candidate_ids:
            raise CycleError("No agents were selected.")
        if not 1 <= interval_minutes <= 1440:
            raise CycleError("Cycle interval must be between 1 and 1440 minutes.")

        employee_targets = self.validate_targets(employee_ids) if employee_ids else []
        candidate_targets = []
        if candidate_ids:
            if not self.report.ok:
                raise CycleError("Registry audit must pass before candidate job search.")
            world = self._world_config()
            if world.get("agent_autostart_enabled") is not False:
                raise CycleError("Autostart must remain explicitly disabled.")
            if not self.gateway.communication.enabled:
                raise CycleError("Communication is disabled; candidate applications cannot be delivered.")
            agents = {row.get("agent_id"): row for row in self.report.agents}
            unknown = sorted(set(candidate_ids) - set(agents))
            if unknown:
                raise CycleError("Unknown agent IDs: " + ", ".join(unknown))
            blocked = sorted(
                agent_id for agent_id in set(candidate_ids)
                if agents[agent_id].get("employment_status", "").strip() != "unemployed"
            )
            if blocked:
                raise CycleError("Only unemployed agents can be selected as candidates: " + ", ".join(blocked))
            candidate_targets = [agents[agent_id] for agent_id in candidate_ids]

        self.interval_minutes = interval_minutes
        self.stop_event.clear()
        self.worker = threading.Thread(
            target=self._run_mixed,
            args=(employee_targets, candidate_targets),
            daemon=True,
        )
        self.worker.start()

    def _run_mixed(self, employee_targets, candidate_targets) -> None:
        if candidate_targets and not self.stop_event.is_set():
            self.on_event("cycle", "", f"Starting recruitment for {len(candidate_targets)} selected candidate(s).")
            self._run_candidates(candidate_targets)
        if employee_targets and not self.stop_event.is_set():
            self._run(employee_targets, once=False)
        elif not employee_targets:
            self.on_event("stopped", "", "Selected candidate round finished.")

    def start_candidates(self, agent_ids: list[str]) -> None:
        """Run one isolated job-search round for explicitly selected unemployed agents."""
        if self.running:
            raise CycleError("A cycle runner is already active.")
        if not self.report.ok:
            raise CycleError("Registry audit must pass before candidate job search.")
        world = self._world_config()
        if world.get("agent_autostart_enabled") is not False:
            raise CycleError("Autostart must remain explicitly disabled.")
        if not self.gateway.communication.enabled:
            raise CycleError("Communication is disabled; candidate applications cannot be delivered.")
        if not agent_ids:
            raise CycleError("Select at least one unemployed candidate.")
        agents = {row.get("agent_id"): row for row in self.report.agents}
        unknown = sorted(set(agent_ids) - set(agents))
        if unknown:
            raise CycleError("Unknown agent IDs: " + ", ".join(unknown))
        blocked = sorted(
            agent_id for agent_id in set(agent_ids)
            if agents[agent_id].get("employment_status", "").strip() != "unemployed"
        )
        if blocked:
            raise CycleError("Only agents with unemployed status can search for work: " + ", ".join(blocked))
        targets = [agents[agent_id] for agent_id in agent_ids]
        self.stop_event.clear()
        self.worker = threading.Thread(target=self._run_candidates, args=(targets,), daemon=True)
        self.worker.start()

    def _run_candidates(self, targets: list[dict[str, str]]) -> None:
        applications_path = self.root / "agent_manager_data" / "recruitment" / "applications.jsonl"
        contacts_by_org: dict[str, list[str]] = {}
        for agent in self.report.agents:
            hr = self.report.hr_records.get(agent.get("hr_employee_id", ""), {})
            role = (hr.get("role") or agent.get("current_role") or "").lower()
            department = (hr.get("department") or agent.get("current_department") or "").lower()
            organization_id = (hr.get("_organization_id") or agent.get("current_organization_id") or "").strip()
            if organization_id and ("hr" in department or "hr manager" in role or role == "ceo"):
                contacts_by_org.setdefault(organization_id, []).append(agent["agent_id"])

        sent_pairs = set()
        if applications_path.is_file():
            try:
                for line in applications_path.read_text(encoding="utf-8").splitlines():
                    item = json.loads(line)
                    sent_pairs.add((item.get("candidate_id"), item.get("organization_id")))
            except (OSError, json.JSONDecodeError):
                self.on_event("warning", "", "Recruitment history could not be fully read; no existing records were changed.")

        organizations = []
        for organization_id, org in self.report.organizations.items():
            if (org.get("status") or "").strip().upper() == "INACTIVE":
                continue
            contacts = sorted(set(contacts_by_org.get(organization_id, [])))
            if contacts:
                organizations.append({
                    "organization_id": organization_id,
                    "name": org.get("name", organization_id),
                    "industry": org.get("industry", ""),
                    "contacts": contacts,
                })

        self.on_event("cycle", "", f"Candidate recruitment round started for {len(targets)} candidate(s).")
        for candidate in targets:
            if self.stop_event.is_set():
                break
            candidate_id = candidate["agent_id"]
            try:
                if candidate.get("employment_status", "").strip() != "unemployed":
                    raise CycleError("Candidate is no longer unemployed; skipped.")
                context = self.gateway.build_candidate_context(candidate_id)
                interest_department, interest_role = candidate_job_interest(candidate)
                preferred_org = candidate.get("preferred_organization_id", "").strip()
                eligible = [
                    org for org in organizations
                    if (candidate_id, org["organization_id"]) not in sent_pairs
                    and (not preferred_org or preferred_org == org["organization_id"])
                ]
                if not eligible:
                    self.on_event("agent", candidate_id, "No eligible organization/contact found, or applications were already sent.")
                    continue
                assignment = self.client.assignments.resolve(candidate_id, interest_department or None)
                if assignment["provider"] == "deepseek" and is_peak_utc():
                    self.on_event("warning", candidate_id, "DeepSeek peak pricing applies to this candidate cycle.")
                history = self._load_history(candidate_id)
                org_context = json.dumps(
                    [{k: v for k, v in org.items() if k != "contacts"} for org in eligible],
                    ensure_ascii=False,
                )
                task_text = (
                    "Jesteś bezrobotnym kandydatem w symulowanym społeczeństwie AI. Znajdź odpowiednią pracę. "
                    "Przeanalizuj profil i dostępne organizacje. Napisz zwięzłą, zgodną z prawdą aplikację po polsku. "
                    "Nie wymyślaj doświadczenia ani kwalifikacji. Nie negocjuj i nie akceptuj zatrudnienia. "
                    "Zwróć wyłącznie treść aplikacji, bez nagłówków e-mail. Zainteresowanie: "
                    f"{interest_department or 'nie określono'} / {interest_role or 'nie określono'}. "
                    f"Dostępne organizacje: {org_context}"
                )
                messages = [
                    {"role": "system", "content": CORE_SYSTEM_PROMPT},
                    {"role": "system", "content": "Działasz wyłącznie w odizolowanym trybie rekrutacyjnym. Nie możesz zmieniać HR, przyjmować ofert, zmieniać finansów ani aktywować organizacji."},
                    {"role": "system", "content": "PROFIL KANDYDATA:\n" + bounded_text(json.dumps(context.profile, ensure_ascii=False), 3500, "candidate profile")},
                    {"role": "system", "content": "OSOBOWOŚĆ:\n" + bounded_text(context.memory["osobowosc.md"], 1800, "personality")},
                    {"role": "system", "content": "PAMIĘĆ OSOBISTA:\n" + bounded_text(context.memory["pamiec.md"], 2500, "personal memory")},
                    *compact_history(history, keep_last=4, max_summary_chars=1000),
                    {"role": "user", "content": task_text},
                ]
                answer, model = self.client.complete(
                    messages, employee_id=candidate_id, department=interest_department or None
                )
                if not answer.strip():
                    raise CycleError("Candidate generated an empty application.")
                for org in eligible:
                    if self.stop_event.is_set():
                        break
                    recipients = org["contacts"]
                    message = self.gateway.communication.send(
                        sender_id=candidate_id,
                        recipient_ids=recipients,
                        subject=f"Kandydatura — {candidate_id}",
                        body=bounded_text(answer.strip(), 10000, "application"),
                        message_type="DIRECT",
                        classification="PRIVATE",
                    )
                    record = {
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "candidate_id": candidate_id,
                        "organization_id": org["organization_id"],
                        "recipient_ids": recipients,
                        "message_id": message["message_id"],
                        "status": "SENT_FOR_REVIEW",
                    }
                    applications_path.parent.mkdir(parents=True, exist_ok=True)
                    with applications_path.open("a", encoding="utf-8") as stream:
                        stream.write(json.dumps(record, ensure_ascii=False) + "\n")
                    sent_pairs.add((candidate_id, org["organization_id"]))
                    self.on_event("agent", candidate_id, f"Application sent to {org['name']} for HR review.")
                history.extend([
                    {"role": "user", "content": task_text},
                    {"role": "assistant", "content": answer},
                ])
                self._save_history(candidate_id, history)
                self._write_report(candidate_id, answer, model)
            except (CycleError, RuntimeGateError, ProviderError, OSError, ValueError) as exc:
                self.on_event("error", candidate_id, str(exc))
        self.on_event("stopped", "", "Candidate recruitment round finished. No HR/employment records were changed.")

    def _assigned_company_task(self, agent_id: str):
        database_path = self.root / "agent_manager_data" / "simulator" / "sandbox.sqlite3"
        if not database_path.is_file():
            return None, None
        try:
            engine = SimulationEngine(
                self.root,
                database_path=database_path,
                sandbox=True,
            )
            society_registry = self.root / "society" / "registry" / "agents.csv"
            organization_registry = self.root / "organizations" / "REGISTRY.csv"
            if society_registry.is_file() and organization_registry.is_file():
                seed_registry_snapshot(engine)
            company = CompanySimulator(engine)
            candidates = [
                item for item in company.list_work_items()
                if item.get("assignee_id") == agent_id
                and item.get("status") in {"ASSIGNED", "CHANGES_REQUESTED"}
            ]
            if not candidates:
                return None, None
            candidates.sort(
                key=lambda item: (
                    {"URGENT": 0, "HIGH": 1, "NORMAL": 2, "LOW": 3}.get(item.get("priority"), 4),
                    item.get("due_at") or "9999",
                    item.get("created_at", ""),
                    item["work_item_id"],
                )
            )
            return company, candidates[0]
        except (SimulationError, OSError, ValueError) as exc:
            self.on_event("warning", agent_id, f"Company task queue unavailable: {exc}")
            return None, None

    @staticmethod
    def _assigned_work_context(company: CompanySimulator, work_item: dict[str, str]) -> str:
        project_id = work_item.get("project_id")
        if not project_id:
            return "To zadanie nie jest przypisane do projektu."
        project = next(
            (
                item for item in company.list_projects()
                if item["project_id"] == project_id
            ),
            None,
        )
        if project is None:
            return "Powiązany projekt nie jest dostępny w bieżącym sandboxie."
        milestone_id = work_item.get("milestone_id")
        milestone = None
        if milestone_id:
            milestone = next(
                (
                    item for item in company.list_milestones(project_id)
                    if item["milestone_id"] == milestone_id
                ),
                None,
            )
        resources = company.list_resources(project["organization_id"])
        reservations = company.list_reservations(
            organization_id=project["organization_id"],
            project_id=project_id,
        )
        resource_by_id = {item["resource_id"]: item for item in resources}
        reserved_resources = []
        for reservation in reservations:
            resource = resource_by_id.get(reservation["resource_id"], {})
            reserved_resources.append({
                "name": resource.get("name", reservation["resource_id"]),
                "category": resource.get("category", ""),
                "unit": resource.get("unit", ""),
                "reserved_remaining": reservation["remaining"],
                "status": reservation["status"],
            })
        products = [
            {
                "name": item["name"],
                "type": item["product_type"],
                "status": item["status"],
            }
            for item in company.list_products(project["organization_id"])
            if item.get("project_id") == project_id
        ]
        return bounded_text(
            json.dumps(
                {
                    "project": {
                        "title": project["title"],
                        "description": project["description"],
                        "status": project["status"],
                        "target_at": project.get("target_at"),
                    },
                    "milestone": (
                        {
                            "title": milestone["title"],
                            "description": milestone["description"],
                            "status": milestone["status"],
                            "due_at": milestone.get("due_at"),
                        }
                        if milestone else None
                    ),
                    "products": products,
                    "reserved_resources": reserved_resources,
                },
                ensure_ascii=False,
            ),
            5000,
            "project and resource context",
        )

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
                company_service = None
                work_item = None
                work_item_started = False
                try:
                    # Re-read world configuration and re-check the full allowlist before every API call.
                    self.validate_targets([agent_id])
                    context = self.gateway.build_context(agent_id)
                    repository_head_sha = None
                    try:
                        repository_context, repository_head_sha = self.github.read_context()
                    except GitHubAdapterError as exc:
                        repository_context = "GitHub context unavailable: " + str(exc)
                    board = self._board_read()
                    hr = self.report.hr_records.get(agent.get("hr_employee_id", ""), {})
                    assignment = self.client.assignments.resolve(agent_id, hr.get("department"))
                    if assignment["provider"] == "deepseek" and is_peak_utc():
                        self.on_event(
                            "warning", agent_id,
                            "DeepSeek działa teraz w godzinach peak; stawki input i output są 2x wyższe niż off-peak."
                        )
                    history = self._load_history(agent_id)
                    company_service, work_item = self._assigned_company_task(agent_id)
                    if work_item is not None:
                        company_service.start_work_item(
                            work_item["work_item_id"],
                            actor_id=agent_id,
                        )
                        work_item_started = True
                        feedback = work_item.get("review_feedback", "").strip()
                        project_context = self._assigned_work_context(company_service, work_item)
                        task_content = (
                            "WYKONAJ PRZYDZIELONE ZADANIE W FIRMIE.\n"
                            f"ID: {work_item['work_item_id']}\n"
                            f"Organizacja: {work_item['organization_id']}\n"
                            f"Dział: {work_item['department']}\n"
                            f"Tytuł: {work_item['title']}\n"
                            f"Opis: {work_item['description']}\n"
                            f"Priorytet: {work_item['priority']}\n"
                            f"Termin UTC: {work_item.get('due_at') or 'nie określono'}\n"
                            f"KONTEKST PROJEKTU, ETAPÓW, PRODUKTÓW I ZASOBÓW:\n{project_context}\n"
                            + (f"Uwagi do poprawy: {feedback}\n" if feedback else "")
                            + "Przygotuj konkretny rezultat i opisz, co zostało wykonane. "
                            "Nie zgłaszaj fikcyjnych działań. Nie zmieniaj HR, zatrudnienia, "
                            "prawa, rachunków, sald ani emisji waluty. Nie wykonuj commitów. "
                            "Zmiany kodu przedstawiaj wyłącznie przez istniejący mechanizm "
                            "propozycji rozwoju symulatora. Wynik trafi do akceptacji właściciela."
                        )
                        task = {"role": "user", "content": task_content}
                        self.on_event(
                            "task",
                            agent_id,
                            f"Started assigned work item {work_item['work_item_id']}: {work_item['title']}",
                        )
                    else:
                        task = {
                            "role": "user",
                            "content": "Perform one work cycle appropriate to your role. If no actionable work is available, state that clearly. Do not claim repository changes unless they are actually committed by an available tool.",
                        }
                    shared_query = "\n".join([
                        str(agent.get("agent_id", "")),
                        str(hr.get("role", "")),
                        str(hr.get("department", "")),
                        json.dumps(list(context.inbox[-8:]), ensure_ascii=False),
                        board[-1800:],
                        task["content"],
                    ])
                    shared = self._shared_context(agent, shared_query)
                    repository_prompt = bounded_text(repository_context, 22000, "repository context")
                    agent_prompt = (
                        f"AGENT ID: {agent_id}\n"
                        f"PROFILE:\n{bounded_text(json.dumps(context.profile, ensure_ascii=False), 3000, 'profile')}\n"
                        f"PERSONALITY:\n{bounded_text(context.memory['osobowosc.md'], 2500, 'personality')}\n"
                        f"PERSONAL MEMORY:\n{bounded_text(context.memory['pamiec.md'], 3000, 'personal memory')}\n"
                        f"INBOX:\n{bounded_text(json.dumps(list(context.inbox[-8:]), ensure_ascii=False), 2500, 'inbox')}\n"
                         "MAIL ACTION PROTOCOL: To send one message, append exactly one <AI_CORPO_MAIL> JSON block. "
                         "For a new message use {\"to\":[\"AGENT-ID\"],\"subject\":\"...\",\"body\":\"...\",\"type\":\"DIRECT\"}. "
                         "Use only DIRECT or INTERNAL, and only verified colleagues in your own organization. "
                         "To reply, use {\"reply_to\":\"MESSAGE-ID\",\"subject\":\"...\",\"body\":\"...\"}. "
                         "Do not claim a message was sent; the manager confirms delivery after validation."
                    )
                    messages = [
                        {"role": "system", "content": CORE_SYSTEM_PROMPT},
                        {"role": "system", "content": CYCLE_POLICY_PROMPT},
                        {"role": "system", "content": "REPOSITORY CONTEXT:\n" + repository_prompt},
                        {"role": "system", "content": "SHARED ORGANIZATION CONTEXT:\n" + bounded_text(shared, 16000, "shared context")},
                        {"role": "system", "content": agent_prompt},
                        {"role": "system", "content": "RECENT ORGANIZATION BOARD:\n" + bounded_text(board, 5000, "cycle board")},
                        *compact_history(history, keep_last=8, max_summary_chars=1800),
                        task,
                    ]
                    answer, model = self.client.complete(
                        messages,
                        employee_id=agent_id,
                        department=hr.get("department"),
                    )
                    if not isinstance(answer, str) or not answer.strip():
                        raise CycleError("Agent returned an empty work result.")
                    answer, mail_action = extract_agent_mail_action(answer)
                    mail_confirmation = ""
                    if mail_action is not None:
                        try:
                            sent_message = self._execute_mail_action(agent_id, mail_action)
                            mail_confirmation = (
                                f"\n\n[Message sent: {sent_message['message_id']} "
                                f"to {', '.join(sent_message['recipient_ids'])}.]"
                            )
                            self.on_event(
                                "mail", agent_id,
                                f"Sent message {sent_message['message_id']} to {', '.join(sent_message['recipient_ids'])}.",
                            )
                        except (CommunicationError, RuntimeGateError, ValueError) as exc:
                            mail_confirmation = f"\n\n[Message not sent: {exc}]"
                            self.on_event("warning", agent_id, f"Agent mail action rejected: {exc}")
                    consumed_message_ids = [
                        item["message_id"]
                        for item in context.inbox[-8:]
                        if isinstance(item.get("message_id"), str)
                        and (mail_action is None or item["message_id"] != mail_action.get("reply_to"))
                    ]
                    if consumed_message_ids:
                        self.gateway.mark_inbox_read(agent_id, consumed_message_ids)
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
                    status_text += mail_confirmation
                    if work_item is not None and company_service is not None:
                        submitted = company_service.submit_work_item(
                            work_item["work_item_id"],
                            agent_id,
                            bounded_text(status_text, 3800, "company work result"),
                        )
                        work_item_started = False
                        self.on_event(
                            "task",
                            agent_id,
                            f"Work item {submitted['work_item_id']} submitted for owner review.",
                        )
                    history.extend([task, {"role": "assistant", "content": status_text}])
                    self._save_history(agent_id, history)
                    self._write_report(agent_id, status_text, model)
                    self._board_append(agent_id, hr.get("role", ""), status_text)
                    self.on_event("agent", agent_id, f"Cycle complete ({model}).")
                except (CycleError, RuntimeGateError, ProviderError, GitHubAdapterError, DevelopmentProposalError, SimulationError, OSError, ValueError) as exc:
                    if company_service is not None and work_item is not None and work_item_started:
                        try:
                            company_service.fail_work_item(
                                work_item["work_item_id"],
                                agent_id,
                                str(exc),
                            )
                            self.on_event(
                                "task",
                                agent_id,
                                f"Work item {work_item['work_item_id']} failed and can be reassigned.",
                            )
                        except SimulationError as failure_error:
                            self.on_event("warning", agent_id, f"Could not record work-item failure: {failure_error}")
                    self.on_event("error", agent_id, str(exc))
            if once or self.stop_event.is_set():
                break
            self.on_event("wait", "", f"Next cycle in {self.interval_minutes} minutes.")
            if self.stop_event.wait(self.interval_minutes * 60):
                break
        self.on_event("stopped", "", "Runner stopped.")

    def _shared_context(self, agent: dict[str, str], query: str) -> str:
        organization_id = agent.get("current_organization_id", "").strip()
        org = self.report.organizations.get(organization_id, {})
        sources = load_shared_document_sources(self.root, org.get("profile_path"))
        return self.context_cache.retrieve_relevant_documents(
            [("organization:" + path, content) for path, content in sources],
            query,
            max_chars=6000,
            max_chunks=8,
        )

    def _board_path(self) -> Path:
        return self.root / "agent_manager_data" / "cycle_board.md"

    def _board_read(self) -> str:
        path = self._board_path()
        if not path.is_file():
            return "(No previous cycle reports.)"
        return bounded_text(path.read_text(encoding="utf-8")[-6000:], 6000, "cycle board")

    def _board_append(self, agent_id: str, role: str, report: str) -> None:
        path = self._board_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        old = path.read_text(encoding="utf-8") if path.is_file() else ""
        entry = (
            f"\n\n## {datetime.now(timezone.utc).isoformat(timespec='minutes')} — "
            f"{agent_id} / {role}\n\n{report.strip()}\n"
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
