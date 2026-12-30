from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from .communication import CommunicationError, CommunicationService


MESSAGE_TYPES = ("DIRECT", "INTERNAL", "OFFICIAL", "PUBLIC", "DEV")


def visible_mailbox_agent_ids(service: CommunicationService, admin_actor) -> list[str]:
    return sorted(
        agent_id for agent_id, row in service.agents.items()
        if admin_actor.organization_id == "GLOBAL"
        or service._organization(row) == admin_actor.organization_id
    )


class CommunicationWindow:
    """Administrator-operated local message center; it does not launch agents."""

    def __init__(self, root: tk.Tk, service: CommunicationService, admin_actor):
        if not service.enabled:
            raise CommunicationError("Communication must be explicitly enabled before opening the GUI.")
        if admin_actor is None:
            raise CommunicationError("A verified administrator identity is required.")
        self.root = root
        self.service = service
        self.admin_actor = admin_actor
        self.root.title("AI Society — Agent Manager v2")
        self.root.geometry("1240x780")
        self.agent_ids = visible_mailbox_agent_ids(service, admin_actor)
        self.messages: list[dict] = []
        self.threads: list[dict] = []
        self.current_thread_messages: list[dict] = []
        self.current_thread_id: str | None = None
        self._build()
        if self.agent_ids:
            self.agent_box.current(0)
            self.refresh()

    def _build(self) -> None:
        outer = ttk.Frame(self.root, padding=10)
        outer.pack(fill="both", expand=True)

        header = ttk.Frame(outer)
        header.pack(fill="x")
        ttk.Label(header, text="Widok administratora — skrzynka", font=("TkDefaultFont", 10, "bold")).pack(side="left")
        self.agent_var = tk.StringVar()
        self.agent_box = ttk.Combobox(header, textvariable=self.agent_var, values=self.agent_ids, state="readonly", width=28)
        self.agent_box.pack(side="left", padx=8)
        self.agent_box.bind("<<ComboboxSelected>>", lambda _event: self.refresh())
        ttk.Button(header, text="Odśwież", command=self.refresh).pack(side="left")
        ttk.Label(header, text="Wyszukaj").pack(side="left", padx=(18, 5))
        self.search_var = tk.StringVar()
        search = ttk.Entry(header, textvariable=self.search_var, width=30)
        search.pack(side="left")
        search.bind("<KeyRelease>", lambda _event: self.refresh())
        ttk.Label(header, text="Filtr typu").pack(side="left", padx=(12, 5))
        self.filter_var = tk.StringVar(value="ALL")
        filter_box = ttk.Combobox(header, textvariable=self.filter_var, values=("ALL", *MESSAGE_TYPES), state="readonly", width=12)
        filter_box.pack(side="left")
        filter_box.bind("<<ComboboxSelected>>", lambda _event: self.refresh())

        panes = ttk.Panedwindow(outer, orient="horizontal")
        panes.pack(fill="both", expand=True, pady=10)
        left = ttk.Frame(panes, padding=5)
        right = ttk.Frame(panes, padding=8)
        panes.add(left, weight=3)
        panes.add(right, weight=2)

        self.tabs = ttk.Notebook(left)
        self.tabs.pack(fill="both", expand=True)
        inbox_tab = ttk.Frame(self.tabs, padding=5)
        sent_tab = ttk.Frame(self.tabs, padding=5)
        thread_tab = ttk.Frame(self.tabs, padding=5)
        self.tabs.add(inbox_tab, text="Odebrane")
        self.tabs.add(sent_tab, text="Wysłane")
        self.tabs.add(thread_tab, text="Wątki")
        self.thread_tab = thread_tab
        self.inbox = tk.Listbox(inbox_tab, height=20, exportselection=False)
        self.inbox.pack(fill="both", expand=True)
        self.sent_list = tk.Listbox(sent_tab, height=20, exportselection=False)
        self.sent_list.pack(fill="both", expand=True)
        self.thread_list = tk.Listbox(thread_tab, height=20, exportselection=False)
        self.thread_list.pack(fill="both", expand=True)
        self.inbox.bind("<<ListboxSelect>>", lambda _event: self.show_selected(self.inbox))
        self.sent_list.bind("<<ListboxSelect>>", lambda _event: self.show_selected(self.sent_list))
        self.thread_list.bind("<<ListboxSelect>>", lambda _event: self.show_thread())

        ttk.Label(left, text="Podgląd wiadomości").pack(anchor="w", pady=(8, 0))
        self.preview = tk.Text(left, height=13, wrap="word", state="disabled")
        self.preview.pack(fill="both", expand=True)
        ttk.Button(left, text="Odpowiedz nadawcy", command=self.reply).pack(anchor="e", pady=(6, 0))

        ttk.Label(right, text="Nowa wiadomość", font=("TkDefaultFont", 11, "bold")).pack(anchor="w")
        ttk.Label(right, text="Nadawca (ID; administrator wybiera tożsamość)").pack(anchor="w", pady=(8, 0))
        self.sender_var = tk.StringVar()
        self.sender_box = ttk.Combobox(right, textvariable=self.sender_var, values=self.agent_ids, state="readonly")
        self.sender_box.pack(fill="x")
        self.sender_box.bind("<<ComboboxSelected>>", lambda _event: self._sync_identity())
        ttk.Label(right, text="Odbiorcy (ID, oddziel przecinkami; puste dla PUBLIC/rozgłoszenia INTERNAL)").pack(anchor="w", pady=(8, 0))
        self.to_var = tk.StringVar()
        ttk.Entry(right, textvariable=self.to_var).pack(fill="x")
        ttk.Label(right, text="Typ wiadomości").pack(anchor="w", pady=(8, 0))
        self.type_var = tk.StringVar(value="DIRECT")
        ttk.Combobox(right, textvariable=self.type_var, values=MESSAGE_TYPES, state="readonly").pack(fill="x")
        ttk.Label(right, text="Temat").pack(anchor="w", pady=(8, 0))
        self.subject = ttk.Entry(right)
        self.subject.pack(fill="x")
        ttk.Label(right, text="Treść").pack(anchor="w", pady=(8, 0))
        self.body = tk.Text(right, height=16, wrap="word")
        self.body.pack(fill="both", expand=True)
        self.reply_to: str | None = None
        ttk.Button(right, text="Wyślij jako wybrany agent", command=self.send).pack(anchor="e", pady=8)
        ttk.Label(
            right,
            text="Panel administracyjny może przeglądać treść wszystkich skrzynek. Lokalny JSONL nie jest szyfrowany end-to-end ani prywatny wobec administratora komputera. Nie wysyłaj tu sekretów ani danych poufnych.",
            wraplength=330,
        ).pack(anchor="w", pady=8)

    def _sync_identity(self) -> None:
        self.agent_var.set(self.sender_var.get())
        self.refresh()

    def _current_messages(self) -> list[dict]:
        agent_id = self.agent_var.get()
        return self.service.admin_inbox(agent_id, self.admin_actor) if agent_id else []

    def refresh(self) -> None:
        agent_id = self.agent_var.get()
        if self.sender_var.get() != agent_id:
            self.sender_var.set(agent_id)
        incoming = self.service.admin_inbox(agent_id, self.admin_actor) if agent_id else []
        outgoing = self.service.admin_sent(agent_id, self.admin_actor) if agent_id else []
        threads = self.service.admin_threads(agent_id, self.admin_actor) if agent_id else []
        self.current_thread_messages = []
        self.current_thread_id = None
        query = self.search_var.get().strip().casefold()
        kind = self.filter_var.get()

        def filtered(items: list[dict]) -> list[dict]:
            result = []
            for item in items:
                haystack = " ".join((item.get("subject", ""), item.get("body", ""), item.get("sender_id", ""), " ".join(item.get("recipient_ids", [])))).casefold()
                if kind != "ALL" and item.get("type") != kind:
                    continue
                if query and query not in haystack:
                    continue
                result.append(item)
            return result

        self.incoming = filtered(incoming)
        self.outgoing = filtered(outgoing)
        self.threads = [
            thread for thread in threads
            if (kind == "ALL" or thread.get("latest_type") == kind)
            and (
                not query
                or query in " ".join((
                    thread.get("latest_subject", ""),
                    thread.get("latest_sender_id", ""),
                    " ".join(thread.get("participants", [])),
                    thread.get("thread_id", ""),
                )).casefold()
            )
        ]
        self._fill_list(self.inbox, self.incoming)
        self._fill_list(self.sent_list, self.outgoing)
        self._fill_thread_list()
        self.preview.configure(state="normal")
        self.preview.delete("1.0", tk.END)
        self.preview.configure(state="disabled")

    def _fill_thread_list(self) -> None:
        self.thread_list.delete(0, tk.END)
        for thread in self.threads:
            self.thread_list.insert(
                tk.END,
                f'{thread["latest_timestamp"][:19]} | {thread["message_count"]} wiadomości '
                f'({thread["unread_count"]} nieprzeczytanych) | '
                f'{thread["latest_sender_id"]} | {thread["latest_subject"]}',
            )

    @staticmethod
    def _fill_list(widget: tk.Listbox, messages: list[dict]) -> None:
        widget.delete(0, tk.END)
        for message in messages:
            widget.insert(
                tk.END,
                f'{message["timestamp"][:19]} | {message["type"]} | {message["status"]} | {message["sender_id"]} | {message["subject"]}',
            )

    def show_selected(self, widget: tk.Listbox) -> None:
        selection = widget.curselection()
        if not selection:
            return
        messages = self.incoming if widget is self.inbox else self.outgoing
        message = messages[selection[0]]
        recipient_status = ", ".join(
            f"{recipient}: {details['status']}"
            for recipient, details in message.get("recipient_status", {}).items()
        )
        text = (
            f'Od: {message["sender_id"]}\n'
            f'Do: {", ".join(message["recipient_ids"])}\n'
            f'Status odbiorców: {recipient_status or "brak"}\n'
            f'Odpowiedź: {message.get("replied_by") or "brak"}\n'
            f'Typ: {message["type"]}\n'
            f'Klasyfikacja: {message["classification"]}\n'
            f'Temat: {message["subject"]}\n'
            f'Data: {message["timestamp"]}\n'
            f'Wątek: {message["thread_id"]}\n'
            f'ID: {message["message_id"]}\n'
            f'Status: {message["status"]}\n\n{message["body"]}'
        )
        self.preview.configure(state="normal")
        self.preview.delete("1.0", tk.END)
        self.preview.insert("1.0", text)
        self.preview.configure(state="disabled")

    def show_thread(self) -> None:
        selection = self.thread_list.curselection()
        if not selection:
            return
        thread = self.threads[selection[0]]
        agent_id = self.agent_var.get()
        messages = self.service.admin_thread(
            agent_id, thread["thread_id"], self.admin_actor
        )
        self.current_thread_id = thread["thread_id"]
        self.current_thread_messages = messages
        blocks = []
        for message in messages:
            recipient_status = ", ".join(
                f"{recipient}: {details['status']}"
                for recipient, details in message.get("recipient_status", {}).items()
            )
            blocks.append(
                f'{message["timestamp"]} | {message["sender_id"]} -> '
                f'{", ".join(message["recipient_ids"])}\\n'
                f'{message["subject"]} | {message["type"]} | '
                f'{message["status"]} | {recipient_status or "brak"}\\n\\n'
                f'{message["body"]}'
            )
        self.preview.configure(state="normal")
        self.preview.delete("1.0", tk.END)
        self.preview.insert("1.0", "\\n\\n" + ("-" * 48) + "\\n\\n".join(blocks))
        self.preview.configure(state="disabled")

    def reply(self) -> None:
        if self.tabs.select() == str(self.thread_tab):
            if not self.current_thread_messages:
                messagebox.showwarning("Brak wyboru", "Wybierz wątek.", parent=self.root)
                return
            agent_id = self.agent_var.get()
            message = self.current_thread_messages[-1]
            if message["sender_id"] == agent_id:
                recipients = [
                    recipient for recipient in message.get("recipient_ids", [])
                    if recipient != agent_id
                ]
            elif agent_id in message.get("recipient_ids", []):
                recipients = [message["sender_id"]]
            else:
                recipients = []
            if not recipients:
                messagebox.showwarning(
                    "Brak odbiorcy", "Nie można odpowiedzieć w tym wątku.", parent=self.root
                )
                return
            self.to_var.set(", ".join(recipients))
            self.subject.delete(0, tk.END)
            subject = message["subject"]
            self.subject.insert(0, subject if subject.lower().startswith("re:") else f"Re: {subject}")
            self.reply_to = message["message_id"]
            self.type_var.set("DIRECT")
            self.body.delete("1.0", tk.END)
            self.body.focus_set()
            return
        selection = self.inbox.curselection()
        if not selection:
            messagebox.showwarning("Brak wyboru", "Wybierz wiadomość z Odebranych.", parent=self.root)
            return
        message = self.incoming[selection[0]]
        self.to_var.set(message["sender_id"])
        self.subject.delete(0, tk.END)
        subject = message["subject"]
        self.subject.insert(0, subject if subject.lower().startswith("re:") else f"Re: {subject}")
        self.reply_to = message["message_id"]
        self.type_var.set("DIRECT")
        self.body.delete("1.0", tk.END)
        self.body.focus_set()

    def send(self) -> None:
        sender = self.sender_var.get()
        kind = self.type_var.get()
        subject = self.subject.get().strip()
        body = self.body.get("1.0", tk.END).strip()
        raw_recipients = self.to_var.get().strip()
        recipients = [part.strip() for part in raw_recipients.split(",") if part.strip()]
        try:
            self.service.admin_send(
                sender_id=sender,
                recipient_ids=None if kind == "PUBLIC" or (kind == "INTERNAL" and not recipients) else recipients,
                subject=subject,
                body=body,
                message_type=kind,
                reply_to=self.reply_to,
                actor=self.admin_actor,
            )
        except CommunicationError as exc:
            messagebox.showerror("Nie wysłano", str(exc), parent=self.root)
            return
        self.subject.delete(0, tk.END)
        self.body.delete("1.0", tk.END)
        self.to_var.set("")
        self.reply_to = None
        self.refresh()
        messagebox.showinfo("Wysłano", "Wiadomość została zapisana w lokalnej skrzynce.", parent=self.root)


def launch_communication_gui(service: CommunicationService, admin_actor) -> None:
    root = tk.Tk()
    CommunicationWindow(root, service, admin_actor)
    root.mainloop()
