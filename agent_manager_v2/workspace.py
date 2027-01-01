from __future__ import annotations

import csv
import io
import os
import hmac
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote
import queue
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

from .communication import CommunicationService
from .cycles import CycleError, CycleRunner, candidate_job_interest, partition_selected_agents
from .desktop import CommunicationWindow
from .providers import ChatCompletionClient, ModelAssignments, PROVIDERS, ProviderError, load_env_file
from .registry import AuditReport, RegistryLoader
from .runtime import AgentRuntimeGateway
from .sessions import ManualChatService, ManualChatStore, SessionError
from .domain_validation import validate_application_registries
from .application_history import STATUS_HISTORY_PATH, build_application_status_update, validate_application_status_history
from .recruitment_history import OPENINGS_PATH, RECRUITMENT_HISTORY_PATH, build_recruitment_opening_creation, build_recruitment_status_update, validate_recruitment_status_history
from .domain_commands import OPENING_STATUS_TRANSITIONS, OpeningInput
from .recruitment_audit import build_recruitment_audit
from .employment_validation import validate_hired_employment_consistency
from .economy_ledger import validate_economy_ledger
from .github_data_adapter import GitHubDataAdapter, UrllibGitHubTransport
from .github_snapshot import GitHubSnapshotReader
from .authorization import ActorAuthenticator, AuthorizationError, AuthorizationPolicy, authorize_audited_capability, authorize_audited_read, load_domain_permission_grants
from .domain_write_service import DomainWriteService
from .write_api import DomainCommand, DomainCommandType, DomainWritePlanner
from .platform_audit import PlatformAuditor
from .development import DevelopmentProposalError, DevelopmentProposalStore
from .github_adapter import GitHubAdapter, GitHubAdapterError
from .usage import is_peak_utc
from .shared_memory_service import SharedMemoryError, SharedMemoryService


class AgentManagerWorkspace:
    def __init__(self, root: tk.Tk, root_path, report: AuditReport, communication: CommunicationService):
        self.root, self.root_path, self.report, self.communication = root, root_path, report, communication
        self.admin_sensitive_windows = []
        self.assignments = ModelAssignments(root_path)
        self.client = ChatCompletionClient(root_path, self.assignments)
        self.gateway = AgentRuntimeGateway(root_path, report, communication)
        self.chats = ManualChatService(self.gateway, self.client, self.assignments, ManualChatStore(root_path))
        self.events: queue.Queue = queue.Queue()
        self.runner = CycleRunner(root_path, report, self.gateway, self.client, self._event)
        self.development_proposals = DevelopmentProposalStore(root_path)
        self.development_github = GitHubAdapter(root_path)
        self.agents = {row["agent_id"]: row for row in report.agents}
        self.activity: dict[str, str] = {}
        self.departments = []
        self.root.title("AI Society — Agent Manager v2")
        self.root.geometry("1450x850")
        self.root.minsize(1050, 650)
        self._build()
        self._refresh()
        self._last_registry_signature = self._registry_source_signature()
        self._last_failed_registry_signature = None
        self._registry_refresh_pending = False
        self.root.after(150, self._poll)
        self.root.after(5000, self._poll_registry_sources)
        self.root.protocol("WM_DELETE_WINDOW", self._close)

    def _build(self):
        outer = ttk.Frame(self.root, padding=10)
        outer.pack(fill="both", expand=True)
        header = ttk.Frame(outer)
        header.pack(fill="x")
        ttk.Label(
            header,
            text="AI SOCIETY — AGENT MANAGER v2",
            font=("TkDefaultFont", 17, "bold"),
        ).pack(side="left")
        self.simulation_button = ttk.Button(
            header,
            text="Symulator firm",
            command=self._open_company_simulator,
        )
        self.simulation_button.pack(side="right", padx=(8, 0))
        self.mail_button = ttk.Button(
            header,
            text="Otwórz pocztę agentów",
            command=self._open_mail,
        )
        self.mail_button.pack(side="right", padx=(8, 0))
        self.registry_summary = tk.StringVar(
            value="Zaloguj się z rolą agent_registry_reader, aby wyświetlić rejestr agentów i HR."
        )
        self.registry_summary_label = ttk.Label(
            outer, textvariable=self.registry_summary, wraplength=1100
        )
        self.registry_summary_label.pack(anchor="w", pady=(2, 8))
        tabs = ttk.Notebook(outer)
        tabs.pack(fill="both", expand=True)
        self.control_tab = ttk.Frame(tabs, padding=8)
        self.domain_tab = ttk.Frame(tabs, padding=8)
        self.development_tab = ttk.Frame(tabs, padding=8)
        self.shared_memory_tab = ttk.Frame(tabs, padding=8)
        tabs.add(self.control_tab, text="Control Center")
        tabs.add(self.domain_tab, text="Rejestry i operacje")
        tabs.add(self.development_tab, text="Rozwój symulatora")
        tabs.add(self.shared_memory_tab, text="Shared Memory")
        self._build_control()
        self._build_domain_tab()
        self._build_development_tab()
        self._build_shared_memory_tab()

    def _build_control(self):
        config = ttk.LabelFrame(self.control_tab, text="Dostawca API i przypisania modeli", padding=8)
        config.pack(fill="x")
        ttk.Label(config, text="Provider").grid(row=0, column=0, sticky="w")
        self.provider = tk.StringVar(value="openrouter")
        provider_box = ttk.Combobox(config, textvariable=self.provider, values=list(PROVIDERS), state="readonly", width=18)
        provider_box.grid(row=1, column=0, padx=(0, 8))
        provider_box.bind("<<ComboboxSelected>>", lambda _e: self.model.set(PROVIDERS[self.provider.get()]["default_model"]))
        ttk.Label(config, text="Model ID").grid(row=0, column=1, sticky="w")
        self.model = tk.StringVar(value=PROVIDERS["openrouter"]["default_model"])
        ttk.Entry(config, textvariable=self.model, width=36).grid(row=1, column=1, padx=(0, 8))
        ttk.Label(config, text="Department").grid(row=0, column=2, sticky="w")
        self.department = tk.StringVar(value=self.departments[0] if self.departments else "")
        self.department_box = ttk.Combobox(config, textvariable=self.department, values=self.departments, state="readonly", width=22)
        self.department_box.grid(row=1, column=2, padx=(0, 8))
        actions = ttk.Frame(config)
        actions.grid(row=1, column=3, sticky="w")
        for label, command in (
            ("Set default", self._set_default), ("Apply to department", self._set_department),
            ("Apply to selected", self._set_selected), ("Clear department override", self._clear_department),
            ("Clear selected overrides", self._clear_selected),
        ):
            ttk.Button(actions, text=label, command=command).pack(side="left", padx=2)

        frame = ttk.LabelFrame(self.control_tab, text="Registered agents — select one or more", padding=6)
        frame.pack(fill="both", expand=True, pady=8)
        columns = ("agent_id", "hr_id", "role", "department", "employment", "runtime", "organization", "model", "activity")
        self.tree = ttk.Treeview(frame, columns=columns, show="tree headings", selectmode="extended")
        self.tree.heading("#0", text="Korporacja / dział / stanowisko / agent")
        self.tree.column("#0", width=390, minwidth=260, anchor="w")
        specs = {
            "agent_id": ("Agent ID", 155), "hr_id": ("HR employee ID", 125),
            "role": ("Role", 190), "department": ("Department", 115),
            "employment": ("HR status", 180), "runtime": ("Runtime", 100),
            "organization": ("Organization / pending", 190),
            "model": ("Provider / model", 250), "activity": ("Activity", 100),
        }
        for col, (label, width) in specs.items():
            self.tree.heading(col, text=label)
            self.tree.column(col, width=width, anchor="w")
        self.tree.pack(fill="both", expand=True)
        self.checkbox_selected: set[str] = set()
        self.checkbox_mode = False
        self.checkbox_labels: dict[str, str] = {}
        self.tree.bind("<Button-1>", self._on_tree_checkbox_click, add="+")

        controls = ttk.LabelFrame(self.control_tab, text="Autonomous cycles — explicit start only", padding=8)
        controls.pack(fill="x")
        ttk.Label(controls, text="Interval (minutes)").pack(side="left")
        default_interval = os.getenv("AGENT_CYCLE_INTERVAL_MINUTES", "60")
        if not default_interval.isdigit() or not 1 <= int(default_interval) <= 1440:
            default_interval = "60"
        self.interval = tk.StringVar(value=default_interval)
        ttk.Entry(controls, textvariable=self.interval, width=6).pack(side="left", padx=5)
        ttk.Button(controls, text="URUCHOM ZAZNACZONYCH", command=self._start_checked_mixed).pack(side="left", padx=3)
        ttk.Button(controls, text="START department", command=self._start_department).pack(side="left", padx=3)
        ttk.Button(controls, text="START all eligible", command=self._start_all).pack(side="left", padx=3)
        ttk.Button(controls, text="STOP", command=self._stop).pack(side="left", padx=3)
        ttk.Button(controls, text="Manual chat", command=self._open_chat).pack(side="left", padx=3)
        ttk.Button(controls, text="Refresh HR / Society", command=self._reload_registry_snapshot).pack(side="right")
        ttk.Label(controls, text="Auto-refresh lokalnych rejestrów: co 5 s").pack(side="right", padx=8)
        log_frame = ttk.LabelFrame(self.control_tab, text="Technical log", padding=6)
        log_frame.pack(fill="x")
        self.log = tk.Text(log_frame, height=6, wrap="word", state="disabled")
        self.log.pack(fill="x")

    def _build_domain_tab(self):
        """Cross-domain Control Center. All world-changing controls remain gated."""
        audit_frame = ttk.LabelFrame(self.domain_tab, text="AI Society — przegląd systemu", padding=8)
        audit_frame.pack(fill="x")
        toolbar = ttk.Frame(audit_frame)
        toolbar.pack(fill="x")
        ttk.Button(toolbar, text="Uruchom pełny audyt platformy", command=self._run_platform_audit).pack(side="left")
        self.platform_status = tk.StringVar(value="Audyt platformy: nie wykonano")
        ttk.Label(toolbar, textvariable=self.platform_status).pack(side="left", padx=12)

        columns = ("module", "status", "detail")
        self.platform_tree = ttk.Treeview(audit_frame, columns=columns, show="headings", height=11)
        self.platform_tree.heading("module", text="Moduł")
        self.platform_tree.heading("status", text="Status")
        self.platform_tree.heading("detail", text="Opis / ograniczenia")
        self.platform_tree.column("module", width=210, minwidth=150)
        self.platform_tree.column("status", width=190, minwidth=130)
        self.platform_tree.column("detail", width=760, minwidth=300)
        self.platform_tree.pack(fill="both", expand=True, pady=(8, 6))

        self.platform_counts = tk.StringVar(value="Liczby rejestrów pojawią się po audycie.")
        ttk.Label(audit_frame, textvariable=self.platform_counts, wraplength=1100).pack(anchor="w")
        self.platform_errors = tk.Text(audit_frame, height=5, wrap="word", state="disabled")
        self.platform_errors.pack(fill="x", pady=(6, 0))

        github_frame = ttk.LabelFrame(self.domain_tab, text="Snapshot rejestrów na GitHub", padding=8)
        github_frame.pack(fill="x", pady=(8, 0))
        ttk.Button(
            github_frame,
            text="Odczytaj i zweryfikuj rejestry GitHub",
            command=self._load_domain_snapshot,
        ).pack(side="left")
        ttk.Button(
            github_frame,
            text="Historia statusów aplikacji",
            command=self._show_application_history,
        ).pack(side="left", padx=(8, 0))
        ttk.Button(
            github_frame,
            text="Historia statusów naborów",
            command=self._show_recruitment_history,
        ).pack(side="left", padx=(8, 0))
        ttk.Button(
            github_frame,
            text="Przygotuj decyzję rekrutacyjną",
            command=self._open_application_decision_preview,
        ).pack(side="left", padx=(8, 0))
        ttk.Button(
            github_frame,
            text="Audyt naborów",
            command=self._show_recruitment_audit,
        ).pack(side="left", padx=(8, 0))
        ttk.Button(
            github_frame,
            text="Przygotuj nowy nabór",
            command=self._open_recruitment_opening_preview,
        ).pack(side="left", padx=(8, 0))
        ttk.Button(
            github_frame,
            text="Przygotuj zmianę statusu naboru",
            command=self._open_recruitment_status_preview,
        ).pack(side="left", padx=(8, 0))
        self.domain_status = tk.StringVar(value="GitHub: nie sprawdzono")
        ttk.Label(github_frame, textvariable=self.domain_status).pack(side="left", padx=12)
        self.domain_snapshot_text = tk.Text(github_frame, height=6, wrap="word", state="disabled")
        self.domain_snapshot_text.pack(fill="x", pady=(6, 0))
        ttk.Label(
            self.domain_tab,
            text="Panel jest na razie kontrolno-audytowy. Nie zapisuje aplikacji ani HR, "
                 "nie zmienia zatrudnienia, nie aktywuje organizacji lub rządu, nie wykonuje "
                 "transakcji i nie uruchamia agentów. Emisja SRT pozostaje zablokowana.",
            wraplength=1100,
        ).pack(anchor="w", pady=(6, 0))

        employment_frame = ttk.LabelFrame(
            self.domain_tab,
            text="Pracownicy — HR i Society (podgląd tylko do odczytu)",
            padding=8,
        )
        employment_frame.pack(fill="both", expand=True, pady=(8, 0))
        employment_columns = (
            "agent_id", "organization", "department", "role",
            "society_status", "hr_status", "start_date", "runtime",
        )
        self.employment_tree = ttk.Treeview(
            employment_frame,
            columns=employment_columns,
            show="headings",
            height=9,
        )
        employment_specs = {
            "agent_id": ("Agent ID", 145),
            "organization": ("Organizacja", 180),
            "department": ("Dział", 130),
            "role": ("Stanowisko", 210),
            "society_status": ("Status Society", 175),
            "hr_status": ("Status HR / zgodność", 190),
            "start_date": ("Data startu", 110),
            "runtime": ("Runtime", 110),
        }
        for column, (heading, width) in employment_specs.items():
            self.employment_tree.heading(column, text=heading)
            self.employment_tree.column(column, width=width, minwidth=90, anchor="w")
        employment_scroll = ttk.Scrollbar(
            employment_frame, orient="vertical", command=self.employment_tree.yview
        )
        self.employment_tree.configure(yscrollcommand=employment_scroll.set)
        self.employment_tree.pack(side="left", fill="both", expand=True)
        employment_scroll.pack(side="right", fill="y")
        self.employment_summary = tk.StringVar(value="Dane pracowników pojawią się po odczycie snapshotu.")
        ttk.Label(self.domain_tab, textvariable=self.employment_summary).pack(anchor="w", pady=(4, 0))
        self._build_domain_admin_access()

    def _build_domain_admin_access(self):
        frame = ttk.LabelFrame(
            self.domain_tab,
            text="Dostęp administratora do operacji domenowych",
            padding=8,
        )
        frame.pack(fill="x", pady=(8, 0))
        self.domain_admin_status = tk.StringVar(
            value="Niezalogowany — zapisy domenowe pozostają wyłączone."
        )
        ttk.Label(frame, textvariable=self.domain_admin_status).pack(anchor="w")
        ttk.Button(
            frame,
            text="Uwierzytelnij administratora",
            command=self._authenticate_domain_admin,
        ).pack(side="left", pady=(6, 0))
        ttk.Button(
            frame,
            text="Wyloguj",
            command=self._logout_domain_admin,
        ).pack(side="left", padx=6, pady=(6, 0))
        self.domain_admin_actor = None
        self.domain_admin_authenticator = None
        self.domain_admin_policy = AuthorizationPolicy({})

    def _close_admin_sensitive_windows(self):
        for window in list(self.admin_sensitive_windows):
            try:
                if window.winfo_exists():
                    window.destroy()
            except tk.TclError:
                pass
        self.admin_sensitive_windows = []

    def _logout_domain_admin(self):
        self._close_admin_sensitive_windows()
        self.domain_admin_actor = None
        self.domain_admin_authenticator = None
        self.domain_admin_policy = AuthorizationPolicy({})
        self.communication.set_admin_authorization(None)
        if hasattr(self, "domain_write_service"):
            self.domain_write_service.set_authorization(self.domain_admin_policy)
        self.domain_admin_status.set(
            "Niezalogowany — zapisy domenowe pozostają wyłączone."
        )
        if hasattr(self, "development_tree"):
            for item in self.development_tree.get_children():
                self.development_tree.delete(item)
            self.development_access_status.set(
                "Dostęp do propozycji rozwoju wymaga roli globalnej simulator_proposal_reviewer."
            )
            self.development_details.configure(state="normal")
            self.development_details.delete("1.0", tk.END)
            self.development_details.insert(
                "1.0", "Zaloguj się z rolą simulator_proposal_reviewer, aby przeglądać propozycje."
            )
            self.development_details.configure(state="disabled")
        if hasattr(self, "shared_memory_tree"):
            self._shared_memory_records = {}
            for item in self.shared_memory_tree.get_children():
                self.shared_memory_tree.delete(item)
            self.shared_memory_status.set("Zaloguj się z rolą shared_memory_admin, aby odczytać kolejkę.")
            self._set_shared_memory_details("Dostęp do propozycji wymaga uprawnienia shared_memory_admin.")
        if hasattr(self, "tree"):
            for item in self.tree.get_children():
                self.tree.delete(item)
            self.checkbox_labels = {}
            self._visible_hr_records = {}
            self.checkbox_selected = set()
            self.checkbox_mode = False
            self.registry_summary.set(
                "Rejestr agentów i HR ukryty po wylogowaniu. Wymagana rola agent_registry_reader."
            )
            self.departments = []
            if hasattr(self, "department_box"):
                self.department_box.configure(values=[])
                self.department.set("")
        if hasattr(self, "platform_tree"):
            for item in self.platform_tree.get_children():
                self.platform_tree.delete(item)
            self.platform_status.set("Audyt ukryty po wylogowaniu.")
            self.platform_counts.set("Zaloguj się z rolą platform_audit_reader.")
            self.platform_errors.configure(state="normal")
            self.platform_errors.delete("1.0", tk.END)
            self.platform_errors.insert("1.0", "Dostęp do raportu wymaga uprawnienia platform_audit_reader.")
            self.platform_errors.configure(state="disabled")
        if hasattr(self, "employment_tree"):
            for item in self.employment_tree.get_children():
                self.employment_tree.delete(item)
            self.employment_summary.set("Dane HR ukryte po wylogowaniu.")
        self._last_domain_files = None
        self._last_domain_snapshot = None
        if hasattr(self, "domain_snapshot_text"):
            self.domain_snapshot_text.configure(state="normal")
            self.domain_snapshot_text.delete("1.0", tk.END)
            self.domain_snapshot_text.insert("1.0", "Dostęp do snapshotu wymaga uprawnienia domain_report_reader.")
            self.domain_snapshot_text.configure(state="disabled")
            self.domain_status.set("Snapshot ukryty po wylogowaniu.")

    def _authenticate_domain_admin(self):
        self._logout_domain_admin()
        actor_id = simpledialog.askstring(
            "Logowanie administratora", "ID administratora:", parent=self.root
        )
        if not actor_id or not actor_id.strip():
            return
        organization_id = simpledialog.askstring(
            "Logowanie administratora", "ID organizacji:", parent=self.root
        )
        if not organization_id or not organization_id.strip():
            return
        secret = simpledialog.askstring(
            "Logowanie administratora",
            "Podaj lokalny DOMAIN_AUTH_SECRET:",
            show="*",
            parent=self.root,
        )
        if secret is None:
            return
        try:
            load_env_file(self.root_path)
            configured_secret = os.getenv("DOMAIN_AUTH_SECRET", "")
            if not configured_secret or not hmac.compare_digest(secret, configured_secret):
                raise PermissionError("Podany sekret nie pasuje do lokalnego DOMAIN_AUTH_SECRET.")
            grants = load_domain_permission_grants(self.root_path)
            authenticator = ActorAuthenticator(configured_secret)
            actor = authenticator.authenticate(actor_id.strip(), organization_id.strip())
            policy = AuthorizationPolicy(grants, authenticator)
            roles = sorted(
                role for (org_id, role), actor_ids in grants.items()
                if actor.actor_id in actor_ids
                and (
                    org_id == actor.organization_id
                    or (org_id == "GLOBAL" and role in AuthorizationPolicy.GLOBAL_SCOPED_ROLES)
                )
            )
            if not roles:
                raise PermissionError(
                    "Ten administrator nie ma żadnego grantu dla wskazanej organizacji."
                )
            if not authenticator.verify(actor):
                raise PermissionError("Nie udało się zweryfikować tożsamości administratora.")
            self.domain_admin_actor = actor
            self.domain_admin_authenticator = authenticator
            self.domain_admin_policy = policy
            self.communication.set_admin_authorization(policy)
            if hasattr(self, "domain_write_service"):
                self.domain_write_service.set_authorization(policy)
            self.domain_admin_status.set(
                f"Zalogowano: {actor.actor_id} | {actor.organization_id} | role: {', '.join(roles)} "
                "| zapisy nadal WYŁĄCZONE"
            )
            if hasattr(self, "tree"):
                self._refresh()
            if hasattr(self, "shared_memory_tree"):
                self._refresh_shared_memory()
            if hasattr(self, "development_tree"):
                self._refresh_development_queue()
        except (ValueError, OSError, PermissionError) as exc:
            self._logout_domain_admin()
            messagebox.showerror("Logowanie nieudane", str(exc), parent=self.root)

    def _run_platform_audit(self):
        try:
            authorize_audited_read(
                self.root_path, self.domain_admin_policy, self.domain_admin_actor,
                "platform_audit_reader", "read_platform_audit", "reports/platform_audit",
            )
        except AuthorizationError as exc:
            for item in self.platform_tree.get_children():
                self.platform_tree.delete(item)
            self.platform_counts.set("Brak autoryzowanego dostępu do raportu.")
            self.platform_status.set("AUDYT ZABLOKOWANY")
            self.platform_errors.configure(state="normal")
            self.platform_errors.delete("1.0", tk.END)
            self.platform_errors.insert("1.0", str(exc))
            self.platform_errors.configure(state="disabled")
            return
        report = PlatformAuditor(self.root_path).run()
        for item in self.platform_tree.get_children():
            self.platform_tree.delete(item)
        for module in report.modules:
            self.platform_tree.insert(
                "",
                "end",
                values=(module.label, module.status, module.detail),
            )
        counts = report.counts
        self.platform_counts.set(
            " | ".join(
                f"{label}: {counts.get(key, 0)}"
                for key, label in (
                    ("agents", "Agenci"),
                    ("organizations", "Organizacje"),
                    ("hr_records", "HR"),
                    ("applications", "Aplikacje"),
                    ("recruitment_openings", "Nabory"),
                    ("economy_accounts", "Konta SRT"),
                    ("economy_transactions", "Transakcje"),
                    ("economy_journal_entries", "Wpisy księgi"),
                )
            )
        )
        self.platform_status.set(
            "AUDYT OK — bez błędów" if report.ok
            else f"AUDYT BŁĘDY — {len(report.errors)}"
        )
        messages = []
        if report.errors:
            messages.append("BŁĘDY:\n" + "\n".join("- " + item for item in report.errors))
        if report.warnings:
            messages.append("OSTRZEŻENIA:\n" + "\n".join("- " + item for item in report.warnings))
        if not messages:
            messages.append("Nie wykryto naruszeń sprawdzanych niezmienników.")
        self.platform_errors.configure(state="normal")
        self.platform_errors.delete("1.0", tk.END)
        self.platform_errors.insert("1.0", "\n\n".join(messages))
        self.platform_errors.configure(state="disabled")

    def _domain_components(self):
        load_env_file(self.root_path)
        token = os.getenv("GITHUB_TOKEN", "").strip()
        repository = os.getenv("GITHUB_REPOSITORY", "Jadwigowka/AI_corpo").strip()
        branch = os.getenv("GITHUB_BRANCH", "main").strip()
        if not token:
            raise RuntimeError("Brak GITHUB_TOKEN w lokalnym .env. Odczyt GitHub nie został wykonany.")
        transport = UrllibGitHubTransport(token)
        reader = GitHubSnapshotReader(transport, repository, branch)
        adapter = GitHubDataAdapter(transport, repository, branch)
        # Authenticated grants are supplied by the local admin session; writes remain disabled.
        self.domain_write_service = DomainWriteService(
            planner=DomainWritePlanner(),
            authorization=self.domain_admin_policy,
            adapter=adapter,
            writes_enabled=False,
        )
        return reader

    def _build_shared_memory_tab(self):
        frame = ttk.LabelFrame(
            self.shared_memory_tab,
            text="Propozycje pamięci wspólnej — moderacja właściciela",
            padding=8,
        )
        frame.pack(fill="both", expand=True)
        ttk.Label(
            frame,
            text=(
                "Propozycje agentów pozostają niepubliczne do czasu decyzji właściciela. "
                "Zatwierdzenie publikuje treść do WORLD_MEMORY.md lub EVENT_LOG.md; "
                "odrzucenie zapisuje decyzję w audycie. Samo odświeżenie niczego nie zmienia."
            ),
            wraplength=1100,
        ).pack(anchor="w", pady=(0, 8))

        toolbar = ttk.Frame(frame)
        toolbar.pack(fill="x")
        ttk.Button(
            toolbar, text="Odśwież propozycje", command=self._refresh_shared_memory
        ).pack(side="left")
        ttk.Button(
            toolbar, text="Zatwierdź wybraną", command=lambda: self._review_shared_memory("APPROVE")
        ).pack(side="left", padx=4)
        ttk.Button(
            toolbar, text="Odrzuć wybraną", command=lambda: self._review_shared_memory("REJECT")
        ).pack(side="left", padx=4)
        self.shared_memory_status = tk.StringVar(value="Kolejka nie została odczytana.")
        ttk.Label(toolbar, textvariable=self.shared_memory_status).pack(side="right")

        columns = ("category", "title", "agent", "status", "credibility", "created")
        self.shared_memory_tree = ttk.Treeview(
            frame, columns=columns, show="headings", height=10, selectmode="browse"
        )
        specs = {
            "category": ("Kategoria", 120),
            "title": ("Tytuł", 300),
            "agent": ("Autor", 140),
            "status": ("Status", 120),
            "credibility": ("Wiarygodność", 120),
            "created": ("Utworzono", 190),
        }
        for column, (heading, width) in specs.items():
            self.shared_memory_tree.heading(column, text=heading)
            self.shared_memory_tree.column(column, width=width, minwidth=80, anchor="w")
        self.shared_memory_tree.pack(fill="both", expand=True, pady=(8, 6))
        self.shared_memory_tree.bind(
            "<<TreeviewSelect>>", lambda _event: self._show_shared_memory_proposal()
        )

        ttk.Label(frame, text="Treść wybranej propozycji:").pack(anchor="w")
        self.shared_memory_details = tk.Text(frame, height=13, wrap="word", state="disabled")
        details_scroll = ttk.Scrollbar(
            frame, orient="vertical", command=self.shared_memory_details.yview
        )
        self.shared_memory_details.configure(yscrollcommand=details_scroll.set)
        self.shared_memory_details.pack(side="left", fill="both", expand=True)
        details_scroll.pack(side="right", fill="y")
        self._shared_memory_records = {}
        self._refresh_shared_memory()

    def _shared_memory_service(self):
        return SharedMemoryService(
            self.root_path, self.domain_admin_policy, self.domain_admin_actor
        )

    def _selected_shared_memory_id(self):
        selection = self.shared_memory_tree.selection()
        return selection[0] if selection else None

    def _refresh_shared_memory(self):
        try:
            records = self._shared_memory_service().list_proposals()
            self._shared_memory_records = {item["proposal_id"]: item for item in records}
            for item in self.shared_memory_tree.get_children():
                self.shared_memory_tree.delete(item)
            pending = 0
            for proposal in records:
                if proposal.get("approval_status") == "PROPOSED":
                    pending += 1
                self.shared_memory_tree.insert(
                    "", "end", iid=proposal["proposal_id"],
                    values=(
                        proposal.get("category", ""),
                        proposal.get("title", ""),
                        proposal.get("proposed_by", ""),
                        proposal.get("approval_status", ""),
                        proposal.get("credibility", ""),
                        proposal.get("recorded_at", ""),
                    ),
                )
            self.shared_memory_status.set(
                f"Propozycje: {len(records)} | oczekujące: {pending}"
            )
            self._show_shared_memory_proposal()
        except (SharedMemoryError, OSError, ValueError) as exc:
            self.shared_memory_status.set("Brak dostępu lub błąd odczytu kolejki")
            self._set_shared_memory_details(f"Nie można odczytać propozycji:\n{exc}")

    def _set_shared_memory_details(self, content):
        self.shared_memory_details.configure(state="normal")
        self.shared_memory_details.delete("1.0", tk.END)
        self.shared_memory_details.insert("1.0", content)
        self.shared_memory_details.configure(state="disabled")

    def _show_shared_memory_proposal(self):
        proposal_id = self._selected_shared_memory_id()
        proposal = self._shared_memory_records.get(proposal_id) if proposal_id else None
        if not proposal:
            self._set_shared_memory_details("Wybierz propozycję z kolejki.")
            return
        details = [
            f"ID: {proposal.get('proposal_id', '')}",
            f"Kategoria: {proposal.get('category', '')}",
            f"Status: {proposal.get('approval_status', '')}",
            f"Autor: {proposal.get('proposed_by', '')}",
            f"Źródło: {proposal.get('source', '')}",
            f"Wiarygodność: {proposal.get('credibility', '')}",
            f"Czas zdarzenia: {proposal.get('event_time') or 'nie podano'}",
            "",
            proposal.get("title", ""),
            "",
            proposal.get("content", ""),
        ]
        if proposal.get("review_reason"):
            details.extend(["", "Uzasadnienie decyzji:", proposal["review_reason"]])
        self._set_shared_memory_details("\n".join(details))

    def _review_shared_memory(self, decision):
        proposal_id = self._selected_shared_memory_id()
        proposal = self._shared_memory_records.get(proposal_id) if proposal_id else None
        if not proposal:
            messagebox.showwarning(
                "Brak wyboru", "Najpierw wybierz propozycję.", parent=self.root
            )
            return
        if proposal.get("approval_status") != "PROPOSED":
            messagebox.showinfo(
                "Propozycja już rozpatrzona",
                "Można rozpatrywać wyłącznie propozycje ze statusem PROPOSED.",
                parent=self.root,
            )
            return
        action = "zatwierdzić i opublikować" if decision == "APPROVE" else "odrzucić"
        if not messagebox.askyesno(
            "Potwierdzenie decyzji",
            f"Czy na pewno chcesz {action} propozycję?\n\n"
            f"{proposal.get('title', '')}\nID: {proposal_id}",
            icon="warning", parent=self.root,
        ):
            return
        secret = simpledialog.askstring(
            "Uwierzytelnienie właściciela",
            "Podaj Shared Memory owner secret:",
            show="*", parent=self.root,
        )
        if secret is None:
            return
        reason = simpledialog.askstring(
            "Uzasadnienie decyzji",
            "Uzasadnienie (opcjonalne):",
            parent=self.root,
        )
        if reason is None:
            return
        try:
            result = self._shared_memory_service().review_proposal(
                proposal_id, decision, owner_secret=secret, reason=reason
            )
            self.shared_memory_status.set(
                f"{result['approval_status']}: {proposal_id}"
            )
            messagebox.showinfo(
                "Decyzja zapisana",
                f"Propozycja: {proposal_id}\nStatus: {result['approval_status']}",
                parent=self.root,
            )
        except (SharedMemoryError, OSError, ValueError) as exc:
            messagebox.showerror("Nie wykonano decyzji", str(exc), parent=self.root)
        finally:
            self._refresh_shared_memory()

    def _build_development_tab(self):
        frame = ttk.LabelFrame(
            self.development_tab,
            text="AI Society Simulator — propozycje zmian",
            padding=8,
        )
        frame.pack(fill="both", expand=True)
        ttk.Label(
            frame,
            text=(
                "Agenci mogą przygotowywać propozycje rozwoju symulatora. "
                "Żaden kod nie jest zapisywany do GitHub bez Twojego zatwierdzenia. "
                "Zgoda dotyczy tylko jednej propozycji i pokazanych plików."
            ),
            wraplength=1100,
        ).pack(anchor="w", pady=(0, 8))

        toolbar = ttk.Frame(frame)
        toolbar.pack(fill="x")
        ttk.Button(
            toolbar,
            text="Odśwież kolejkę",
            command=self._refresh_development_queue,
        ).pack(side="left")
        ttk.Button(
            toolbar,
            text="Odrzuć propozycję",
            command=self._reject_development_proposal,
        ).pack(side="left", padx=4)
        ttk.Button(
            toolbar,
            text="Zatwierdź i zapisz na gałęzi symulatora",
            command=self._approve_development_proposal,
        ).pack(side="left", padx=4)
        branch = os.getenv("SIMULATOR_DEVELOPMENT_BRANCH", "").strip()
        self.development_branch_status = tk.StringVar(
            value=f"Gałąź zapisu: {branch}" if branch else
            "Gałąź zapisu: nie skonfigurowano — zatwierdzanie commitów jest zablokowane."
        )
        ttk.Label(toolbar, textvariable=self.development_branch_status).pack(side="right")
        self.development_access_status = tk.StringVar(
            value="Zaloguj się z globalną rolą simulator_proposal_reviewer."
        )
        ttk.Label(frame, textvariable=self.development_access_status).pack(anchor="w", pady=(4, 0))

        columns = ("agent", "title", "status", "files", "base")
        self.development_tree = ttk.Treeview(
            frame, columns=columns, show="headings", height=9, selectmode="browse"
        )
        specs = {
            "agent": ("Agent", 135),
            "title": ("Propozycja", 360),
            "status": ("Status", 190),
            "files": ("Pliki", 65),
            "base": ("Bazowy commit", 160),
        }
        for column, (heading, width) in specs.items():
            self.development_tree.heading(column, text=heading)
            self.development_tree.column(column, width=width, minwidth=80, anchor="w")
        self.development_tree.pack(fill="both", expand=True, pady=(8, 6))
        self.development_tree.bind(
            "<<TreeviewSelect>>", lambda _event: self._show_development_proposal()
        )

        ttk.Label(frame, text="Szczegóły i pełna treść proponowanych plików:").pack(anchor="w")
        self.development_details = tk.Text(frame, height=16, wrap="none", state="disabled")
        details_scroll = ttk.Scrollbar(
            frame, orient="vertical", command=self.development_details.yview
        )
        self.development_details.configure(yscrollcommand=details_scroll.set)
        self.development_details.pack(side="left", fill="both", expand=True)
        details_scroll.pack(side="right", fill="y")
        self._refresh_development_queue()

    def _refresh_development_queue(self):
        for item in self.development_tree.get_children():
            self.development_tree.delete(item)
        try:
            authorize_audited_read(
                self.root_path, self.domain_admin_policy, self.domain_admin_actor,
                "simulator_proposal_reviewer", "read_simulator_proposal_queue",
                "simulator/development_proposals",
            )
        except AuthorizationError as exc:
            self.development_access_status.set(f"Brak dostępu: {exc}")
            self.development_details.configure(state="normal")
            self.development_details.delete("1.0", tk.END)
            self.development_details.insert(
                "1.0", "Kolejka propozycji jest ukryta. Wymagany globalny grant simulator_proposal_reviewer."
            )
            self.development_details.configure(state="disabled")
            return
        self.development_access_status.set("Dostęp autoryzowany i audytowany.")
        for proposal in self.development_proposals.list():
            self.development_tree.insert(
                "",
                "end",
                iid=proposal.proposal_id,
                values=(
                    proposal.agent_id,
                    proposal.title,
                    proposal.status,
                    len(proposal.files),
                    proposal.base_sha[:12],
                ),
            )
        branch = os.getenv("SIMULATOR_DEVELOPMENT_BRANCH", "").strip()
        self.development_branch_status.set(
            f"Gałąź zapisu: {branch}" if branch else
            "Gałąź zapisu: nie skonfigurowano — zatwierdzanie commitów jest zablokowane."
        )
        self._show_development_proposal()

    def _selected_development_id(self):
        selection = self.development_tree.selection()
        return selection[0] if selection else None

    def _show_development_proposal(self):
        proposal_id = self._selected_development_id()
        if not proposal_id:
            detail = "Wybierz propozycję z kolejki."
        else:
            try:
                authorize_audited_read(
                    self.root_path, self.domain_admin_policy, self.domain_admin_actor,
                    "simulator_proposal_reviewer", "read_simulator_proposal",
                    f"simulator/proposal/{proposal_id}",
                )
                payload = self.development_proposals.get(proposal_id)
                lines = [
                    f"PROJEKT: {payload['project_id']}",
                    f"PROPOSAL ID: {proposal_id}",
                    f"AGENT: {payload['agent_id']}",
                    f"STATUS: {payload['status']}",
                    f"TYTUŁ: {payload['title']}",
                    "",
                    "OPIS:",
                    payload["summary"],
                    "",
                    f"BAZOWY COMMIT: {payload['base_sha']}",
                    f"HASH PROPOZYCJI: {payload['proposal_sha256']}",
                    "",
                ]
                approval = payload.get("approval")
                if approval:
                    lines.extend(["APPROVAL:", json.dumps(approval, ensure_ascii=False, indent=2), ""])
                for item in payload["files"]:
                    lines.extend([
                        "=" * 72,
                        f"FILE: {item['path']}",
                        "=" * 72,
                        item["content"],
                        "",
                    ])
                if payload.get("status_note"):
                    lines.extend(["STATUS NOTE:", payload["status_note"]])
                if payload.get("commit_sha"):
                    lines.extend(["COMMIT:", payload["commit_sha"]])
                detail = "\n".join(lines)
            except (DevelopmentProposalError, AuthorizationError, OSError, ValueError) as exc:
                detail = f"Nie można odczytać propozycji: {exc}"

        self.development_details.configure(state="normal")
        self.development_details.delete("1.0", tk.END)
        self.development_details.insert("1.0", detail)
        self.development_details.configure(state="disabled")

    def _approve_development_proposal(self):
        proposal_id = self._selected_development_id()
        if not proposal_id:
            messagebox.showwarning(
                "Brak wyboru", "Najpierw wybierz propozycję.", parent=self.root
            )
            return
        branch = os.getenv("SIMULATOR_DEVELOPMENT_BRANCH", "").strip()
        if not branch or branch in {"main", "master"}:
            messagebox.showerror(
                "Brak bezpiecznej gałęzi",
                "Ustaw SIMULATOR_DEVELOPMENT_BRANCH na osobną gałąź, inną niż main. "
                "Do tego czasu żaden commit symulatora nie zostanie wykonany.",
                parent=self.root,
            )
            return
        try:
            authorize_audited_capability(
                self.root_path, self.domain_admin_policy, self.domain_admin_actor,
                "simulator_proposal_reviewer", "approve_simulator_proposal",
                f"simulator/proposal/{proposal_id}",
            )
            proposal = self.development_proposals.get(proposal_id)
            if proposal.get("status") != "PENDING_OWNER_REVIEW":
                raise DevelopmentProposalError("Ta propozycja nie oczekuje już na decyzję.")
            paths = [item["path"] for item in proposal["files"]]
            message = (
                f"Projekt: {proposal['project_id']}\n"
                f"Agent: {proposal['agent_id']}\n"
                f"Propozycja: {proposal['title']}\n"
                f"Gałąź: {branch}\n"
                f"Bazowy commit: {proposal['base_sha']}\n\n"
                "Zostaną zapisane dokładnie te pliki:\n"
                + "\n".join("- " + path for path in paths)
                + "\n\nZapis obejmie również wpis w APPROVAL_LOG.jsonl. "
                "Zmiany trafią do osobnej gałęzi, nie do main. "
                "Nie nastąpi merge, deployment, uruchomienie symulatora ani dodatkowe wywołanie API.\n\n"
                "Czy zatwierdzasz TEN konkretny zestaw zmian?"
            )
            if not messagebox.askyesno(
                "Wymagana zgoda właściciela",
                message,
                icon="warning",
                parent=self.root,
            ):
                return

            approval = {
                "proposal_id": proposal_id,
                "proposal_sha256": proposal["proposal_sha256"],
                "scope": "EXACT_PROPOSAL_SINGLE_COMMIT",
                "approved_by": "LOCAL_OWNER_UI_CONFIRMATION",
                "approved_at": datetime.now(timezone.utc).isoformat(),
                "branch": branch,
                "expected_head_sha": proposal["base_sha"],
                "approved_files": sorted(paths),
            }
            self.development_proposals.mark(
                proposal_id,
                "APPROVED_FOR_SINGLE_COMMIT",
                status_note="Owner approved exact proposal from Control Center.",
                approval=approval,
            )
            try:
                commit_sha, committed_paths = self.development_github.commit_approved_simulator_proposal(
                    proposal, approval
                )
            except Exception as exc:
                state = "STALE" if "stale" in str(exc).lower() or "moved" in str(exc).lower() else "FAILED"
                self.development_proposals.mark(
                    proposal_id, state, status_note=str(exc)
                )
                raise

            self.development_proposals.mark(
                proposal_id,
                "COMMITTED",
                status_note=f"Owner-approved commit: {commit_sha}",
                commit_sha=commit_sha,
            )
            messagebox.showinfo(
                "Propozycja zapisana",
                f"Commit: {commit_sha}\nPliki: {committed_paths}\n\n"
                "Zmiany są na gałęzi symulatora. Nie zostały scalone z main.",
                parent=self.root,
            )
        except (DevelopmentProposalError, AuthorizationError, GitHubAdapterError, OSError, ValueError) as exc:
            messagebox.showerror("Nie wykonano zapisu", str(exc), parent=self.root)
        finally:
            self._refresh_development_queue()

    def _reject_development_proposal(self):
        proposal_id = self._selected_development_id()
        if not proposal_id:
            messagebox.showwarning(
                "Brak wyboru", "Najpierw wybierz propozycję.", parent=self.root
            )
            return
        try:
            authorize_audited_capability(
                self.root_path, self.domain_admin_policy, self.domain_admin_actor,
                "simulator_proposal_reviewer", "reject_simulator_proposal",
                f"simulator/proposal/{proposal_id}",
            )
            proposal = self.development_proposals.get(proposal_id)
            if proposal.get("status") != "PENDING_OWNER_REVIEW":
                raise DevelopmentProposalError("Ta propozycja nie oczekuje już na decyzję.")
            if not messagebox.askyesno(
                "Odrzucić propozycję?",
                f"Czy odrzucić propozycję {proposal_id}?\n{proposal['title']}",
                parent=self.root,
            ):
                return
            self.development_proposals.mark(
                proposal_id, "REJECTED", status_note="Rejected by owner in Control Center."
            )
        except (DevelopmentProposalError, OSError, ValueError) as exc:
            messagebox.showerror("Nie udało się odrzucić", str(exc), parent=self.root)
        finally:
            self._refresh_development_queue()

    def _render_employment_snapshot(self, files):
        for item in self.employment_tree.get_children():
            self.employment_tree.delete(item)

        organization_names = {}
        for row in csv.DictReader(io.StringIO(files["organizations/REGISTRY.csv"])):
            organization_names[row.get("organization_id", "")] = row.get("name", "")

        hr_by_id = {}
        for path, content in files.items():
            if not path.startswith("organizations/corporations/") or not path.endswith("/HR/pracownicy.csv"):
                continue
            organization_id = path.split("/")[2]
            for row in csv.DictReader(io.StringIO(content)):
                employee_id = (row.get("employee_id") or "").strip()
                if employee_id:
                    hr_by_id[employee_id] = (organization_id, row)

        statuses = {
            "active_working_assignment",
            "accepted_pending_start",
            "accepted_conditional_pending_start",
            "role_recorded_launch_unverified",
        }
        counts = {}
        mismatches = 0
        displayed = 0
        for agent in csv.DictReader(io.StringIO(files["society/registry/agents.csv"])):
            society_status = (agent.get("employment_status") or "").strip()
            if society_status not in statuses:
                continue
            agent_id = (agent.get("agent_id") or "").strip()
            employee_id = (agent.get("hr_employee_id") or "").strip()
            linked = hr_by_id.get(employee_id)
            if linked is None:
                organization_id = agent.get("current_organization_id") or agent.get("pending_organization_id") or ""
                department = agent.get("current_department") or ""
                role = agent.get("current_role") or ""
                hr_status = "BRAK REKORDU HR"
                start_date = ""
                mismatches += 1
            else:
                organization_id, employee = linked
                department = agent.get("current_department") or employee.get("department") or ""
                role = agent.get("current_role") or employee.get("role") or ""
                hr_status_value = (employee.get("employment_status") or "").strip()
                start_date = employee.get("start_date", "")
                reasons = []
                if hr_status_value != society_status:
                    reasons.append(f"status HR={hr_status_value}")
                society_organization = (
                    agent.get("current_organization_id")
                    or agent.get("pending_organization_id")
                    or ""
                )
                if society_organization != organization_id:
                    reasons.append("organizacja")
                if society_status == "active_working_assignment":
                    if (
                        agent.get("current_role") != employee.get("role")
                        or agent.get("current_department") != employee.get("department")
                        or agent.get("manager_id") != employee.get("manager_id")
                    ):
                        reasons.append("stanowisko/dział/przełożony")
                elif society_status == "accepted_pending_start":
                    if (
                        agent.get("current_organization_id")
                        or agent.get("current_role")
                        or agent.get("current_department")
                        or agent.get("manager_id")
                    ):
                        reasons.append("pola aktywnego zatrudnienia przed startem")
                if reasons:
                    hr_status = "NIEZGODNY: " + ", ".join(reasons)
                    mismatches += 1
                else:
                    hr_status = "ZGODNY"
            counts[society_status] = counts.get(society_status, 0) + 1
            displayed += 1
            self.employment_tree.insert(
                "",
                "end",
                values=(
                    agent_id,
                    organization_names.get(organization_id, organization_id),
                    department,
                    role,
                    society_status,
                    hr_status,
                    start_date,
                    agent.get("runtime_status", ""),
                ),
            )

        status_text = ", ".join(f"{key}: {value}" for key, value in sorted(counts.items()))
        self.employment_summary.set(
            f"Pracownicy: {displayed} | Rozbieżności Society/HR: {mismatches}"
            + (f" | {status_text}" if status_text else "")
            + " | Runtime agentów nie jest uruchamiany."
        )

    def _load_domain_snapshot(self):
        try:
            authorize_audited_read(
                self.root_path, self.domain_admin_policy, self.domain_admin_actor,
                "domain_report_reader", "read_domain_hr_snapshot", "reports/domain_hr_snapshot",
            )
            reader = self._domain_components()
            snapshot = reader.read_snapshot()
            self._last_domain_files = snapshot.files
            self._last_domain_snapshot = snapshot
            validate_application_registries(snapshot.files, allow_hired=True)
            validate_hired_employment_consistency(snapshot.files)
            economy_ledger = validate_economy_ledger(snapshot.files)
            self._render_employment_snapshot(snapshot.files)
            application_count = sum(1 for _ in csv.DictReader(
                io.StringIO(snapshot.files["society/applications/APPLICATIONS.csv"])
            ))
            opening_count = sum(1 for _ in csv.DictReader(
                io.StringIO(snapshot.files["society/applications/RECRUITMENT_OPENINGS.csv"])
            ))
            summary = (
                "Połączenie: OK\n"
                f"Repozytorium: {os.getenv('GITHUB_REPOSITORY', 'Jadwigowka/AI_corpo')}\n"
                f"Gałąź: {os.getenv('GITHUB_BRANCH', 'main')}\n"
                f"Commit snapshotu: {snapshot.commit_sha}\n"
                f"Aplikacje: {application_count}\n"
                f"Nabory: {opening_count}\n"
                f"HIRED: {sum(1 for row in csv.DictReader(io.StringIO(snapshot.files['society/applications/APPLICATIONS.csv'])) if row.get('status') == 'HIRED')}\n"
                f"Konta SRT: {economy_ledger.account_count} | transakcje: {economy_ledger.transaction_count} | wpisy księgi: {economy_ledger.entry_count}\n"
                "Walidacja rejestrów i księgi: OK\n"
                "DomainWriteService: skonfigurowany\n"
                "Granty operacyjne: brak\n"
                "writes_enabled: False\n"
                "Nie wykonano żadnego zapisu."
            )
            self.domain_status.set("Status: połączenie poprawne — rejestry prawidłowe")
        except Exception as exc:
            summary = (
                f"Odczyt lub walidacja nie powiodły się:\n{type(exc).__name__}: {exc}\n\n"
                "Nie wykonano żadnego zapisu."
            )
            self.domain_status.set("Status: błąd połączenia, autoryzacji lub walidacji")
            if isinstance(exc, AuthorizationError):
                for item in self.employment_tree.get_children():
                    self.employment_tree.delete(item)
                self.employment_summary.set("Brak autoryzowanego dostępu do danych HR.")
        self.domain_snapshot_text.configure(state="normal")
        self.domain_snapshot_text.delete("1.0", tk.END)
        self.domain_snapshot_text.insert("1.0", summary)
        self.domain_snapshot_text.configure(state="disabled")

    def _show_application_history(self):
        try:
            authorize_audited_read(
                self.root_path, self.domain_admin_policy, self.domain_admin_actor,
                "domain_report_reader", "read_application_status_history",
                "society/applications/APPLICATION_STATUS_HISTORY.csv",
            )
            if getattr(self, "_last_domain_files", None) is None:
                raise ValueError("Najpierw odczytaj i zweryfikuj snapshot rejestrów GitHub.")
            history_csv = self._last_domain_files.get(STATUS_HISTORY_PATH)
            if history_csv is None:
                raise ValueError("Snapshot nie zawiera jeszcze rejestru historii statusów.")
            applications_csv = self._last_domain_files.get("society/applications/APPLICATIONS.csv")
            if applications_csv is None:
                raise ValueError("Snapshot nie zawiera rejestru APPLICATIONS.csv.")
            validate_application_status_history(
                history_csv,
                applications_csv=applications_csv,
            )
            rows = list(csv.DictReader(io.StringIO(history_csv, newline="")))
        except (AuthorizationError, ValueError, OSError) as exc:
            messagebox.showerror("Historia aplikacji — brak dostępu", str(exc), parent=self.root)
            return

        window = tk.Toplevel(self.root)
        window.title("Historia statusów aplikacji — tylko odczyt")
        window.geometry("1100x480")
        window.transient(self.root)
        self.admin_sensitive_windows.append(window)
        columns = (
            "event_id", "application_id", "previous_status", "next_status",
            "changed_at", "changed_by", "decision_note", "offer_reference", "expires_at",
        )
        tree = ttk.Treeview(window, columns=columns, show="headings")
        labels = {
            "event_id": "Event ID", "application_id": "Application ID",
            "previous_status": "Poprzedni status", "next_status": "Nowy status",
            "changed_at": "Data", "changed_by": "Zmienił",
            "decision_note": "Uzasadnienie", "offer_reference": "Oferta",
            "expires_at": "Wygasa",
        }
        widths = {
            "event_id": 130, "application_id": 130, "previous_status": 125,
            "next_status": 125, "changed_at": 105, "changed_by": 110,
            "decision_note": 220, "offer_reference": 130, "expires_at": 100,
        }
        for column in columns:
            tree.heading(column, text=labels[column])
            tree.column(column, width=widths[column], minwidth=80, anchor="w")
        scrollbar = ttk.Scrollbar(window, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scrollbar.set)
        tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        for row in rows:
            tree.insert("", "end", values=tuple(row.get(column, "") for column in columns))
        if not rows:
            ttk.Label(window, text="Historia nie zawiera jeszcze żadnych zdarzeń.").pack(pady=8)

    def _show_recruitment_history(self):
        try:
            authorize_audited_read(
                self.root_path, self.domain_admin_policy, self.domain_admin_actor,
                "domain_report_reader", "read_recruitment_status_history",
                RECRUITMENT_HISTORY_PATH,
            )
            if getattr(self, "_last_domain_files", None) is None:
                raise ValueError("Najpierw odczytaj i zweryfikuj snapshot rejestrów GitHub.")
            history_csv = self._last_domain_files.get(RECRUITMENT_HISTORY_PATH)
            if history_csv is None:
                raise ValueError("Snapshot nie zawiera rejestru historii statusów naborów.")
            openings_csv = self._last_domain_files.get("society/applications/RECRUITMENT_OPENINGS.csv")
            if openings_csv is None:
                raise ValueError("Snapshot nie zawiera rejestru RECRUITMENT_OPENINGS.csv.")
            validate_recruitment_status_history(
                history_csv,
                openings_csv=openings_csv,
            )
            rows = list(csv.DictReader(io.StringIO(history_csv, newline="")))
        except (AuthorizationError, ValueError, OSError, KeyError) as exc:
            messagebox.showerror("Historia naborów — brak dostępu", str(exc), parent=self.root)
            return

        window = tk.Toplevel(self.root)
        window.title("Historia statusów naborów — tylko odczyt")
        window.geometry("1050x460")
        window.transient(self.root)
        self.admin_sensitive_windows.append(window)
        columns = (
            "event_id", "opening_id", "previous_status", "next_status",
            "changed_at", "changed_by", "approval_reference",
        )
        labels = {
            "event_id": "Event ID", "opening_id": "Nabór",
            "previous_status": "Poprzedni status", "next_status": "Nowy status",
            "changed_at": "Data", "changed_by": "Zatwierdził",
            "approval_reference": "Podstawa zatwierdzenia",
        }
        widths = {
            "event_id": 145, "opening_id": 135, "previous_status": 135,
            "next_status": 125, "changed_at": 150, "changed_by": 145,
            "approval_reference": 230,
        }
        frame = ttk.Frame(window, padding=8)
        frame.pack(fill="both", expand=True)
        tree = ttk.Treeview(frame, columns=columns, show="headings", height=14)
        for column in columns:
            tree.heading(column, text=labels[column])
            tree.column(column, width=widths[column], minwidth=90, anchor="w")
        vertical = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        horizontal = ttk.Scrollbar(frame, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        tree.grid(row=0, column=0, sticky="nsew")
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        for row in rows:
            tree.insert("", "end", values=tuple(row.get(column, "") for column in columns))
        if not rows:
            ttk.Label(frame, text="Historia nie zawiera jeszcze żadnych zdarzeń.").grid(
                row=2, column=0, sticky="w", pady=(8, 0)
            )

    def _show_recruitment_audit(self):
        try:
            authorize_audited_read(
                self.root_path, self.domain_admin_policy, self.domain_admin_actor,
                "domain_report_reader", "read_recruitment_audit",
                "society/applications/RECRUITMENT_OPENINGS.csv",
            )
            snapshot = getattr(self, "_last_domain_snapshot", None)
            if snapshot is None:
                raise ValueError("Najpierw odczytaj i zweryfikuj snapshot GitHub.")
            report = build_recruitment_audit(snapshot.files)
        except (AuthorizationError, ValueError, KeyError) as exc:
            messagebox.showerror("Audyt naborów — błąd", str(exc), parent=self.root)
            return

        window = tk.Toplevel(self.root)
        window.title("Audyt naborów — tylko odczyt")
        window.geometry("1050x520")
        window.transient(self.root)
        self.admin_sensitive_windows.append(window)
        frame = ttk.Frame(window, padding=10)
        frame.pack(fill="both", expand=True)
        columns = ("opening", "organization", "position", "title", "status", "applications", "limit", "hr")
        tree = ttk.Treeview(frame, columns=columns, show="headings", height=12)
        headings = {
            "opening": "Nabór", "organization": "Organizacja", "position": "Stanowisko",
            "title": "Tytuł", "status": "Status", "applications": "Aplikacje",
            "limit": "Limit", "hr": "Stanowisko HR",
        }
        widths = {"opening": 110, "organization": 110, "position": 110, "title": 190,
                  "status": 90, "applications": 90, "limit": 75, "hr": 100}
        for column in columns:
            tree.heading(column, text=headings[column])
            tree.column(column, width=widths[column], anchor="w")
        tree.pack(fill="both", expand=True)
        for item in report.rows:
            limit = str(item.application_limit) if item.application_limit is not None else "bez limitu"
            tree.insert("", "end", values=(
                item.opening_id, item.organization_id, item.position_id, item.position_title,
                item.status, item.application_count, limit,
                "znalezione" if item.position_found else "BRAK",
            ))
        ttk.Label(frame, text=f"Łącznie aplikacji w snapshotcie: {report.total_applications}").pack(anchor="w", pady=(8, 0))
        warnings = tk.Text(frame, height=6, wrap="word", state="normal")
        warnings.pack(fill="x", pady=(6, 0))
        warnings.insert("1.0", "\n".join(report.warnings) if report.warnings else "Nie wykryto rozbieżności.")
        warnings.configure(state="disabled")

    def _open_application_decision_preview(self):
        try:
            authorize_audited_capability(
                self.root_path, self.domain_admin_policy, self.domain_admin_actor,
                "recruitment_decide", "prepare_application_decision_preview",
                "society/applications/APPLICATIONS.csv",
            )
            if self.domain_admin_actor is None:
                raise AuthorizationError("Wymagane jest uwierzytelnione konto administratora.")
            if getattr(self, "_last_domain_snapshot", None) is None:
                raise ValueError("Najpierw odczytaj i zweryfikuj snapshot GitHub.")
            snapshot = self._last_domain_snapshot
            rows = list(csv.DictReader(io.StringIO(
                snapshot.files["society/applications/APPLICATIONS.csv"], newline=""
            )))
            eligible = [row for row in rows if row.get("status") not in {"HIRED", "DECLINED", "WITHDRAWN", "EXPIRED", "CANCELLED"}]
            if not eligible:
                raise ValueError("Brak aplikacji, których status można rozpatrzyć.")
        except (AuthorizationError, ValueError, KeyError) as exc:
            messagebox.showerror("Decyzja rekrutacyjna — brak dostępu", str(exc), parent=self.root)
            return

        window = tk.Toplevel(self.root)
        window.title("Podgląd decyzji rekrutacyjnej — bez zapisu")
        window.geometry("760x520")
        window.transient(self.root)
        self.admin_sensitive_windows.append(window)
        frame = ttk.Frame(window, padding=12)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Aplikacja").grid(row=0, column=0, sticky="w", pady=4)
        labels = {
            f"{row['application_id']} | {row.get('agent_id', '')} | {row.get('status', '')}": row
            for row in eligible
        }
        selected = tk.StringVar(value=next(iter(labels)))
        application_box = ttk.Combobox(frame, textvariable=selected, values=list(labels), state="readonly", width=68)
        application_box.grid(row=0, column=1, sticky="ew", pady=4)
        ttk.Label(frame, text="Nowy status").grid(row=1, column=0, sticky="w", pady=4)
        status = tk.StringVar(value="UNDER_REVIEW")
        ttk.Combobox(
            frame, textvariable=status,
            values=("UNDER_REVIEW", "OFFERED", "DECLINED", "CANCELLED"),
            state="readonly", width=30,
        ).grid(row=1, column=1, sticky="w", pady=4)
        ttk.Label(frame, text="Uzasadnienie").grid(row=2, column=0, sticky="nw", pady=4)
        note = tk.Text(frame, height=4, width=58, wrap="word")
        note.grid(row=2, column=1, sticky="ew", pady=4)
        ttk.Label(frame, text="Numer oferty (wymagany dla OFFERED)").grid(row=3, column=0, sticky="w", pady=4)
        offer = tk.StringVar()
        ttk.Entry(frame, textvariable=offer, width=42).grid(row=3, column=1, sticky="w", pady=4)
        ttk.Label(frame, text="Data wygaśnięcia YYYY-MM-DD").grid(row=4, column=0, sticky="w", pady=4)
        expiry = tk.StringVar()
        ttk.Entry(frame, textvariable=expiry, width=22).grid(row=4, column=1, sticky="w", pady=4)
        ttk.Label(
            frame,
            text=f"Aktor: {self.domain_admin_actor.actor_id} | Organizacja: {self.domain_admin_actor.organization_id}",
        ).grid(row=5, column=0, columnspan=2, sticky="w", pady=6)
        result = tk.Text(frame, height=12, wrap="word", state="disabled")
        result.grid(row=7, column=0, columnspan=2, sticky="nsew", pady=(8, 0))
        frame.columnconfigure(1, weight=1)
        frame.rowconfigure(7, weight=1)

        def prepare_preview():
            try:
                current_reader = self._domain_components()
                fresh = current_reader.read_snapshot()
                if fresh.commit_sha != snapshot.commit_sha:
                    raise ValueError("Snapshot GitHub zmienił się od czasu otwarcia formularza. Odczytaj go ponownie.")
                item = labels[selected.get()]
                application_id = item["application_id"]
                actor = self.domain_admin_actor
                if actor is None or self.domain_admin_authenticator is None or not self.domain_admin_authenticator.verify(actor):
                    raise AuthorizationError("Sesja administratora nie jest już ważna.")
                if actor.organization_id != "GLOBAL" and actor.organization_id != item.get("organization_id", ""):
                    raise AuthorizationError("Administrator may decide only applications belonging to their organization.")
                changed_at = datetime.now(timezone.utc).date().isoformat()
                proposed = build_application_status_update(
                    fresh.files["society/applications/APPLICATIONS.csv"],
                    fresh.files[STATUS_HISTORY_PATH],
                    event_id="evt-" + uuid.uuid4().hex,
                    application_id=application_id,
                    next_status=status.get(),
                    updated_at=changed_at,
                    changed_by=actor.actor_id,
                    decision_note=note.get("1.0", "end-1c").strip(),
                    offer_reference=offer.get().strip(),
                    expires_at=expiry.get().strip(),
                )
                command = DomainCommand(
                    operation_id="preview-" + uuid.uuid4().hex,
                    command_type=DomainCommandType.UPDATE_APPLICATION_STATUS,
                    actor_id=actor.actor_id,
                    actor_organization=actor.organization_id,
                    reason="Recruitment decision preview; no write requested.",
                    expected_head_sha=fresh.commit_sha,
                    expected_record_versions={
                        "application:" + application_id: fresh.record_versions["application:" + application_id]
                    },
                )
                plan = self.domain_write_service.prepare(actor, command, fresh, proposed)
                lines = [
                    "PLAN GOTOWY — WYŁĄCZNIE PODGLĄD",
                    f"Aplikacja: {application_id}",
                    f"Zmiana: {item.get('status', '')} -> {status.get()}",
                    f"Aktor zweryfikowany: {actor.actor_id}",
                    f"Commit bazowy: {plan.base_commit_sha}",
                    f"Hash planu: {plan.plan_sha256}",
                    "Pliki objęte jedną operacją:",
                ]
                lines.extend(
                    f"- {change.path} | SHA256: {change.content_sha256}"
                    for change in plan.changes
                )
                lines.extend([
                    "",
                    "DomainWriteService.prepare() zakończył walidację.",
                    "Nie wywołano execute(). Nie zapisano żadnego pliku ani commita.",
                    "writes_enabled pozostaje False.",
                ])
                rendered = "\n".join(lines)
            except Exception as exc:
                rendered = f"Nie udało się przygotować planu:\n{type(exc).__name__}: {exc}\n\nNie wykonano zapisu."
            result.configure(state="normal")
            result.delete("1.0", tk.END)
            result.insert("1.0", rendered)
            result.configure(state="disabled")

        ttk.Button(frame, text="Zweryfikuj i pokaż plan (bez zapisu)", command=prepare_preview).grid(
            row=6, column=1, sticky="e", pady=6
        )

    def _open_recruitment_opening_preview(self):
        try:
            if self.domain_admin_actor is None or self.domain_admin_authenticator is None:
                raise AuthorizationError("Wymagane jest uwierzytelnione konto administratora.")
            if not self.domain_admin_authenticator.verify(self.domain_admin_actor):
                raise AuthorizationError("Sesja administratora nie jest już ważna.")
            if getattr(self, "_last_domain_snapshot", None) is None:
                raise ValueError("Najpierw odczytaj i zweryfikuj snapshot GitHub.")
            snapshot = self._last_domain_snapshot
        except (AuthorizationError, ValueError) as exc:
            messagebox.showerror("Nowy nabór — brak dostępu", str(exc), parent=self.root)
            return

        window = tk.Toplevel(self.root)
        window.title("Przygotowanie naboru — bez zapisu")
        window.geometry("760x610")
        window.transient(self.root)
        self.admin_sensitive_windows.append(window)
        frame = ttk.Frame(window, padding=12)
        frame.pack(fill="both", expand=True)

        fields = (
            ("ID naboru", "opening_id", "OPEN-" + uuid.uuid4().hex[:8].upper()),
            ("ID organizacji", "organization_id", self.domain_admin_actor.organization_id if self.domain_admin_actor.organization_id != "GLOBAL" else ""),
            ("ID stanowiska", "position_id", ""),
            ("Tytuł stanowiska", "position_title_snapshot", ""),
            ("Data zamknięcia YYYY-MM-DD (opcjonalna)", "closes_at", ""),
            ("Limit aplikacji (opcjonalny)", "max_applications", ""),
            ("Numer/podstawa zatwierdzenia (wymagany dla OPEN)", "approval_reference", ""),
            ("Źródło / referencja (opcjonalne)", "source_reference", ""),
        )
        values = {}
        for row, (label, key, initial) in enumerate(fields):
            ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w", pady=4)
            variable = tk.StringVar(value=initial)
            entry = ttk.Entry(frame, textvariable=variable, width=48)
            entry.grid(row=row, column=1, sticky="ew", pady=4)
            values[key] = variable
            if key == "organization_id" and self.domain_admin_actor.organization_id != "GLOBAL":
                entry.configure(state="readonly")

        status = tk.StringVar(value="DRAFT")
        ttk.Label(frame, text="Status początkowy").grid(row=8, column=0, sticky="w", pady=4)
        ttk.Combobox(frame, textvariable=status, values=("DRAFT", "OPEN"), state="readonly", width=18).grid(
            row=8, column=1, sticky="w", pady=4
        )
        opened_at = tk.StringVar(value=datetime.now(timezone.utc).date().isoformat())
        ttk.Label(frame, text="Data otwarcia YYYY-MM-DD (dla OPEN)").grid(row=9, column=0, sticky="w", pady=4)
        ttk.Entry(frame, textvariable=opened_at, width=24).grid(row=9, column=1, sticky="w", pady=4)
        ttk.Label(
            frame,
            text=f"Aktor: {self.domain_admin_actor.actor_id} | Organizacja aktora: {self.domain_admin_actor.organization_id}",
        ).grid(row=10, column=0, columnspan=2, sticky="w", pady=6)
        result = tk.Text(frame, height=12, wrap="word", state="disabled")
        result.grid(row=12, column=0, columnspan=2, sticky="nsew", pady=(8, 0))
        frame.columnconfigure(1, weight=1)
        frame.rowconfigure(12, weight=1)

        def prepare_preview():
            try:
                current_reader = self._domain_components()
                fresh = current_reader.read_snapshot()
                if fresh.commit_sha != snapshot.commit_sha:
                    raise ValueError("Snapshot GitHub zmienił się od czasu otwarcia formularza. Odczytaj go ponownie.")
                actor = self.domain_admin_actor
                if actor is None or self.domain_admin_authenticator is None or not self.domain_admin_authenticator.verify(actor):
                    raise AuthorizationError("Sesja administratora nie jest już ważna.")
                organization_id = values["organization_id"].get().strip()
                if actor.organization_id != "GLOBAL" and organization_id != actor.organization_id:
                    raise AuthorizationError("Administrator może przygotować nabór wyłącznie dla swojej organizacji.")
                item = OpeningInput(
                    opening_id=values["opening_id"].get().strip(),
                    organization_id=organization_id,
                    position_id=values["position_id"].get().strip(),
                    position_title_snapshot=values["position_title_snapshot"].get().strip(),
                    status=status.get(),
                    opened_at=opened_at.get().strip() if status.get() == "OPEN" else "",
                    closes_at=values["closes_at"].get().strip(),
                    approved_by=actor.actor_id if status.get() == "OPEN" else "",
                    approval_reference=values["approval_reference"].get().strip() if status.get() == "OPEN" else "",
                    max_applications=values["max_applications"].get().strip(),
                    source_reference=values["source_reference"].get().strip(),
                )
                proposed = build_recruitment_opening_creation(
                    fresh.files[OPENINGS_PATH],
                    fresh.files[RECRUITMENT_HISTORY_PATH],
                    item,
                    event_id="evt-" + uuid.uuid4().hex,
                )
                command = DomainCommand(
                    operation_id="preview-" + uuid.uuid4().hex,
                    command_type=DomainCommandType.CREATE_RECRUITMENT_OPENING,
                    actor_id=actor.actor_id,
                    actor_organization=actor.organization_id,
                    reason="Recruitment opening creation preview; no write requested.",
                    expected_head_sha=fresh.commit_sha,
                    expected_record_versions={},
                )
                plan = self.domain_write_service.prepare(actor, command, fresh, proposed)
                lines = [
                    "PLAN GOTOWY — WYŁĄCZNIE PODGLĄD",
                    f"Nabór: {item.opening_id}",
                    f"Organizacja: {item.organization_id}",
                    f"Stanowisko: {item.position_id} — {item.position_title_snapshot}",
                    f"Status początkowy: {item.status}",
                    f"Aktor zweryfikowany: {actor.actor_id}",
                    f"Commit bazowy: {plan.base_commit_sha}",
                    f"Hash planu: {plan.plan_sha256}",
                    "Pliki objęte jedną operacją:",
                ]
                lines.extend(
                    f"- {change.path} | SHA256: {change.content_sha256}"
                    for change in plan.changes
                )
                lines.extend([
                    "",
                    "DomainWriteService.prepare() zakończył walidację.",
                    "Nie wywołano execute(). Nie zapisano żadnego pliku ani commita.",
                    "writes_enabled pozostaje False.",
                ])
                rendered = "\n".join(lines)
            except Exception as exc:
                rendered = f"Nie udało się przygotować planu:\n{type(exc).__name__}: {exc}\n\nNie wykonano zapisu."
            result.configure(state="normal")
            result.delete("1.0", tk.END)
            result.insert("1.0", rendered)
            result.configure(state="disabled")

        ttk.Button(frame, text="Zweryfikuj i pokaż plan (bez zapisu)", command=prepare_preview).grid(
            row=11, column=1, sticky="e", pady=6
        )

    def _open_recruitment_status_preview(self):
        try:
            authorize_audited_capability(
                self.root_path, self.domain_admin_policy, self.domain_admin_actor,
                "recruitment_admin", "prepare_recruitment_status_preview",
                RECRUITMENT_HISTORY_PATH,
            )
            if self.domain_admin_actor is None or self.domain_admin_authenticator is None:
                raise AuthorizationError("Wymagane jest uwierzytelnione konto administratora.")
            if not self.domain_admin_authenticator.verify(self.domain_admin_actor):
                raise AuthorizationError("Sesja administratora nie jest już ważna.")
            if getattr(self, "_last_domain_snapshot", None) is None:
                raise ValueError("Najpierw odczytaj i zweryfikuj snapshot GitHub.")
            snapshot = self._last_domain_snapshot
            openings = list(csv.DictReader(io.StringIO(snapshot.files[OPENINGS_PATH], newline="")))
            eligible = [row for row in openings if row.get("status") in {"DRAFT", "OPEN", "PAUSED"}]
            if not eligible:
                raise ValueError("Brak naborów, których status można zmienić.")
        except (AuthorizationError, ValueError, KeyError) as exc:
            messagebox.showerror("Zmiana statusu naboru — brak dostępu", str(exc), parent=self.root)
            return

        window = tk.Toplevel(self.root)
        window.title("Podgląd zmiany statusu naboru — bez zapisu")
        window.geometry("760x520")
        window.transient(self.root)
        self.admin_sensitive_windows.append(window)
        frame = ttk.Frame(window, padding=12)
        frame.pack(fill="both", expand=True)
        labels = {
            f"{row['opening_id']} | {row.get('position_title_snapshot', '')} | {row.get('status', '')}": row
            for row in eligible
        }
        ttk.Label(frame, text="Nabór").grid(row=0, column=0, sticky="w", pady=4)
        selected = tk.StringVar(value=next(iter(labels)))
        opening_box = ttk.Combobox(
            frame, textvariable=selected, values=list(labels), state="readonly", width=68
        )
        opening_box.grid(row=0, column=1, sticky="ew", pady=4)
        ttk.Label(frame, text="Nowy status").grid(row=1, column=0, sticky="w", pady=4)
        next_status = tk.StringVar()
        status_box = ttk.Combobox(
            frame, textvariable=next_status, state="readonly", width=24
        )
        status_box.grid(row=1, column=1, sticky="w", pady=4)

        def update_allowed_statuses(_event=None):
            current = labels[selected.get()].get("status", "")
            allowed = sorted(OPENING_STATUS_TRANSITIONS.get(current, set()))
            status_box.configure(values=allowed)
            next_status.set(allowed[0] if allowed else "")

        opening_box.bind("<<ComboboxSelected>>", update_allowed_statuses)
        update_allowed_statuses()
        ttk.Label(frame, text="Podstawa zatwierdzenia (wymagana przy OPEN)").grid(
            row=2, column=0, sticky="w", pady=4
        )
        approval = tk.StringVar()
        ttk.Entry(frame, textvariable=approval, width=48).grid(row=2, column=1, sticky="w", pady=4)
        ttk.Label(
            frame,
            text=f"Aktor: {self.domain_admin_actor.actor_id} | Organizacja: {self.domain_admin_actor.organization_id}",
        ).grid(row=3, column=0, columnspan=2, sticky="w", pady=6)
        result = tk.Text(frame, height=12, wrap="word", state="disabled")
        result.grid(row=5, column=0, columnspan=2, sticky="nsew", pady=(8, 0))
        frame.columnconfigure(1, weight=1)
        frame.rowconfigure(5, weight=1)

        def prepare_preview():
            try:
                fresh = self._domain_components().read_snapshot()
                if fresh.commit_sha != snapshot.commit_sha:
                    raise ValueError("Snapshot GitHub zmienił się od czasu otwarcia formularza. Odczytaj go ponownie.")
                actor = self.domain_admin_actor
                if actor is None or self.domain_admin_authenticator is None or not self.domain_admin_authenticator.verify(actor):
                    raise AuthorizationError("Sesja administratora nie jest już ważna.")
                item = labels[selected.get()]
                if actor.organization_id != "GLOBAL" and actor.organization_id != item.get("organization_id", ""):
                    raise AuthorizationError("Administrator może zmieniać statusy wyłącznie naborów swojej organizacji.")
                opening_id = item["opening_id"]
                changed_at = datetime.now(timezone.utc).date().isoformat()
                proposed = build_recruitment_status_update(
                    fresh.files[OPENINGS_PATH],
                    fresh.files[RECRUITMENT_HISTORY_PATH],
                    event_id="evt-" + uuid.uuid4().hex,
                    opening_id=opening_id,
                    next_status=next_status.get(),
                    updated_at=changed_at,
                    changed_by=actor.actor_id,
                    approval_reference=approval.get().strip(),
                )
                command = DomainCommand(
                    operation_id="preview-" + uuid.uuid4().hex,
                    command_type=DomainCommandType.UPDATE_RECRUITMENT_STATUS,
                    actor_id=actor.actor_id,
                    actor_organization=actor.organization_id,
                    reason="Recruitment opening status preview; no write requested.",
                    expected_head_sha=fresh.commit_sha,
                    expected_record_versions={
                        "opening:" + opening_id: fresh.record_versions["opening:" + opening_id]
                    },
                )
                plan = self.domain_write_service.prepare(actor, command, fresh, proposed)
                lines = [
                    "PLAN GOTOWY — WYŁĄCZNIE PODGLĄD",
                    f"Nabór: {opening_id}",
                    f"Zmiana: {item.get('status', '')} -> {next_status.get()}",
                    f"Aktor zweryfikowany: {actor.actor_id}",
                    f"Commit bazowy: {plan.base_commit_sha}",
                    f"Hash planu: {plan.plan_sha256}",
                    "Pliki objęte jedną operacją:",
                ]
                lines.extend(
                    f"- {change.path} | SHA256: {change.content_sha256}"
                    for change in plan.changes
                )
                lines.extend([
                    "",
                    "DomainWriteService.prepare() zakończył walidację.",
                    "Nie wywołano execute(). Nie zapisano żadnego pliku ani commita.",
                    "writes_enabled pozostaje False.",
                ])
                rendered = "\n".join(lines)
            except Exception as exc:
                rendered = f"Nie udało się przygotować planu:\n{type(exc).__name__}: {exc}\n\nNie wykonano zapisu."
            result.configure(state="normal")
            result.delete("1.0", tk.END)
            result.insert("1.0", rendered)
            result.configure(state="disabled")

        ttk.Button(frame, text="Zweryfikuj i pokaż plan (bez zapisu)", command=prepare_preview).grid(
            row=4, column=1, sticky="e", pady=6
        )

    def _config(self):
        provider, model = self.provider.get(), self.model.get().strip()
        if provider not in PROVIDERS or not model:
            raise ProviderError("Choose a provider and enter a model ID.")
        return provider, model

    def _set_default(self):
        self._save_assignment("default")
    def _set_department(self):
        self._save_assignment("department")
    def _set_selected(self):
        self._save_assignment("selected")

    def _assignment_target_ids(self):
        if self.checkbox_mode:
            return sorted(agent_id for agent_id in self.checkbox_selected if agent_id in self.agents)
        selected = set()
        for item in self.tree.selection():
            selected.update(self._checkbox_agent_ids(item))
        return sorted(agent_id for agent_id in selected if agent_id in self.agents)

    def _save_assignment(self, target):
        try:
            provider, model = self._config()
            if target == "default":
                self.assignments.assign_default(provider, model)
            elif target == "department":
                self.assignments.assign_department(self.department.get(), provider, model)
            else:
                ids = self._assignment_target_ids()
                if not ids:
                    raise ProviderError("Zaznacz checkboxem co najmniej jednego agenta lub grupę.")
                for agent_id in ids:
                    self.assignments.assign_employee(agent_id, provider, model)
            self._refresh()
            self._log(f"Saved {target} model assignment: {provider} / {model}")
        except Exception as exc:
            messagebox.showerror("Model assignment", str(exc), parent=self.root)

    def _clear_department(self):
        self.assignments.clear_department(self.department.get())
        self._refresh()
    def _clear_selected(self):
        ids = self._assignment_target_ids()
        if not ids:
            messagebox.showwarning("Brak zaznaczenia", "Zaznacz checkboxem co najmniej jednego agenta lub grupę.", parent=self.root)
            return
        for agent_id in ids:
            self.assignments.clear_employee(agent_id)
        self._refresh()

    @staticmethod
    def _position_sort_key(role: str):
        value = role.casefold()
        if "chief executive" in value or value == "ceo":
            rank = 0
        elif "chair" in value or "board director" in value:
            rank = 1
        elif "vice president" in value or "director" in value:
            rank = 2
        elif "manager" in value or "head of" in value:
            rank = 3
        elif "high level executive" in value or "hr manager" in value:
            rank = 4
        elif "mid level executive" in value:
            rank = 5
        elif "assistant" in value:
            rank = 6
        elif "low level executive" in value:
            rank = 7
        elif "worker" in value or "programmer" in value:
            rank = 8
        else:
            rank = 9
        return rank, value

    @staticmethod
    def _department_reporting_parent(org_id, department, hr_records, agents):
        """Return the verified manager that heads a department.

        The department is placed beneath its manager only when all top-level
        HR records in that department point to one unambiguous manager outside
        the department, and that manager is represented by an agent in the
        same organization. No corporation ID, CEO title, or department name
        is special-cased.
        """
        department_records = {
            employee_id: record
            for employee_id, record in hr_records.items()
            if record.get("_organization_id") == org_id
            and record.get("department", "").strip() == department
        }
        if not department_records:
            return None

        department_heads = []
        for employee_id, record in department_records.items():
            manager_id = record.get("manager_id", "").strip()
            if not manager_id:
                return None

            manager = hr_records.get(manager_id)
            manager_is_internal = (
                manager is not None
                and manager.get("_organization_id") == org_id
                and manager.get("department", "").strip() == department
            )
            if not manager_is_internal:
                department_heads.append((employee_id, manager_id))

        if not department_heads:
            return None

        manager_ids = {manager_id for _employee_id, manager_id in department_heads}
        if len(manager_ids) != 1:
            return None

        manager_hr_id = next(iter(manager_ids))
        manager = hr_records.get(manager_hr_id)
        if not manager or manager.get("_organization_id") != org_id:
            return None
        if manager.get("department", "").strip() == department:
            return None

        return next(
            (
                row.get("agent_id")
                for row in agents
                if row.get("hr_employee_id", "").strip() == manager_hr_id
                and (
                    row.get("current_organization_id", "").strip()
                    or row.get("pending_organization_id", "").strip()
                    or manager.get("_organization_id", "").strip()
                ) == org_id
            ),
            None,
        )

    @staticmethod
    def _role_reporting_parent(org_id, team, role_agents, hr_records, agents):
        """Return a verified in-organization manager for a homogeneous role group.

        The group is nested only when every listed employee has the same manager,
        that manager belongs to the same organization and department, and the
        manager is a different employee from all members of the group.
        """
        employee_hr_ids = set()
        manager_ids = set()
        for row in role_agents:
            employee_id = row.get("hr_employee_id", "").strip()
            employee = hr_records.get(employee_id)
            if not employee_id or employee is None:
                return None
            employee_hr_ids.add(employee_id)
            manager_id = employee.get("manager_id", "").strip()
            if not manager_id:
                return None
            manager_ids.add(manager_id)

        if len(manager_ids) != 1:
            return None
        manager_hr_id = next(iter(manager_ids))
        if manager_hr_id in employee_hr_ids:
            return None
        manager = hr_records.get(manager_hr_id)
        if not manager:
            return None
        if manager.get("_organization_id") != org_id:
            return None
        if manager.get("department", "").strip() != team:
            return None

        return next(
            (
                row.get("agent_id")
                for row in agents
                if row.get("hr_employee_id", "").strip() == manager_hr_id
            ),
            None,
        )

    def _nest_department_teams(self, org_id, department, department_node, roles):
        """Generate team nodes from live HR manager_id relationships.

        A team is represented when an employee in this department manages at
        least one other employee in the same department. Its manager is shown
        inside the team node and all direct-report role groups are placed
        inside it. Nested managers produce nested teams. No team names, roles,
        or organization identifiers are hardcoded.
        """
        hr_records = self.report.hr_records
        agent_by_hr_id = {
            row.get("hr_employee_id", "").strip(): row
            for row in self.report.agents
            if row.get("hr_employee_id", "").strip()
            and (
                row.get("current_organization_id", "").strip()
                or hr_records.get(row.get("hr_employee_id", "").strip(), {}).get("_organization_id", "").strip()
                or row.get("pending_organization_id", "").strip()
            ) == org_id
        }

        department_records = {
            employee_id: record
            for employee_id, record in hr_records.items()
            if record.get("_organization_id") == org_id
            and record.get("department", "").strip() == department
        }

        # A team leader must be an HR employee in this department, have a
        # corresponding Society agent, and have at least one direct report here.
        manager_ids = {
            record.get("manager_id", "").strip()
            for record in department_records.values()
            if record.get("manager_id", "").strip() in department_records
        }
        manager_ids = {
            manager_id for manager_id in manager_ids
            if manager_id in agent_by_hr_id
        }
        if not manager_ids:
            return

        created_nodes = {}
        pending = set(manager_ids)

        # Create parent teams before their subordinate teams. If a cycle or
        # broken manager chain exists, the unresolved teams remain at department
        # level rather than being attached to an arbitrary employee.
        while pending:
            progressed = False
            for manager_hr_id in sorted(pending):
                manager = department_records[manager_hr_id]
                parent_hr_id = manager.get("manager_id", "").strip()
                if parent_hr_id in manager_ids and parent_hr_id not in created_nodes:
                    continue

                manager_agent = agent_by_hr_id[manager_hr_id]
                manager_agent_id = manager_agent.get("agent_id", "").strip()
                if not manager_agent_id or not self.tree.exists(manager_agent_id):
                    pending.remove(manager_hr_id)
                    progressed = True
                    break

                parent_node = created_nodes.get(parent_hr_id, department_node)
                team_node = f"{department_node}::team::{manager_hr_id}"
                team_label = (
                    f"Zespół: {manager.get('role', 'Team manager').strip()} "
                    f"[{manager_agent_id}]"
                )
                self.tree.insert(
                    parent_node,
                    "end",
                    iid=team_node,
                    text=team_label,
                    values=("", "", "", "", "", "", "", "", ""),
                    open=True,
                )

                # The manager is a direct child of their own generated team.
                self.tree.move(manager_agent_id, team_node, "end")

                # Place every role group managed by this person in the team.
                for (role, reporting_manager_id), _role_agents in roles.items():
                    if reporting_manager_id != manager_hr_id:
                        continue
                    role_node = (
                        f"{department_node}::role::{role}::manager::{manager_hr_id}"
                    )
                    if self.tree.exists(role_node):
                        self.tree.move(role_node, team_node, "end")

                created_nodes[manager_hr_id] = team_node
                pending.remove(manager_hr_id)
                progressed = True
                break

            if not progressed:
                # The remaining items form a cycle. Keep their employees visible
                # at the department level; do not fabricate a team relationship.
                break

        # Remove empty position containers left behind after their manager was
        # moved into a dedicated team node.
        for (role, reporting_manager_id), _role_agents in roles.items():
            role_node = (
                f"{department_node}::role::{role}::manager::{reporting_manager_id or 'unassigned'}"
            )
            if self.tree.exists(role_node) and not self.tree.get_children(role_node):
                self.tree.delete(role_node)

    def _on_tree_checkbox_click(self, event):
        """Toggle a checkbox on an agent or an organizational group."""
        if self.tree.identify_region(event.x, event.y) != "tree":
            return
        if self.tree.identify_element(event.x, event.y) == "Treeitem.indicator":
            return
        item = self.tree.identify_row(event.y)
        if not item:
            return
        self.checkbox_mode = True
        affected = self._checkbox_agent_ids(item)
        if not affected:
            return
        if all(agent_id in self.checkbox_selected for agent_id in affected):
            self.checkbox_selected.difference_update(affected)
        else:
            self.checkbox_selected.update(affected)
        self._refresh_checkbox_labels()
        return "break"

    def _checkbox_agent_ids(self, item):
        """Return all agent IDs below a tree item, including the item itself."""
        if item in self.agents:
            return [item]
        result = []
        pending = list(self.tree.get_children(item))
        while pending:
            child = pending.pop()
            if child in self.agents:
                result.append(child)
            else:
                pending.extend(self.tree.get_children(child))
        return result

    def _refresh_checkbox_labels(self):
        """Render checked, unchecked and partially checked states in the tree."""
        for item, label in list(self.checkbox_labels.items()):
            if not self.tree.exists(item):
                self.checkbox_labels.pop(item, None)
                continue
            agent_ids = self._checkbox_agent_ids(item)
            if not agent_ids:
                mark = "☐"
            else:
                checked = sum(agent_id in self.checkbox_selected for agent_id in agent_ids)
                mark = "☑" if checked == len(agent_ids) else ("◩" if checked else "☐")
            self.tree.item(item, text=f"{mark} {label}")

    def _insert_agent_row(self, parent_id, row):
        agent_id = row["agent_id"]
        hr_records = getattr(self, "_visible_hr_records", self.report.hr_records)
        hr = hr_records.get(row.get("hr_employee_id", "").strip(), {})
        try:
            cfg = self.assignments.resolve(agent_id, hr.get("department", ""))
            model = f'{cfg["provider"]} / {cfg["model"]}'
        except ProviderError as exc:
            model = str(exc)
        organization_label = (
            row.get("current_organization_id", "").strip()
            or row.get("pending_organization_id", "").strip()
            or hr.get("_organization_id", "").strip()
        )
        self.tree.insert(parent_id, "end", iid=agent_id, text="Agent", values=(
            agent_id, row.get("hr_employee_id", ""), hr.get("role", ""),
            hr.get("department", ""), row.get("employment_status", ""),
            row.get("runtime_status", ""), organization_label, model,
            self.activity.get(agent_id, "IDLE"),
        ))

    def _registry_source_signature(self):
        """Return a cheap signature for files that determine the live hierarchy."""
        root = Path(self.root_path)
        paths = [
            root / "society/registry/agents.csv",
            root / "organizations/REGISTRY.csv",
            *sorted((root / "organizations/corporations").glob("*/HR/pracownicy.csv")),
        ]
        signature = []
        for path in paths:
            try:
                stat = path.stat()
                signature.append((
                    path.relative_to(root).as_posix(),
                    stat.st_mtime_ns,
                    stat.st_size,
                ))
            except OSError:
                signature.append((str(path), None, None))
        return tuple(signature)

    def _reload_registry_snapshot(self, manual=True):
        """Reload validated local HR/Society data after an audited admin grant."""
        signature = self._registry_source_signature()
        if self.runner.running:
            self._registry_refresh_pending = True
            if manual:
                messagebox.showinfo(
                    "Refresh wstrzymany",
                    "Rejestry zostaną odświeżone po zatrzymaniu aktywnego cyklu agentów.",
                    parent=self.root,
                )
            return False

        try:
            authorize_audited_read(
                self.root_path, self.domain_admin_policy, self.domain_admin_actor,
                "agent_registry_reader", "reload_agent_registry", "agent_registry",
            )
        except AuthorizationError as exc:
            if manual:
                messagebox.showerror("Brak dostępu", str(exc), parent=self.root)
            return False

        report = RegistryLoader(Path(self.root_path)).load()
        if not report.ok:
            if manual or signature != self._last_failed_registry_signature:
                self._log(
                    "Odrzucono odświeżenie rejestrów — poprzedni poprawny widok pozostaje bez zmian."
                )
            self._last_failed_registry_signature = signature
            if manual:
                messagebox.showwarning(
                    "Nie można odświeżyć rejestrów",
                    "Nowe dane nie przeszły walidacji. Widok pozostaje przy ostatnim poprawnym snapshotcie.",
                    parent=self.root,
                )
            return False

        self.report = report
        self.agents = {row["agent_id"]: row for row in report.agents}
        # Keep the read-only UI and runtime gates on the same validated snapshot.
        self.gateway.report = report
        self.gateway.agents = dict(self.agents)
        self.runner.report = report
        self.communication.agents = dict(self.agents)
        self._refresh()
        self._last_registry_signature = signature
        self._last_failed_registry_signature = None
        self._registry_refresh_pending = False
        self._log("Rejestry odświeżone i zwalidowane dla uprawnionej organizacji.")
        return True

    def _poll_registry_sources(self):
        """Notice local Git-pull or registry-file changes without rebuilding on every tick."""
        if not self.root.winfo_exists():
            return

        signature = self._registry_source_signature()
        if signature != self._last_registry_signature or self._registry_refresh_pending:
            if not self.runner.running and self.domain_admin_actor is not None:
                try:
                    self.domain_admin_policy.authorize_read(
                        self.domain_admin_actor, "agent_registry_reader"
                    )
                except PermissionError:
                    pass
                else:
                    self._reload_registry_snapshot(manual=False)

        if self.root.winfo_exists():
            self.root.after(5000, self._poll_registry_sources)

    def _refresh(self):
        self.checkbox_labels = {}
        for item in self.tree.get_children():
            self.tree.delete(item)
        try:
            authorize_audited_read(
                self.root_path, self.domain_admin_policy, self.domain_admin_actor,
                "agent_registry_reader", "read_agent_registry_view", "agent_registry",
            )
        except AuthorizationError as exc:
            self._visible_hr_records = {}
            self.registry_summary.set(
                f"Brak dostępu do rejestru. Wymagana rola agent_registry_reader. {exc}"
            )
            return
        actor_org = self.domain_admin_actor.organization_id
        if actor_org == "GLOBAL":
            view_agents = list(self.report.agents)
            view_hr_records = self.report.hr_records
            view_organizations = self.report.organizations
        else:
            view_agents = []
            for row in self.report.agents:
                hr_id = row.get("hr_employee_id", "").strip()
                hr = self.report.hr_records.get(hr_id, {})
                current_org = row.get("current_organization_id", "").strip()
                hr_org = hr.get("_organization_id", "").strip()
                if current_org and hr_org and current_org != hr_org:
                    continue
                row_org = current_org or hr_org or row.get("pending_organization_id", "").strip()
                if row_org == actor_org:
                    view_agents.append(row)
            view_hr_records = {
                employee_id: record
                for employee_id, record in self.report.hr_records.items()
                if record.get("_organization_id", "").strip() == actor_org
            }
            view_organizations = {
                actor_org: self.report.organizations.get(actor_org, {})
            }
        self._visible_hr_records = view_hr_records
        view_agent_ids = {row["agent_id"] for row in view_agents}
        view_launchable = [
            agent_id for agent_id in self.report.launchable_agents
            if agent_id in view_agent_ids
        ]
        linked_hr_ids = {
            row.get("hr_employee_id", "").strip()
            for row in view_agents
            if row.get("hr_employee_id", "").strip()
        }
        unlinked_hr_count = len(set(view_hr_records) - linked_hr_ids)
        self.registry_summary.set(
            f"Organizacja: {actor_org} | agenci: {len(view_agents)} | rekordy HR: {len(view_hr_records)} "
            f"| HR bez powiązanego agenta: {unlinked_hr_count} "
            f"| runtime-eligible: {len(view_launchable)} "
            f"| registry audit: {'OK' if self.report.ok else 'ERROR'}"
        )
        self.departments = sorted({
            row.get("department", "").strip()
            for row in view_hr_records.values()
            if row.get("department", "").strip()
        })
        if hasattr(self, "department_box"):
            self.department_box.configure(values=self.departments)
            if self.department.get() not in self.departments:
                self.department.set(self.departments[0] if self.departments else "")

        # AI Society has separate top-level units. Only corporations are nested
        # under the corporation category; unemployed residents and government
        # are independent organizational units.
        hierarchy = {}
        unemployed = []
        for row in view_agents:
            agent_id = row["agent_id"]
            hr_id = row.get("hr_employee_id", "").strip()
            hr = view_hr_records.get(hr_id, {})
            current_org = row.get("current_organization_id", "").strip()
            pending_org = row.get("pending_organization_id", "").strip()
            hr_org = hr.get("_organization_id", "").strip()

            # An HR-linked pending hire belongs under its hiring corporation.
            org_id = current_org or hr_org or pending_org
            if not org_id:
                unemployed.append(row)
                continue

            org = view_organizations.get(org_id, {})
            org_name = org.get("name", org_id)
            org_label = f"{org_name} ({org_id})"
            team = (
                hr.get("department", "").strip()
                or row.get("current_department", "").strip()
                or "Zespół nieustalony"
            )
            role = (
                hr.get("role", "").strip()
                or row.get("current_role", "").strip()
                or "Stanowisko nieustalone"
            )
            hierarchy.setdefault(org_id, {"label": org_label, "teams": {}})
            role_group = (role, hr.get("manager_id", "").strip())
            hierarchy[org_id]["teams"].setdefault(team, {}).setdefault(role_group, []).append(row)

        corporations_node = "unit::corporations"
        self.tree.insert(
            "", "end", iid=corporations_node, text="Korporacje",
            values=("", "", "", "", "", "", "", "", ""), open=True,
        )

        for org_id, org_data in sorted(
            hierarchy.items(), key=lambda item: item[1]["label"].casefold()
        ):
            org_node = f"org::{org_id}"
            self.tree.insert(
                corporations_node, "end", iid=org_node, text=org_data["label"],
                values=("", "", "", "", "", "", "", "", ""), open=True,
            )
            for team, roles in sorted(org_data["teams"].items(), key=lambda item: item[0].casefold()):
                team_node = f"{org_node}::team::{team}"
                self.tree.insert(
                    org_node, "end", iid=team_node, text=f"Dział: {team}",
                    values=("", "", "", "", "", "", "", "", ""), open=True,
                )
                for (role, manager_hr_id), agents in sorted(
                    roles.items(),
                    key=lambda item: (self._position_sort_key(item[0][0]), item[0][1].casefold()),
                ):
                    role_node = f"{team_node}::role::{role}::manager::{manager_hr_id or 'unassigned'}"
                    self.tree.insert(
                        team_node, "end", iid=role_node, text=f"Stanowisko: {role}",
                        values=("", "", "", "", "", "", "", "", ""), open=True,
                    )
                    for row in sorted(agents, key=lambda item: item["agent_id"].casefold()):
                        self._insert_agent_row(role_node, row)

            # Both department nesting and team construction are derived from
            # current HR records. Teams are generated from manager_id chains.
            for department, roles in org_data["teams"].items():
                parent_agent_id = self._department_reporting_parent(
                    org_id, department, view_hr_records, view_agents
                )
                department_node = f"{org_node}::team::{department}"
                if parent_agent_id and self.tree.exists(parent_agent_id):
                    self.tree.move(department_node, parent_agent_id, "end")
                    self.tree.item(parent_agent_id, open=True)

                self._nest_department_teams(
                    org_id, department, department_node, roles
                )

        unemployed_node = "unit::unemployed"
        self.tree.insert(
            "", "end", iid=unemployed_node, text="Bezrobotni",
            values=("", "", "", "", "", "", "", "", ""), open=True,
        )
        unemployed_hierarchy = {}
        for row in unemployed:
            department, role = self._unemployed_interest(row)
            unemployed_hierarchy.setdefault(department, {}).setdefault(role, []).append(row)

        self.unemployed_group_agents = {unemployed_node: [
            row["agent_id"] for row in unemployed
        ]}
        for department, roles in sorted(
            unemployed_hierarchy.items(), key=lambda item: item[0].casefold()
        ):
            department_node = (
                f"{unemployed_node}::department::{quote(department, safe='')}"
            )
            department_agents = [
                row for role_rows in roles.values() for row in role_rows
            ]
            self.tree.insert(
                unemployed_node, "end", iid=department_node,
                text=f"Dział: {department} ({len(department_agents)})",
                values=("", "", "", "", "", "", "", "", ""), open=True,
            )
            self.unemployed_group_agents[department_node] = [
                row["agent_id"] for row in department_agents
            ]
            for role, role_rows in sorted(
                roles.items(), key=lambda item: self._position_sort_key(item[0])
            ):
                role_node = f"{department_node}::role::{quote(role, safe='')}"
                self.tree.insert(
                    department_node, "end", iid=role_node,
                    text=f"Stanowisko: {role} ({len(role_rows)})",
                    values=("", "", "", "", "", "", "", "", ""), open=True,
                )
                self.unemployed_group_agents[role_node] = [
                    row["agent_id"] for row in role_rows
                ]
                for row in sorted(
                    role_rows, key=lambda item: item["agent_id"].casefold()
                ):
                    self._insert_agent_row(role_node, row)

        government_node = "unit::government"
        self.tree.insert(
            "", "end", iid=government_node, text="Rząd",
            values=("", "", "", "", "", "", "", "", ""), open=True,
        )
        executive_node = f"{government_node}::executive"
        self.tree.insert(
            government_node, "end", iid=executive_node, text="Władza wykonawcza",
            values=("", "", "", "", "", "", "", "", ""), open=True,
        )
        prime_minister_node = f"{executive_node}::prime-minister"
        self.tree.insert(
            executive_node, "end", iid=prime_minister_node,
            text="Premier — stanowisko nieobsadzone",
            values=("", "", "", "", "", "", "", "", ""), open=True,
        )
        cabinet_node = f"{prime_minister_node}::cabinet"
        self.tree.insert(
            prime_minister_node, "end", iid=cabinet_node, text="Rada Ministrów",
            values=("", "", "", "", "", "", "", "", ""), open=True,
        )
        self.tree.insert(
            cabinet_node, "end", iid=f"{cabinet_node}::ministries",
            text="Ministerstwa — struktura do zaprojektowania",
            values=("", "", "", "", "", "", "", "", ""), open=False,
        )

        # Tests and legacy callers may construct the workspace without __init__.
        if not hasattr(self, "checkbox_selected"):
            self.checkbox_selected = set()
        if not hasattr(self, "checkbox_mode"):
            self.checkbox_mode = False
        # Older tests and lightweight callers may supply only a tree/report stub.
        # In that case there is no validated agent index to reconcile checkbox IDs against.
        if hasattr(self, "agents"):
            # On first load, check every agent belonging to AI-CORPO-000.
            # Later refreshes preserve the user's current checkbox choices.
            if not self.checkbox_mode:
                corporation_node = "org::AI-CORPO-000"
                if self.tree.exists(corporation_node):
                    self.checkbox_selected.update(self._checkbox_agent_ids(corporation_node))
                    self.checkbox_mode = True
            # Preserve only IDs that still exist after a validated registry refresh.
            self.checkbox_selected.intersection_update(view_agent_ids)
            self.checkbox_labels = {}
            pending = list(self.tree.get_children())
            while pending:
                item = pending.pop()
                self.checkbox_labels[item] = self.tree.item(item, "text")
                pending.extend(self.tree.get_children(item))
            self._refresh_checkbox_labels()
        else:
            self.checkbox_labels = {}
        for unit_id, label in (
            ("parliament", "Parlament"),
            ("courts", "Sądy"),
        ):
            self.tree.insert(
                government_node, "end", iid=f"{government_node}::{unit_id}",
                text=label, values=("", "", "", "", "", "", "", "", ""), open=False,
            )

    @staticmethod
    def _unemployed_interest(row):
        return candidate_job_interest(row)

    def _selected(self):
        if self.checkbox_mode:
            return [
                agent_id for agent_id in self.checkbox_selected
                if agent_id in self.agents
                and self.agents[agent_id].get("employment_status", "").strip() != "unemployed"
            ]
        return [item for item in self.tree.selection() if item in self.agents]

    def _selected_candidates(self):
        """Return checked unemployed candidates, or legacy tree selection."""
        if self.checkbox_mode:
            selected_ids = self.checkbox_selected
        else:
            selected_ids = set()
            for item in self.tree.selection():
                selected_ids.update(self._checkbox_agent_ids(item))
        return [
            agent_id for agent_id in dict.fromkeys(selected_ids)
            if agent_id in self.agents
            and self.agents[agent_id].get("employment_status", "").strip() == "unemployed"
        ]

    def _agent_organization(self, agent_id):
        agent = self.agents.get(agent_id, {})
        hr = self.report.hr_records.get(agent.get("hr_employee_id", ""), {})
        current_org = agent.get("current_organization_id", "").strip()
        hr_org = hr.get("_organization_id", "").strip()
        if current_org and hr_org and current_org != hr_org:
            return "CONFLICT"
        return current_org or hr_org or agent.get("pending_organization_id", "").strip()

    def _department_ids(self):
        actor = self.domain_admin_actor
        if actor is None:
            return []
        department = self.department.get()
        actor_org = actor.organization_id
        return [
            row["agent_id"] for row in self.report.agents
            if self.report.hr_records.get(row.get("hr_employee_id", ""), {}).get("department", "") == department
            and (actor_org == "GLOBAL" or self._agent_organization(row["agent_id"]) == actor_org)
        ]

    def _launch_blocker_text(self, agent_ids):
        lines = []
        for agent_id in agent_ids:
            reasons = self.report.launchability_reasons.get(agent_id, [])
            if reasons:
                lines.append(f"{agent_id}: " + "; ".join(reasons))
            else:
                lines.append(f"{agent_id}: brak na zweryfikowanej liście agentów uruchamialnych")
        return "\n".join(lines)

    def _start(self, ids, label):
        try:
            authorize_audited_capability(
                self.root_path, self.domain_admin_policy, self.domain_admin_actor,
                "agent_runtime_operator", "start_agent_runtime", "agent_runtime/cycles",
            )
        except AuthorizationError as exc:
            messagebox.showerror("Brak uprawnień do uruchamiania agentów", str(exc), parent=self.root)
            return
        requested = list(dict.fromkeys(ids))
        actor_org = self.domain_admin_actor.organization_id
        if actor_org != "GLOBAL":
            foreign = [
                agent_id for agent_id in requested
                if agent_id in self.agents and self._agent_organization(agent_id) != actor_org
            ]
            if foreign:
                self._log("Pominięto agentów spoza organizacji administratora: " + ", ".join(foreign))
            requested = [agent_id for agent_id in requested if agent_id not in foreign]
        unknown = [agent_id for agent_id in requested if agent_id not in self.agents]
        if unknown:
            messagebox.showerror(
                "Nieznany agent",
                "Nie znaleziono agentów: " + ", ".join(unknown),
                parent=self.root,
            )
            return
        launchable = set(self.report.launchable_agents)
        eligible_ids = [agent_id for agent_id in requested if agent_id in launchable]
        blocked_ids = [agent_id for agent_id in requested if agent_id not in launchable]
        if blocked_ids:
            self._log(
                "Pominięto agentów niespełniających bramek uruchomienia:\n"
                + self._launch_blocker_text(blocked_ids)
            )
        if not eligible_ids:
            details = self._launch_blocker_text(blocked_ids) if blocked_ids else "Nie wybrano żadnego agenta."
            messagebox.showwarning(
                "Brak agentów gotowych do uruchomienia",
                "Żaden z wybranych agentów nie spełnia warunków startu.\n\n" + details,
                parent=self.root,
            )
            return
        try:
            interval_minutes = int(self.interval.get())
            current_utc = datetime.now(timezone.utc)
            deepseek_agents = []
            for agent_id in eligible_ids:
                agent = self.agents.get(agent_id, {})
                hr = self.report.hr_records.get(agent.get("hr_employee_id", ""), {})
                assignment = self.assignments.resolve(agent_id, hr.get("department"))
                if assignment["provider"] == "deepseek":
                    deepseek_agents.append(agent_id)
            if deepseek_agents and is_peak_utc(current_utc):
                local_now = current_utc.astimezone()
                local_windows = []
                for start_hour, end_hour in ((1, 4), (6, 10)):
                    start_utc = current_utc.replace(hour=start_hour, minute=0, second=0, microsecond=0)
                    end_utc = current_utc.replace(hour=end_hour, minute=0, second=0, microsecond=0)
                    local_windows.append(
                        f"{start_utc.astimezone().strftime('%H:%M')}–{end_utc.astimezone().strftime('%H:%M')}"
                    )
                warning = (
                    "Uruchamiasz agentów korzystających z DeepSeek w godzinach szczytu cenowego.\n\n"
                    f"Wybrani agenci DeepSeek: {len(deepseek_agents)} z {len(ids)}.\n"
                    f"Aktualna godzina lokalna: {local_now.strftime('%H:%M')}.\n"
                    f"Okna peak w Twojej strefie: {' oraz '.join(local_windows)}.\n\n"
                    "W peak ceny tokenów wejściowych (cache hit i miss) oraz wyjściowych są 2 razy wyższe niż poza szczytem.\n"
                    "DeepSeek wyłącza chińskie święta publiczne z peak; ten komunikat sprawdza tylko dzień tygodnia i godzinę, więc może ostrzec także w takie święto.\n\n"
                    "Czy mimo to uruchomić cykle?"
                )
                if not messagebox.askyesno("DeepSeek — ostrzeżenie o cenach peak", warning, parent=self.root):
                    self._log("Start anulowany: użytkownik odrzucił uruchomienie w godzinach peak DeepSeek.")
                    return
            self.runner.start(eligible_ids, interval_minutes)
            self._log(f"Start requested: {label} ({len(eligible_ids)} agents).")
        except (ValueError, CycleError, ProviderError) as exc:
            messagebox.showerror("Runtime gate", str(exc), parent=self.root)

    def _start_selected_corporation(self):
        selected = self.tree.selection()
        organization_ids = {
            item.split("::", 1)[1]
            for item in selected
            if item.startswith("org::")
        }
        if not organization_ids:
            for agent_id in self._selected():
                agent = self.agents.get(agent_id, {})
                hr = self.report.hr_records.get(agent.get("hr_employee_id", ""), {})
                organization_id = (
                    agent.get("current_organization_id", "").strip()
                    or hr.get("_organization_id", "").strip()
                )
                if organization_id:
                    organization_ids.add(organization_id)
        if len(organization_ids) != 1:
            messagebox.showwarning(
                "Wybór korporacji",
                "Zaznacz dokładnie jedną korporację w drzewie albo pracownika należącego do jednej korporacji.",
                parent=self.root,
            )
            return
        organization_id = next(iter(organization_ids))
        ids = [
            row["agent_id"] for row in self.report.agents
            if row.get("employment_status", "").strip() == "active_working_assignment"
            and (
                row.get("current_organization_id", "").strip()
                or self.report.hr_records.get(row.get("hr_employee_id", ""), {}).get("_organization_id", "").strip()
            ) == organization_id
        ]
        if not ids:
            messagebox.showwarning(
                "Brak pracowników",
                f"{organization_id} nie ma pracowników z aktywnym przydziałem pracy.",
                parent=self.root,
            )
            return
        self._start(ids, f"corporation {organization_id}")

    def _start_checked_mixed(self):
        try:
            authorize_audited_capability(
                self.root_path, self.domain_admin_policy, self.domain_admin_actor,
                "agent_runtime_operator", "start_agent_runtime", "agent_runtime/cycles",
            )
        except AuthorizationError as exc:
            messagebox.showerror("Brak uprawnień do uruchamiania agentów", str(exc), parent=self.root)
            return
        selected_ids = sorted(self.checkbox_selected) if self.checkbox_mode else (
            self._selected() + self._selected_candidates()
        )
        selected_ids = list(dict.fromkeys(selected_ids))
        actor_org = self.domain_admin_actor.organization_id
        if actor_org != "GLOBAL":
            selected_ids = [
                agent_id for agent_id in selected_ids
                if self._agent_organization(agent_id) == actor_org
            ]
        employee_ids, candidate_ids, blocked_ids = partition_selected_agents(
            selected_ids, self.agents, self.report.launchable_agents
        )
        if blocked_ids:
            self._log(
                "Pominięto nieuruchamialnych pracowników; nie blokują już cyklu kandydatów:\n"
                + self._launch_blocker_text(blocked_ids)
            )
        if not employee_ids and not candidate_ids:
            if blocked_ids:
                message = (
                    "Wybrane osoby nie spełniają warunków uruchomienia. "
                    "Nie potwierdzono ich tożsamości runtime lub statusu zatrudnienia.\n\n"
                    + self._launch_blocker_text(blocked_ids)
                )
                title = "Brak agentów gotowych do uruchomienia"
            else:
                message = "Zaznacz checkboxami pracowników, kandydatów lub całe grupy."
                title = "Brak zaznaczonych agentów"
            messagebox.showwarning(title, message, parent=self.root)
            return
        try:
            interval_minutes = int(self.interval.get())
            self.runner.start_mixed(employee_ids, candidate_ids, interval_minutes)
            self._log(
                f"Mixed selection requested: {len(employee_ids)} eligible employee(s), "
                f"{len(candidate_ids)} unemployed candidate(s), "
                f"{len(blocked_ids)} blocked employee record(s) skipped."
            )
        except (ValueError, CycleError, ProviderError) as exc:
            messagebox.showerror("Start selected agents", str(exc), parent=self.root)

    def _start_selected(self):
        self._start_checked_mixed()

    def _start_selected_candidates(self):
        self._start_checked_mixed()

    def _start_department(self):
        self._start(self._department_ids(), "department")
    def _start_all(self):
        self._start(list(self.report.launchable_agents), "all eligible agents")
    def _stop(self):
        self.runner.stop()
        self._log("STOP requested. An in-flight API request may finish.")

    def _open_company_simulator(self):
        try:
            authorize_audited_capability(
                self.root_path, self.domain_admin_policy, self.domain_admin_actor,
                "company_simulator_operator", "open_company_simulator", "simulator/company",
            )
        except AuthorizationError as exc:
            messagebox.showerror("Brak uprawnień", str(exc), parent=self.root)
            return
        from simulator.desktop import open_company_simulator
        simulator_view = open_company_simulator(self.root_path, self.root)
        simulator_window = getattr(simulator_view, "window", None)
        if simulator_window is not None:
            self.admin_sensitive_windows.append(simulator_window)

    def _open_mail(self):
        actor = self.domain_admin_actor
        if actor is None:
            messagebox.showwarning(
                "Wymagane logowanie",
                "Zaloguj się jako administrator z uprawnieniem communications_admin.",
                parent=self.root,
            )
            return
        try:
            self.domain_admin_policy.authorize_read(actor, "communications_admin")
        except PermissionError as exc:
            messagebox.showerror("Brak uprawnień", str(exc), parent=self.root)
            return
        window = tk.Toplevel(self.root)
        try:
            CommunicationWindow(window, self.communication, actor)
            if not hasattr(self, "admin_sensitive_windows"):
                self.admin_sensitive_windows = []
            self.admin_sensitive_windows.append(window)
        except Exception:
            destroy_window = getattr(window, "destroy", None)
            if callable(destroy_window):
                destroy_window()
            raise

    def _open_chat(self):
        try:
            authorize_audited_capability(
                self.root_path, self.domain_admin_policy, self.domain_admin_actor,
                "agent_runtime_operator", "open_manual_agent_chat", "agent_runtime/manual_chat",
            )
        except AuthorizationError as exc:
            messagebox.showerror("Brak uprawnień", str(exc), parent=self.root)
            return
        ids = self._selected()
        if len(ids) != 1:
            messagebox.showwarning("Select one agent", "Select exactly one agent.", parent=self.root)
            return
        self._chat_window(ids[0])

    def _chat_window(self, agent_id):
        window = tk.Toplevel(self.root)
        self.admin_sensitive_windows.append(window)
        window.title(f"Manual chat — {agent_id}")
        window.geometry("850x650")
        history = []
        chat_id = self.chats.new_chat_id()
        chat_store = self.chats.store
        existing = chat_store.list(agent_id)
        chat_values = [f'{item["title"]} [{item["chat_id"][:8]}]' for item in existing]
        chat_map = {label: item["chat_id"] for label, item in zip(chat_values, existing)}
        chat_var = tk.StringVar(value=chat_values[0] if chat_values else "New chat")
        session_bar = ttk.Frame(window, padding=8)
        session_bar.pack(fill="x")
        ttk.Label(session_bar, text="Conversation").pack(side="left")
        session_box = ttk.Combobox(session_bar, textvariable=chat_var, values=chat_values or ["New chat"], state="readonly", width=48)
        session_box.pack(side="left", padx=6)
        transcript = tk.Text(window, wrap="word", state="disabled")
        transcript.pack(fill="both", expand=True, padx=8, pady=8)
        composer = ttk.Frame(window, padding=8)
        composer.pack(fill="x")
        message = tk.StringVar()
        entry = ttk.Entry(composer, textvariable=message)
        entry.pack(side="left", fill="x", expand=True)
        def render():
            transcript.configure(state="normal")
            transcript.delete("1.0", tk.END)
            for item in history:
                transcript.insert(tk.END, ("You" if item["role"] == "user" else agent_id) + ":\n" + item["content"] + "\n\n")
            transcript.configure(state="disabled")
            transcript.see(tk.END)
        def select_session(_event=None):
            nonlocal chat_id, history
            selected = chat_map.get(chat_var.get())
            if selected:
                chat_id = selected
                history = chat_store.load(agent_id, chat_id)
            else:
                chat_id = self.chats.new_chat_id()
                history = []
            render()
        def new_session():
            nonlocal chat_id, history
            chat_id = self.chats.new_chat_id()
            history = []
            chat_var.set("New chat")
            render()
        def send():
            nonlocal history
            prompt = message.get().strip()
            if not prompt:
                return
            send_button.configure(state="disabled")
            message.set("")
            try:
                history, model = self.chats.reply(agent_id, chat_id, prompt)
                render()
                self._log(f"Manual chat {agent_id}: {model}")
                refreshed = chat_store.list(agent_id)
                new_values = [f'{item["title"]} [{item["chat_id"][:8]}]' for item in refreshed]
                chat_map.clear()
                chat_map.update({label: item["chat_id"] for label, item in zip(new_values, refreshed)})
                session_box.configure(values=new_values)
                if chat_id in chat_map.values():
                    chat_var.set(next(label for label, value in chat_map.items() if value == chat_id))
            except SessionError as exc:
                messagebox.showerror("Chat unavailable", str(exc), parent=window)
            finally:
                send_button.configure(state="normal")
        session_box.bind("<<ComboboxSelected>>", select_session)
        ttk.Button(composer, text="New chat", command=new_session).pack(side="left", padx=6)
        send_button = ttk.Button(composer, text="Send", command=send)
        send_button.pack(side="right", padx=6)
        entry.bind("<Return>", lambda _e: send())
        if existing:
            select_session()
        render()
        entry.focus_set()

    def _event(self, kind, agent_id, message):
        self.events.put((kind, agent_id, message))

    def _poll(self):
        try:
            while True:
                kind, agent_id, message = self.events.get_nowait()
                if agent_id:
                    state = {"cycle": "WORKING", "working": "WORKING", "agent": "DONE", "error": "ERROR"}.get(kind)
                    if state:
                        self._set_activity(agent_id, state)
                if kind == "proposal":
                    self._refresh_development_queue()
                if kind == "stopped":
                    for current_id in self.activity:
                        if self.activity[current_id] == "WORKING":
                            self._set_activity(current_id, "STOPPED")
                self._log(f"{agent_id}: {message}" if agent_id else message)
        except queue.Empty:
            pass
        if self.root.winfo_exists():
            self.root.after(150, self._poll)

    def _set_activity(self, agent_id, state):
        self.activity[agent_id] = state
        if self.tree.exists(agent_id):
            values = list(self.tree.item(agent_id, "values"))
            if len(values) >= 9:
                values[8] = state
                self.tree.item(agent_id, values=values)

    def _log(self, message):
        self.log.configure(state="normal")
        self.log.insert(tk.END, message + "\n")
        self.log.see(tk.END)
        self.log.configure(state="disabled")

    def _close(self):
        self.runner.stop()
        self.root.destroy()


def launch_agent_manager(root_path, report: AuditReport, service: CommunicationService):
    load_env_file(root_path)
    root = tk.Tk()
    AgentManagerWorkspace(root, root_path, report, service)
    root.mainloop()
