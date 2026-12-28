from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from .communication import CommunicationError, CommunicationService


class CommunicationWindow:
    """Administrator-operated local message center; it does not launch agents."""

    def __init__(self, root: tk.Tk, service: CommunicationService):
        if not service.enabled:
            raise CommunicationError("Communication must be explicitly enabled before opening the GUI.")
        self.root = root
        self.service = service
        self.root.title("AI Society — Agent Communication")
        self.root.geometry("1050x700")
        self.agent_ids = sorted(service.agents)
        self._build()
        if self.agent_ids:
            self.agent_box.current(0)
            self.refresh()

    def _build(self) -> None:
        outer = ttk.Frame(self.root, padding=10)
        outer.pack(fill="both", expand=True)
        header = ttk.Frame(outer)
        header.pack(fill="x")
        ttk.Label(header, text="Tożsamość agenta", font=("TkDefaultFont", 10, "bold")).pack(side="left")
        self.agent_var = tk.StringVar()
        self.agent_box = ttk.Combobox(header, textvariable=self.agent_var, values=self.agent_ids, state="readonly", width=28)
        self.agent_box.pack(side="left", padx=8)
        self.agent_box.bind("<<ComboboxSelected>>", lambda _event: self.refresh())
        ttk.Button(header, text="Odśwież", command=self.refresh).pack(side="left")

        panes = ttk.Panedwindow(outer, orient="horizontal")
        panes.pack(fill="both", expand=True, pady=10)
        left = ttk.Frame(panes, padding=5)
        right = ttk.Frame(panes, padding=5)
        panes.add(left, weight=3)
        panes.add(right, weight=2)

        ttk.Label(left, text="Skrzynka odbiorcza").pack(anchor="w")
        self.inbox = tk.Listbox(left, height=18, exportselection=False)
        self.inbox.pack(fill="both", expand=True)
        self.inbox.bind("<<ListboxSelect>>", self.show_selected)
        ttk.Label(left, text="Treść wiadomości").pack(anchor="w", pady=(8, 0))
        self.preview = tk.Text(left, height=10, wrap="word", state="disabled")
        self.preview.pack(fill="both", expand=True)

        ttk.Label(right, text="Nowa wiadomość").pack(anchor="w")
        ttk.Label(right, text="Odbiorca (ID)").pack(anchor="w", pady=(8, 0))
        self.to_var = tk.StringVar()
        self.to_box = ttk.Combobox(right, textvariable=self.to_var, values=self.agent_ids, state="readonly")
        self.to_box.pack(fill="x")
        ttk.Label(right, text="Typ").pack(anchor="w", pady=(8, 0))
        self.type_var = tk.StringVar(value="DIRECT")
        ttk.Combobox(right, textvariable=self.type_var, values=("DIRECT", "INTERNAL", "OFFICIAL", "PUBLIC"), state="readonly").pack(fill="x")
        ttk.Label(right, text="Temat").pack(anchor="w", pady=(8, 0))
        self.subject = ttk.Entry(right)
        self.subject.pack(fill="x")
        ttk.Label(right, text="Treść").pack(anchor="w", pady=(8, 0))
        self.body = tk.Text(right, height=12, wrap="word")
        self.body.pack(fill="both", expand=True)
        ttk.Button(right, text="Wyślij", command=self.send).pack(anchor="e", pady=8)
        ttk.Label(right, text="Panel administratora. Nie uruchamia agentów ani modeli.", wraplength=260).pack(anchor="w", pady=8)

    def refresh(self) -> None:
        agent_id = self.agent_var.get()
        self.inbox.delete(0, tk.END)
        self.messages = self.service.inbox(agent_id) if agent_id else []
        for message in self.messages:
            self.inbox.insert(tk.END, f'{message["timestamp"][:19]} | {message["type"]} | {message["sender_id"]} | {message["subject"]}')

    def show_selected(self, _event=None) -> None:
        selection = self.inbox.curselection()
        if not selection:
            return
        message = self.messages[selection[0]]
        text = (
            f'Od: {message["sender_id"]}\n'
            f'Do: {", ".join(message["recipient_ids"])}\n'
            f'Typ: {message["type"]}\n'
            f'Temat: {message["subject"]}\n'
            f'Data: {message["timestamp"]}\n'
            f'Status: {message["status"]}\n\n{message["body"]}'
        )
        self.preview.configure(state="normal")
        self.preview.delete("1.0", tk.END)
        self.preview.insert("1.0", text)
        self.preview.configure(state="disabled")

    def send(self) -> None:
        sender = self.agent_var.get()
        recipient = self.to_var.get()
        kind = self.type_var.get()
        subject = self.subject.get().strip()
        body = self.body.get("1.0", tk.END).strip()
        recipients = None if kind == "PUBLIC" else ([recipient] if kind != "INTERNAL" else ([recipient] if recipient else None))
        try:
            self.service.send(sender, recipients, subject, body, message_type=kind)
        except CommunicationError as exc:
            messagebox.showerror("Nie wysłano", str(exc), parent=self.root)
            return
        self.subject.delete(0, tk.END)
        self.body.delete("1.0", tk.END)
        self.refresh()
        messagebox.showinfo("Wysłano", "Wiadomość została zapisana w lokalnej skrzynce.", parent=self.root)


def launch_communication_gui(service: CommunicationService) -> None:
    root = tk.Tk()
    CommunicationWindow(root, service)
    root.mainloop()
