from __future__ import annotations

import tkinter as tk
from datetime import timedelta
from pathlib import Path
from tkinter import messagebox, simpledialog, ttk

from .bootstrap import seed_registry_snapshot
from .companies import CompanySimulator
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
        work_tab = ttk.Frame(tabs, padding=8)
        tabs.add(company_tab, text="Firmy i zatrudnienie")
        tabs.add(work_tab, text="Zadania firmowe")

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
        ttk.Button(toolbar, text="Akceptuj wynik", command=self.accept_work_item).pack(side="left", padx=4)
        ttk.Button(toolbar, text="Poproś o poprawę", command=self.request_work_item_changes).pack(side="left", padx=4)
        ttk.Button(toolbar, text="Anuluj", command=self.cancel_work_item).pack(side="left", padx=4)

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
            totals = report["totals"]
            self.summary_var.set(
                f"Czas symulacji: {report['simulation_time']} | Firmy: {totals['organizations']} "
                f"| Pracownicy: {totals['employees']} | Aktywni: {totals['active_employees']} "
                f"| Runtime gotowy: {totals['runtime_ready_employees']} "
                f"| Wakaty: {totals['vacancies']} | Zadania: {totals['work_items']}"
            )
            self.status_var.set(
                "SANDBOX — dane lokalne | księgowanie wyłączone | uruchamianie agentów: tylko po weryfikacji"
            )
        except (SimulationError, IntegrityError, OSError, ValueError) as exc:
            messagebox.showerror("Błąd symulatora", str(exc), parent=self.window)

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

        ttk.Label(frame, text="Termin za godzin").grid(row=4, column=0, sticky="w", pady=4)
        due_var = tk.StringVar()
        ttk.Entry(frame, textvariable=due_var).grid(row=4, column=1, sticky="ew", pady=4)

        ttk.Label(frame, text="Opis").grid(row=5, column=0, sticky="nw", pady=4)
        description = tk.Text(frame, height=9, wrap="word")
        description.grid(row=5, column=1, sticky="nsew", pady=4)
        frame.columnconfigure(1, weight=1)
        frame.rowconfigure(5, weight=1)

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


def open_company_simulator(repository_root: Path, parent: tk.Misc | None = None) -> None:
    if parent is None:
        root = tk.Tk()
        root.withdraw()
        window = CompanySimulationWindow(repository_root, root)
        window.window.protocol("WM_DELETE_WINDOW", root.destroy)
        root.mainloop()
        return
    CompanySimulationWindow(repository_root, parent)
