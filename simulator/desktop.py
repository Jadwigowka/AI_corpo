from __future__ import annotations

import json
from typing import Any
import tkinter as tk
from datetime import timedelta
from pathlib import Path
from tkinter import messagebox, simpledialog, ttk

from .bootstrap import seed_registry_snapshot
from .companies import CompanySimulator
from .intercompany import IntercompanySimulator
from .logistics import LogisticsSimulator
from .transport import TransportSimulator
from .engine import SimulationEngine, SimulationError
from .store import IntegrityError, utc_iso


class CompanySimulationWindow:
    def __init__(self, repository_root: Path, parent: tk.Misc):
        self.repository_root = Path(repository_root).resolve()
        self.window = tk.Toplevel(parent)
        self.window.title("AI Society — Symulator firm")
        self.window.geometry("1280x780")
        self.window.minsize(1000, 620)

        self.engine = SimulationEngine(self.repository_root, sandbox=True)
        if not any(
            entity.get("entity_type") == "organization"
            for entity in self.engine.state["entities"].values()
        ):
            seed_registry_snapshot(self.engine)
        else:
            seed_registry_snapshot(self.engine)
        self.company = CompanySimulator(self.engine)
        self.trade = IntercompanySimulator(self.engine)
        self.logistics = LogisticsSimulator(self.engine)
        self.transport = TransportSimulator(self.engine)
        self._promotion_suggestion_rows: dict[str, dict[str, Any]] = {}

        self.summary_var = tk.StringVar()
        self.status_var = tk.StringVar(value="SANDBOX — dane lokalne, bez uruchamiania agentów i finansów")
        self._build()
        self.refresh()

    def _build(self) -> None:
        outer = ttk.Frame(self.window, padding=10)
        outer.pack(fill="both", expand=True)

        header = ttk.Frame(outer)
        header.pack(fill="x")
        ttk.Label(
            header,
            text="AI SOCIETY — SYMULATOR FIRM",
            font=("TkDefaultFont", 16, "bold"),
        ).pack(side="left")
        ttk.Button(header, text="Odśwież", command=self.refresh).pack(side="right", padx=3)
        ttk.Button(header, text="Audyt historii", command=self.show_audit).pack(side="right", padx=3)
        ttk.Button(header, text="Dzień +1", command=self.run_day).pack(side="right", padx=3)

        ttk.Label(outer, textvariable=self.status_var).pack(anchor="w", pady=(6, 2))
        ttk.Label(outer, textvariable=self.summary_var, wraplength=1200).pack(anchor="w", pady=(0, 8))

        tabs = ttk.Notebook(outer)
        tabs.pack(fill="both", expand=True)
        company_tab = ttk.Frame(tabs, padding=8)
        performance_tab = ttk.Frame(tabs, padding=8)
        work_tab = ttk.Frame(tabs, padding=8)
        training_tab = ttk.Frame(tabs, padding=8)
        career_tab = ttk.Frame(tabs, padding=8)
        project_tab = ttk.Frame(tabs, padding=8)
        resource_tab = ttk.Frame(tabs, padding=8)
        product_tab = ttk.Frame(tabs, padding=8)
        production_tab = ttk.Frame(tabs, padding=8)
        customer_tab = ttk.Frame(tabs, padding=8)
        trade_tab = ttk.Frame(tabs, padding=8)
        returns_tab = ttk.Frame(tabs, padding=8)
        logistics_tab = ttk.Frame(tabs, padding=8)
        transport_tab = ttk.Frame(tabs, padding=8)
        alerts_tab = ttk.Frame(tabs, padding=8)
        tabs.add(company_tab, text="Firmy i zatrudnienie")
        tabs.add(performance_tab, text="Wydajność")
        tabs.add(work_tab, text="Zadania firmowe")
        tabs.add(training_tab, text="Szkolenia")
        tabs.add(career_tab, text="Kariera i awanse")
        tabs.add(project_tab, text="Projekty")
        tabs.add(resource_tab, text="Zasoby")
        tabs.add(product_tab, text="Produkty i usługi")
        tabs.add(production_tab, text="Produkcja")
        tabs.add(customer_tab, text="Zamówienia")
        tabs.add(trade_tab, text="Handel międzyfirmowy")
        tabs.add(returns_tab, text="Zwroty międzyfirmowe")
        tabs.add(logistics_tab, text="Magazyny i logistyka")
        tabs.add(transport_tab, text="Transport")
        tabs.add(alerts_tab, text="Alerty")

        ttk.Label(
            performance_tab,
            text="Raport operacyjny. Wskaźniki nie zmieniają zatrudnienia, wynagrodzeń ani przydziałów.",
        ).pack(anchor="w", pady=(0, 6))

        performance_review_toolbar = ttk.Frame(performance_tab)
        performance_review_toolbar.pack(fill="x", pady=(0, 5))
        ttk.Button(performance_review_toolbar, text="Nowa ocena okresowa", command=self.create_performance_review).pack(side="left", padx=(0, 4))
        ttk.Button(performance_review_toolbar, text="Pokaż dane", command=self.show_performance_review_details).pack(side="left", padx=4)
        ttk.Button(performance_review_toolbar, text="Wprowadź ocenę", command=self.submit_performance_review).pack(side="left", padx=4)
        ttk.Button(performance_review_toolbar, text="Zatwierdź / odrzuć", command=self.finalize_performance_review).pack(side="left", padx=4)
        collaboration_report_toolbar = ttk.Frame(performance_tab)
        collaboration_report_toolbar.pack(fill="x", pady=(0, 5))
        ttk.Button(collaboration_report_toolbar, text="Raport współpracy", command=self.show_collaboration_report).pack(side="left", padx=(0, 4))
        ttk.Button(collaboration_report_toolbar, text="Porównaj okresy", command=self.compare_collaboration_periods).pack(side="left", padx=4)
        ttk.Button(collaboration_report_toolbar, text="Efektywność działów", command=self.show_department_efficiency_report).pack(side="left", padx=4)
        self.performance_review_tree = ttk.Treeview(
            performance_tab,
            columns=("id", "employee", "period", "score", "status", "evaluator"),
            show="headings",
            height=5,
        )
        performance_review_columns = {
            "id": ("ID", 170),
            "employee": ("Pracownik", 170),
            "period": ("Okres", 180),
            "score": ("Średnia", 75),
            "status": ("Status", 155),
            "evaluator": ("Oceniający", 125),
        }
        for column, (heading, width) in performance_review_columns.items():
            self.performance_review_tree.heading(column, text=heading)
            self.performance_review_tree.column(column, width=width, minwidth=60, anchor="w")
        performance_review_scroll = ttk.Scrollbar(
            performance_tab, orient="vertical",
            command=self.performance_review_tree.yview,
        )
        self.performance_review_tree.configure(yscrollcommand=performance_review_scroll.set)
        self.performance_review_tree.pack(side="left", fill="x", expand=True, pady=(0, 6))
        performance_review_scroll.pack(side="right", fill="y")

        employee_performance_frame = ttk.LabelFrame(
            performance_tab, text="Pracownicy", padding=4,
        )
        employee_performance_frame.pack(fill="both", expand=True, pady=(0, 6))
        self.employee_performance_tree = ttk.Treeview(
            employee_performance_frame,
            columns=("employee", "department", "assigned", "accepted", "failed", "attempts", "rework", "overdue", "on_time", "late", "average"),
            show="headings", height=10,
        )
        for column, heading, width in (
            ("employee", "Agent", 130), ("department", "Dział", 120),
            ("assigned", "Przydzielone", 85), ("accepted", "Zaakceptowane", 95),
            ("failed", "Nieudane", 75), ("attempts", "Błędy wykonania", 105),
            ("rework", "Poprawki", 75), ("overdue", "Po terminie", 75),
            ("on_time", "Terminowo", 75), ("late", "Spóźnione", 75),
            ("average", "Śr. czas h", 80),
        ):
            self.employee_performance_tree.heading(column, text=heading)
            self.employee_performance_tree.column(column, width=width, minwidth=55, anchor="w")
        employee_perf_scroll = ttk.Scrollbar(
            employee_performance_frame, orient="vertical",
            command=self.employee_performance_tree.yview,
        )
        self.employee_performance_tree.configure(yscrollcommand=employee_perf_scroll.set)
        self.employee_performance_tree.pack(side="left", fill="both", expand=True)
        employee_perf_scroll.pack(side="right", fill="y")

        department_performance_frame = ttk.LabelFrame(
            performance_tab, text="Działy", padding=4,
        )
        department_performance_frame.pack(fill="both", expand=True)
        self.department_performance_tree = ttk.Treeview(
            department_performance_frame,
            columns=("department", "total", "accepted", "in_progress", "pending", "failed", "overdue", "rework", "on_time", "late", "average"),
            show="headings", height=7,
        )
        for column, heading, width in (
            ("department", "Dział", 145), ("total", "Zadania", 75),
            ("accepted", "Zaakceptowane", 95), ("in_progress", "W toku", 70),
            ("pending", "Do oceny", 75), ("failed", "Nieudane", 75),
            ("overdue", "Po terminie", 80), ("rework", "Poprawki", 75),
            ("on_time", "Terminowo", 75), ("late", "Spóźnione", 75),
            ("average", "Śr. czas h", 80),
        ):
            self.department_performance_tree.heading(column, text=heading)
            self.department_performance_tree.column(column, width=width, minwidth=55, anchor="w")
        department_perf_scroll = ttk.Scrollbar(
            department_performance_frame, orient="vertical",
            command=self.department_performance_tree.yview,
        )
        self.department_performance_tree.configure(yscrollcommand=department_perf_scroll.set)
        self.department_performance_tree.pack(side="left", fill="both", expand=True)
        department_perf_scroll.pack(side="right", fill="y")

        self.company_tree = ttk.Treeview(
            company_tab,
            columns=("organization", "status", "employees", "active", "ready", "positions", "vacancies", "tasks", "overdue"),
            show="headings",
            height=16,
        )
        company_columns = {
            "organization": ("Firma", 250),
            "status": ("Status", 110),
            "employees": ("Pracownicy", 90),
            "active": ("Aktywni HR", 90),
            "ready": ("Runtime gotowy", 110),
            "positions": ("Stanowiska", 90),
            "vacancies": ("Wakaty", 80),
            "tasks": ("Zadania", 80),
            "overdue": ("Po terminie", 90),
        }
        for column, (heading, width) in company_columns.items():
            self.company_tree.heading(column, text=heading)
            self.company_tree.column(column, width=width, minwidth=60, anchor="w")
        company_scroll = ttk.Scrollbar(company_tab, orient="vertical", command=self.company_tree.yview)
        self.company_tree.configure(yscrollcommand=company_scroll.set)
        self.company_tree.pack(side="left", fill="both", expand=True)
        company_scroll.pack(side="right", fill="y")

        toolbar = ttk.Frame(work_tab)
        toolbar.pack(fill="x", pady=(0, 6))
        ttk.Button(toolbar, text="Nowe zadanie", command=self.create_work_item).pack(side="left", padx=(0, 4))
        ttk.Button(toolbar, text="Przydziel", command=self.assign_work_item).pack(side="left", padx=4)
        ttk.Button(toolbar, text="Profil kompetencji", command=self.manage_employee_skill_profile).pack(side="left", padx=4)
        ttk.Button(toolbar, text="Wymagane kompetencje", command=self.set_work_item_required_skills).pack(side="left", padx=4)
        ttk.Button(toolbar, text="Podpowiedz pracownika", command=self.suggest_work_item_assignees).pack(side="left", padx=4)
        ttk.Button(toolbar, text="Akceptuj wynik", command=self.accept_work_item).pack(side="left", padx=4)
        ttk.Button(toolbar, text="Poproś o poprawę", command=self.request_work_item_changes).pack(side="left", padx=4)
        ttk.Button(toolbar, text="Anuluj", command=self.cancel_work_item).pack(side="left", padx=4)
        collaboration_toolbar = ttk.Frame(work_tab)
        collaboration_toolbar.pack(fill="x", pady=(0, 6))
        ttk.Button(
            collaboration_toolbar, text="Zapisz współpracę",
            command=self.record_work_item_collaboration,
        ).pack(side="left", padx=(0, 4))
        ttk.Button(
            collaboration_toolbar, text="Historia współpracy",
            command=self.show_work_item_collaboration,
        ).pack(side="left", padx=4)
        ttk.Button(collaboration_toolbar, text="Luki kompetencyjne", command=self.show_skill_gap_report).pack(side="left", padx=4)
        ttk.Button(collaboration_toolbar, text="Propozycje szkoleń", command=self.show_skill_training_recommendations).pack(side="left", padx=4)

        self.work_tree = ttk.Treeview(
            work_tab,
            columns=("id", "organization", "title", "department", "priority", "status", "assignee", "due"),
            show="headings",
            height=16,
        )
        work_columns = {
            "id": ("ID", 145),
            "organization": ("Organizacja", 125),
            "title": ("Zadanie", 250),
            "department": ("Dział", 100),
            "priority": ("Priorytet", 85),
            "status": ("Status", 105),
            "assignee": ("Pracownik", 130),
            "due": ("Termin UTC", 150),
        }
        for column, (heading, width) in work_columns.items():
            self.work_tree.heading(column, text=heading)
            self.work_tree.column(column, width=width, minwidth=60, anchor="w")
        work_scroll = ttk.Scrollbar(work_tab, orient="vertical", command=self.work_tree.yview)
        self.work_tree.configure(yscrollcommand=work_scroll.set)
        self.work_tree.pack(side="left", fill="both", expand=True)
        work_scroll.pack(side="right", fill="y")

        training_toolbar = ttk.Frame(training_tab)
        training_toolbar.pack(fill="x", pady=(0, 6))
        ttk.Button(training_toolbar, text="Nowe szkolenie", command=self.create_employee_training).pack(side="left", padx=(0, 4))
        ttk.Button(training_toolbar, text="Rozpocznij", command=self.start_employee_training).pack(side="left", padx=4)
        ttk.Button(training_toolbar, text="Zaliczyć moduł", command=self.complete_employee_training_module).pack(side="left", padx=4)
        ttk.Button(training_toolbar, text="Zgłoś ukończenie", command=self.submit_employee_training).pack(side="left", padx=4)
        ttk.Button(training_toolbar, text="Raport dowodów", command=self.assess_employee_training).pack(side="left", padx=4)
        ttk.Button(training_toolbar, text="Oceń wynik", command=self.review_employee_training).pack(side="left", padx=4)
        self.training_tree = ttk.Treeview(
            training_tab,
            columns=("id", "organization", "employee", "skill", "level", "title", "status"),
            show="headings",
            height=16,
        )
        training_columns = {
            "id": ("ID", 150),
            "organization": ("Organizacja", 120),
            "employee": ("Pracownik", 125),
            "skill": ("Kompetencja", 140),
            "level": ("Poziom docelowy", 100),
            "title": ("Szkolenie", 260),
            "status": ("Status", 150),
        }
        for column, (heading, width) in training_columns.items():
            self.training_tree.heading(column, text=heading)
            self.training_tree.column(column, width=width, minwidth=60, anchor="w")
        training_scroll = ttk.Scrollbar(training_tab, orient="vertical", command=self.training_tree.yview)
        self.training_tree.configure(yscrollcommand=training_scroll.set)
        self.training_tree.pack(side="left", fill="both", expand=True)
        training_scroll.pack(side="right", fill="y")

        career_toolbar = ttk.Frame(career_tab)
        career_toolbar.pack(fill="x", pady=(0, 6))
        ttk.Button(career_toolbar, text="Kryteria stanowiska", command=self.configure_position_career_requirements).pack(side="left", padx=(0, 4))
        ttk.Button(career_toolbar, text="Rekomendacje awansów", command=self.show_promotion_recommendations).pack(side="left", padx=4)
        ttk.Button(career_toolbar, text="Utwórz propozycję", command=self.create_selected_promotion_proposal).pack(side="left", padx=4)
        ttk.Button(career_toolbar, text="Oceń propozycję", command=self.review_selected_promotion_proposal).pack(side="left", padx=4)
        ttk.Label(
            career_tab,
            text="Rekomendacje są odczytowe. Akceptacja oznacza przekazanie propozycji do HR; nie zmienia zatrudnienia ani rejestrów źródłowych.",
            wraplength=1180,
        ).pack(anchor="w", pady=(0, 6))

        recommendation_frame = ttk.LabelFrame(career_tab, text="Kandydaci do awansu", padding=4)
        recommendation_frame.pack(fill="both", expand=True, pady=(0, 6))
        self.promotion_recommendation_tree = ttk.Treeview(
            recommendation_frame,
            columns=("position", "target_role", "employee", "current_role", "tenure", "accepted", "skills", "eligible", "reasons"),
            show="headings",
            height=9,
        )
        recommendation_columns = {
            "position": ("Stanowisko", 145),
            "target_role": ("Rola docelowa", 170),
            "employee": ("Pracownik", 135),
            "current_role": ("Obecna rola", 145),
            "tenure": ("Staż dni", 70),
            "accepted": ("Zadania OK", 80),
            "skills": ("Kompetencje", 90),
            "eligible": ("Kwalifikacja", 95),
            "reasons": ("Braki / uwagi", 340),
        }
        for column, (heading, width) in recommendation_columns.items():
            self.promotion_recommendation_tree.heading(column, text=heading)
            self.promotion_recommendation_tree.column(column, width=width, minwidth=60, anchor="w")
        recommendation_scroll = ttk.Scrollbar(
            recommendation_frame, orient="vertical",
            command=self.promotion_recommendation_tree.yview,
        )
        self.promotion_recommendation_tree.configure(yscrollcommand=recommendation_scroll.set)
        self.promotion_recommendation_tree.pack(side="left", fill="both", expand=True)
        recommendation_scroll.pack(side="right", fill="y")

        proposal_frame = ttk.LabelFrame(career_tab, text="Propozycje i decyzje", padding=4)
        proposal_frame.pack(fill="both", expand=True)
        self.promotion_proposal_tree = ttk.Treeview(
            proposal_frame,
            columns=("id", "employee", "source", "target", "status", "reviewer"),
            show="headings",
            height=6,
        )
        proposal_columns = {
            "id": ("ID", 155),
            "employee": ("Pracownik", 150),
            "source": ("Obecna rola", 190),
            "target": ("Proponowana rola", 210),
            "status": ("Status", 175),
            "reviewer": ("Recenzent", 120),
        }
        for column, (heading, width) in proposal_columns.items():
            self.promotion_proposal_tree.heading(column, text=heading)
            self.promotion_proposal_tree.column(column, width=width, minwidth=60, anchor="w")
        proposal_scroll = ttk.Scrollbar(
            proposal_frame, orient="vertical",
            command=self.promotion_proposal_tree.yview,
        )
        self.promotion_proposal_tree.configure(yscrollcommand=proposal_scroll.set)
        self.promotion_proposal_tree.pack(side="left", fill="both", expand=True)
        proposal_scroll.pack(side="right", fill="y")

        project_toolbar = ttk.Frame(project_tab)
        project_toolbar.pack(fill="x", pady=(0, 6))
        ttk.Button(project_toolbar, text="Nowy projekt", command=self.create_project).pack(side="left", padx=(0, 4))
        ttk.Button(project_toolbar, text="Dodaj kamień milowy", command=self.create_milestone).pack(side="left", padx=4)
        ttk.Button(project_toolbar, text="Status projektu", command=self.change_project_status).pack(side="left", padx=4)
        ttk.Button(project_toolbar, text="Status etapu", command=self.change_milestone_status).pack(side="left", padx=4)

        project_frame = ttk.LabelFrame(project_tab, text="Portfel projektów", padding=4)
        project_frame.pack(fill="both", expand=True, pady=(0, 6))
        self.project_tree = ttk.Treeview(
            project_frame,
            columns=("id", "organization", "title", "status", "target", "milestones"),
            show="headings",
            height=8,
        )
        project_columns = {
            "id": ("ID", 150),
            "organization": ("Firma", 120),
            "title": ("Projekt", 260),
            "status": ("Status", 110),
            "target": ("Cel UTC", 150),
            "milestones": ("Etapy", 80),
        }
        for column, (heading, width) in project_columns.items():
            self.project_tree.heading(column, text=heading)
            self.project_tree.column(column, width=width, minwidth=60, anchor="w")
        project_scroll = ttk.Scrollbar(project_frame, orient="vertical", command=self.project_tree.yview)
        self.project_tree.configure(yscrollcommand=project_scroll.set)
        self.project_tree.pack(side="left", fill="both", expand=True)
        project_scroll.pack(side="right", fill="y")
        self.project_tree.bind("<<TreeviewSelect>>", lambda _event: self.refresh_milestones())

        milestone_frame = ttk.LabelFrame(project_tab, text="Kamienie milowe", padding=4)
        milestone_frame.pack(fill="both", expand=True)
        self.milestone_tree = ttk.Treeview(
            milestone_frame,
            columns=("id", "project", "title", "status", "due"),
            show="headings",
            height=7,
        )
        milestone_columns = {
            "id": ("ID", 150),
            "project": ("Projekt", 150),
            "title": ("Etap", 300),
            "status": ("Status", 120),
            "due": ("Termin UTC", 160),
        }
        for column, (heading, width) in milestone_columns.items():
            self.milestone_tree.heading(column, text=heading)
            self.milestone_tree.column(column, width=width, minwidth=60, anchor="w")
        milestone_scroll = ttk.Scrollbar(milestone_frame, orient="vertical", command=self.milestone_tree.yview)
        self.milestone_tree.configure(yscrollcommand=milestone_scroll.set)
        self.milestone_tree.pack(side="left", fill="both", expand=True)
        milestone_scroll.pack(side="right", fill="y")

        resource_toolbar = ttk.Frame(resource_tab)
        resource_toolbar.pack(fill="x", pady=(0, 6))
        ttk.Button(resource_toolbar, text="Nowy zasób", command=self.create_resource).pack(side="left", padx=(0, 4))
        ttk.Button(resource_toolbar, text="Korekta stanu", command=self.adjust_resource_stock).pack(side="left", padx=4)
        ttk.Button(resource_toolbar, text="Rezerwuj", command=self.reserve_resource).pack(side="left", padx=4)
        ttk.Button(resource_toolbar, text="Zwolnij rezerwację", command=self.release_resource).pack(side="left", padx=4)
        ttk.Button(resource_toolbar, text="Zużyj", command=self.consume_resource).pack(side="left", padx=4)

        resource_frame = ttk.LabelFrame(resource_tab, text="Zasoby organizacji", padding=4)
        resource_frame.pack(fill="both", expand=True, pady=(0, 6))
        self.resource_tree = ttk.Treeview(
            resource_frame,
            columns=("id", "organization", "name", "category", "unit", "quantity", "reserved", "available", "reorder"),
            show="headings",
            height=8,
        )
        resource_columns = {
            "id": ("ID", 145),
            "organization": ("Firma", 120),
            "name": ("Zasób", 190),
            "category": ("Kategoria", 145),
            "unit": ("Jednostka", 85),
            "quantity": ("Stan", 70),
            "reserved": ("Zarezerwowane", 105),
            "available": ("Dostępne", 75),
            "reorder": ("Próg", 70),
        }
        for column, (heading, width) in resource_columns.items():
            self.resource_tree.heading(column, text=heading)
            self.resource_tree.column(column, width=width, minwidth=55, anchor="w")
        resource_scroll = ttk.Scrollbar(resource_frame, orient="vertical", command=self.resource_tree.yview)
        self.resource_tree.configure(yscrollcommand=resource_scroll.set)
        self.resource_tree.pack(side="left", fill="both", expand=True)
        resource_scroll.pack(side="right", fill="y")

        reservation_frame = ttk.LabelFrame(resource_tab, text="Rezerwacje", padding=4)
        reservation_frame.pack(fill="both", expand=True)
        self.reservation_tree = ttk.Treeview(
            reservation_frame,
            columns=("id", "resource", "project", "quantity", "remaining", "status"),
            show="headings",
            height=7,
        )
        reservation_columns = {
            "id": ("Rezerwacja", 170),
            "resource": ("Zasób", 150),
            "project": ("Projekt", 150),
            "quantity": ("Początkowo", 90),
            "remaining": ("Pozostało", 90),
            "status": ("Status", 135),
        }
        for column, (heading, width) in reservation_columns.items():
            self.reservation_tree.heading(column, text=heading)
            self.reservation_tree.column(column, width=width, minwidth=55, anchor="w")
        reservation_scroll = ttk.Scrollbar(reservation_frame, orient="vertical", command=self.reservation_tree.yview)
        self.reservation_tree.configure(yscrollcommand=reservation_scroll.set)
        self.reservation_tree.pack(side="left", fill="both", expand=True)
        reservation_scroll.pack(side="right", fill="y")

        product_toolbar = ttk.Frame(product_tab)
        product_toolbar.pack(fill="x", pady=(0, 6))
        ttk.Button(product_toolbar, text="Nowy produkt / usługa", command=self.create_product).pack(side="left", padx=(0, 4))
        ttk.Button(product_toolbar, text="Status produktu", command=self.change_product_status).pack(side="left", padx=4)
        ttk.Button(product_toolbar, text="Ustaw recepturę", command=self.set_product_recipe).pack(side="left", padx=4)

        product_frame = ttk.LabelFrame(product_tab, text="Katalog produktów i usług", padding=4)
        product_frame.pack(fill="both", expand=True)
        self.product_tree = ttk.Treeview(
            product_frame,
            columns=("id", "organization", "name", "type", "status", "project", "version", "stock", "reserved", "available", "recipe"),
            show="headings",
            height=16,
        )
        product_columns = {
            "id": ("ID", 150),
            "organization": ("Firma", 120),
            "name": ("Nazwa", 220),
            "type": ("Typ", 145),
            "status": ("Status", 120),
            "project": ("Projekt", 160),
            "version": ("Wersja", 80),
            "stock": ("Stan całkowity", 95),
            "reserved": ("Zarezerwowany", 95),
            "available": ("Dostępny", 85),
            "recipe": ("Receptura", 85),
        }
        for column, (heading, width) in product_columns.items():
            self.product_tree.heading(column, text=heading)
            self.product_tree.column(column, width=width, minwidth=55, anchor="w")
        product_scroll = ttk.Scrollbar(product_frame, orient="vertical", command=self.product_tree.yview)
        self.product_tree.configure(yscrollcommand=product_scroll.set)
        self.product_tree.pack(side="left", fill="both", expand=True)
        product_scroll.pack(side="right", fill="y")

        production_toolbar = ttk.Frame(production_tab)
        production_toolbar.pack(fill="x", pady=(0, 6))
        ttk.Button(production_toolbar, text="Nowe zlecenie", command=self.create_production_order).pack(side="left", padx=(0, 4))
        ttk.Button(production_toolbar, text="Rozpocznij", command=self.start_production_order).pack(side="left", padx=4)
        ttk.Button(production_toolbar, text="Ukończ / przyjmij", command=self.complete_production_order).pack(side="left", padx=4)
        ttk.Button(production_toolbar, text="Anuluj", command=self.cancel_production_order).pack(side="left", padx=4)
        ttk.Button(production_toolbar, text="Ustaw progi zapasu", command=self.set_product_reorder_policy).pack(side="left", padx=4)
        ttk.Button(production_toolbar, text="Utwórz sugerowane zlecenie", command=self.create_recommended_production_order).pack(side="left", padx=4)

        recommendation_frame = ttk.LabelFrame(production_tab, text="Rekomendacje uzupełniania zapasów — bez automatycznego uruchamiania produkcji", padding=4)
        recommendation_frame.pack(fill="x", pady=(0, 6))
        self.production_recommendation_tree = ttk.Treeview(
            recommendation_frame,
            columns=("product", "available", "pipeline", "reorder", "target", "recommended", "producible", "status"),
            show="headings", height=5,
        )
        for column, heading, width in (
            ("product", "Produkt", 190), ("available", "Dostępny stan", 85),
            ("pipeline", "W produkcji", 85), ("reorder", "Próg", 65),
            ("target", "Cel", 65), ("recommended", "Zalecane", 75),
            ("producible", "Możliwe teraz", 95), ("status", "Status", 125),
        ):
            self.production_recommendation_tree.heading(column, text=heading)
            self.production_recommendation_tree.column(column, width=width, minwidth=55, anchor="w")
        recommendation_scroll = ttk.Scrollbar(
            recommendation_frame, orient="vertical",
            command=self.production_recommendation_tree.yview,
        )
        self.production_recommendation_tree.configure(
            yscrollcommand=recommendation_scroll.set,
        )
        self.production_recommendation_tree.pack(side="left", fill="x", expand=True)
        recommendation_scroll.pack(side="right", fill="y")

        production_frame = ttk.LabelFrame(production_tab, text="Zlecenia produkcyjne", padding=4)
        production_frame.pack(fill="both", expand=True)
        self.production_tree = ttk.Treeview(
            production_frame,
            columns=("id", "product", "quantity", "status", "recipe", "project", "created"),
            show="headings",
            height=16,
        )
        production_columns = {
            "id": ("Zlecenie", 180),
            "product": ("Produkt", 220),
            "quantity": ("Ilość", 80),
            "status": ("Status", 120),
            "recipe": ("Wersja receptury", 120),
            "project": ("Projekt", 170),
            "created": ("Utworzono UTC", 170),
        }
        for column, (heading, width) in production_columns.items():
            self.production_tree.heading(column, text=heading)
            self.production_tree.column(column, width=width, minwidth=55, anchor="w")
        production_scroll = ttk.Scrollbar(production_frame, orient="vertical", command=self.production_tree.yview)
        self.production_tree.configure(yscrollcommand=production_scroll.set)
        self.production_tree.pack(side="left", fill="both", expand=True)
        production_scroll.pack(side="right", fill="y")

        customer_toolbar = ttk.Frame(customer_tab)
        customer_toolbar.pack(fill="x", pady=(0, 6))
        ttk.Button(customer_toolbar, text="Nowe zamówienie z produktu", command=self.create_customer_order).pack(side="left", padx=(0, 4))
        ttk.Button(customer_toolbar, text="Akceptuj i rezerwuj", command=self.accept_customer_order).pack(side="left", padx=4)
        ttk.Button(customer_toolbar, text="Oznacz jako dostarczone", command=self.deliver_customer_order).pack(side="left", padx=4)
        ttk.Button(customer_toolbar, text="Anuluj zamówienie", command=self.cancel_customer_order).pack(side="left", padx=4)
        ttk.Button(customer_toolbar, text="Pokaż wszystkie", command=self.refresh).pack(side="left", padx=4)

        customer_frame = ttk.LabelFrame(customer_tab, text="Zamówienia klientów — bez płatności i księgowania", padding=4)
        customer_frame.pack(fill="both", expand=True)
        self.customer_tree = ttk.Treeview(
            customer_frame,
            columns=("id", "organization", "buyer", "product", "quantity", "status", "due", "created"),
            show="headings",
            height=16,
        )
        customer_columns = {
            "id": ("Zamówienie", 180),
            "organization": ("Firma", 120),
            "buyer": ("Klient", 180),
            "product": ("Produkt", 220),
            "quantity": ("Ilość", 70),
            "status": ("Status", 110),
            "due": ("Termin", 160),
            "created": ("Utworzono UTC", 170),
        }
        for column, (heading, width) in customer_columns.items():
            self.customer_tree.heading(column, text=heading)
            self.customer_tree.column(column, width=width, minwidth=55, anchor="w")
        customer_scroll = ttk.Scrollbar(customer_frame, orient="vertical", command=self.customer_tree.yview)
        self.customer_tree.configure(yscrollcommand=customer_scroll.set)
        self.customer_tree.pack(side="left", fill="both", expand=True)
        customer_scroll.pack(side="right", fill="y")

        trade_toolbar = ttk.Frame(trade_tab)
        trade_toolbar.pack(fill="x", pady=(0, 6))
        ttk.Button(trade_toolbar, text="Nowe zamówienie", command=self.create_intercompany_order).pack(side="left", padx=(0, 4))
        ttk.Button(trade_toolbar, text="Akceptuj", command=self.accept_intercompany_order).pack(side="left", padx=4)
        ttk.Button(trade_toolbar, text="Odrzuć", command=self.reject_intercompany_order).pack(side="left", padx=4)
        ttk.Button(trade_toolbar, text="Przygotuj przesyłkę", command=self.create_intercompany_shipment).pack(side="left", padx=4)
        ttk.Button(trade_toolbar, text="Przypisz przewóz", command=self.assign_intercompany_shipment_to_transport).pack(side="left", padx=4)
        ttk.Button(trade_toolbar, text="Wyślij", command=self.dispatch_intercompany_shipment).pack(side="left", padx=4)
        ttk.Button(trade_toolbar, text="Potwierdź odbiór", command=self.deliver_intercompany_shipment).pack(side="left", padx=4)
        ttk.Button(trade_toolbar, text="Anuluj", command=self.cancel_intercompany_order).pack(side="left", padx=4)
        ttk.Button(trade_toolbar, text="Historia zamówienia", command=self.show_intercompany_order_history).pack(side="left", padx=4)
        ttk.Button(trade_toolbar, text="Historia przesyłki", command=self.show_intercompany_shipment_history).pack(side="left", padx=4)

        trade_orders_frame = ttk.LabelFrame(trade_tab, text="Zamówienia między firmami", padding=4)
        trade_orders_frame.pack(fill="both", expand=True, pady=(0, 6))
        self.trade_order_tree = ttk.Treeview(
            trade_orders_frame,
            columns=("id", "buyer", "supplier", "product", "quantity", "status", "shipment"),
            show="headings",
            height=8,
        )
        trade_order_columns = {
            "id": ("Zamówienie", 180), "buyer": ("Kupujący", 110),
            "supplier": ("Dostawca", 110), "product": ("Produkt", 190),
            "quantity": ("Ilość", 65), "status": ("Status", 105),
            "shipment": ("Przesyłka", 180),
        }
        for column, (heading, width) in trade_order_columns.items():
            self.trade_order_tree.heading(column, text=heading)
            self.trade_order_tree.column(column, width=width, minwidth=55, anchor="w")
        trade_order_scroll = ttk.Scrollbar(trade_orders_frame, orient="vertical", command=self.trade_order_tree.yview)
        self.trade_order_tree.configure(yscrollcommand=trade_order_scroll.set)
        self.trade_order_tree.pack(side="left", fill="both", expand=True)
        trade_order_scroll.pack(side="right", fill="y")

        trade_bottom = ttk.Frame(trade_tab)
        trade_bottom.pack(fill="both", expand=True)
        shipment_frame = ttk.LabelFrame(trade_bottom, text="Przesyłki i transport", padding=4)
        shipment_frame.pack(side="left", fill="both", expand=True, padx=(0, 4))
        self.trade_shipment_tree = ttk.Treeview(
            shipment_frame,
            columns=("id", "order", "status", "created"),
            show="headings",
            height=6,
        )
        for column, heading, width in (
            ("id", "Przesyłka", 180), ("order", "Zamówienie", 180),
            ("status", "Status", 110), ("created", "Utworzono UTC", 150),
        ):
            self.trade_shipment_tree.heading(column, text=heading)
            self.trade_shipment_tree.column(column, width=width, minwidth=55, anchor="w")
        shipment_scroll = ttk.Scrollbar(shipment_frame, orient="vertical", command=self.trade_shipment_tree.yview)
        self.trade_shipment_tree.configure(yscrollcommand=shipment_scroll.set)
        self.trade_shipment_tree.pack(side="left", fill="both", expand=True)
        shipment_scroll.pack(side="right", fill="y")

        incoming_frame = ttk.LabelFrame(trade_bottom, text="Przyjęty towar kupujących", padding=4)
        incoming_frame.pack(side="left", fill="both", expand=True, padx=(4, 0))
        self.incoming_inventory_tree = ttk.Treeview(
            incoming_frame,
            columns=("organization", "product", "product_name", "quantity"),
            show="headings",
            height=6,
        )
        for column, heading, width in (
            ("organization", "Kupujący", 110), ("product", "Produkt ID", 170),
            ("product_name", "Nazwa", 150), ("quantity", "Przyjęto", 75),
        ):
            self.incoming_inventory_tree.heading(column, text=heading)
            self.incoming_inventory_tree.column(column, width=width, minwidth=55, anchor="w")
        incoming_scroll = ttk.Scrollbar(incoming_frame, orient="vertical", command=self.incoming_inventory_tree.yview)
        self.incoming_inventory_tree.configure(yscrollcommand=incoming_scroll.set)
        self.incoming_inventory_tree.pack(side="left", fill="both", expand=True)
        incoming_scroll.pack(side="right", fill="y")

        return_toolbar = ttk.Frame(returns_tab)
        return_toolbar.pack(fill="x", pady=(0, 6))
        ttk.Button(return_toolbar, text="Zgłoś zwrot z zamówienia", command=self.create_intercompany_return).pack(side="left", padx=(0, 4))
        ttk.Button(return_toolbar, text="Akceptuj zwrot", command=self.accept_intercompany_return).pack(side="left", padx=4)
        ttk.Button(return_toolbar, text="Odrzuć zwrot", command=self.reject_intercompany_return).pack(side="left", padx=4)
        ttk.Button(return_toolbar, text="Przygotuj przesyłkę", command=self.create_intercompany_return_shipment).pack(side="left", padx=4)
        ttk.Button(return_toolbar, text="Przypisz przewóz", command=self.assign_intercompany_return_to_transport).pack(side="left", padx=4)
        ttk.Button(return_toolbar, text="Wyślij", command=self.dispatch_intercompany_return_shipment).pack(side="left", padx=4)
        ttk.Button(return_toolbar, text="Potwierdź odbiór", command=self.deliver_intercompany_return_shipment).pack(side="left", padx=4)
        ttk.Button(return_toolbar, text="Odśwież", command=self.refresh).pack(side="left", padx=4)

        returns_frame = ttk.LabelFrame(returns_tab, text="Zgłoszenia zwrotów — wybierz zgłoszenie do decyzji lub przesyłkę poniżej", padding=4)
        returns_frame.pack(fill="both", expand=True, pady=(0, 6))
        self.trade_return_tree = ttk.Treeview(
            returns_frame,
            columns=("id", "order", "buyer", "supplier", "product", "quantity", "status"),
            show="headings", height=10,
        )
        for column, heading, width in (
            ("id", "Zwrot", 180), ("order", "Zamówienie", 180),
            ("buyer", "Kupujący", 110), ("supplier", "Dostawca", 110),
            ("product", "Produkt", 190), ("quantity", "Ilość", 65), ("status", "Status", 105),
        ):
            self.trade_return_tree.heading(column, text=heading)
            self.trade_return_tree.column(column, width=width, minwidth=55, anchor="w")
        return_scroll = ttk.Scrollbar(returns_frame, orient="vertical", command=self.trade_return_tree.yview)
        self.trade_return_tree.configure(yscrollcommand=return_scroll.set)
        self.trade_return_tree.pack(side="left", fill="both", expand=True)
        return_scroll.pack(side="right", fill="y")

        return_shipments_frame = ttk.LabelFrame(returns_tab, text="Przesyłki zwrotne", padding=4)
        return_shipments_frame.pack(fill="both", expand=True)
        self.trade_return_shipment_tree = ttk.Treeview(
            return_shipments_frame,
            columns=("id", "return", "status", "created"),
            show="headings", height=7,
        )
        for column, heading, width in (
            ("id", "Przesyłka", 210), ("return", "Zwrot", 210),
            ("status", "Status", 120), ("created", "Utworzono UTC", 180),
        ):
            self.trade_return_shipment_tree.heading(column, text=heading)
            self.trade_return_shipment_tree.column(column, width=width, minwidth=55, anchor="w")
        return_shipment_scroll = ttk.Scrollbar(return_shipments_frame, orient="vertical", command=self.trade_return_shipment_tree.yview)
        self.trade_return_shipment_tree.configure(yscrollcommand=return_shipment_scroll.set)
        self.trade_return_shipment_tree.pack(side="left", fill="both", expand=True)
        return_shipment_scroll.pack(side="right", fill="y")

        logistics_toolbar = ttk.Frame(logistics_tab)
        logistics_toolbar.pack(fill="x", pady=(0, 6))
        ttk.Button(logistics_toolbar, text="Nowy magazyn", command=self.create_warehouse).pack(side="left", padx=(0, 4))
        ttk.Button(logistics_toolbar, text="Przydziel stan", command=self.initialize_warehouse_stock).pack(side="left", padx=4)
        ttk.Button(logistics_toolbar, text="Utwórz przesunięcie", command=self.create_warehouse_transfer).pack(side="left", padx=4)
        ttk.Button(logistics_toolbar, text="Wyślij", command=self.dispatch_warehouse_transfer).pack(side="left", padx=4)
        ttk.Button(logistics_toolbar, text="Przyjmij", command=self.receive_warehouse_transfer).pack(side="left", padx=4)
        ttk.Button(logistics_toolbar, text="Anuluj", command=self.cancel_warehouse_transfer).pack(side="left", padx=4)

        logistics_top = ttk.Frame(logistics_tab)
        logistics_top.pack(fill="both", expand=True, pady=(0, 6))
        warehouse_frame = ttk.LabelFrame(logistics_top, text="Magazyny — wybierz źródło lub miejsce alokacji", padding=4)
        warehouse_frame.pack(side="left", fill="both", expand=True, padx=(0, 4))
        self.warehouse_tree = ttk.Treeview(
            warehouse_frame, columns=("id", "organization", "name", "location", "status"),
            show="headings", height=7,
        )
        for column, heading, width in (
            ("id", "ID", 170), ("organization", "Firma", 110),
            ("name", "Magazyn", 150), ("location", "Lokalizacja", 190), ("status", "Status", 80),
        ):
            self.warehouse_tree.heading(column, text=heading)
            self.warehouse_tree.column(column, width=width, minwidth=55, anchor="w")
        warehouse_scroll = ttk.Scrollbar(warehouse_frame, orient="vertical", command=self.warehouse_tree.yview)
        self.warehouse_tree.configure(yscrollcommand=warehouse_scroll.set)
        self.warehouse_tree.pack(side="left", fill="both", expand=True)
        warehouse_scroll.pack(side="right", fill="y")

        inventory_frame = ttk.LabelFrame(logistics_top, text="Stan magazynowy", padding=4)
        inventory_frame.pack(side="left", fill="both", expand=True, padx=(4, 0))
        self.warehouse_inventory_tree = ttk.Treeview(
            inventory_frame,
            columns=("warehouse", "product", "name", "quantity", "damaged", "reserved", "available"),
            show="headings", height=7,
        )
        for column, heading, width in (
            ("warehouse", "Magazyn", 115), ("product", "Produkt ID", 135),
            ("name", "Produkt", 125), ("quantity", "Stan", 55),
            ("damaged", "Kwarantanna", 85), ("reserved", "Zarezerw.", 70),
            ("available", "Dostępne", 70),
        ):
            self.warehouse_inventory_tree.heading(column, text=heading)
            self.warehouse_inventory_tree.column(column, width=width, minwidth=55, anchor="w")
        inventory_scroll = ttk.Scrollbar(inventory_frame, orient="vertical", command=self.warehouse_inventory_tree.yview)
        self.warehouse_inventory_tree.configure(yscrollcommand=inventory_scroll.set)
        self.warehouse_inventory_tree.pack(side="left", fill="both", expand=True)
        inventory_scroll.pack(side="right", fill="y")

        transfer_frame = ttk.LabelFrame(logistics_tab, text="Przesunięcia magazynowe", padding=4)
        transfer_frame.pack(fill="both", expand=True)
        self.warehouse_transfer_tree = ttk.Treeview(
            transfer_frame, columns=("id", "source", "destination", "product", "quantity", "status"),
            show="headings", height=7,
        )
        for column, heading, width in (
            ("id", "Przesunięcie", 190), ("source", "Z magazynu", 180),
            ("destination", "Do magazynu", 180), ("product", "Produkt", 180),
            ("quantity", "Ilość", 65), ("status", "Status", 100),
        ):
            self.warehouse_transfer_tree.heading(column, text=heading)
            self.warehouse_transfer_tree.column(column, width=width, minwidth=55, anchor="w")
        transfer_scroll = ttk.Scrollbar(transfer_frame, orient="vertical", command=self.warehouse_transfer_tree.yview)
        self.warehouse_transfer_tree.configure(yscrollcommand=transfer_scroll.set)
        self.warehouse_transfer_tree.pack(side="left", fill="both", expand=True)
        transfer_scroll.pack(side="right", fill="y")

        transport_toolbar = ttk.Frame(transport_tab)
        transport_toolbar.pack(fill="x", pady=(0, 6))
        for label, command in (
            ("Nowy przewoźnik", self.create_transport_carrier),
            ("Dodaj pojazd", self.create_transport_vehicle),
            ("Dodaj trasę", self.create_transport_route),
            ("Przypisz przesunięcie", self.assign_transfer_to_transport),
            ("Wyślij", self.dispatch_freight_shipment),
            ("Opóźnienie", self.delay_freight_shipment),
            ("Incydent", self.report_freight_incident),
            ("Przyjazd", self.arrive_freight_shipment),
            ("Reklamacja", self.create_transport_claim),
            ("Decyzja reklamacji", self.decide_transport_claim),
        ):
            ttk.Button(transport_toolbar, text=label, command=command).pack(side="left", padx=2)

        freight_frame = ttk.LabelFrame(transport_tab, text="Przesyłki i przewozy", padding=4)
        freight_frame.pack(fill="both", expand=True, pady=(0, 6))
        self.transport_shipment_tree = ttk.Treeview(
            freight_frame,
            columns=("id", "carrier", "vehicle", "route", "cargo", "quantity", "status", "eta", "damaged", "lost"),
            show="headings", height=10,
        )
        for column, heading, width in (
            ("id", "ID przesyłki", 165), ("carrier", "Przewoźnik", 135),
            ("vehicle", "Pojazd", 110), ("route", "Trasa", 150),
            ("cargo", "Ładunek", 130), ("quantity", "Ilość", 50),
            ("status", "Status", 125), ("eta", "ETA UTC", 165),
            ("damaged", "Uszk.", 55), ("lost", "Utrac.", 55),
        ):
            self.transport_shipment_tree.heading(column, text=heading)
            self.transport_shipment_tree.column(column, width=width, minwidth=45, anchor="w")
        freight_scroll = ttk.Scrollbar(freight_frame, orient="vertical", command=self.transport_shipment_tree.yview)
        self.transport_shipment_tree.configure(yscrollcommand=freight_scroll.set)
        self.transport_shipment_tree.pack(side="left", fill="both", expand=True)
        freight_scroll.pack(side="right", fill="y")

        claims_frame = ttk.LabelFrame(transport_tab, text="Reklamacje transportowe", padding=4)
        claims_frame.pack(fill="both", expand=True)
        self.transport_claim_tree = ttk.Treeview(
            claims_frame, columns=("id", "shipment", "damaged", "lost", "status", "description"),
            show="headings", height=5,
        )
        for column, heading, width in (
            ("id", "ID reklamacji", 165), ("shipment", "Przesyłka", 165),
            ("damaged", "Uszkodzone", 80), ("lost", "Utracone", 80),
            ("status", "Status", 100), ("description", "Opis", 360),
        ):
            self.transport_claim_tree.heading(column, text=heading)
            self.transport_claim_tree.column(column, width=width, minwidth=45, anchor="w")
        claims_scroll = ttk.Scrollbar(claims_frame, orient="vertical", command=self.transport_claim_tree.yview)
        self.transport_claim_tree.configure(yscrollcommand=claims_scroll.set)
        self.transport_claim_tree.pack(side="left", fill="both", expand=True)
        claims_scroll.pack(side="right", fill="y")

        alert_frame = ttk.LabelFrame(alerts_tab, text="Bieżące alerty operacyjne", padding=4)
        alert_frame.pack(fill="both", expand=True)
        self.alert_tree = ttk.Treeview(
            alert_frame,
            columns=("severity", "organization", "type", "reference", "message"),
            show="headings",
            height=18,
        )
        alert_columns = {
            "severity": ("Waga", 90),
            "organization": ("Firma", 120),
            "type": ("Rodzaj", 170),
            "reference": ("ID obiektu", 180),
            "message": ("Opis", 540),
        }
        for column, (heading, width) in alert_columns.items():
            self.alert_tree.heading(column, text=heading)
            self.alert_tree.column(column, width=width, minwidth=60, anchor="w")
        alert_scroll = ttk.Scrollbar(alert_frame, orient="vertical", command=self.alert_tree.yview)
        self.alert_tree.configure(yscrollcommand=alert_scroll.set)
        self.alert_tree.pack(side="left", fill="both", expand=True)
        alert_scroll.pack(side="right", fill="y")

        ttk.Label(
            outer,
            text=(
                "Tryb SANDBOX. Zmiany zapisują się wyłącznie w lokalnej bazie symulacji. "
                "Nie modyfikują HR, rejestrów organizacji ani księgi SRT. "
                "Zadania przydzielone agentom są wykonywane w ich cyklach pracy. Wyniki trafiają do akceptacji właściciela."
            ),
            wraplength=1200,
        ).pack(anchor="w", pady=(8, 0))

    def refresh(self) -> None:
        try:
            seed_registry_snapshot(self.engine)
            report = self.company.report()
            for item in self.company_tree.get_children():
                self.company_tree.delete(item)
            for row in report["organizations"]:
                self.company_tree.insert(
                    "",
                    "end",
                    iid=row["organization_id"],
                    values=(
                        row["name"],
                        row["organization_status"],
                        row["employees_total"],
                        row["employees_active"],
                        row["employees_runtime_ready"],
                        row["positions_total"],
                        row["positions_vacant"],
                        row["work_items_total"],
                        row["work_items_overdue"],
                    ),
                )
            for item in self.work_tree.get_children():
                self.work_tree.delete(item)
            for row in self.company.list_work_items():
                self.work_tree.insert(
                    "",
                    "end",
                    iid=row["work_item_id"],
                    values=(
                        row["work_item_id"],
                        row["organization_id"],
                        row["title"],
                        row["department"],
                        row["priority"],
                        row["status"],
                        row["assignee_id"] or "—",
                        row["due_at"] or "—",
                    ),
                )
            for item in self.performance_review_tree.get_children():
                self.performance_review_tree.delete(item)
            for review in self.company.list_employee_performance_reviews():
                self.performance_review_tree.insert(
                    "",
                    "end",
                    iid=review["review_id"],
                    values=(
                        review["review_id"],
                        f'{review["display_name"]} ({review["employee_id"]})',
                        f'{review["period_start"]} – {review["period_end"]}',
                        review["overall_score"] if review["overall_score"] is not None else "—",
                        review["status"],
                        review.get("evaluator_id") or "—",
                    ),
                )
            for item in self.training_tree.get_children():
                self.training_tree.delete(item)
            for training in self.company.list_employee_trainings():
                self.training_tree.insert(
                    "",
                    "end",
                    iid=training["training_id"],
                    values=(
                        training["training_id"],
                        training["organization_id"],
                        training["employee_id"],
                        training["skill_name"],
                        training["target_level"],
                        training["title"],
                        training["status"],
                    ),
                )
            for item in self.promotion_proposal_tree.get_children():
                self.promotion_proposal_tree.delete(item)
            for proposal in self.company.list_promotion_proposals():
                self.promotion_proposal_tree.insert(
                    "",
                    "end",
                    iid=proposal["proposal_id"],
                    values=(
                        proposal["proposal_id"],
                        proposal["display_name"],
                        proposal["source_role"],
                        proposal["target_role"],
                        proposal["status"],
                        proposal.get("reviewer_id") or "—",
                    ),
                )
            for item in self.project_tree.get_children():
                self.project_tree.delete(item)
            project_state = self.company._project_work_state()
            for project in self.company.list_projects():
                project_milestones = [
                    milestone for milestone in project_state["milestones"].values()
                    if milestone["project_id"] == project["project_id"]
                ]
                milestone_summary = (
                    f"{sum(x['status'] == 'COMPLETED' for x in project_milestones)}/"
                    f"{len(project_milestones)}"
                )
                self.project_tree.insert(
                    "",
                    "end",
                    iid=project["project_id"],
                    values=(
                        project["project_id"],
                        project["organization_id"],
                        project["title"],
                        project["status"],
                        project["target_at"] or "—",
                        milestone_summary,
                    ),
                )
            self.refresh_milestones()
            for item in self.resource_tree.get_children():
                self.resource_tree.delete(item)
            for resource in self.company.list_resources():
                self.resource_tree.insert(
                    "",
                    "end",
                    iid=resource["resource_id"],
                    values=(
                        resource["resource_id"],
                        resource["organization_id"],
                        resource["name"],
                        resource["category"],
                        resource["unit"],
                        resource["quantity"],
                        resource["reserved"],
                        resource["available"],
                        resource["reorder_level"],
                    ),
                )
            for item in self.reservation_tree.get_children():
                self.reservation_tree.delete(item)
            for reservation in self.company.list_reservations(active_only=False):
                self.reservation_tree.insert(
                    "",
                    "end",
                    iid=reservation["reservation_id"],
                    values=(
                        reservation["reservation_id"],
                        reservation["resource_id"],
                        reservation.get("project_id") or "—",
                        reservation["quantity"],
                        reservation["remaining"],
                        reservation["status"],
                    ),
                )
            for item in self.customer_tree.get_children():
                self.customer_tree.delete(item)
            for order in self.company.list_customer_orders():
                self.customer_tree.insert(
                    "",
                    "end",
                    iid=order["order_id"],
                    values=(
                        order["order_id"],
                        order["organization_id"],
                        order["buyer"],
                        order["product_name"],
                        order["quantity"],
                        order["status"],
                        order.get("due_at") or "—",
                        order["created_at"],
                    ),
                )
            for item in self.trade_order_tree.get_children():
                self.trade_order_tree.delete(item)
            for order in self.trade.list_orders():
                self.trade_order_tree.insert(
                    "", "end", iid=order["order_id"],
                    values=(
                        order["order_id"], order["buyer_organization_id"],
                        order["supplier_organization_id"], order["product_name"],
                        order["quantity"], order["status"], order.get("shipment_id") or "—",
                    ),
                )
            for item in self.trade_shipment_tree.get_children():
                self.trade_shipment_tree.delete(item)
            for shipment in self.trade.list_shipments():
                self.trade_shipment_tree.insert(
                    "", "end", iid=shipment["shipment_id"],
                    values=(
                        shipment["shipment_id"], shipment["order_id"],
                        shipment["status"], shipment["created_at"],
                    ),
                )
            for item in self.incoming_inventory_tree.get_children():
                self.incoming_inventory_tree.delete(item)
            for record in self.trade.incoming_inventory():
                self.incoming_inventory_tree.insert(
                    "", "end", iid=f'{record["organization_id"]}:{record["product_id"]}',
                    values=(
                        record["organization_id"], record["product_id"],
                        record["product_name"], record["quantity_received"],
                    ),
                )
            for item in self.trade_return_tree.get_children():
                self.trade_return_tree.delete(item)
            for item in self.trade.list_returns():
                self.trade_return_tree.insert(
                    "", "end", iid=item["return_id"],
                    values=(item["return_id"], item["order_id"], item["buyer_organization_id"],
                            item["supplier_organization_id"], item["product_name"], item["quantity"], item["status"]),
                )
            for item in self.trade_return_shipment_tree.get_children():
                self.trade_return_shipment_tree.delete(item)
            for shipment in self.trade.list_return_shipments():
                self.trade_return_shipment_tree.insert(
                    "", "end", iid=shipment["shipment_id"],
                    values=(shipment["shipment_id"], shipment["return_id"], shipment["status"], shipment["created_at"]),
                )
            for item in self.warehouse_tree.get_children():
                self.warehouse_tree.delete(item)
            warehouses = self.logistics.list_warehouses()
            warehouse_names = {item["warehouse_id"]: item["name"] for item in warehouses}
            for item in warehouses:
                self.warehouse_tree.insert(
                    "", "end", iid=item["warehouse_id"],
                    values=(item["warehouse_id"], item["organization_id"], item["name"], item["location"], item["status"]),
                )
            for item in self.warehouse_inventory_tree.get_children():
                self.warehouse_inventory_tree.delete(item)
            for item in self.logistics.list_inventory():
                self.warehouse_inventory_tree.insert(
                    "", "end", iid=f'{item["warehouse_id"]}:{item["product_id"]}',
                    values=(
                        item["warehouse_name"], item["product_id"], item["product_name"],
                        item["quantity"], item.get("damaged_quantity", 0),
                        item["reserved_quantity"], item["available_quantity"],
                    ),
                )
            for item in self.warehouse_transfer_tree.get_children():
                self.warehouse_transfer_tree.delete(item)
            for item in self.logistics.list_transfers():
                self.warehouse_transfer_tree.insert(
                    "", "end", iid=item["transfer_id"],
                    values=(item["transfer_id"], warehouse_names.get(item["source_warehouse_id"], item["source_warehouse_id"]),
                            warehouse_names.get(item["destination_warehouse_id"], item["destination_warehouse_id"]),
                            item["product_name"], item["quantity"], item["status"]),
                )
            for item in self.transport_shipment_tree.get_children():
                self.transport_shipment_tree.delete(item)
            carriers = {item["carrier_id"]: item["name"] for item in self.transport.list_carriers()}
            vehicles = {item["vehicle_id"]: item["name"] for item in self.transport.list_vehicles()}
            routes = {item["route_id"]: item["name"] for item in self.transport.list_routes()}
            for shipment in self.transport.list_shipments():
                self.transport_shipment_tree.insert(
                    "", "end", iid=shipment["shipment_id"],
                    values=(
                        shipment["shipment_id"],
                        carriers.get(shipment["carrier_id"], shipment["carrier_id"]),
                        vehicles.get(shipment["vehicle_id"], shipment["vehicle_id"]),
                        routes.get(shipment["route_id"], shipment["route_id"]),
                        shipment["cargo_name"], shipment["quantity"], shipment["status"],
                        shipment["estimated_arrival"], shipment["damaged_quantity"],
                        shipment["lost_quantity"],
                    ),
                )
            for item in self.transport_claim_tree.get_children():
                self.transport_claim_tree.delete(item)
            for claim in self.transport.list_claims():
                self.transport_claim_tree.insert(
                    "", "end", iid=claim["claim_id"],
                    values=(
                        claim["claim_id"], claim["shipment_id"],
                        claim["damaged_quantity"], claim["lost_quantity"],
                        claim["status"], claim["description"],
                    ),
                )
            for item in self.employee_performance_tree.get_children():
                self.employee_performance_tree.delete(item)
            for item in self.department_performance_tree.get_children():
                self.department_performance_tree.delete(item)
            for organization in report["organizations"]:
                org_id = organization["organization_id"]
                for metric in organization.get("employee_performance", []):
                    self.employee_performance_tree.insert(
                        "", "end", iid=f'{org_id}:{metric["employee_id"]}',
                        values=(
                            metric["display_name"], metric["department"],
                            metric["tasks_assigned"], metric["tasks_accepted"],
                            metric["tasks_failed"], metric["failed_attempts"],
                            metric["rework_requests"], metric["tasks_overdue"],
                            metric["completed_on_time"], metric["completed_late"],
                            metric["average_cycle_hours"] if metric["average_cycle_hours"] is not None else "—",
                        ),
                    )
                for metric in organization.get("department_performance", []):
                    self.department_performance_tree.insert(
                        "", "end", iid=f'{org_id}:{metric["department"]}',
                        values=(
                            metric["department"], metric["tasks_assigned"],
                            metric["tasks_accepted"], metric["tasks_in_progress"],
                            metric["tasks_pending_review"], metric["tasks_failed"],
                            metric["tasks_overdue"], metric["rework_requests"],
                            metric["completed_on_time"], metric["completed_late"],
                            metric["average_cycle_hours"] if metric["average_cycle_hours"] is not None else "—",
                        ),
                    )
            for item in self.alert_tree.get_children():
                self.alert_tree.delete(item)
            for index, alert in enumerate(report["alerts"]):
                self.alert_tree.insert(
                    "",
                    "end",
                    iid=f"alert-{index}",
                    values=(
                        alert["severity"],
                        alert["organization_id"],
                        alert["type"],
                        alert["reference_id"],
                        alert["message"],
                    ),
                )
            for item in self.product_tree.get_children():
                self.product_tree.delete(item)
            for product in self.company.list_products():
                self.product_tree.insert(
                    "",
                    "end",
                    iid=product["product_id"],
                    values=(
                        product["product_id"],
                        product["organization_id"],
                        product["name"],
                        product["product_type"],
                        product["status"],
                        product.get("project_id") or "—",
                        product["version"],
                        product.get("stock_quantity", 0),
                        product.get("stock_reserved", 0),
                        product.get("stock_quantity", 0) - product.get("stock_reserved", 0),
                        product.get("recipe_version", 0),
                    ),
                )
            for item in self.production_recommendation_tree.get_children():
                self.production_recommendation_tree.delete(item)
            for recommendation in self.company.production_recommendations():
                self.production_recommendation_tree.insert(
                    "", "end", iid=recommendation["product_id"],
                    values=(
                        recommendation["product_name"],
                        recommendation["available_stock"],
                        recommendation["active_production_quantity"],
                        recommendation["reorder_point"],
                        recommendation["target_stock"],
                        recommendation["recommended_quantity"],
                        recommendation["actionable_quantity"],
                        recommendation["status"],
                    ),
                )
            for item in self.production_tree.get_children():
                self.production_tree.delete(item)
            for order in self.company.list_production_orders():
                self.production_tree.insert(
                    "",
                    "end",
                    iid=order["production_order_id"],
                    values=(
                        order["production_order_id"],
                        order["product_name"],
                        order["quantity"],
                        order["status"],
                        order["recipe_version"],
                        order.get("project_id") or "—",
                        order["created_at"],
                    ),
                )
            totals = report["totals"]
            self.summary_var.set(
                f"Czas symulacji: {report['simulation_time']} | Firmy: {totals['organizations']} "
                f"| Pracownicy: {totals['employees']} | Aktywni: {totals['active_employees']} "
                f"| Runtime gotowy: {totals['runtime_ready_employees']} "
                f"| Wakaty: {totals['vacancies']} | Projekty: {totals['projects']} "
                f"| Zadania: {totals['work_items']} "
                f"| Zamówienia: {totals.get('customer_orders', 0)} "
                f"| Dostępny stan produktów: {totals.get('finished_stock_available', 0)}"
            )
            self.status_var.set(
                "SANDBOX — dane lokalne | księgowanie wyłączone | uruchamianie agentów: tylko po weryfikacji"
            )
        except (SimulationError, IntegrityError, OSError, ValueError) as exc:
            messagebox.showerror("Błąd symulatora", str(exc), parent=self.window)

    def _selected_intercompany_order_id(self) -> str | None:
        selection = self.trade_order_tree.selection()
        return selection[0] if selection else None

    def _selected_intercompany_shipment_id(self) -> str | None:
        selection = self.trade_shipment_tree.selection()
        return selection[0] if selection else None

    def create_intercompany_order(self) -> None:
        product_id = self._selected_product_id()
        if not product_id:
            messagebox.showwarning("Wybór produktu", "Wybierz produkt dostawcy w zakładce Produkty i usługi.", parent=self.window)
            return
        product = self.company._get_product(product_id)
        if product["product_type"] != "PHYSICAL_PRODUCT" or product["status"] != "AVAILABLE":
            messagebox.showwarning("Produkt niedostępny", "Zamówienie międzyfirmowe wymaga dostępnego produktu fizycznego.", parent=self.window)
            return
        organizations = [
            row["organization_id"] for row in self.company.report()["organizations"]
            if row["organization_id"] != product["organization_id"]
            and row["organization_status"].upper() not in {"INACTIVE", "RETIRED"}
        ]
        if not organizations:
            messagebox.showwarning("Brak kupujących", "Nie ma drugiej aktywnej organizacji w sandboxie.", parent=self.window)
            return
        buyer_id = simpledialog.askstring(
            "Zamówienie międzyfirmowe",
            "ID firmy kupującej:\n" + ", ".join(organizations),
            parent=self.window,
        )
        if not buyer_id:
            return
        quantity = simpledialog.askinteger("Zamówienie międzyfirmowe", "Ilość:", minvalue=1, parent=self.window)
        if quantity is None:
            return
        try:
            order = self.trade.create_order(
                buyer_id.strip(), product["organization_id"], product_id, quantity,
            )
            self.refresh()
            messagebox.showinfo("Zamówienie utworzone", f"{order['order_id']} — oczekuje na decyzję dostawcy.", parent=self.window)
        except SimulationError as exc:
            messagebox.showerror("Nie utworzono zamówienia", str(exc), parent=self.window)

    def accept_intercompany_order(self) -> None:
        order_id = self._selected_intercompany_order_id()
        if not order_id:
            messagebox.showwarning("Wybór zamówienia", "Wybierz zamówienie międzyfirmowe.", parent=self.window)
            return
        try:
            order = self.trade.accept_order(order_id)
            self.refresh()
            messagebox.showinfo("Zamówienie zaakceptowane", f"Zarezerwowano {order['quantity']} sztuk.", parent=self.window)
        except SimulationError as exc:
            messagebox.showerror("Nie zaakceptowano zamówienia", str(exc), parent=self.window)

    def reject_intercompany_order(self) -> None:
        order_id = self._selected_intercompany_order_id()
        if not order_id:
            messagebox.showwarning("Wybór zamówienia", "Wybierz zamówienie międzyfirmowe.", parent=self.window)
            return
        reason = simpledialog.askstring("Odrzucenie zamówienia", "Powód odrzucenia:", parent=self.window)
        if not reason:
            return
        try:
            self.trade.reject_order(order_id, reason.strip())
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie odrzucono zamówienia", str(exc), parent=self.window)

    def create_intercompany_shipment(self) -> None:
        order_id = self._selected_intercompany_order_id()
        if not order_id:
            messagebox.showwarning("Wybór zamówienia", "Wybierz zaakceptowane zamówienie.", parent=self.window)
            return
        try:
            shipment = self.trade.create_shipment(order_id)
            self.refresh()
            messagebox.showinfo("Przesyłka przygotowana", shipment["shipment_id"], parent=self.window)
        except SimulationError as exc:
            messagebox.showerror("Nie utworzono przesyłki", str(exc), parent=self.window)

    def _select_freight_resources(self, title: str) -> tuple[str, str, str] | None:
        carriers = self.transport.list_carriers()
        carrier_id = self._choose_transport_record(
            title, "Wybierz przewoźnika:", carriers, "carrier_id", "name",
        )
        if not carrier_id:
            return None
        vehicles = self.transport.list_vehicles(carrier_id)
        vehicle_id = self._choose_transport_record(
            title, "Wybierz pojazd:", vehicles, "vehicle_id", "name",
        )
        if not vehicle_id:
            return None
        routes = self.transport.list_routes(carrier_id)
        route_id = self._choose_transport_record(
            title, "Wybierz trasę:", routes, "route_id", "name",
        )
        if not route_id:
            return None
        return carrier_id, vehicle_id, route_id

    def assign_intercompany_shipment_to_transport(self) -> None:
        shipment_id = self._selected_intercompany_shipment_id()
        if not shipment_id:
            messagebox.showwarning(
                "Wybór przesyłki", "Wybierz przygotowaną przesyłkę międzyfirmową.",
                parent=self.window,
            )
            return
        try:
            resources = self._select_freight_resources("Transport dostawy międzyfirmowej")
            if not resources:
                return
            carrier_id, vehicle_id, route_id = resources
            self.transport.create_intercompany_freight_shipment(
                shipment_id, carrier_id, vehicle_id, route_id,
            )
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie przypisano przewozu", str(exc), parent=self.window)

    def dispatch_intercompany_shipment(self) -> None:
        shipment_id = self._selected_intercompany_shipment_id()
        if not shipment_id:
            messagebox.showwarning("Wybór przesyłki", "Wybierz przesyłkę do wysłania.", parent=self.window)
            return
        note = simpledialog.askstring("Wysyłka", "Notatka transportowa (opcjonalnie):", parent=self.window) or ""
        try:
            self.trade.dispatch_shipment(shipment_id, note=note)
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie wysłano przesyłki", str(exc), parent=self.window)

    def deliver_intercompany_shipment(self) -> None:
        shipment_id = self._selected_intercompany_shipment_id()
        if not shipment_id:
            messagebox.showwarning("Wybór przesyłki", "Wybierz przesyłkę do potwierdzenia odbioru.", parent=self.window)
            return
        if not messagebox.askyesno("Potwierdzenie odbioru", "Potwierdzić odbiór? Stan dostawcy zostanie pomniejszony, a towar zapisany u kupującego.", parent=self.window):
            return
        note = simpledialog.askstring("Odbiór przesyłki", "Notatka odbioru (opcjonalnie):", parent=self.window) or ""
        try:
            self.trade.deliver_shipment(shipment_id, note=note)
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie potwierdzono odbioru", str(exc), parent=self.window)

    def show_intercompany_order_history(self) -> None:
        order_id = self._selected_intercompany_order_id()
        if not order_id:
            messagebox.showwarning("Wybór zamówienia", "Wybierz zamówienie międzyfirmowe.", parent=self.window)
            return
        order = next((item for item in self.trade.list_orders() if item["order_id"] == order_id), None)
        if order is None:
            return
        lines = [
            f"{item['at']} — {item['status']} — {item.get('actor_id', 'OWNER')}"
            + (f" — {item['reason']}" if item.get("reason") else "")
            for item in order.get("history", [])
        ]
        messagebox.showinfo("Historia zamówienia", "\n".join(lines) or "Brak historii.", parent=self.window)

    def show_intercompany_shipment_history(self) -> None:
        shipment_id = self._selected_intercompany_shipment_id()
        if not shipment_id:
            messagebox.showwarning("Wybór przesyłki", "Wybierz przesyłkę.", parent=self.window)
            return
        shipment = next((item for item in self.trade.list_shipments() if item["shipment_id"] == shipment_id), None)
        if shipment is None:
            return
        lines = [
            f"{item['at']} — {item['status']} — {item.get('actor_id', 'OWNER')}"
            + (f" — {item['note']}" if item.get("note") else "")
            for item in shipment.get("history", [])
        ]
        messagebox.showinfo("Historia przesyłki", "\n".join(lines) or "Brak historii.", parent=self.window)

    def cancel_intercompany_order(self) -> None:
        order_id = self._selected_intercompany_order_id()
        if not order_id:
            messagebox.showwarning("Wybór zamówienia", "Wybierz zamówienie międzyfirmowe.", parent=self.window)
            return
        reason = simpledialog.askstring("Anulowanie zamówienia", "Powód anulowania:", parent=self.window)
        if not reason:
            return
        try:
            self.trade.cancel_order(order_id, reason.strip())
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie anulowano zamówienia", str(exc), parent=self.window)

    def _selected_intercompany_return_id(self) -> str | None:
        selection = self.trade_return_tree.selection()
        return selection[0] if selection else None

    def _selected_intercompany_return_shipment_id(self) -> str | None:
        selection = self.trade_return_shipment_tree.selection()
        return selection[0] if selection else None

    def create_intercompany_return(self) -> None:
        order_id = self._selected_intercompany_order_id()
        if not order_id:
            messagebox.showwarning("Wybór zamówienia", "Wybierz dostarczone zamówienie w zakładce Handel międzyfirmowy.", parent=self.window)
            return
        quantity = simpledialog.askinteger("Zgłoszenie zwrotu", "Zwracana ilość:", minvalue=1, parent=self.window)
        if quantity is None:
            return
        reason = simpledialog.askstring("Zgłoszenie zwrotu", "Przyczyna zwrotu:", parent=self.window)
        if not reason:
            return
        try:
            item = self.trade.create_return(order_id, quantity, reason.strip())
            self.refresh()
            messagebox.showinfo("Zwrot zgłoszony", f"{item['return_id']} — oczekuje na decyzję dostawcy.", parent=self.window)
        except SimulationError as exc:
            messagebox.showerror("Nie zgłoszono zwrotu", str(exc), parent=self.window)

    def accept_intercompany_return(self) -> None:
        return_id = self._selected_intercompany_return_id()
        if not return_id:
            messagebox.showwarning("Wybór zwrotu", "Wybierz zgłoszenie zwrotu.", parent=self.window)
            return
        try:
            self.trade.decide_return(return_id, True)
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie zaakceptowano zwrotu", str(exc), parent=self.window)

    def reject_intercompany_return(self) -> None:
        return_id = self._selected_intercompany_return_id()
        if not return_id:
            messagebox.showwarning("Wybór zwrotu", "Wybierz zgłoszenie zwrotu.", parent=self.window)
            return
        reason = simpledialog.askstring("Odrzucenie zwrotu", "Powód odrzucenia:", parent=self.window)
        if not reason:
            return
        try:
            self.trade.decide_return(return_id, False, reason.strip())
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie odrzucono zwrotu", str(exc), parent=self.window)

    def create_intercompany_return_shipment(self) -> None:
        return_id = self._selected_intercompany_return_id()
        if not return_id:
            messagebox.showwarning("Wybór zwrotu", "Wybierz zaakceptowany zwrot.", parent=self.window)
            return
        try:
            self.trade.create_return_shipment(return_id)
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie przygotowano przesyłki zwrotnej", str(exc), parent=self.window)

    def assign_intercompany_return_to_transport(self) -> None:
        shipment_id = self._selected_intercompany_return_shipment_id()
        if not shipment_id:
            messagebox.showwarning(
                "Wybór przesyłki", "Wybierz przygotowaną przesyłkę zwrotną.",
                parent=self.window,
            )
            return
        try:
            resources = self._select_freight_resources("Transport zwrotu międzyfirmowego")
            if not resources:
                return
            carrier_id, vehicle_id, route_id = resources
            self.transport.create_intercompany_return_freight_shipment(
                shipment_id, carrier_id, vehicle_id, route_id,
            )
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie przypisano przewozu zwrotnego", str(exc), parent=self.window)

    def dispatch_intercompany_return_shipment(self) -> None:
        shipment_id = self._selected_intercompany_return_shipment_id()
        if not shipment_id:
            messagebox.showwarning("Wybór przesyłki", "Wybierz przesyłkę zwrotną.", parent=self.window)
            return
        note = simpledialog.askstring("Wysyłka zwrotu", "Notatka transportowa (opcjonalnie):", parent=self.window) or ""
        try:
            self.trade.dispatch_return_shipment(shipment_id, note=note)
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie wysłano zwrotu", str(exc), parent=self.window)

    def deliver_intercompany_return_shipment(self) -> None:
        shipment_id = self._selected_intercompany_return_shipment_id()
        if not shipment_id:
            messagebox.showwarning("Wybór przesyłki", "Wybierz przesyłkę zwrotną.", parent=self.window)
            return
        if not messagebox.askyesno("Potwierdzenie zwrotu", "Potwierdzić odbiór zwrotu przez dostawcę? Stan dostawcy wzrośnie, a ilość netto kupującego zostanie zmniejszona.", parent=self.window):
            return
        note = simpledialog.askstring("Odbiór zwrotu", "Notatka odbioru (opcjonalnie):", parent=self.window) or ""
        try:
            self.trade.deliver_return_shipment(shipment_id, note=note)
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie potwierdzono odbioru zwrotu", str(exc), parent=self.window)

    def _selected_warehouse_id(self) -> str | None:
        selection = self.warehouse_tree.selection()
        return selection[0] if selection else None

    def _selected_warehouse_transfer_id(self) -> str | None:
        selection = self.warehouse_transfer_tree.selection()
        return selection[0] if selection else None

    def create_warehouse(self) -> None:
        organizations = [row["organization_id"] for row in self.company.report()["organizations"]]
        if not organizations:
            messagebox.showwarning("Brak firm", "Nie znaleziono organizacji w sandboxie.", parent=self.window)
            return
        organization_id = simpledialog.askstring("Nowy magazyn", "ID organizacji:\n" + ", ".join(organizations), parent=self.window)
        if not organization_id:
            return
        name = simpledialog.askstring("Nowy magazyn", "Nazwa magazynu:", parent=self.window)
        if not name:
            return
        location = simpledialog.askstring("Nowy magazyn", "Lokalizacja:", parent=self.window)
        if not location:
            return
        try:
            self.logistics.create_warehouse(organization_id.strip(), name.strip(), location.strip())
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie utworzono magazynu", str(exc), parent=self.window)

    def initialize_warehouse_stock(self) -> None:
        warehouse_id = self._selected_warehouse_id()
        product_id = self._selected_product_id()
        if not warehouse_id or not product_id:
            messagebox.showwarning("Wybór", "Wybierz magazyn oraz produkt fizyczny w zakładce Produkty i usługi.", parent=self.window)
            return
        quantity = simpledialog.askinteger("Przydzielenie stanu", "Ilość do przydzielenia z nieprzypisanego stanu:", minvalue=1, parent=self.window)
        if quantity is None:
            return
        try:
            self.logistics.initialize_stock(warehouse_id, product_id, quantity)
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie przydzielono stanu", str(exc), parent=self.window)

    def create_warehouse_transfer(self) -> None:
        source_id = self._selected_warehouse_id()
        if not source_id:
            messagebox.showwarning("Magazyn źródłowy", "Wybierz magazyn źródłowy.", parent=self.window)
            return
        warehouses = [item for item in self.logistics.list_warehouses() if item["warehouse_id"] != source_id]
        if not warehouses:
            messagebox.showwarning("Brak magazynu docelowego", "Utwórz drugi magazyn tej samej firmy.", parent=self.window)
            return
        destination_id = simpledialog.askstring(
            "Przesunięcie magazynowe",
            "ID magazynu docelowego:\n" + "\n".join(f'{item["warehouse_id"]} — {item["name"]}' for item in warehouses),
            parent=self.window,
        )
        if not destination_id:
            return
        product_id = simpledialog.askstring("Przesunięcie magazynowe", "ID produktu:", parent=self.window)
        if not product_id:
            return
        quantity = simpledialog.askinteger("Przesunięcie magazynowe", "Ilość:", minvalue=1, parent=self.window)
        if quantity is None:
            return
        reason = simpledialog.askstring("Przesunięcie magazynowe", "Powód:", parent=self.window)
        if not reason:
            return
        try:
            self.logistics.create_transfer(source_id, destination_id.strip(), product_id.strip(), quantity, reason=reason.strip())
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie utworzono przesunięcia", str(exc), parent=self.window)

    def dispatch_warehouse_transfer(self) -> None:
        transfer_id = self._selected_warehouse_transfer_id()
        if not transfer_id:
            messagebox.showwarning("Wybór przesunięcia", "Wybierz przesunięcie.", parent=self.window)
            return
        try:
            self.logistics.dispatch_transfer(transfer_id)
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie wysłano przesunięcia", str(exc), parent=self.window)

    def receive_warehouse_transfer(self) -> None:
        transfer_id = self._selected_warehouse_transfer_id()
        if not transfer_id:
            messagebox.showwarning("Wybór przesunięcia", "Wybierz przesunięcie.", parent=self.window)
            return
        if not messagebox.askyesno("Przyjęcie przesunięcia", "Potwierdzić przyjęcie towaru do magazynu docelowego?", parent=self.window):
            return
        try:
            self.logistics.receive_transfer(transfer_id)
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie przyjęto przesunięcia", str(exc), parent=self.window)

    def cancel_warehouse_transfer(self) -> None:
        transfer_id = self._selected_warehouse_transfer_id()
        if not transfer_id:
            messagebox.showwarning("Wybór przesunięcia", "Wybierz przesunięcie.", parent=self.window)
            return
        reason = simpledialog.askstring("Anulowanie przesunięcia", "Powód anulowania:", parent=self.window)
        if not reason:
            return
        try:
            self.logistics.cancel_transfer(transfer_id, reason.strip())
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie anulowano przesunięcia", str(exc), parent=self.window)

    def _selected_transport_shipment_id(self) -> str | None:
        selection = self.transport_shipment_tree.selection()
        return selection[0] if selection else None

    def _selected_transport_claim_id(self) -> str | None:
        selection = self.transport_claim_tree.selection()
        return selection[0] if selection else None

    def _choose_transport_record(self, title: str, prompt: str, items: list[dict], id_key: str, label_key: str) -> str | None:
        if not items:
            messagebox.showwarning(title, "Brak dostępnych pozycji. Najpierw utwórz wymagany rekord.", parent=self.window)
            return None
        choices = "\n".join(
            f'{item[id_key]} — {item.get(label_key, item[id_key])}'
            for item in items
        )
        value = simpledialog.askstring(title, f"{prompt}\n{choices}", parent=self.window)
        return value.strip() if value and value.strip() else None

    def create_transport_carrier(self) -> None:
        organizations = self.company.report()["organizations"]
        organization_id = self._choose_transport_record(
            "Nowy przewoźnik", "Wybierz ID organizacji:", organizations,
            "organization_id", "name",
        )
        if not organization_id:
            return
        name = simpledialog.askstring("Nowy przewoźnik", "Nazwa przewoźnika:", parent=self.window)
        if not name:
            return
        contact = simpledialog.askstring("Nowy przewoźnik", "Kontakt (opcjonalnie):", parent=self.window) or ""
        try:
            self.transport.create_carrier(organization_id, name, contact=contact)
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie utworzono przewoźnika", str(exc), parent=self.window)

    def create_transport_vehicle(self) -> None:
        carriers = self.transport.list_carriers()
        carrier_id = self._choose_transport_record(
            "Nowy pojazd", "Wybierz przewoźnika:", carriers, "carrier_id", "name",
        )
        if not carrier_id:
            return
        name = simpledialog.askstring("Nowy pojazd", "Nazwa pojazdu:", parent=self.window)
        vehicle_type = simpledialog.askstring("Nowy pojazd", "Typ pojazdu (np. TRUCK, VAN):", parent=self.window)
        capacity = simpledialog.askinteger("Nowy pojazd", "Ładowność w jednostkach:", minvalue=1, parent=self.window)
        if not name or not vehicle_type or capacity is None:
            return
        registration = simpledialog.askstring("Nowy pojazd", "Numer rejestracyjny (opcjonalnie):", parent=self.window) or ""
        try:
            self.transport.create_vehicle(
                carrier_id, name, vehicle_type, capacity, registration=registration,
            )
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie utworzono pojazdu", str(exc), parent=self.window)

    def create_transport_route(self) -> None:
        carriers = self.transport.list_carriers()
        carrier_id = self._choose_transport_record(
            "Nowa trasa", "Wybierz przewoźnika:", carriers, "carrier_id", "name",
        )
        if not carrier_id:
            return
        origin = simpledialog.askstring("Nowa trasa", "Punkt początkowy:", parent=self.window)
        destination = simpledialog.askstring("Nowa trasa", "Punkt docelowy:", parent=self.window)
        distance = simpledialog.askfloat("Nowa trasa", "Odległość w kilometrach:", minvalue=0.01, parent=self.window)
        hours = simpledialog.askfloat("Nowa trasa", "Szacowany czas przejazdu w godzinach:", minvalue=0.01, parent=self.window)
        if not origin or not destination or distance is None or hours is None:
            return
        try:
            self.transport.create_route(
                carrier_id, origin, destination, distance, hours,
            )
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie utworzono trasy", str(exc), parent=self.window)

    def assign_transfer_to_transport(self) -> None:
        transfer_id = self._selected_warehouse_transfer_id()
        if not transfer_id:
            messagebox.showwarning(
                "Wybór przesunięcia",
                "Wybierz przygotowane przesunięcie w zakładce Magazyny i logistyka.",
                parent=self.window,
            )
            return
        transfer = self.logistics._transfer(transfer_id)
        if transfer["status"] != "PREPARING":
            messagebox.showwarning("Przesunięcie", "Można przypisać tylko przesunięcie w statusie PREPARING.", parent=self.window)
            return
        carriers = self.transport.list_carriers()
        carrier_id = self._choose_transport_record(
            "Transport przesunięcia", "Wybierz przewoźnika:", carriers,
            "carrier_id", "name",
        )
        if not carrier_id:
            return
        vehicles = self.transport.list_vehicles(carrier_id)
        vehicle_id = self._choose_transport_record(
            "Transport przesunięcia", "Wybierz pojazd:", vehicles,
            "vehicle_id", "name",
        )
        if not vehicle_id:
            return
        routes = self.transport.list_routes(carrier_id)
        route_id = self._choose_transport_record(
            "Transport przesunięcia", "Wybierz trasę:", routes,
            "route_id", "name",
        )
        if not route_id:
            return
        try:
            self.transport.create_warehouse_transfer_shipment(
                transfer_id, carrier_id, vehicle_id, route_id,
            )
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie przypisano transportu", str(exc), parent=self.window)

    def dispatch_freight_shipment(self) -> None:
        shipment_id = self._selected_transport_shipment_id()
        if not shipment_id:
            messagebox.showwarning("Wybór przesyłki", "Wybierz przesyłkę.", parent=self.window)
            return
        try:
            self.transport.dispatch_shipment(shipment_id, note="Dispatch from company simulator GUI.")
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie wysłano przesyłki", str(exc), parent=self.window)

    def delay_freight_shipment(self) -> None:
        shipment_id = self._selected_transport_shipment_id()
        if not shipment_id:
            messagebox.showwarning("Wybór przesyłki", "Wybierz przesyłkę.", parent=self.window)
            return
        hours = simpledialog.askfloat("Opóźnienie transportu", "Dodatkowe godziny:", minvalue=0.01, parent=self.window)
        if hours is None:
            return
        note = simpledialog.askstring("Opóźnienie transportu", "Powód opóźnienia:", parent=self.window)
        if not note:
            return
        try:
            self.transport.delay_shipment(shipment_id, hours, note=note.strip())
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie zarejestrowano opóźnienia", str(exc), parent=self.window)

    def report_freight_incident(self) -> None:
        shipment_id = self._selected_transport_shipment_id()
        if not shipment_id:
            messagebox.showwarning("Wybór przesyłki", "Wybierz przesyłkę.", parent=self.window)
            return
        damaged = simpledialog.askinteger("Incydent transportowy", "Liczba uszkodzonych sztuk:", minvalue=0, parent=self.window)
        lost = simpledialog.askinteger("Incydent transportowy", "Liczba utraconych sztuk:", minvalue=0, parent=self.window)
        if damaged is None or lost is None:
            return
        note = simpledialog.askstring("Incydent transportowy", "Opis incydentu:", parent=self.window)
        if not note:
            return
        try:
            self.transport.report_incident(
                shipment_id, damaged_quantity=damaged, lost_quantity=lost, note=note.strip(),
            )
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie zarejestrowano incydentu", str(exc), parent=self.window)

    def arrive_freight_shipment(self) -> None:
        shipment_id = self._selected_transport_shipment_id()
        if not shipment_id:
            messagebox.showwarning("Wybór przesyłki", "Wybierz przesyłkę.", parent=self.window)
            return
        if not messagebox.askyesno("Przyjazd pojazdu", "Potwierdzić przyjazd? Operacja wymaga osiągnięcia ETA.", parent=self.window):
            return
        try:
            shipment = self.transport.arrive_shipment(shipment_id, note="Arrival confirmed in GUI.")
            if shipment["status"] == "DELIVERED_WITH_ISSUE" and messagebox.askyesno(
                "Incydent dostawy", "Otworzyć reklamację dla uszkodzonego lub utraconego ładunku?",
                parent=self.window,
            ):
                self.transport.create_claim(
                    shipment_id, "Reklamacja po dostawie z uszkodzeniem lub utratą ładunku.",
                )
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie potwierdzono przyjazdu", str(exc), parent=self.window)

    def create_transport_claim(self) -> None:
        shipment_id = self._selected_transport_shipment_id()
        if not shipment_id:
            messagebox.showwarning("Wybór przesyłki", "Wybierz przesyłkę.", parent=self.window)
            return
        description = simpledialog.askstring("Nowa reklamacja", "Opis reklamacji:", parent=self.window)
        if not description:
            return
        try:
            self.transport.create_claim(shipment_id, description.strip())
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie utworzono reklamacji", str(exc), parent=self.window)

    def decide_transport_claim(self) -> None:
        claim_id = self._selected_transport_claim_id()
        if not claim_id:
            messagebox.showwarning("Wybór reklamacji", "Wybierz reklamację.", parent=self.window)
            return
        accepted = messagebox.askyesno(
            "Decyzja reklamacyjna", "Zaakceptować reklamację? Wybierz Nie, aby ją odrzucić.",
            parent=self.window,
        )
        note = simpledialog.askstring("Decyzja reklamacyjna", "Uzasadnienie decyzji:", parent=self.window)
        if not note:
            return
        try:
            self.transport.decide_claim(claim_id, accepted, note.strip())
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie zapisano decyzji reklamacyjnej", str(exc), parent=self.window)

    def _selected_customer_order_id(self) -> str | None:
        selection = self.customer_tree.selection()
        return selection[0] if selection else None

    def create_customer_order(self) -> None:
        product_id = self._selected_product_id()
        if not product_id:
            messagebox.showwarning(
                "Wybór produktu",
                "Najpierw wybierz produkt fizyczny w zakładce Produkty i usługi.",
                parent=self.window,
            )
            return
        product = self.company._get_product(product_id)
        if product["product_type"] != "PHYSICAL_PRODUCT" or product["status"] != "AVAILABLE":
            messagebox.showwarning(
                "Produkt niedostępny",
                "Zamówienia można tworzyć wyłącznie dla produktów fizycznych ze statusem AVAILABLE.",
                parent=self.window,
            )
            return
        buyer = simpledialog.askstring("Nowe zamówienie", "Nazwa klienta:", parent=self.window)
        if not buyer:
            return
        quantity = simpledialog.askinteger(
            "Nowe zamówienie", "Zamawiana ilość:", minvalue=1, parent=self.window,
        )
        if quantity is None:
            return
        due_at = simpledialog.askstring(
            "Nowe zamówienie",
            "Termin UTC w formacie ISO-8601 (opcjonalnie):",
            parent=self.window,
        ) or ""
        try:
            order = self.company.create_customer_order(
                product["organization_id"], product_id, quantity, buyer.strip(),
                due_at=due_at.strip() or None,
            )
            self.refresh()
            messagebox.showinfo(
                "Zamówienie utworzone",
                f"{order['order_id']} — REQUESTED. Stan magazynowy nie został jeszcze zarezerwowany.",
                parent=self.window,
            )
        except SimulationError as exc:
            messagebox.showerror("Nie utworzono zamówienia", str(exc), parent=self.window)

    def accept_customer_order(self) -> None:
        order_id = self._selected_customer_order_id()
        if not order_id:
            messagebox.showwarning("Wybór zamówienia", "Najpierw wybierz zamówienie.", parent=self.window)
            return
        try:
            order = self.company.accept_customer_order(order_id)
            self.refresh()
            messagebox.showinfo(
                "Zamówienie zaakceptowane",
                f"{order_id}: zarezerwowano {order['quantity']} szt.",
                parent=self.window,
            )
        except SimulationError as exc:
            messagebox.showerror("Nie zaakceptowano zamówienia", str(exc), parent=self.window)

    def deliver_customer_order(self) -> None:
        order_id = self._selected_customer_order_id()
        if not order_id:
            messagebox.showwarning("Wybór zamówienia", "Najpierw wybierz zamówienie.", parent=self.window)
            return
        if not messagebox.askyesno(
            "Potwierdź dostawę",
            "Oznaczyć zamówienie jako dostarczone? Stan magazynowy zostanie pomniejszony.",
            parent=self.window,
        ):
            return
        note = simpledialog.askstring("Dostawa", "Notatka dostawy (opcjonalnie):", parent=self.window) or ""
        try:
            self.company.deliver_customer_order(order_id, delivery_note=note)
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie zrealizowano dostawy", str(exc), parent=self.window)

    def cancel_customer_order(self) -> None:
        order_id = self._selected_customer_order_id()
        if not order_id:
            messagebox.showwarning("Wybór zamówienia", "Najpierw wybierz zamówienie.", parent=self.window)
            return
        reason = simpledialog.askstring(
            "Anulowanie zamówienia", "Powód anulowania:", parent=self.window,
        )
        if not reason:
            return
        try:
            self.company.cancel_customer_order(order_id, reason.strip())
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie anulowano zamówienia", str(exc), parent=self.window)

    def _selected_production_order_id(self) -> str | None:
        selection = self.production_tree.selection()
        return selection[0] if selection else None

    def _selected_recommendation_product_id(self) -> str | None:
        selection = self.production_recommendation_tree.selection()
        return selection[0] if selection else None

    def set_product_reorder_policy(self) -> None:
        product_id = self._selected_product_id()
        if not product_id:
            messagebox.showwarning(
                "Wybór produktu", "Wybierz produkt w zakładce Produkty i usługi.",
                parent=self.window,
            )
            return
        product = self.company._get_product(product_id)
        if product["product_type"] != "PHYSICAL_PRODUCT":
            messagebox.showwarning(
                "Polityka zapasu niedostępna",
                "Politykę uzupełniania można ustawić tylko dla produktów fizycznych.",
                parent=self.window,
            )
            return
        reorder_point = simpledialog.askinteger(
            "Polityka zapasu", "Próg ponownego uzupełnienia:",
            minvalue=0, parent=self.window,
        )
        if reorder_point is None:
            return
        target_stock = simpledialog.askinteger(
            "Polityka zapasu", "Docelowy stan magazynowy:",
            minvalue=reorder_point + 1, parent=self.window,
        )
        if target_stock is None:
            return
        try:
            self.company.set_product_reorder_policy(
                product_id, reorder_point, target_stock,
            )
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie zapisano polityki zapasu", str(exc), parent=self.window)

    def create_recommended_production_order(self) -> None:
        product_id = self._selected_recommendation_product_id()
        if not product_id:
            messagebox.showwarning(
                "Wybór rekomendacji", "Wybierz produkt z tabeli rekomendacji.",
                parent=self.window,
            )
            return
        try:
            recommendation = next(
                item for item in self.company.production_recommendations()
                if item["product_id"] == product_id
            )
            order = self.company.create_recommended_production_order(product_id)
            self.refresh()
            messagebox.showinfo(
                "Zlecenie utworzone",
                f"Utworzono zlecenie na {order['quantity']} szt. produktu "
                f"{order['product_name']}. Zalecana ilość dla pełnego celu: "
                f"{recommendation['recommended_quantity']} szt. "
                "Zlecenie wymaga osobnego rozpoczęcia.",
                parent=self.window,
            )
        except (SimulationError, StopIteration) as exc:
            messagebox.showerror("Nie utworzono zlecenia", str(exc), parent=self.window)

    def set_product_recipe(self) -> None:
        product_id = self._selected_product_id()
        if not product_id:
            messagebox.showwarning("Wybór produktu", "Najpierw wybierz produkt fizyczny.", parent=self.window)
            return
        product = self.company._get_product(product_id)
        if product["product_type"] != "PHYSICAL_PRODUCT":
            messagebox.showwarning(
                "Receptura niedostępna",
                "Receptury materiałowe są obecnie dostępne wyłącznie dla produktów fizycznych.",
                parent=self.window,
            )
            return
        resources = self.company.list_resources(product["organization_id"])
        if not resources:
            messagebox.showwarning("Brak zasobów", "Najpierw zarejestruj zasoby firmy.", parent=self.window)
            return
        existing = self.company.get_product_recipe(product_id)
        components = list(existing["components"]) if existing else []
        while True:
            choices = "\n".join(
                f"{item['resource_id']} — {item['name']} ({item['available']} {item['unit']} dostępne)"
                for item in resources
            )
            resource_id = simpledialog.askstring(
                "Receptura produktu",
                "Podaj ID zasobu, który ma wejść do jednej sztuki produktu:\n" + choices,
                parent=self.window,
            )
            if not resource_id:
                break
            quantity = simpledialog.askinteger(
                "Receptura produktu",
                "Ilość tego zasobu na jedną sztukę produktu:",
                minvalue=1,
                parent=self.window,
            )
            if quantity is None:
                break
            components = [
                item for item in components
                if item["resource_id"] != resource_id.strip()
            ]
            components.append({
                "resource_id": resource_id.strip(),
                "quantity_per_unit": quantity,
            })
            if not messagebox.askyesno(
                "Receptura produktu",
                "Dodać kolejny składnik?",
                parent=self.window,
            ):
                break
        if not components:
            return
        try:
            recipe = self.company.set_product_recipe(product_id, components)
            self.refresh()
            messagebox.showinfo(
                "Receptura zapisana",
                f"Zapisano wersję receptury {recipe['version']} z {len(recipe['components'])} składnikami.",
                parent=self.window,
            )
        except SimulationError as exc:
            messagebox.showerror("Nie zapisano receptury", str(exc), parent=self.window)

    def create_production_order(self) -> None:
        product_id = self._selected_product_id()
        if not product_id:
            messagebox.showwarning("Wybór produktu", "Wybierz produkt, który chcesz wytworzyć.", parent=self.window)
            return
        quantity = simpledialog.askinteger(
            "Nowe zlecenie produkcyjne",
            "Ile sztuk wyprodukować?",
            minvalue=1,
            parent=self.window,
        )
        if quantity is None:
            return
        project_id = simpledialog.askstring(
            "Nowe zlecenie produkcyjne",
            "ID aktywnego projektu (opcjonalnie):",
            parent=self.window,
        ) or ""
        reason = simpledialog.askstring(
            "Nowe zlecenie produkcyjne",
            "Cel / uwagi do produkcji:",
            parent=self.window,
        ) or ""
        try:
            order = self.company.create_production_order(
                product_id,
                quantity,
                project_id=project_id.strip() or None,
                reason=reason,
            )
            self.refresh()
            messagebox.showinfo(
                "Zlecenie utworzone",
                f"{order['production_order_id']} — zarezerwowano wszystkie materiały.",
                parent=self.window,
            )
        except SimulationError as exc:
            messagebox.showerror("Nie utworzono zlecenia", str(exc), parent=self.window)

    def start_production_order(self) -> None:
        order_id = self._selected_production_order_id()
        if not order_id:
            messagebox.showwarning("Wybór zlecenia", "Najpierw wybierz zlecenie produkcyjne.", parent=self.window)
            return
        try:
            self.company.start_production_order(order_id)
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie rozpoczęto produkcji", str(exc), parent=self.window)

    def complete_production_order(self) -> None:
        order_id = self._selected_production_order_id()
        if not order_id:
            messagebox.showwarning("Wybór zlecenia", "Najpierw wybierz zlecenie produkcyjne.", parent=self.window)
            return
        if not messagebox.askyesno(
            "Przyjęcie produkcji",
            "Potwierdź ukończenie. Materiały zostaną zużyte, a ilość gotowego produktu zwiększona.",
            parent=self.window,
        ):
            return
        note = simpledialog.askstring(
            "Przyjęcie produkcji",
            "Notatka z kontroli jakości (opcjonalnie):",
            parent=self.window,
        ) or ""
        warehouse_state = self.logistics._state()
        organization_id = self.company._get_production_order(order_id)["organization_id"]
        warehouses = [
            item for item in warehouse_state["warehouses"].values()
            if item["organization_id"] == organization_id and item["status"] == "ACTIVE"
        ]
        warehouse_id = None
        if warehouses:
            choices = "\n".join(f"{item['name']} — {item['warehouse_id']}" for item in warehouses)
            warehouse_id = simpledialog.askstring(
                "Magazyn docelowy",
                "Wpisz ID magazynu. Puste pole wybierze pierwszy utworzony magazyn.\n\n" + choices,
                parent=self.window,
            )
            if warehouse_id is None:
                return
            warehouse_id = warehouse_id.strip() or None
        try:
            completed = self.company.complete_production_order(
                order_id,
                result_note=note,
                warehouse_id=warehouse_id,
            )
            self.refresh()
            if completed.get("warehouse_id"):
                messagebox.showinfo(
                    "Przyjęto produkcję",
                    f"Gotowy produkt przyjęto do magazynu: {completed['warehouse_id']}",
                    parent=self.window,
                )
        except SimulationError as exc:
            messagebox.showerror("Nie ukończono produkcji", str(exc), parent=self.window)

    def cancel_production_order(self) -> None:
        order_id = self._selected_production_order_id()
        if not order_id:
            messagebox.showwarning("Wybór zlecenia", "Najpierw wybierz zlecenie produkcyjne.", parent=self.window)
            return
        reason = simpledialog.askstring(
            "Anulowanie produkcji",
            "Powód anulowania:",
            parent=self.window,
        )
        if not reason:
            return
        try:
            self.company.cancel_production_order(order_id, reason)
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie anulowano produkcji", str(exc), parent=self.window)

    def _selected_product_id(self) -> str | None:
        selection = self.product_tree.selection()
        return selection[0] if selection else None

    def create_product(self) -> None:
        organization_ids = [
            row["organization_id"] for row in self.company.report()["organizations"]
        ]
        organization_id = simpledialog.askstring(
            "Nowy produkt lub usługa",
            "ID organizacji:\n" + ", ".join(organization_ids),
            parent=self.window,
        )
        if not organization_id:
            return
        name = simpledialog.askstring("Nowy produkt lub usługa", "Nazwa:", parent=self.window)
        if not name:
            return
        product_type = simpledialog.askstring(
            "Nowy produkt lub usługa",
            "Typ: DIGITAL_PRODUCT, PHYSICAL_PRODUCT, SERVICE",
            initialvalue="SERVICE",
            parent=self.window,
        )
        if not product_type:
            return
        description = simpledialog.askstring(
            "Nowy produkt lub usługa",
            "Opis i przeznaczenie:",
            parent=self.window,
        )
        if not description:
            return
        project_id = simpledialog.askstring(
            "Nowy produkt lub usługa",
            "ID projektu (opcjonalnie):",
            parent=self.window,
        ) or ""
        try:
            product = self.company.create_product(
                organization_id.strip(),
                name.strip(),
                product_type.strip().upper(),
                description.strip(),
                project_id=project_id.strip() or None,
            )
            self.refresh()
            messagebox.showinfo(
                "Produkt zarejestrowany",
                f"{product['product_id']} — status IDEA.",
                parent=self.window,
            )
        except SimulationError as exc:
            messagebox.showerror("Nie utworzono produktu", str(exc), parent=self.window)

    def change_product_status(self) -> None:
        product_id = self._selected_product_id()
        if not product_id:
            messagebox.showwarning("Wybór produktu", "Najpierw wybierz produkt lub usługę.", parent=self.window)
            return
        product = self.company._get_product(product_id)
        allowed = sorted(self.company.PRODUCT_TRANSITIONS[product["status"]])
        if not allowed:
            messagebox.showinfo("Produkt zamknięty", "Ten produkt ma status końcowy.", parent=self.window)
            return
        status = simpledialog.askstring(
            "Status produktu",
            "Dozwolone: " + ", ".join(allowed) + "\nNowy status:",
            parent=self.window,
        )
        if not status:
            return
        release_note = ""
        if status.strip().upper() == "AVAILABLE":
            release_note = simpledialog.askstring(
                "Nota wydania",
                "Opisz testy i gotowość produktu (minimum 12 znaków):",
                parent=self.window,
            ) or ""
        try:
            self.company.change_product_status(
                product_id,
                status.strip().upper(),
                release_note=release_note,
            )
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie zmieniono statusu produktu", str(exc), parent=self.window)

    def _selected_resource_id(self) -> str | None:
        selection = self.resource_tree.selection()
        return selection[0] if selection else None

    def _selected_reservation_id(self) -> str | None:
        selection = self.reservation_tree.selection()
        return selection[0] if selection else None

    def create_resource(self) -> None:
        organization_ids = [
            row["organization_id"] for row in self.company.report()["organizations"]
        ]
        organization_id = simpledialog.askstring(
            "Nowy zasób",
            "ID organizacji:\n" + ", ".join(organization_ids),
            parent=self.window,
        )
        if not organization_id:
            return
        name = simpledialog.askstring("Nowy zasób", "Nazwa zasobu:", parent=self.window)
        if not name:
            return
        category = simpledialog.askstring(
            "Nowy zasób",
            "Kategoria: HARDWARE, SOFTWARE_LICENSE, MATERIAL, FACILITY, OTHER",
            initialvalue="OTHER",
            parent=self.window,
        )
        if not category:
            return
        unit = simpledialog.askstring(
            "Nowy zasób",
            "Jednostka ilości (np. szt., licencje, GB):",
            initialvalue="pcs",
            parent=self.window,
        )
        if not unit:
            return
        quantity = simpledialog.askinteger(
            "Nowy zasób", "Ilość początkowa:", initialvalue=0, minvalue=0, parent=self.window
        )
        if quantity is None:
            return
        reorder_level = simpledialog.askinteger(
            "Nowy zasób", "Próg uzupełnienia:", initialvalue=0, minvalue=0, parent=self.window
        )
        if reorder_level is None:
            return
        description = simpledialog.askstring("Nowy zasób", "Opis (opcjonalnie):", parent=self.window) or ""
        try:
            self.company.create_resource(
                organization_id.strip(), name.strip(), category.strip().upper(), unit.strip(),
                quantity=quantity, reorder_level=reorder_level, description=description,
            )
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie utworzono zasobu", str(exc), parent=self.window)

    def adjust_resource_stock(self) -> None:
        resource_id = self._selected_resource_id()
        if not resource_id:
            messagebox.showwarning("Wybór zasobu", "Najpierw wybierz zasób.", parent=self.window)
            return
        delta = simpledialog.askinteger(
            "Korekta stanu",
            "Zmiana ilości (dodatnia = przyjęcie, ujemna = korekta rozchodu):",
            parent=self.window,
        )
        if delta is None:
            return
        reason = simpledialog.askstring("Korekta stanu", "Uzasadnienie:", parent=self.window)
        if not reason:
            return
        try:
            self.company.adjust_resource_stock(resource_id, delta, reason)
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie zmieniono stanu", str(exc), parent=self.window)

    def reserve_resource(self) -> None:
        resource_id = self._selected_resource_id()
        if not resource_id:
            messagebox.showwarning("Wybór zasobu", "Najpierw wybierz zasób.", parent=self.window)
            return
        quantity = simpledialog.askinteger(
            "Rezerwacja zasobu", "Ilość do rezerwacji:", minvalue=1, parent=self.window
        )
        if quantity is None:
            return
        project_id = simpledialog.askstring(
            "Rezerwacja zasobu",
            "ID projektu (opcjonalnie, puste = rezerwacja ogólna):",
            parent=self.window,
        ) or ""
        reason = simpledialog.askstring("Rezerwacja zasobu", "Cel rezerwacji:", parent=self.window) or ""
        try:
            reservation = self.company.reserve_resource(
                resource_id, quantity, project_id=project_id.strip() or None, reason=reason,
            )
            self.refresh()
            messagebox.showinfo(
                "Zasób zarezerwowany",
                f"Rezerwacja: {reservation['reservation_id']}",
                parent=self.window,
            )
        except SimulationError as exc:
            messagebox.showerror("Nie zarezerwowano zasobu", str(exc), parent=self.window)

    def release_resource(self) -> None:
        reservation_id = self._selected_reservation_id()
        if not reservation_id:
            messagebox.showwarning("Wybór rezerwacji", "Najpierw wybierz rezerwację.", parent=self.window)
            return
        quantity = simpledialog.askinteger(
            "Zwolnij rezerwację",
            "Ilość do zwolnienia (wpisz 0, aby zwolnić całość):",
            minvalue=0,
            parent=self.window,
        )
        if quantity is None:
            return
        try:
            self.company.release_resource_reservation(
                reservation_id,
                None if quantity == 0 else quantity,
                reason="Released from company simulator window.",
            )
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie zwolniono rezerwacji", str(exc), parent=self.window)

    def consume_resource(self) -> None:
        reservation_id = self._selected_reservation_id()
        if not reservation_id:
            messagebox.showwarning("Wybór rezerwacji", "Najpierw wybierz rezerwację.", parent=self.window)
            return
        quantity = simpledialog.askinteger(
            "Zużycie zasobu",
            "Ilość do zużycia (wpisz 0, aby zużyć całość):",
            minvalue=0,
            parent=self.window,
        )
        if quantity is None:
            return
        try:
            self.company.consume_resource_reservation(
                reservation_id,
                None if quantity == 0 else quantity,
                reason="Consumed from company simulator window.",
            )
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie zużyto zasobu", str(exc), parent=self.window)

    def _selected_project_id(self) -> str | None:
        selection = self.project_tree.selection()
        return selection[0] if selection else None

    def _selected_milestone_id(self) -> str | None:
        selection = self.milestone_tree.selection()
        return selection[0] if selection else None

    def refresh_milestones(self) -> None:
        if not hasattr(self, "milestone_tree"):
            return
        for item in self.milestone_tree.get_children():
            self.milestone_tree.delete(item)
        selected_project = self._selected_project_id()
        milestones = []
        if selected_project:
            milestones = self.company.list_milestones(selected_project)
        else:
            for project in self.company.list_projects():
                milestones.extend(self.company.list_milestones(project["project_id"]))
        for milestone in milestones:
            self.milestone_tree.insert(
                "",
                "end",
                iid=milestone["milestone_id"],
                values=(
                    milestone["milestone_id"],
                    milestone["project_id"],
                    milestone["title"],
                    milestone["status"],
                    milestone["due_at"] or "—",
                ),
            )

    def create_project(self) -> None:
        report = self.company.report()
        organization_ids = [row["organization_id"] for row in report["organizations"]]
        organization_id = simpledialog.askstring(
            "Nowy projekt",
            "ID organizacji, do której należy projekt:\n" + ", ".join(organization_ids),
            parent=self.window,
        )
        if not organization_id:
            return
        title = simpledialog.askstring("Nowy projekt", "Nazwa projektu:", parent=self.window)
        if not title:
            return
        description = simpledialog.askstring("Nowy projekt", "Opis i cel projektu:", parent=self.window)
        if not description:
            return
        try:
            project = self.company.create_project(
                organization_id.strip(),
                title.strip(),
                description.strip(),
            )
            self.refresh()
            messagebox.showinfo(
                "Projekt utworzony",
                f"Projekt {project['project_id']} został zapisany jako IDEA.",
                parent=self.window,
            )
        except SimulationError as exc:
            messagebox.showerror("Nie utworzono projektu", str(exc), parent=self.window)

    def create_milestone(self) -> None:
        project_id = self._selected_project_id()
        if not project_id:
            messagebox.showwarning("Wybór projektu", "Najpierw wybierz projekt.", parent=self.window)
            return
        title = simpledialog.askstring("Nowy kamień milowy", "Nazwa etapu:", parent=self.window)
        if not title:
            return
        description = simpledialog.askstring(
            "Nowy kamień milowy",
            "Opis i kryterium ukończenia:",
            parent=self.window,
        )
        if not description:
            return
        due_text = simpledialog.askstring(
            "Nowy kamień milowy",
            "Termin za ile godzin? (puste = bez terminu)",
            parent=self.window,
        )
        try:
            due_at = None
            if due_text:
                due_hours = float(due_text)
                if due_hours <= 0:
                    raise SimulationError("Termin musi być dodatnią liczbą godzin.")
                due_at = utc_iso(self.engine.simulation_time + timedelta(hours=due_hours))
            milestone = self.company.create_milestone(
                project_id,
                title.strip(),
                description.strip(),
                due_at=due_at,
            )
            self.refresh()
            messagebox.showinfo(
                "Etap dodany",
                f"Utworzono kamień milowy {milestone['milestone_id']}.",
                parent=self.window,
            )
        except (SimulationError, ValueError) as exc:
            messagebox.showerror("Nie utworzono etapu", str(exc), parent=self.window)

    def change_project_status(self) -> None:
        project_id = self._selected_project_id()
        if not project_id:
            messagebox.showwarning("Wybór projektu", "Najpierw wybierz projekt.", parent=self.window)
            return
        project = self.company._get_project(project_id)
        allowed = sorted(self.company.PROJECT_TRANSITIONS[project["status"]])
        if not allowed:
            messagebox.showinfo("Projekt zamknięty", "Ten projekt ma status końcowy.", parent=self.window)
            return
        status = simpledialog.askstring(
            "Status projektu",
            "Dozwolone: " + ", ".join(allowed) + "\nNowy status:",
            parent=self.window,
        )
        if not status:
            return
        try:
            self.company.change_project_status(project_id, status.strip().upper())
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie zmieniono statusu", str(exc), parent=self.window)

    def change_milestone_status(self) -> None:
        milestone_id = self._selected_milestone_id()
        if not milestone_id:
            messagebox.showwarning("Wybór etapu", "Najpierw wybierz kamień milowy.", parent=self.window)
            return
        milestone = self.company._project_work_state()["milestones"][milestone_id]
        allowed = sorted(self.company.MILESTONE_TRANSITIONS[milestone["status"]])
        if not allowed:
            messagebox.showinfo("Etap zamknięty", "Ten etap ma status końcowy.", parent=self.window)
            return
        status = simpledialog.askstring(
            "Status kamienia milowego",
            "Dozwolone: " + ", ".join(allowed) + "\nNowy status:",
            parent=self.window,
        )
        if not status:
            return
        reason = simpledialog.askstring("Powód zmiany", "Uzasadnienie:", parent=self.window) or ""
        try:
            self.company.change_milestone_status(
                milestone_id,
                status.strip().upper(),
                reason=reason,
            )
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie zmieniono statusu etapu", str(exc), parent=self.window)

    def _selected_work_item_id(self) -> str | None:
        selection = self.work_tree.selection()
        return selection[0] if selection else None

    def create_work_item(self) -> None:
        dialog = tk.Toplevel(self.window)
        dialog.title("Nowe zadanie firmowe")
        dialog.transient(self.window)
        dialog.grab_set()
        dialog.geometry("560x470")

        report = self.company.report()
        companies = [
            row for row in report["organizations"]
            if row["organization_status"].upper() not in {"INACTIVE", "RETIRED"}
        ]
        if not companies:
            messagebox.showwarning("Brak firm", "Nie ma organizacji dostępnych w sandboxie.", parent=dialog)
            dialog.destroy()
            return

        frame = ttk.Frame(dialog, padding=12)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Organizacja").grid(row=0, column=0, sticky="w", pady=4)
        organization_var = tk.StringVar(value=companies[0]["organization_id"])
        ttk.Combobox(
            frame,
            textvariable=organization_var,
            values=[row["organization_id"] for row in companies],
            state="readonly",
        ).grid(row=0, column=1, sticky="ew", pady=4)

        ttk.Label(frame, text="Tytuł").grid(row=1, column=0, sticky="w", pady=4)
        title_var = tk.StringVar()
        ttk.Entry(frame, textvariable=title_var).grid(row=1, column=1, sticky="ew", pady=4)

        ttk.Label(frame, text="Dział").grid(row=2, column=0, sticky="w", pady=4)
        department_var = tk.StringVar(value="General")
        ttk.Entry(frame, textvariable=department_var).grid(row=2, column=1, sticky="ew", pady=4)

        ttk.Label(frame, text="Priorytet").grid(row=3, column=0, sticky="w", pady=4)
        priority_var = tk.StringVar(value="NORMAL")
        ttk.Combobox(
            frame,
            textvariable=priority_var,
            values=("LOW", "NORMAL", "HIGH", "URGENT"),
            state="readonly",
        ).grid(row=3, column=1, sticky="ew", pady=4)

        ttk.Label(frame, text="Projekt (opcjonalnie)").grid(row=4, column=0, sticky="w", pady=4)
        project_var = tk.StringVar(value="")
        project_box = ttk.Combobox(
            frame, textvariable=project_var, values=[""], state="readonly"
        )
        project_box.grid(row=4, column=1, sticky="ew", pady=4)

        ttk.Label(frame, text="Kamień milowy (opcjonalnie)").grid(row=5, column=0, sticky="w", pady=4)
        milestone_var = tk.StringVar(value="")
        milestone_box = ttk.Combobox(
            frame, textvariable=milestone_var, values=[""], state="readonly"
        )
        milestone_box.grid(row=5, column=1, sticky="ew", pady=4)

        def refresh_project_choices(*_args):
            selected_org = organization_var.get()
            valid_projects = [
                project for project in self.company.list_projects(selected_org)
                if project["status"] in {"PLANNING", "ACTIVE"}
            ]
            project_values = [""] + [project["project_id"] for project in valid_projects]
            project_box.configure(values=project_values)
            if project_var.get() not in project_values:
                project_var.set("")
            refresh_milestone_choices()

        def refresh_milestone_choices(*_args):
            selected_project = project_var.get()
            valid_milestones = (
                self.company.list_milestones(selected_project)
                if selected_project else []
            )
            milestone_values = [""] + [
                item["milestone_id"] for item in valid_milestones
                if item["status"] not in {"COMPLETED", "CANCELLED"}
            ]
            milestone_box.configure(values=milestone_values)
            if milestone_var.get() not in milestone_values:
                milestone_var.set("")

        organization_var.trace_add("write", refresh_project_choices)
        project_var.trace_add("write", refresh_milestone_choices)
        refresh_project_choices()

        ttk.Label(frame, text="Termin za godzin").grid(row=6, column=0, sticky="w", pady=4)
        due_var = tk.StringVar()
        ttk.Entry(frame, textvariable=due_var).grid(row=6, column=1, sticky="ew", pady=4)

        ttk.Label(frame, text="Opis").grid(row=7, column=0, sticky="nw", pady=4)
        description = tk.Text(frame, height=7, wrap="word")
        description.grid(row=7, column=1, sticky="nsew", pady=4)
        frame.columnconfigure(1, weight=1)
        frame.rowconfigure(7, weight=1)

        def save() -> None:
            try:
                due_at = None
                due_text = due_var.get().strip()
                if due_text:
                    due_hours = float(due_text)
                    if due_hours <= 0:
                        raise SimulationError("Termin musi być dodatnią liczbą godzin.")
                    due_at = utc_iso(self.engine.simulation_time + timedelta(hours=due_hours))
                item = self.company.create_work_item(
                    organization_var.get(),
                    title_var.get(),
                    description.get("1.0", "end").strip(),
                    department_var.get(),
                    priority=priority_var.get(),
                    due_at=due_at,
                    project_id=project_var.get() or None,
                    milestone_id=milestone_var.get() or None,
                )
                dialog.destroy()
                self.refresh()
                messagebox.showinfo(
                    "Zadanie utworzone",
                    f"Utworzono zadanie {item['work_item_id']}.",
                    parent=self.window,
                )
            except (SimulationError, ValueError) as exc:
                messagebox.showerror("Nie utworzono zadania", str(exc), parent=dialog)

        buttons = ttk.Frame(frame)
        buttons.grid(row=6, column=0, columnspan=2, sticky="e", pady=(8, 0))
        ttk.Button(buttons, text="Anuluj", command=dialog.destroy).pack(side="right", padx=4)
        ttk.Button(buttons, text="Utwórz", command=save).pack(side="right", padx=4)

    def manage_employee_skill_profile(self) -> None:
        work_item_id = self._selected_work_item_id()
        if not work_item_id:
            messagebox.showwarning("Wybór zadania", "Wybierz zadanie, aby wskazać organizację.", parent=self.window)
            return
        work_item = self.company._get_work_item(work_item_id)
        employee_id = simpledialog.askstring(
            "Profil kompetencji",
            f'Podaj ID aktywnego pracownika z organizacji {work_item["organization_id"]}:',
            parent=self.window,
        )
        if not employee_id:
            return
        profile = self.company.get_employee_skill_profile(
            work_item["organization_id"], employee_id.strip(),
        ) or {"skills": []}
        current = json.dumps(profile["skills"], ensure_ascii=False, separators=(",", ":"))
        skills_json = simpledialog.askstring(
            "Profil kompetencji",
            'Wklej tablicę JSON, np. [{"name":"Python","level":4,"verified":true,'
            '"evidence":"Przegląd kodu i projektu."}]. Poziom 1–5. '
            "Umiejętności niezweryfikowane ustaw jako verified=false. "
            "Zapis zastępuje cały profil:",
            initialvalue=current,
            parent=self.window,
        )
        if skills_json is None:
            return
        try:
            skills = json.loads(skills_json)
            saved = self.company.set_employee_skill_profile(
                work_item["organization_id"], employee_id.strip(), skills,
            )
            self.refresh()
            messagebox.showinfo(
                "Profil zapisany",
                f'Zapisano {len(saved["skills"])} kompetencji dla {saved["employee_id"]}.',
                parent=self.window,
            )
        except (SimulationError, ValueError) as exc:
            messagebox.showerror("Nie zapisano profilu", str(exc), parent=self.window)

    def set_work_item_required_skills(self) -> None:
        work_item_id = self._selected_work_item_id()
        if not work_item_id:
            messagebox.showwarning("Wybór zadania", "Najpierw wybierz zadanie.", parent=self.window)
            return
        work_item = self.company._get_work_item(work_item_id)
        current = json.dumps(
            work_item.get("required_skills", []),
            ensure_ascii=False,
            separators=(",", ":"),
        )
        skills_json = simpledialog.askstring(
            "Wymagane kompetencje",
            'Wklej tablicę JSON, np. [{"name":"Python","min_level":3}]. '
            "Poziom wymagany 1–5. Pusta tablica usuwa wymagania:",
            initialvalue=current,
            parent=self.window,
        )
        if skills_json is None:
            return
        try:
            requirements = json.loads(skills_json)
            saved = self.company.set_work_item_required_skills(
                work_item_id, requirements,
            )
            self.refresh()
            messagebox.showinfo(
                "Wymagania zapisane",
                f'Zadanie wymaga teraz {len(saved["required_skills"])} kompetencji.',
                parent=self.window,
            )
        except (SimulationError, ValueError) as exc:
            messagebox.showerror("Nie zapisano wymagań", str(exc), parent=self.window)

    def suggest_work_item_assignees(self) -> None:
        work_item_id = self._selected_work_item_id()
        if not work_item_id:
            messagebox.showwarning("Wybór zadania", "Najpierw wybierz zadanie.", parent=self.window)
            return
        try:
            suggestions = self.company.suggest_work_item_assignees(work_item_id)
            if not suggestions:
                messagebox.showinfo(
                    "Brak rekomendacji",
                    "Nie znaleziono aktywnych pracowników z potwierdzoną tożsamością runtime, "
                    "którzy mogą rozpocząć to zadanie.",
                    parent=self.window,
                )
                return
            lines = []
            for item in suggestions:
                lines.append(
                    f'{item["rank"]}. {item["display_name"]} ({item["employee_id"]}) — '
                    f'{item["department"]}; kompetencje: {item["matched_skill_count"]}/'
                    f'{item["required_skill_count"]}; {"spełnia wymagania" if item["skills_qualified"] else "brak pełnego dopasowania"}; '
                    f'aktywne: {item["active_workload"]}; zaległe: {item["overdue_workload"]}; '
                    f'błędy: {item["failed_attempts"]}; '
                    f'{"zgodność działu" if item["department_match"] else "inny dział"}'
                )
            messagebox.showinfo(
                "Rekomendowani pracownicy",
                "Ranking uwzględnia zweryfikowane kompetencje wymagane przez zadanie, zgodność działu, "
                "aktywne obciążenie i zaległości. "
                "To tylko podpowiedź — nic nie zostało przydzielone.\n\n"
                + "\n".join(lines),
                parent=self.window,
            )
            selected = simpledialog.askstring(
                "Potwierdź przydział",
                "Wpisz ID pracownika z listy, aby przydzielić zadanie. Puste pole anuluje operację:",
                parent=self.window,
            )
            if not selected or not selected.strip():
                return
            candidate_id = selected.strip()
            if candidate_id not in {item["employee_id"] for item in suggestions}:
                messagebox.showerror(
                    "Nieprawidłowy wybór",
                    "Wskazany pracownik nie znajduje się na liście rekomendacji.",
                    parent=self.window,
                )
                return
            self.company.assign_work_item(work_item_id, candidate_id)
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie wygenerowano rekomendacji", str(exc), parent=self.window)

    def record_work_item_collaboration(self) -> None:
        work_item_id = self._selected_work_item_id()
        if not work_item_id:
            messagebox.showwarning(
                "Wybór zadania", "Najpierw wybierz zadanie firmowe.",
                parent=self.window,
            )
            return
        event_type = simpledialog.askstring(
            "Rodzaj współpracy",
            "Typ: HANDOFF, HELP_REQUEST, HELP_RESPONSE, PEER_REVIEW lub JOINT_CONTRIBUTION:",
            parent=self.window,
        )
        if not event_type:
            return
        actor_id = simpledialog.askstring(
            "Współpraca", "ID pracownika wykonującego działanie:", parent=self.window,
        )
        if not actor_id:
            return
        other_id = simpledialog.askstring(
            "Współpraca", "ID drugiego aktywnego pracownika tej samej firmy:",
            parent=self.window,
        )
        if not other_id:
            return
        evidence = simpledialog.askstring(
            "Dowód współpracy", "Opis zdarzenia (8–1500 znaków):",
            parent=self.window,
        )
        if evidence is None:
            return
        try:
            event = self.company.record_employee_collaboration_event(
                work_item_id, event_type, actor_id, other_id, evidence,
            )
            self.refresh()
            messagebox.showinfo(
                "Zdarzenie zapisane",
                f'{event["event_type"]}: {event["actor_employee_id"]} ↔ '
                f'{event["other_employee_id"]}. Zapis dokumentuje współpracę; '
                "nie zmienia przydziału ani statusu zadania.",
                parent=self.window,
            )
        except SimulationError as exc:
            messagebox.showerror("Nie zapisano współpracy", str(exc), parent=self.window)

    def show_work_item_collaboration(self) -> None:
        work_item_id = self._selected_work_item_id()
        if not work_item_id:
            messagebox.showwarning(
                "Wybór zadania", "Najpierw wybierz zadanie firmowe.",
                parent=self.window,
            )
            return
        events = self.company.list_employee_collaboration_events(
            work_item_id=work_item_id,
        )
        if not events:
            messagebox.showinfo(
                "Historia współpracy", "Brak udokumentowanych zdarzeń dla tego zadania.",
                parent=self.window,
            )
            return
        lines = [
            f'{event["created_at"]} | {event["event_type"]} | '
            f'{event["actor_employee_id"]} -> {event["other_employee_id"]} | '
            f'{event["evidence"]}'
            for event in events
        ]
        messagebox.showinfo(
            "Historia współpracy",
            "\n\n".join(lines),
            parent=self.window,
        )

    def _ask_collaboration_period(self, title: str) -> tuple[str, str] | None:
        period_start = simpledialog.askstring(
            title, "Data początkowa (YYYY-MM-DD):", parent=self.window,
        )
        if not period_start:
            return None
        period_end = simpledialog.askstring(
            title, "Data końcowa (YYYY-MM-DD):", parent=self.window,
        )
        if not period_end:
            return None
        return period_start.strip(), period_end.strip()

    def _show_collaboration_rows(self, title: str, summary: str, rows: list[dict[str, Any]]) -> None:
        dialog = tk.Toplevel(self.window)
        dialog.title(title)
        dialog.geometry("1050x560")
        dialog.minsize(760, 380)
        frame = ttk.Frame(dialog, padding=10)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=summary, wraplength=1000, justify="left").pack(anchor="w", pady=(0, 8))
        columns = ("scope", "name", "events", "metrics")
        tree = ttk.Treeview(frame, columns=columns, show="headings")
        for column, heading, width in (
            ("scope", "Poziom", 100), ("name", "Dział / pracownik", 220),
            ("events", "Zdarzenia / zmiana", 130), ("metrics", "Liczniki / zmiany", 540),
        ):
            tree.heading(column, text=heading)
            tree.column(column, width=width, minwidth=80, anchor="w")
        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scrollbar.set)
        tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        for row in rows:
            metrics = row.get("metric_changes", row.get("metrics", {}))
            tree.insert("", "end", values=(
                row.get("scope", ""), row.get("name", ""),
                row.get("events", 0), json.dumps(metrics, ensure_ascii=False, sort_keys=True),
            ))
        ttk.Label(
            dialog, text="Raport ma charakter opisowy; nie wylicza automatycznego wyniku produktywności ani decyzji kadrowych.",
        ).pack(anchor="w", padx=10, pady=(0, 8))

    def show_skill_training_recommendations(self) -> None:
        organization_id = simpledialog.askstring(
            "Propozycje szkoleń", "ID organizacji (ALL = cała korporacja):",
            initialvalue="ALL", parent=self.window,
        )
        if not organization_id:
            return
        try:
            report = self.company.get_skill_training_recommendations(
                organization_id=None if organization_id.strip().upper() == "ALL" else organization_id.strip(),
            )
        except SimulationError as exc:
            messagebox.showerror("Nie wygenerowano propozycji", str(exc), parent=self.window)
            return

        dialog = tk.Toplevel(self.window)
        dialog.title("Propozycje szkoleń i weryfikacji")
        dialog.geometry("1120x590")
        dialog.minsize(850, 420)
        frame = ttk.Frame(dialog, padding=10)
        frame.pack(fill="both", expand=True)
        summary = (
            f'Organizacja: {report["organization_id"]}; propozycje szkoleń: '
            f'{report["training_proposals"]}; propozycje weryfikacji: '
            f'{report["verification_proposals"]}; już aktywne szkolenia: '
            f'{report["already_training"]}. '
            "Zaznacz propozycję szkolenia, aby utworzyć wpis PLANNED. "
            "Weryfikacja istniejącej kompetencji wymaga osobnego sprawdzenia dowodów."
        )
        ttk.Label(frame, text=summary, wraplength=1060, justify="left").pack(anchor="w", pady=(0, 8))
        columns = ("action", "employee", "department", "skill", "current", "required", "target", "status")
        tree = ttk.Treeview(frame, columns=columns, show="headings", selectmode="browse")
        headings = (
            ("action", "Działanie", 145), ("employee", "Pracownik", 210),
            ("department", "Dział", 110), ("skill", "Kompetencja", 140),
            ("current", "Poziom obecny", 95), ("required", "Wymagany", 85),
            ("target", "Docelowy", 85), ("status", "Stan profilu", 135),
        )
        for column, heading, width in headings:
            tree.heading(column, text=heading)
            tree.column(column, width=width, minwidth=65, anchor="w")
        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scrollbar.set)
        tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        recommendations = {}
        for index, item in enumerate(report["recommendations"]):
            action_label = {
                "PROPOSE_TRAINING": "Utwórz szkolenie",
                "VERIFY_EXISTING_SKILL": "Zweryfikuj dowody",
                "TRAINING_ALREADY_ACTIVE": "Szkolenie aktywne",
            }.get(item["action"], item["action"])
            tree.insert("", "end", iid=str(index), values=(
                action_label,
                f'{item["display_name"]} ({item["employee_id"]})',
                item["department"], item["skill"], item["current_level"],
                item["required_level"], item["suggested_target_level"] or "—",
                item["gap_status"],
            ))
            recommendations[str(index)] = item

        details = tk.StringVar(value="Wybierz wiersz, aby zobaczyć uzasadnienie.")
        ttk.Label(dialog, textvariable=details, wraplength=1080, justify="left").pack(
            fill="x", padx=10, pady=(0, 8),
        )

        def show_details(_event=None):
            selected = tree.selection()
            if not selected:
                return
            item = recommendations[selected[0]]
            details.set(
                f'{item["rationale"]} Poziom wymagany: {item["required_level"]}; '
                f'obecny: {item["current_level"]}; docelowy: '
                f'{item["suggested_target_level"] or "nie dotyczy"}.'
            )

        def create_selected_training():
            selected = tree.selection()
            if not selected:
                messagebox.showwarning("Wybór propozycji", "Najpierw zaznacz propozycję.", parent=dialog)
                return
            item = recommendations[selected[0]]
            if item["action"] == "TRAINING_ALREADY_ACTIVE":
                messagebox.showinfo(
                    "Szkolenie już istnieje",
                    f'Aktywne szkolenie {item["active_training_id"]} ma status '
                    f'{item["active_training_status"]}. Nie twórz duplikatu.',
                    parent=dialog,
                )
                return
            if item["action"] != "PROPOSE_TRAINING":
                messagebox.showinfo(
                    "Wymagana weryfikacja",
                    "Ta pozycja dotyczy istniejącej, niezweryfikowanej kompetencji. "
                    "Sprawdź dowody w profilu pracownika; nie twórz szkolenia automatycznie.",
                    parent=dialog,
                )
                return
            if not messagebox.askyesno(
                "Zatwierdź utworzenie szkolenia",
                f'Utworzyć szkolenie dla {item["display_name"]} ({item["employee_id"]})?\n\n'
                f'Kompetencja: {item["skill"]}\n'
                f'Poziom obecny: {item["current_level"]}\n'
                f'Poziom docelowy: {item["suggested_target_level"]}\n'
                "Wpis zostanie zapisany jako PLANNED. Nie uruchomi szkolenia ani agenta.",
                parent=dialog,
            ):
                return
            try:
                training = self.company.create_employee_training(
                    item["organization_id"], item["employee_id"], item["skill"],
                    item["suggested_target_level"], item["suggested_title"],
                    created_by="OWNER",
                )
                self.refresh()
                messagebox.showinfo(
                    "Szkolenie utworzone",
                    f'Szkolenie {training["training_id"]} zapisano jako PLANNED.',
                    parent=dialog,
                )
                dialog.destroy()
            except SimulationError as exc:
                messagebox.showerror("Nie utworzono szkolenia", str(exc), parent=dialog)

        tree.bind("<<TreeviewSelect>>", show_details)
        actions = ttk.Frame(dialog, padding=(10, 0, 10, 10))
        actions.pack(fill="x")
        ttk.Button(
            actions, text="Zatwierdź i utwórz szkolenie",
            command=create_selected_training,
        ).pack(side="left")
        ttk.Button(actions, text="Zamknij", command=dialog.destroy).pack(side="right")

    def show_skill_gap_report(self) -> None:
        organization_id = simpledialog.askstring(
            "Luki kompetencyjne", "ID organizacji (ALL = cała korporacja):",
            initialvalue="ALL", parent=self.window,
        )
        if not organization_id:
            return
        try:
            report = self.company.get_skill_gap_report(
                organization_id=None if organization_id.strip().upper() == "ALL" else organization_id.strip(),
            )
            rows = []
            for department in report["by_department"]:
                rows.append({
                    "scope": "Dział", "name": department["department"],
                    "events": department["open_tasks"],
                    "metrics": {
                        "active_employees": department["active_employees"],
                        "tasks_with_requirements": department["tasks_with_requirements"],
                        "tasks_without_requirements": department["tasks_without_requirements"],
                        "required_skills": department["required_skill_count"],
                        "skills_without_qualified_employee": department["skills_without_qualified_employee"],
                        "skills_with_partial_coverage": department["skills_with_partial_coverage"],
                    },
                })
            for skill in report["by_skill"]:
                rows.append({
                    "scope": "Kompetencja", "name": f'{skill["department"]} — {skill["skill"]}',
                    "events": skill["required_task_count"],
                    "metrics": {
                        "highest_required_level": skill["highest_required_level"],
                        "qualified_employee_count": skill["qualified_employee_count"],
                        "active_employee_count": skill["active_employee_count"],
                        "coverage_pct": skill["coverage_pct"],
                        "missing_employee_ids": skill["missing_employee_ids"],
                        "unverified_employee_ids": skill["unverified_employee_ids"],
                        "insufficient_level_employees": skill["insufficient_level_employees"],
                    },
                })
            for employee in report["by_employee"]:
                rows.append({
                    "scope": "Pracownik",
                    "name": f'{employee["display_name"]} ({employee["employee_id"]}) — {employee["department"]}',
                    "events": employee["gap_count"],
                    "metrics": {"skill_gaps": employee["skill_gaps"]},
                })
            summary = (
                f'Organizacja: {report["organization_id"]}; otwarte zadania: {report["open_task_count"]}. '
                + report["interpretation_note"]
            )
            self._show_collaboration_rows("Luki kompetencyjne", summary, rows)
        except SimulationError as exc:
            messagebox.showerror("Nie wygenerowano raportu", str(exc), parent=self.window)

    def show_department_efficiency_report(self) -> None:
        organization_id = simpledialog.askstring(
            "Efektywność działów", "ID organizacji (ALL = cała korporacja):",
            initialvalue="ALL", parent=self.window,
        )
        if not organization_id:
            return
        period = self._ask_collaboration_period("Raport efektywności działów")
        if not period:
            return
        try:
            report = self.company.get_department_efficiency_report(
                period[0], period[1],
                organization_id=None if organization_id.strip().upper() == "ALL" else organization_id.strip(),
            )
            rows = []
            for department in report["by_department"]:
                metrics = {
                    "active_employees": department["active_employees"],
                    "tasks_assigned": department["tasks_assigned"],
                    "tasks_submitted": department["tasks_submitted"],
                    "tasks_accepted": department["tasks_accepted"],
                    "rework_requests": department["rework_requests"],
                    "failed_attempts": department["failed_attempts"],
                    "on_time_rate_pct": department["on_time_rate_pct"],
                    "current_backlog": department["current_backlog"],
                    "current_overdue_backlog": department["current_overdue_backlog"],
                    "verified_skill_records": department["verified_skill_records"],
                    "skill_coverage_pct": department["skill_coverage_pct"],
                }
                rows.append({
                    "scope": "Dział", "name": department["department"],
                    "events": department["tasks_assigned"], "metrics": metrics,
                })
            for employee in report["by_employee"]:
                metrics = {
                    "tasks_assigned": employee["tasks_assigned"],
                    "tasks_submitted": employee["tasks_submitted"],
                    "tasks_accepted": employee["tasks_accepted"],
                    "rework_requests": employee["rework_requests"],
                    "failed_attempts": employee["failed_attempts"],
                    "on_time_rate_pct": employee["on_time_rate_pct"],
                    "verified_skills": employee["verified_skills"],
                }
                rows.append({
                    "scope": "Pracownik",
                    "name": f'{employee["display_name"]} ({employee["employee_id"]}) — {employee["department"]}',
                    "events": employee["tasks_assigned"], "metrics": metrics,
                })
            summary = (
                f'Okres wykonania zadań: {report["period_start"]} – {report["period_end"]}; '
                f'organizacja: {report["organization_id"]}; aktywni pracownicy: {report["active_employees"]}. '
                + report["interpretation_note"]
            )
            self._show_collaboration_rows("Efektywność działów", summary, rows)
        except SimulationError as exc:
            messagebox.showerror("Nie wygenerowano raportu", str(exc), parent=self.window)

    def show_collaboration_report(self) -> None:
        organization_id = simpledialog.askstring(
            "Raport współpracy", "ID organizacji (ALL = cała korporacja):",
            initialvalue="ALL", parent=self.window,
        )
        if not organization_id:
            return
        period = self._ask_collaboration_period("Raport współpracy")
        if not period:
            return
        try:
            report = self.company.get_collaboration_report(
                period[0], period[1],
                organization_id=None if organization_id.strip().upper() == "ALL" else organization_id.strip(),
            )
            rows = []
            for department in report["by_department"]:
                rows.append({
                    "scope": "Dział", "name": department["department"],
                    "events": department["events_in_period"], "metrics": department["metrics"],
                })
            for employee in report["by_employee"]:
                rows.append({
                    "scope": "Pracownik",
                    "name": f'{employee["display_name"]} ({employee["employee_id"]}) — {employee["department"]}',
                    "events": employee["events_in_period"], "metrics": employee["metrics"],
                })
            summary = (
                f'Okres: {report["period_start"]} – {report["period_end"]}; organizacja: {report["organization_id"]}; '
                f'aktywni pracownicy: {report["active_employees"]}; z udokumentowaną aktywnością: '
                f'{report["employees_with_events"]}; zdarzenia łącznie: {report["events_in_period"]}.'
            )
            self._show_collaboration_rows("Raport współpracy", summary, rows)
        except SimulationError as exc:
            messagebox.showerror("Nie wygenerowano raportu", str(exc), parent=self.window)

    def compare_collaboration_periods(self) -> None:
        organization_id = simpledialog.askstring(
            "Porównanie współpracy", "ID organizacji (ALL = cała korporacja):",
            initialvalue="ALL", parent=self.window,
        )
        if not organization_id:
            return
        first = self._ask_collaboration_period("Pierwszy okres")
        if not first:
            return
        second = self._ask_collaboration_period("Drugi okres")
        if not second:
            return
        try:
            result = self.company.compare_collaboration_periods(
                first[0], first[1], second[0], second[1],
                organization_id=None if organization_id.strip().upper() == "ALL" else organization_id.strip(),
            )
            rows = []
            for department in result["by_department"]:
                rows.append({
                    "scope": "Dział", "name": department["department"],
                    "events": department["events_change"], "metric_changes": department["metric_changes"],
                })
            for employee in result["by_employee"]:
                rows.append({
                    "scope": "Pracownik",
                    "name": f'{employee["display_name"]} ({employee["employee_id"]}) — {employee["department"]}',
                    "events": employee["events_change"], "metric_changes": employee["metric_changes"],
                })
            summary = (
                f'Okres 1: {first[0]} – {first[1]}; okres 2: {second[0]} – {second[1]}; '
                f'zmiana liczby zdarzeń: {result["events_change"]:+d}; zmiana liczby osób aktywnych: '
                f'{result["employees_with_events_change"]:+d}.'
            )
            self._show_collaboration_rows("Porównanie okresów współpracy", summary, rows)
        except SimulationError as exc:
            messagebox.showerror("Nie porównano okresów", str(exc), parent=self.window)

    def _selected_performance_review_id(self) -> str | None:
        selection = self.performance_review_tree.selection()
        return selection[0] if selection else None

    def create_performance_review(self) -> None:
        organization_id = simpledialog.askstring(
            "Nowa ocena okresowa", "ID organizacji:", parent=self.window,
        )
        if not organization_id:
            return
        employee_id = simpledialog.askstring(
            "Nowa ocena okresowa", "ID aktywnego pracownika:", parent=self.window,
        )
        if not employee_id:
            return
        period_start = simpledialog.askstring(
            "Okres oceny", "Data początkowa (YYYY-MM-DD):", parent=self.window,
        )
        if not period_start:
            return
        period_end = simpledialog.askstring(
            "Okres oceny", "Data końcowa (YYYY-MM-DD):", parent=self.window,
        )
        if not period_end:
            return
        try:
            review = self.company.create_employee_performance_review(
                organization_id.strip(), employee_id.strip(),
                period_start.strip(), period_end.strip(),
            )
            self.refresh()
            messagebox.showinfo(
                "Ocena utworzona",
                f'Zapisano szkic {review["review_id"]}. Migawka obejmuje zadania, kompetencje '
                "oraz zarejestrowane zdarzenia współpracy; ocena kategorii nadal wymaga człowieka.",
                parent=self.window,
            )
        except SimulationError as exc:
            messagebox.showerror("Nie utworzono oceny", str(exc), parent=self.window)

    def show_performance_review_details(self) -> None:
        review_id = self._selected_performance_review_id()
        if not review_id:
            messagebox.showwarning(
                "Wybór oceny", "Najpierw wybierz ocenę okresową.",
                parent=self.window,
            )
            return
        review = self.company._get_employee_performance_review(review_id)
        details = {
            "employee": review["display_name"],
            "period": [review["period_start"], review["period_end"]],
            "status": review["status"],
            "metrics_snapshot": review["metrics_snapshot"],
            "ratings": review["ratings"],
            "evidence": review["evidence"],
            "overall_score": review["overall_score"],
            "evaluator_id": review.get("evaluator_id"),
            "review_feedback": review.get("review_feedback", ""),
        }
        messagebox.showinfo(
            "Dane oceny okresowej",
            json.dumps(details, ensure_ascii=False, indent=2),
            parent=self.window,
        )

    def submit_performance_review(self) -> None:
        review_id = self._selected_performance_review_id()
        if not review_id:
            messagebox.showwarning(
                "Wybór oceny", "Najpierw wybierz szkic oceny okresowej.",
                parent=self.window,
            )
            return
        ratings_json = simpledialog.askstring(
            "Ocena pracownika",
            "Wprowadź JSON z ocenami 1–5 dla: quality, timeliness, collaboration, competency_development.",
            parent=self.window,
        )
        if ratings_json is None:
            return
        evidence_json = simpledialog.askstring(
            "Dowody oceny",
            "Wprowadź JSON z osobną notatką (8–1500 znaków) dla każdej z czterech kategorii.",
            parent=self.window,
        )
        if evidence_json is None:
            return
        evaluator_id = simpledialog.askstring(
            "Oceniający", "ID aktywnego pracownika tej samej organizacji, innego niż oceniany:",
            parent=self.window,
        )
        if not evaluator_id:
            return
        try:
            submitted = self.company.submit_employee_performance_review(
                review_id,
                json.loads(ratings_json),
                json.loads(evidence_json),
                evaluator_id=evaluator_id.strip(),
            )
            self.refresh()
            messagebox.showinfo(
                "Ocena przesłana",
                f'Ocena {submitted["review_id"]} oczekuje na zatwierdzenie przez OWNER. '
                f'Średnia: {submitted["overall_score"]}/5.',
                parent=self.window,
            )
        except (SimulationError, ValueError) as exc:
            messagebox.showerror("Nie przesłano oceny", str(exc), parent=self.window)

    def finalize_performance_review(self) -> None:
        review_id = self._selected_performance_review_id()
        if not review_id:
            messagebox.showwarning(
                "Wybór oceny", "Najpierw wybierz ocenę okresową.",
                parent=self.window,
            )
            return
        decision = simpledialog.askstring(
            "Zatwierdzenie oceny", "Wpisz ACCEPTED albo REJECTED:",
            parent=self.window,
        )
        if not decision:
            return
        decision = decision.strip().upper()
        if decision not in {"ACCEPTED", "REJECTED"}:
            messagebox.showerror(
                "Nieprawidłowa decyzja",
                "Dozwolone decyzje: ACCEPTED lub REJECTED.",
                parent=self.window,
            )
            return
        if decision == "ACCEPTED" and not messagebox.askyesno(
            "Potwierdź ocenę",
            "Czy zatwierdzasz ocenę okresową jako oficjalny zapis w sandboxie? "
            "Nie zmieni to HR, stanowiska, wynagrodzeń ani statusu agenta.",
            parent=self.window,
        ):
            return
        feedback = simpledialog.askstring(
            "Uwagi właściciela", "Uwagi końcowe (opcjonalnie):",
            parent=self.window,
        )
        if feedback is None:
            return
        try:
            reviewed = self.company.finalize_employee_performance_review(
                review_id, decision, reviewer_id="OWNER", feedback=feedback,
            )
            self.refresh()
            messagebox.showinfo(
                "Ocena zakończona",
                f'Status: {reviewed["status"]}. Dane HR i zatrudnienia nie zostały zmienione.',
                parent=self.window,
            )
        except SimulationError as exc:
            messagebox.showerror("Nie zakończono oceny", str(exc), parent=self.window)

    def _promotion_position_choices(self) -> list[dict[str, Any]]:
        return self.company.list_promotion_positions(vacant_only=True)

    def configure_position_career_requirements(self) -> None:
        positions = self._promotion_position_choices()
        if not positions:
            messagebox.showinfo(
                "Brak wakatów", "Nie znaleziono wolnych stanowisk w sandboxie.",
                parent=self.window,
            )
            return
        choices = "\n".join(
            f'{item["position_entity_id"]} — {item["role"]} ({item["department"]}), '
            f'polityka: {"ustawiona" if item["career_policy_configured"] else "brak"}'
            for item in positions
        )
        position_entity_id = simpledialog.askstring(
            "Kryteria stanowiska",
            "Podaj pełny identyfikator stanowiska z listy:\n\n" + choices,
            parent=self.window,
        )
        if not position_entity_id:
            return
        current = self.company.get_position_career_requirements(position_entity_id.strip())
        default = {
            "min_tenure_days": 30,
            "min_accepted_tasks": 2,
            "max_failed_attempts": 1,
            "required_skills": [],
            "eligible_source_departments": [],
            "eligible_source_roles": [],
        }
        if current:
            default = {
                key: current[key] for key in (
                    "min_tenure_days", "min_accepted_tasks", "max_failed_attempts",
                    "required_skills", "eligible_source_departments", "eligible_source_roles",
                )
            }
        requirements_json = simpledialog.askstring(
            "Kryteria awansu",
            "Wprowadź obiekt JSON. Staż w dniach, zaakceptowane zadania, limit błędów "
            "(null = bez limitu), wymagane kompetencje oraz opcjonalne role/działy źródłowe:",
            initialvalue=json.dumps(default, ensure_ascii=False, separators=(",", ":")),
            parent=self.window,
        )
        if requirements_json is None:
            return
        try:
            requirements = json.loads(requirements_json)
            saved = self.company.set_position_career_requirements(
                position_entity_id.strip(), requirements,
            )
            self.refresh()
            messagebox.showinfo(
                "Kryteria zapisane",
                f'Zapisano wymagania dla {saved["target_role"]}.',
                parent=self.window,
            )
        except (SimulationError, ValueError) as exc:
            messagebox.showerror("Nie zapisano kryteriów", str(exc), parent=self.window)

    def show_promotion_recommendations(self) -> None:
        positions = self._promotion_position_choices()
        if not positions:
            messagebox.showinfo(
                "Brak wakatów", "Nie znaleziono wolnych stanowisk w sandboxie.",
                parent=self.window,
            )
            return
        choices = "\n".join(
            f'{item["position_entity_id"]} — {item["role"]} ({item["department"]}); '
            f'kryteria: {"ustawione" if item["career_policy_configured"] else "brak"}'
            for item in positions
        )
        position_entity_id = simpledialog.askstring(
            "Rekomendacje awansów",
            "Podaj ID stanowiska albo pozostaw puste, aby sprawdzić wszystkie "
            "stanowiska z ustawionymi kryteriami:\n\n" + choices,
            parent=self.window,
        )
        if position_entity_id is None:
            return
        try:
            recommendations = self.company.recommend_promotions(
                position_entity_id.strip() or None,
            )
            self._promotion_suggestion_rows.clear()
            for item in self.promotion_recommendation_tree.get_children():
                self.promotion_recommendation_tree.delete(item)
            for index, row in enumerate(recommendations):
                iid = f"promotion-candidate-{index}"
                self._promotion_suggestion_rows[iid] = row
                self.promotion_recommendation_tree.insert(
                    "",
                    "end",
                    iid=iid,
                    values=(
                        row["position_entity_id"],
                        row["target_role"],
                        f'{row["display_name"]} ({row["employee_id"]})',
                        row["current_role"],
                        row["tenure_days"] if row["tenure_days"] is not None else "brak daty",
                        row["accepted_tasks"],
                        f'{row["matched_skill_count"]}/{row["required_skill_count"]}',
                        "TAK" if row["eligible"] else "NIE",
                        "; ".join(row["reasons"]) or "Spełnia wszystkie kryteria",
                    ),
                )
            if not recommendations:
                messagebox.showinfo(
                    "Brak rekomendacji",
                    "Nie ma skonfigurowanych kryteriów dla wskazanego wakatu albo "
                    "nie ma aktywnych kandydatów.",
                    parent=self.window,
                )
        except SimulationError as exc:
            messagebox.showerror("Nie wygenerowano rekomendacji", str(exc), parent=self.window)

    def create_selected_promotion_proposal(self) -> None:
        selection = self.promotion_recommendation_tree.selection()
        if not selection:
            messagebox.showwarning(
                "Wybór kandydata", "Najpierw wybierz rekomendowanego pracownika.",
                parent=self.window,
            )
            return
        row = self._promotion_suggestion_rows.get(selection[0])
        if row is None:
            return
        if not row["eligible"]:
            messagebox.showerror(
                "Kandydat nie spełnia wymagań",
                "Nie można utworzyć propozycji dla osoby, która nie spełnia kryteriów awansu.",
                parent=self.window,
            )
            return
        if not messagebox.askyesno(
            "Utwórz propozycję awansu",
            f'Złożyć propozycję awansu dla {row["display_name"]} na stanowisko '
            f'{row["target_role"]}? Nie zmieni to HR ani zatrudnienia.',
            parent=self.window,
        ):
            return
        try:
            proposal = self.company.create_promotion_proposal(
                row["position_entity_id"], row["employee_id"],
            )
            self.refresh()
            messagebox.showinfo(
                "Propozycja zapisana",
                f'Zapisano propozycję {proposal["proposal_id"]}.',
                parent=self.window,
            )
        except SimulationError as exc:
            messagebox.showerror("Nie utworzono propozycji", str(exc), parent=self.window)

    def review_selected_promotion_proposal(self) -> None:
        selection = self.promotion_proposal_tree.selection()
        if not selection:
            messagebox.showwarning(
                "Wybór propozycji", "Najpierw wybierz propozycję awansu.",
                parent=self.window,
            )
            return
        proposal_id = selection[0]
        decision = simpledialog.askstring(
            "Ocena propozycji", "Wpisz APPROVED albo REJECTED:",
            parent=self.window,
        )
        if not decision:
            return
        decision = decision.strip().upper()
        if decision not in {"APPROVED", "REJECTED"}:
            messagebox.showerror(
                "Nieprawidłowa decyzja",
                "Dozwolone decyzje: APPROVED lub REJECTED.",
                parent=self.window,
            )
            return
        if decision == "APPROVED" and not messagebox.askyesno(
            "Zatwierdzenie do HR",
            "Czy zatwierdzasz propozycję do dalszego rozpatrzenia przez HR? "
            "To nie zmieni stanowiska, działu ani danych HR.",
            parent=self.window,
        ):
            return
        feedback = simpledialog.askstring(
            "Ocena propozycji", "Uwagi recenzenta (opcjonalnie):",
            parent=self.window,
        )
        if feedback is None:
            return
        try:
            reviewed = self.company.review_promotion_proposal(
                proposal_id, decision, reviewer_id="OWNER", feedback=feedback,
            )
            self.refresh()
            messagebox.showinfo(
                "Ocena zapisana",
                f'Status propozycji: {reviewed["status"]}. HR nie zostało zmienione.',
                parent=self.window,
            )
        except SimulationError as exc:
            messagebox.showerror("Nie oceniono propozycji", str(exc), parent=self.window)

    def _selected_employee_training_id(self) -> str | None:
        selection = self.training_tree.selection()
        return selection[0] if selection else None

    def create_employee_training(self) -> None:
        organization_id = simpledialog.askstring(
            "Nowe szkolenie", "ID organizacji:", parent=self.window,
        )
        if not organization_id:
            return
        employee_id = simpledialog.askstring(
            "Nowe szkolenie", "ID aktywnego pracownika:", parent=self.window,
        )
        if not employee_id:
            return
        skill_name = simpledialog.askstring(
            "Nowe szkolenie", "Nazwa kompetencji:", parent=self.window,
        )
        if not skill_name:
            return
        target_level = simpledialog.askinteger(
            "Nowe szkolenie", "Docelowy poziom kompetencji (1–5):",
            minvalue=1, maxvalue=5, parent=self.window,
        )
        if target_level is None:
            return
        title = simpledialog.askstring(
            "Nowe szkolenie", "Nazwa szkolenia:", parent=self.window,
        )
        if not title:
            return
        try:
            training = self.company.create_employee_training(
                organization_id.strip(), employee_id.strip(), skill_name.strip(),
                target_level, title.strip(),
            )
            self.refresh()
            messagebox.showinfo(
                "Szkolenie utworzone",
                f'Szkolenie {training["training_id"]} zapisano jako PLANNED. '
                + (
                    f'Przypisany program: {training["program_id"]}. '
                    if training.get("program_id") else "Brak dopasowanego programu modułowego. "
                )
                + "Nie uruchomiono agenta ani kursu.",
                parent=self.window,
            )
        except SimulationError as exc:
            messagebox.showerror("Nie utworzono szkolenia", str(exc), parent=self.window)

    def start_employee_training(self) -> None:
        training_id = self._selected_employee_training_id()
        if not training_id:
            messagebox.showwarning("Wybór szkolenia", "Najpierw wybierz szkolenie.", parent=self.window)
            return
        try:
            self.company.start_employee_training(training_id)
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie rozpoczęto szkolenia", str(exc), parent=self.window)

    def complete_employee_training_module(self) -> None:
        training_id = self._selected_employee_training_id()
        if not training_id:
            messagebox.showwarning("Wybór szkolenia", "Najpierw wybierz szkolenie.", parent=self.window)
            return
        training = self.company._get_employee_training(training_id)
        program = training.get("program_snapshot")
        if not program:
            messagebox.showinfo(
                "Brak programu", "To szkolenie nie ma przypisanego programu modułowego.",
                parent=self.window,
            )
            return
        completed = training.get("completed_modules", {})
        pending = [
            module for module in program.get("modules", [])
            if module["module_id"] not in completed
        ]
        if not pending:
            messagebox.showinfo("Program ukończony", "Wszystkie moduły są już zaliczone.", parent=self.window)
            return
        choices = [
            f'{module["module_id"]} — {module["title"]}'
            for module in pending
        ]
        choice = simpledialog.askstring(
            "Zaliczenie modułu",
            "Wybierz ID modułu:\n" + "\n".join(choices),
            initialvalue=pending[0]["module_id"],
            parent=self.window,
        )
        if not choice:
            return
        module = next(
            (item for item in pending if item["module_id"] == choice.strip()),
            None,
        )
        if module is None:
            messagebox.showerror("Nieznany moduł", "Wybierz dokładne ID z listy.", parent=self.window)
            return
        criteria = "\n".join(f"• {item}" for item in module.get("acceptance_criteria", []))
        messagebox.showinfo(
            module["title"],
            f'Materiał:\n{module["learning_material"]}\n\n'
            f'Ćwiczenie:\n{module["exercise"]}\n\n'
            f'Kryteria zaliczenia:\n{criteria}',
            parent=self.window,
        )
        evidence = simpledialog.askstring(
            "Dowód wykonania modułu",
            "Opisz wykonanie ćwiczenia i dołącz dowód (8–1000 znaków):",
            parent=self.window,
        )
        if evidence is None:
            return
        try:
            self.company.complete_employee_training_module(
                training_id, training["employee_id"], module["module_id"], evidence,
            )
            self.refresh()
            messagebox.showinfo("Moduł zaliczony", f'Moduł {module["module_id"]} zapisano.', parent=self.window)
        except SimulationError as exc:
            messagebox.showerror("Nie zaliczono modułu", str(exc), parent=self.window)

    def submit_employee_training(self) -> None:
        training_id = self._selected_employee_training_id()
        if not training_id:
            messagebox.showwarning("Wybór szkolenia", "Najpierw wybierz szkolenie.", parent=self.window)
            return
        training = self.company._get_employee_training(training_id)
        evidence = simpledialog.askstring(
            "Zgłoszenie ukończenia",
            "Opisz wykonane ćwiczenia i dowody osiągnięcia poziomu (8–1000 znaków):",
            parent=self.window,
        )
        if evidence is None:
            return
        try:
            self.company.submit_employee_training(
                training_id, training["employee_id"], evidence,
            )
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie zgłoszono ukończenia", str(exc), parent=self.window)

    def assess_employee_training(self) -> None:
        training_id = self._selected_employee_training_id()
        if not training_id:
            messagebox.showwarning("Wybór szkolenia", "Najpierw wybierz szkolenie.", parent=self.window)
            return
        try:
            report = self.company.get_employee_training_assessment(training_id)
            lines = [
                f'Status: {report["status"]}',
                f'Gotowość: {report["readiness"]}',
                (
                    f'Postęp modułów: {report["completed_module_count"]}/'
                    f'{report["module_count"]} ({report["module_progress_percent"]}%)'
                    if report["module_progress_percent"] is not None
                    else "Brak programu modułowego."
                ),
                f'Dowód końcowy: {"jest" if report["final_evidence_present"] else "brak"}',
                "",
            ]
            for module in report["modules"]:
                lines.append(
                    f'{module["module_id"]}: '
                    f'{"ukończony" if module["completed"] else "nieukończony"}; '
                    f'dowód: {module["evidence_characters"]} znaków; '
                    f'kryteria: {module["criteria_count"]}'
                )
            lines.extend(["", report["assessment_note"]])
            messagebox.showinfo(
                "Raport kompletności dowodów",
                "\n".join(lines),
                parent=self.window,
            )
        except SimulationError as exc:
            messagebox.showerror("Nie można ocenić szkolenia", str(exc), parent=self.window)

    def review_employee_training(self) -> None:
        training_id = self._selected_employee_training_id()
        if not training_id:
            messagebox.showwarning("Wybór szkolenia", "Najpierw wybierz szkolenie.", parent=self.window)
            return
        decision = simpledialog.askstring(
            "Ocena szkolenia", "Wpisz ACCEPTED albo REJECTED:",
            parent=self.window,
        )
        if not decision:
            return
        decision = decision.strip().upper()
        if decision not in {"ACCEPTED", "REJECTED"}:
            messagebox.showerror(
                "Nieprawidłowa decyzja", "Dozwolone decyzje: ACCEPTED lub REJECTED.",
                parent=self.window,
            )
            return
        if decision == "ACCEPTED" and not messagebox.askyesno(
            "Potwierdź akceptację",
            "Akceptacja podniesie poziom kompetencji i oznaczy ją jako zweryfikowaną. Kontynuować?",
            parent=self.window,
        ):
            return
        feedback = simpledialog.askstring(
            "Ocena szkolenia", "Uwagi recenzenta (opcjonalnie):",
            parent=self.window,
        )
        if feedback is None:
            return
        criterion_results = None
        if decision == "ACCEPTED":
            checklist = self.company.get_employee_training_review_checklist(training_id)
            if checklist["requires_criterion_review"]:
                criterion_results = {}
                for criterion in checklist["criteria"]:
                    status = simpledialog.askstring(
                        "Weryfikacja kryterium",
                        f'{criterion["module_title"]}\\n{criterion["description"]}\\n'
                        "Wpisz MET, NOT_MET albo NEEDS_MORE_EVIDENCE:",
                        parent=self.window,
                    )
                    if status is None:
                        return
                    status = status.strip().upper()
                    if status not in {"MET", "NOT_MET", "NEEDS_MORE_EVIDENCE"}:
                        messagebox.showerror(
                            "Nieprawidłowa ocena",
                            "Dozwolone wartości: MET, NOT_MET, NEEDS_MORE_EVIDENCE.",
                            parent=self.window,
                        )
                        return
                    note = simpledialog.askstring(
                        "Uzasadnienie kryterium",
                        "Uzasadnienie lub odnośnik do dowodu (opcjonalnie):",
                        parent=self.window,
                    )
                    if note is None:
                        return
                    criterion_results[criterion["criterion_id"]] = {
                        "status": status,
                        "note": note,
                    }
                if any(item["status"] != "MET" for item in criterion_results.values()):
                    messagebox.showwarning(
                        "Brak podstaw do akceptacji",
                        "Nie wszystkie kryteria mają status MET. Szkolenie nie zostanie zaakceptowane.",
                        parent=self.window,
                    )
                    return
        try:
            self.company.review_employee_training(
                training_id, decision, reviewer_id="OWNER", feedback=feedback,
                criterion_results=criterion_results,
            )
            self.refresh()
            messagebox.showinfo(
                "Ocena zapisana",
                f"Wynik szkolenia: {decision}.",
                parent=self.window,
            )
        except SimulationError as exc:
            messagebox.showerror("Nie oceniono szkolenia", str(exc), parent=self.window)

    def assign_work_item(self) -> None:
        work_item_id = self._selected_work_item_id()
        if not work_item_id:
            messagebox.showwarning("Wybór zadania", "Najpierw wybierz zadanie.", parent=self.window)
            return
        assignee = simpledialog.askstring(
            "Przydziel zadanie",
            "Podaj ID pracownika z aktywnym wpisem HR:",
            parent=self.window,
        )
        if not assignee:
            return
        try:
            self.company.assign_work_item(work_item_id, assignee.strip())
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie przydzielono zadania", str(exc), parent=self.window)

    def accept_work_item(self) -> None:
        work_item_id = self._selected_work_item_id()
        if not work_item_id:
            messagebox.showwarning("Wybór zadania", "Najpierw wybierz zadanie.", parent=self.window)
            return
        if not messagebox.askyesno(
            "Akceptacja wyniku",
            "Czy akceptujesz wynik tego zadania? Akceptacja jest zapisywana w historii symulacji.",
            parent=self.window,
        ):
            return
        try:
            self.company.review_work_item(work_item_id, "ACCEPTED")
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie zaakceptowano wyniku", str(exc), parent=self.window)

    def request_work_item_changes(self) -> None:
        work_item_id = self._selected_work_item_id()
        if not work_item_id:
            messagebox.showwarning("Wybór zadania", "Najpierw wybierz zadanie.", parent=self.window)
            return
        feedback = simpledialog.askstring(
            "Poproś o poprawę",
            "Wskaż, co agent ma poprawić:",
            parent=self.window,
        )
        if not feedback:
            return
        try:
            self.company.review_work_item(work_item_id, "CHANGES_REQUESTED", feedback)
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie zapisano uwag", str(exc), parent=self.window)

    def cancel_work_item(self) -> None:
        work_item_id = self._selected_work_item_id()
        if not work_item_id:
            messagebox.showwarning("Wybór zadania", "Najpierw wybierz zadanie.", parent=self.window)
            return
        reason = simpledialog.askstring(
            "Anuluj zadanie",
            "Powód anulowania:",
            parent=self.window,
        )
        if not reason:
            return
        try:
            self.company.cancel_work_item(work_item_id, reason)
            self.refresh()
        except SimulationError as exc:
            messagebox.showerror("Nie anulowano zadania", str(exc), parent=self.window)

    def run_day(self) -> None:
        try:
            result = self.company.run_days(1)
            self.refresh()
            messagebox.showinfo(
                "Dzień symulacji zakończony",
                f"Nowy czas symulacji: {result['report']['simulation_time']}",
                parent=self.window,
            )
        except (SimulationError, IntegrityError, OSError, ValueError) as exc:
            messagebox.showerror("Nie wykonano cyklu dnia", str(exc), parent=self.window)

    def show_audit(self) -> None:
        try:
            report = self.engine.audit()
            messagebox.showinfo(
                "Audyt dziennika symulacji",
                (
                    f"Integralność: {'OK' if report['ok'] else 'BŁĄD'}\n"
                    f"Zdarzenia: {report['event_count']}\n"
                    f"Ostatnia sekwencja: {report['last_sequence']}\n"
                    f"Czas symulacji: {report['simulation_time']}\n"
                    f"Sandbox: {report['sandbox']}"
                ),
                parent=self.window,
            )
        except (SimulationError, IntegrityError, OSError, ValueError) as exc:
            messagebox.showerror("Błąd audytu", str(exc), parent=self.window)


def open_company_simulator(repository_root: Path, parent: tk.Misc | None = None) -> CompanySimulationWindow:
    if parent is None:
        root = tk.Tk()
        root.withdraw()
        window = CompanySimulationWindow(repository_root, root)
        window.window.protocol("WM_DELETE_WINDOW", root.destroy)
        root.mainloop()
        return window
    return CompanySimulationWindow(repository_root, parent)
