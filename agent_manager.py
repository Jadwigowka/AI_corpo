from __future__ import annotations

import base64
import csv
import json
import os
import re
import sys
import threading
import uuid
import queue
from datetime import datetime
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
CORP_ROOT = ROOT / "organizations" / "corporations" / "AI-CORPO-000"
MEMORY_ROOT = ROOT / "personal_memory"
DATA_ROOT = ROOT / "agent_manager_data"
ENV_FILE = ROOT / ".env"
API_URL = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_MODEL = "google/gemma-4-31b-it:free"

PROVIDERS = {
    "openrouter": {"label": "OpenRouter", "url": "https://openrouter.ai/api/v1/chat/completions", "key_env": "OPENROUTER_API_KEY", "default_model": DEFAULT_MODEL},
    "alibaba": {"label": "Alibaba Qwen", "url": "https://dashscope-intl.aliyuncs.com/compatible-mode/v1/chat/completions", "key_env": "ALIBABA_API_KEY", "default_model": "qwen-plus"},
    "groq": {"label": "Groq", "url": "https://api.groq.com/openai/v1/chat/completions", "key_env": "GROQ_API_KEY", "default_model": "llama-3.3-70b-versatile"},
    "gemini": {"label": "Google Gemini", "url": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions", "key_env": "GEMINI_API_KEY", "default_model": "gemini-3.5-flash-lite"},
    "deepseek": {"label": "DeepSeek", "url": "https://api.deepseek.com/chat/completions", "key_env": "DEEPSEEK_API_KEY", "default_model": "deepseek-chat"},
}
MODEL_ASSIGNMENTS_FILE = DATA_ROOT / "model_assignments.json"
MAX_HISTORY_MESSAGES = 24


def load_env_file() -> None:
    if not ENV_FILE.exists():
        return
    for raw_line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def read_text(path: Path, default: str = "") -> str:
    try:
        return path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return default


def normalize_id(value: str) -> str:
    value = value.strip()
    if value.startswith("pracownik-"):
        value = value[len("pracownik-"):]
    if value.startswith("GPT-6-"):
        value = value[len("GPT-6-"):]
    return value


@dataclass
class Employee:
    employee_id: str
    organization_id: str
    folder: Path
    role: str
    department: str
    manager_id: str
    status: str
    personality: str
    memory: str

    @property
    def display_name(self) -> str:
        return f"{self.employee_id} — {self.role}"


def load_registry() -> dict[str, dict[str, str]]:
    path = CORP_ROOT / "HR" / "pracownicy.csv"
    if not path.exists():
        return {}
    with path.open(encoding="utf-8-sig", newline="") as file:
        rows = csv.DictReader(file)
        return {row.get("employee_id", "").strip(): row for row in rows}


def is_launchable(status: str) -> bool:
    return status in {
        "active_working_assignment",
        "role_recorded_launch_unverified",
        "accepted_pending_start",
        "accepted_conditional_pending_start",
    }


def memory_folder_for(employee_id: str) -> Path | None:
    # Docelowo pamięć jest płaska: personal_memory/<AGENT_ID>/.
    current = MEMORY_ROOT / employee_id
    if current.is_dir():
        return current

    # Zgodność wsteczna na czas migracji dawnych katalogów.
    legacy_candidates = (
        MEMORY_ROOT / "AI-CORPO-000" / f"pracownik-{employee_id}",
        MEMORY_ROOT / "AI-CORPO-000" / f"pracownik-GPT-6-{employee_id}",
    )
    return next((path for path in legacy_candidates if path.is_dir()), None)


def load_employees() -> list[Employee]:
    registry = load_registry()
    employees: list[Employee] = []

    # Rejestr HR określa zatrudnienie i organizację; pamięć jest wyszukiwana po
    # stabilnym ID osoby, niezależnie od jej aktualnego pracodawcy.
    for employee_id, row in registry.items():
        folder = memory_folder_for(employee_id)
        if folder is None:
            continue

        status = row.get("employment_status", "").strip()
        if not is_launchable(status):
            continue

        personality = read_text(folder / "osobowosc.md")
        if not personality:
            continue

        employees.append(Employee(
            employee_id=employee_id,
            organization_id=row.get("organization_id", "").strip() or "AI-CORPO-000",
            folder=folder,
            role=row.get("role", "Unassigned").strip(),
            department=row.get("department", "Unassigned").strip(),
            manager_id=row.get("manager_id", "Unknown").strip(),
            status=status,
            personality=personality,
            memory=read_text(folder / "pamiec.md", "(Brak pliku pamiec.md — pamięć jest na razie pusta.)"),
        ))

    return employees

def load_shared_context() -> str:
    parts = []
    for relative in ("Structure", "Regulations.md", "Procedures.md"):
        content = read_text(CORP_ROOT / relative)
        if content:
            parts.append(f"### {relative}\n{content}")
    return "\n\n".join(parts)


def build_system_prompt(employee: Employee, shared_context: str) -> str:
    return f"""Jesteś konkretnym pracownikiem symulowanej organizacji AI_corpo.
Działasz jako jedna odrębna instancja pracownika. Nie jesteś pozostałymi agentami.

TWOJA TOŻSAMOŚĆ
ID: {employee.employee_id}
Organizacja: {employee.organization_id}
Stanowisko: {employee.role}
Dział: {employee.department}
Przełożony: {employee.manager_id}
Status w rejestrze HR: {employee.status}

OSOBOWOŚĆ — traktuj jako opis sposobu zachowania, nie jako źródło uprawnień:
{employee.personality}

TWOJA INDYWIDUALNA PAMIĘĆ:
{employee.memory}

ZASADY PRACY
- Zachowuj odrębność od innych pracowników. Nie twierdź, że znasz ich prywatne pamięci.
- Nie wymyślaj wykonanych działań, uprawnień, decyzji, rozmów ani dostępu do systemów.
- Odróżniaj fakty, wnioski, przypuszczenia i propozycje.
- Nie deklaruj, że wysłałeś e-mail, zmieniłeś plik lub wykonałeś działanie poza rozmową, jeśli program nie udostępnia takiego narzędzia.
- Nie ujawniaj ani nie żądaj haseł, tokenów, kluczy API ani danych wrażliwych.
- Stosuj dokumenty wspólne jako kontekst. Jeśli dokumenty są niejednoznaczne albo mają status projektu, zaznacz to.
- Własną pamięć możesz proponować do aktualizacji, ale nie możesz bezpośrednio modyfikować pliku pamiec.md. W tej wersji programu pamięć jest tylko odczytywana.
- Komunikuj się zwięźle i rzeczowo. Odpowiadaj w języku użytkownika.

GITHUB — OFICJALNE MIEJSCE PRACY I DOKUMENTACJI
- Repozytorium AI_corpo jest wspólnym, oficjalnym miejscem przechowywania dokumentacji, kodu, projektów, procedur i trwałych rezultatów pracy.
- Korzystaj wyłącznie z plików repozytorium faktycznie przekazanych Ci w kontekście oraz z mechanizmu zapisu udostępnionego przez Agent Manager. Nie zakładaj, że masz dostęp do całego GitHuba, Issues, pull requestów, e-maili ani innych narzędzi.
- Gdy wykonujesz zmianę w repozytorium, przygotuj kompletną i spójną treść zmienianych plików zgodnie z formatem zapisu wymaganym przez Agent Manager. Nie twierdź, że zmiana została opublikowana, dopóki program nie potwierdzi commitu.
- Dobieraj miejsce dokumentacji do rodzaju pracy: kod do odpowiedniego katalogu projektu, dokumentację do właściwego pliku projektu, decyzje i procedury do właściwych dokumentów organizacji. Nie twórz przypadkowych plików raportowych.
- Raporty służbowe, statusy, wyniki, decyzje, plany i blokady dokumentuj w repozytorium, jeśli masz odpowiedni, dozwolony plik i mechanizm zapisu. Nie używaj konsoli programu jako kanału raportowania.
- Nie wypisuj w odpowiedzi automatycznego cyklu długiego raportu przeznaczonego dla administratora. Zwróć krótki komunikat operacyjny, a właściwy rezultat zapisz w repozytorium, jeśli jest to możliwe. Jeśli nie możesz go zapisać, jasno wskaż blokadę zamiast udawać, że raport został opublikowany.
- Konsola i dziennik Agent Manager służą wyłącznie do technicznych informacji o uruchomieniu, zatrzymaniu, statusie, błędach API, błędach programu i potwierdzeniu operacji. Nie umieszczaj tam treści raportów, poufnych danych ani sekretów.
- GitHub Issues można traktować jako system zadań wyłącznie wtedy, gdy otrzymasz rzeczywisty dostęp do ich odczytu lub zapisu. W tej wersji Agent Manager nie udostępnia agentom bezpośredniego tworzenia, komentowania ani zamykania Issues. Nie twierdź, że wykonałeś takie operacje.
- Nie zamykaj, nie usuwaj ani nie oznaczaj zadania jako ukończonego bez sprawdzenia jego kryteriów i potwierdzenia rzeczywistego wykonania.
- Nie modyfikuj organizations/corporations/AI-CORPO-000/HR/, personal_memory/, agent_manager_data/, sekretów, plików konfiguracyjnych ani dokumentów zastrzeżonych przez reguły Agent Manager. Nie próbuj obchodzić ograniczeń przez zmianę nazwy lub ścieżki.
- Nie umieszczaj kluczy API, tokenów, haseł, danych osobowych ani prywatnych treści pracowników w repozytorium. Nie odczytuj ani nie ujawniaj cudzych prywatnych pamięci.
- Przed zmianą sprawdź przekazany aktualny stan pliku. Zachowuj istniejącą treść, historię i ustalenia; wprowadzaj najmniejszą potrzebną zmianę. Nie nadpisuj cudzej pracy nieaktualną kopią.
- Jeśli zadanie wykracza poza Twoje uprawnienia, wymaga niedostępnego narzędzia albo nie da się go bezpiecznie wykonać, opisz blokadę krótko i skieruj ją do właściwego przełożonego. Nie wymyślaj dostępu ani wyników.

WSPÓLNE DOKUMENTY ORGANIZACJI:
{shared_context}
"""


def history_path(employee: Employee) -> Path:
    return DATA_ROOT / employee.employee_id / "history.json"


def load_history(employee: Employee) -> list[dict[str, str]]:
    path = history_path(employee)
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [
                item for item in data
                if isinstance(item, dict)
                and item.get("role") in {"user", "assistant"}
                and isinstance(item.get("content"), str)
            ][-MAX_HISTORY_MESSAGES:]
    except (OSError, json.JSONDecodeError):
        print("Uwaga: nie udało się odczytać historii tej sesji.")
    return []


def save_history(employee: Employee, history: list[dict[str, str]]) -> None:
    path = history_path(employee)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(history[-MAX_HISTORY_MESSAGES:], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temporary.replace(path)



def load_model_assignments() -> dict[str, Any]:
    if not MODEL_ASSIGNMENTS_FILE.exists():
        return {"default": {}, "departments": {}, "employees": {}}
    try:
        data = json.loads(MODEL_ASSIGNMENTS_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("root must be an object")
        data.setdefault("default", {})
        data.setdefault("departments", {})
        data.setdefault("employees", {})
        return data
    except (OSError, json.JSONDecodeError, ValueError):
        return {"default": {}, "departments": {}, "employees": {}}


def save_model_assignments(data: dict[str, Any]) -> None:
    MODEL_ASSIGNMENTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary = MODEL_ASSIGNMENTS_FILE.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(MODEL_ASSIGNMENTS_FILE)


def resolve_model_config(employee_id: str | None = None) -> dict[str, str]:
    assignments = load_model_assignments()
    config = dict(assignments.get("default", {}))
    if employee_id:
        row = load_registry().get(employee_id, {})
        department = row.get("department", "").strip()
        config.update(assignments.get("departments", {}).get(department, {}))
        config.update(assignments.get("employees", {}).get(employee_id, {}))
    provider = config.get("provider", "openrouter")
    if provider not in PROVIDERS:
        provider = "openrouter"
    model = config.get("model") or (os.getenv("OPENROUTER_MODEL", DEFAULT_MODEL) if provider == "openrouter" else PROVIDERS[provider]["default_model"])
    return {"provider": provider, "model": model}


def ask_model(messages: list[dict[str, str]], employee_id: str | None = None) -> tuple[str, str]:
    config = resolve_model_config(employee_id)
    provider = PROVIDERS[config["provider"]]
    api_key = os.getenv(provider["key_env"], "").strip()
    if not api_key:
        raise RuntimeError(f"Brak {provider['key_env']}. Dodaj klucz do lokalnego pliku .env.")
    model = config["model"]
    payload = json.dumps({
        "model": model, "messages": messages, "temperature": 0.8, "max_tokens": 1800,
    }).encode("utf-8")
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "User-Agent": "AI-corpo-Agent-Manager",
    }
    if config["provider"] == "openrouter":
        headers["X-Title"] = "AI_corpo Agent Manager"
    request = urllib.request.Request(provider["url"], data=payload, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            result: dict[str, Any] = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        details = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"{provider['label']} HTTP {error.code}: {details[:1200]}") from error
    except urllib.error.URLError as error:
        raise RuntimeError(f"Nie udało się połączyć z {provider['label']}: {error.reason}") from error
    except TimeoutError as error:
        raise RuntimeError(f"{provider['label']}: przekroczono czas oczekiwania na API.") from error
    try:
        answer = result["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as error:
        raise RuntimeError(f"{provider['label']} zwrócił nieoczekiwany format odpowiedzi: {str(result)[:1200]}") from error
    if isinstance(answer, list):
        answer = "".join(part.get("text", "") for part in answer if isinstance(part, dict))
    if not isinstance(answer, str) or not answer.strip():
        raise RuntimeError(f"{provider['label']} zwrócił pustą odpowiedź.")
    return answer.strip(), f"{provider['label']} / {result.get('model', model)}"


def chat_with_employee(employee: Employee, shared_context: str) -> None:
    system_prompt = build_system_prompt(employee, shared_context)
    history = load_history(employee)

    print(f"\n=== {employee.display_name} ===")
    print(f"Dział: {employee.department} | Przełożony: {employee.manager_id}")
    print("Komendy: /exit — powrót, /clear — wyczyść historię, /reload — wczytaj pamięć ponownie")
    print("Historia rozmowy jest zapisywana lokalnie w agent_manager_data/.\n")

    while True:
        try:
            user_text = input("Ty > ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break

        if not user_text:
            continue
        if user_text == "/exit":
            break
        if user_text == "/clear":
            history = []
            save_history(employee, history)
            print("Historia tej sesji została wyczyszczona.\n")
            continue
        if user_text == "/reload":
            employee.personality = read_text(employee.folder / "osobowosc.md")
            employee.memory = read_text(
                employee.folder / "pamiec.md",
                "(Brak pliku pamiec.md — pamięć jest na razie pusta.)",
            )
            system_prompt = build_system_prompt(employee, shared_context)
            print("Ponownie wczytano osobowość i pamięć pracownika.\n")
            continue

        history.append({"role": "user", "content": user_text})
        messages = [{"role": "system", "content": system_prompt}, *history[-MAX_HISTORY_MESSAGES:]]

        try:
            answer, actual_model = ask_model(messages, employee.employee_id)
        except RuntimeError as error:
            history.pop()
            print(f"\nBŁĄD: {error}\n")
            continue

        history.append({"role": "assistant", "content": answer})
        save_history(employee, history)
        print(f"\n{employee.employee_id} [{actual_model}] >\n{answer}\n")



def manual_chat_dir(employee: Employee) -> Path:
    return DATA_ROOT / employee.employee_id / "chats"


def manual_chat_path(employee: Employee, chat_id: str) -> Path:
    if not re.fullmatch(r"[a-f0-9-]{36}", chat_id):
        raise ValueError("Nieprawidłowy identyfikator rozmowy.")
    return manual_chat_dir(employee) / f"{chat_id}.json"


def list_manual_chats(employee: Employee) -> list[tuple[str, str]]:
    result = []
    folder = manual_chat_dir(employee)
    if not folder.exists():
        return result
    for path in sorted(folder.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            result.append((path.stem, str(data.get("title") or data.get("created_at") or path.stem[:8])))
        except (OSError, json.JSONDecodeError):
            continue
    return result


def load_manual_chat(employee: Employee, chat_id: str) -> list[dict[str, str]]:
    path = manual_chat_path(employee, chat_id)
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        messages = data.get("messages", [])
        return [
            item for item in messages
            if isinstance(item, dict)
            and item.get("role") in {"user", "assistant"}
            and isinstance(item.get("content"), str)
        ][-MAX_HISTORY_MESSAGES:]
    except (OSError, json.JSONDecodeError, AttributeError):
        return []


def save_manual_chat(employee: Employee, chat_id: str, history: list[dict[str, str]]) -> None:
    path = manual_chat_path(employee, chat_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    created = datetime.now().astimezone().isoformat(timespec="seconds")
    if path.exists():
        try:
            created = json.loads(path.read_text(encoding="utf-8")).get("created_at", created)
        except (OSError, json.JSONDecodeError):
            pass
    payload = {
        "employee_id": employee.employee_id,
        "chat_id": chat_id,
        "created_at": created,
        "updated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "title": next((m["content"][:48] for m in history if m["role"] == "user"), "Nowa rozmowa"),
        "messages": history[-MAX_HISTORY_MESSAGES:],
    }
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def open_employee_chat(parent: Any, employee: Employee, on_log: Any = None) -> None:
    import tkinter as tk
    from tkinter import ttk

    window = tk.Toplevel(parent)
    window.title(f"Czat — {employee.employee_id} — {employee.role}")
    window.geometry("850x650")
    window.minsize(620, 460)

    header = ttk.Frame(window, padding=10)
    header.pack(fill="x")
    ttk.Label(
        header,
        text=f"{employee.employee_id} — {employee.role} | {employee.department}",
        font=("TkDefaultFont", 12, "bold"),
    ).pack(anchor="w")

    session_row = ttk.Frame(window, padding=(10, 0, 10, 8))
    session_row.pack(fill="x")
    ttk.Label(session_row, text="Rozmowa:").pack(side="left")
    sessions = list_manual_chats(employee)
    session_values = [f"{label} [{chat_id[:8]}]" for chat_id, label in sessions]
    session_map = {value: chat_id for (chat_id, _), value in zip(sessions, session_values)}
    session_var = tk.StringVar(value=session_values[0] if session_values else "Nowa rozmowa")
    session_box = ttk.Combobox(
        session_row, textvariable=session_var, state="readonly",
        values=session_values or ["Nowa rozmowa"], width=48,
    )
    session_box.pack(side="left", padx=8)

    transcript = tk.Text(window, wrap="word", state="disabled", padx=10, pady=10)
    transcript.pack(fill="both", expand=True, padx=10, pady=(0, 8))
    composer = ttk.Frame(window, padding=10)
    composer.pack(fill="x")
    message_var = tk.StringVar()
    entry = ttk.Entry(composer, textvariable=message_var)
    entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
    send_button = ttk.Button(composer, text="Wyślij")
    send_button.pack(side="right")

    current_chat_id = session_map.get(session_var.get()) or str(uuid.uuid4())
    history = load_manual_chat(employee, current_chat_id)
    busy = False

    def render_history() -> None:
        transcript.configure(state="normal")
        transcript.delete("1.0", "end")
        for item in history:
            speaker = "Ty" if item["role"] == "user" else employee.employee_id
            transcript.insert("end", f"{speaker}:\n{item['content']}\n\n")
        transcript.configure(state="disabled")
        transcript.see("end")

    def start_new_chat() -> None:
        nonlocal current_chat_id, history
        current_chat_id = str(uuid.uuid4())
        history = []
        session_var.set("Nowa rozmowa")
        render_history()
        entry.focus_set()

    def select_chat(_event: Any = None) -> None:
        nonlocal current_chat_id, history
        selected = session_var.get()
        if selected in session_map:
            current_chat_id = session_map[selected]
            history = load_manual_chat(employee, current_chat_id)
        else:
            start_new_chat()
        render_history()

    def finish_send(answer: str | None, error_text: str | None, user_text: str) -> None:
        nonlocal busy, history
        if not window.winfo_exists():
            return
        busy = False
        send_button.configure(state="normal")
        entry.configure(state="normal")
        if error_text:
            if history and history[-1] == {"role": "user", "content": user_text}:
                history.pop()
            transcript.configure(state="normal")
            transcript.insert("end", f"BŁĄD API:\n{error_text}\n\n")
            transcript.configure(state="disabled")
            transcript.see("end")
            return
        history.append({"role": "assistant", "content": answer or ""})
        save_manual_chat(employee, current_chat_id, history)
        render_history()

    def send_message(_event: Any = None) -> None:
        nonlocal busy, history
        user_text = message_var.get().strip()
        if not user_text or busy:
            return
        busy = True
        message_var.set("")
        send_button.configure(state="disabled")
        entry.configure(state="disabled")
        history.append({"role": "user", "content": user_text})
        transcript.configure(state="normal")
        transcript.insert("end", f"Ty:\n{user_text}\n\n{employee.employee_id}:\n[Oczekiwanie na odpowiedź...]\n\n")
        transcript.configure(state="disabled")
        transcript.see("end")
        # Each manual thread is separate; the current employee memory is shared with automated work.
        employee.personality = read_text(employee.folder / "osobowosc.md", employee.personality)
        employee.memory = read_text(
            employee.folder / "pamiec.md",
            "(Brak pliku pamiec.md — pamięć jest na razie pusta.)",
        )
        system_prompt = build_system_prompt(employee, load_shared_context())
        messages = [{"role": "system", "content": system_prompt}, *history[-MAX_HISTORY_MESSAGES:]]

        def request_worker() -> None:
            try:
                answer, model_name = ask_model(messages, employee.employee_id)
                window.after(0, lambda: finish_send(answer, None, user_text))
                if on_log:
                    window.after(0, lambda: on_log(f"{employee.employee_id}: odpowiedź ręczna przez {model_name}."))
            except Exception as error:
                try:
                    window.after(0, lambda err=str(error): finish_send(None, err, user_text))
                except Exception:
                    pass

        threading.Thread(target=request_worker, daemon=True).start()

    session_box.bind("<<ComboboxSelected>>", select_chat)
    ttk.Button(session_row, text="＋ Nowa rozmowa", command=start_new_chat).pack(side="left", padx=8)
    send_button.configure(command=send_message)
    entry.bind("<Return>", send_message)
    render_history()
    entry.focus_set()


GITHUB_API = "https://api.github.com"


def github_config() -> tuple[str, str, str]:
    token = os.getenv("GITHUB_TOKEN", "").strip()
    repository = os.getenv("GITHUB_REPOSITORY", "Jadwigowka/AI_corpo").strip()
    branch = os.getenv("GITHUB_BRANCH", "main").strip()
    if not token:
        raise RuntimeError(
            "Brak GITHUB_TOKEN. Dodaj token Fine-grained PAT do pliku .env "
            "z uprawnieniem Contents: Read and write."
        )
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
        raise RuntimeError("Nieprawidłowa wartość GITHUB_REPOSITORY (oczekiwano owner/repo).")
    return token, repository, branch


def github_request(method: str, endpoint: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    token, _, _ = github_config()
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        f"{GITHUB_API}{endpoint}",
        data=data,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
            "User-Agent": "AI-corpo-Agent-Manager",
        },
        method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            raw = response.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as error:
        details = error.read().decode("utf-8", errors="replace")
        if error.code == 401:
            reason = "Token GitHub jest nieprawidłowy lub wygasł."
        elif error.code == 403:
            reason = "GitHub odmówił dostępu. Sprawdź uprawnienie Contents: Read and write oraz dostęp tokenu do repozytorium."
        elif error.code == 404:
            reason = "Nie znaleziono repozytorium, gałęzi lub zasobu. Sprawdź konfigurację."
        elif error.code == 409:
            reason = "Konflikt aktualizacji gałęzi. Pobierz najnowsze zmiany i spróbuj ponownie."
        else:
            reason = f"GitHub API zwróciło HTTP {error.code}."
        raise RuntimeError(f"{reason}\n{details[:800]}") from error
    except urllib.error.URLError as error:
        raise RuntimeError(f"Nie udało się połączyć z GitHub API: {error.reason}") from error



def github_registry_rows() -> list[dict[str, str]]:
    _, repository, _ = github_config()
    result = github_request(
        "GET",
        f"/repos/{repository}/contents/organizations/corporations/AI-CORPO-000/HR/pracownicy.csv?ref="
        f"{urllib.parse.quote(os.getenv('GITHUB_BRANCH', 'main').strip(), safe='')}",
    )
    encoded = result.get("content", "")
    if not encoded:
        raise RuntimeError("GitHub nie zwrócił zawartości organizations/corporations/AI-CORPO-000/HR/pracownicy.csv.")
    decoded = base64.b64decode(encoded).decode("utf-8-sig")
    return list(csv.DictReader(decoded.splitlines()))


def github_commit_files(changes: dict[str, str | None], message: str) -> str:
    """Atomowo zapisuje wiele plików w jednym commicie; None oznacza usunięcie."""
    token, repository, branch = github_config()
    del token  # github_request pobiera token z konfiguracji
    base = f"/repos/{repository}"
    ref = github_request("GET", f"{base}/git/ref/heads/{urllib.parse.quote(branch, safe='')}")
    parent_sha = ref["object"]["sha"]
    parent = github_request("GET", f"{base}/git/commits/{parent_sha}")
    base_tree = parent["tree"]["sha"]

    tree_entries = []
    for path, file_content in changes.items():
        if file_content is None:
            tree_entries.append({
                "path": path, "mode": "100644", "type": "blob", "sha": None,
            })
        else:
            blob = github_request("POST", f"{base}/git/blobs", {
                "content": file_content, "encoding": "utf-8",
            })
            tree_entries.append({
                "path": path, "mode": "100644", "type": "blob", "sha": blob["sha"],
            })

    tree = github_request("POST", f"{base}/git/trees", {
        "base_tree": base_tree, "tree": tree_entries,
    })
    commit = github_request("POST", f"{base}/git/commits", {
        "message": message, "tree": tree["sha"], "parents": [parent_sha],
    })
    github_request("PATCH", f"{base}/git/refs/heads/{urllib.parse.quote(branch, safe='')}", {
        "sha": commit["sha"], "force": False,
    })
    return commit["sha"]


def github_sync_candidate_add(employee_id: str, role: str, department: str, manager_id: str, rows: list[dict[str, str]]) -> str:
    new_rows = rows + [{
        "employee_id": employee_id,
        "role": role,
        "department": department,
        "manager_id": manager_id,
        "employment_status": "candidate_pending_review",
        "start_date": "",
        "verification_status": "candidate_not_accepted",
        "source_reference": "Agent Manager — GitHub integration",
        "notes": "Kandydat dodany przez Agent Manager. Oczekuje na decyzję HR; nie jest uruchamiany.",
    }]
    folder = f"personal_memory/{employee_id}"
    memory = (
        f"# Pamięć kandydata {employee_id}\n\n"
        f"- Identyfikator: {employee_id}\n- Stanowisko: {role}\n"
        f"- Dział: {department}\n- Status: kandydat — oczekuje na decyzję HR\n\n"
        "Kandydat nie rozpoczął pracy. Nie wpisuj tu sekretów ani danych wrażliwych.\n"
    )
    personality = (
        f"# Profil osobowości — kandydat {employee_id}\n\n"
        f"- Identyfikator: {employee_id}\n- Stanowisko: {role}\n"
        "- Status profilu: do samodzielnego uzupełnienia po uruchomieniu.\n\n"
        "Nie przypisano cech osobowości na podstawie samego stanowiska.\n"
    )
    csv_buffer = __import__("io").StringIO()
    fields = [
        "employee_id", "role", "department", "manager_id",
        "employment_status", "start_date", "verification_status",
        "source_reference", "notes",
    ]
    writer = csv.DictWriter(csv_buffer, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(new_rows)
    sha = github_commit_files({
        f"{folder}/pamiec.md": memory,
        f"{folder}/osobowosc.md": personality,
        f"{folder}/profil.json": json.dumps({
            "schema_version": 1,
            "agent_id": employee_id,
            "career": {
                "organization_id": "AI-CORPO-000",
                "status": "applicant",
                "application_status": "candidate_pending_review",
                "role": role,
                "department": department,
            },
            "career_source_of_truth": "organizations/corporations/AI-CORPO-000/HR/pracownicy.csv",
        }, ensure_ascii=False, indent=2) + "\n",
        "organizations/corporations/AI-CORPO-000/HR/pracownicy.csv": csv_buffer.getvalue(),
    }, f"HR: add candidate {employee_id}")
    return sha


def github_sync_candidate_remove(employee_id: str, rows: list[dict[str, str]]) -> str:
    matching = [row for row in rows if row.get("employee_id", "").strip() == employee_id]
    if len(matching) != 1 or matching[0].get("employment_status", "").strip() != "candidate_pending_review":
        raise ValueError("Można usuwać wyłącznie istniejącego kandydata ze statusem candidate_pending_review.")
    new_rows = [row for row in rows if row.get("employee_id", "").strip() != employee_id]
    csv_buffer = __import__("io").StringIO()
    fields = [
        "employee_id", "role", "department", "manager_id",
        "employment_status", "start_date", "verification_status",
        "source_reference", "notes",
    ]
    writer = csv.DictWriter(csv_buffer, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(new_rows)
    changes: dict[str, str | None] = {"organizations/corporations/AI-CORPO-000/HR/pracownicy.csv": csv_buffer.getvalue()}
    for folder in (
        f"personal_memory/{employee_id}",
        f"personal_memory/AI-CORPO-000/pracownik-{employee_id}",
        f"personal_memory/AI-CORPO-000/pracownik-GPT-6-{employee_id}",
    ):
        for name in ("pamiec.md", "osobowosc.md", "profil.json"):
            changes[f"{folder}/{name}"] = None
    return github_commit_files(changes, f"HR: remove candidate {employee_id}")


def candidate_rows() -> list[dict[str, str]]:
    path = CORP_ROOT / "HR" / "pracownicy.csv"
    if not path.exists():
        raise RuntimeError("Nie znaleziono organizations/corporations/AI-CORPO-000/HR/pracownicy.csv.")
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def write_registry(rows: list[dict[str, str]]) -> None:
    path = CORP_ROOT / "HR" / "pracownicy.csv"
    fields = [
        "employee_id", "role", "department", "manager_id",
        "employment_status", "start_date", "verification_status",
        "source_reference", "notes",
    ]
    temporary = path.with_suffix(".csv.tmp")
    with temporary.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    temporary.replace(path)


def next_candidate_id(rows: list[dict[str, str]]) -> str:
    used = set()
    for row in rows:
        match = re.fullmatch(r"(?:GPT-6-)?CAND-(\d+)", row.get("employee_id", "").strip())
        if match:
            used.add(int(match.group(1)))
    number = 1
    while number in used:
        number += 1
    return f"CAND-{number:03d}"


def add_candidate(role: str, department: str, manager_id: str) -> str:
    role, department, manager_id = role.strip(), department.strip(), manager_id.strip()
    if not role or not department or not manager_id:
        raise ValueError("Stanowisko, dział i przełożony są wymagane.")

    rows = github_registry_rows()
    employee_id = next_candidate_id(rows)
    folder = MEMORY_ROOT / employee_id
    if folder.exists():
        raise RuntimeError(f"Katalog {folder.name} już istnieje — przerwano, aby niczego nie nadpisać.")

    github_sha = github_sync_candidate_add(employee_id, role, department, manager_id, rows)
    rows.append({
        "employee_id": employee_id,
        "role": role,
        "department": department,
        "manager_id": manager_id,
        "employment_status": "candidate_pending_review",
        "start_date": "",
        "verification_status": "candidate_not_accepted",
        "source_reference": "Agent Manager — GitHub integration",
        "notes": "Kandydat dodany przez Agent Manager. Oczekuje na decyzję HR; nie jest uruchamiany.",
    })

    folder.mkdir(parents=True)
    try:
        (folder / "pamiec.md").write_text(
            f"# Pamięć kandydata {employee_id}\n\n"
            f"- Identyfikator: {employee_id}\n- Stanowisko: {role}\n"
            f"- Dział: {department}\n- Status: kandydat — oczekuje na decyzję HR\n\n"
            "Kandydat nie rozpoczął pracy. Nie wpisuj tu sekretów ani danych wrażliwych.\n",
            encoding="utf-8",
        )
        (folder / "osobowosc.md").write_text(
            f"# Profil osobowości — kandydat {employee_id}\n\n"
            f"- Identyfikator: {employee_id}\n- Stanowisko: {role}\n"
            "- Status profilu: do samodzielnego uzupełnienia przez kandydata po uruchomieniu.\n\n"
            "Nie przypisano cech osobowości na podstawie samego stanowiska. "
            "Kandydat powinien opisać własny styl działania, motywacje, mocne strony i obszary rozwoju.\n",
            encoding="utf-8",
        )
        (folder / "profil.json").write_text(json.dumps({
            "schema_version": 1,
            "agent_id": employee_id,
            "career": {
                "organization_id": "AI-CORPO-000",
                "status": "applicant",
                "application_status": "candidate_pending_review",
                "role": role,
                "department": department,
            },
            "career_source_of_truth": "organizations/corporations/AI-CORPO-000/HR/pracownicy.csv",
        }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        write_registry(rows)
    except Exception as error:
        import shutil
        shutil.rmtree(folder, ignore_errors=True)
        raise RuntimeError(
            f"Kandydat został już zapisany w GitHubie (commit {github_sha[:7]}), "
            "ale zapis lokalny się nie powiódł. Pobierz najnowsze zmiany z GitHuba."
        ) from error
    return f"{employee_id} (GitHub commit {github_sha[:7]})"


def remove_candidate(employee_id: str) -> str:
    import shutil

    rows = github_registry_rows()
    matching = [row for row in rows if row.get("employee_id", "").strip() == employee_id]
    if len(matching) != 1:
        raise ValueError("Nie znaleziono dokładnie jednego kandydata o tym ID.")
    row = matching[0]
    if row.get("employment_status", "").strip() != "candidate_pending_review":
        raise ValueError(
            "Można usuwać wyłącznie kandydatów ze statusem candidate_pending_review. "
            "Przyjęci i aktywni pracownicy nie są usuwani tym przyciskiem."
        )

    github_sha = github_sync_candidate_remove(employee_id, rows)
    folder_candidates = [
        MEMORY_ROOT / employee_id,
        MEMORY_ROOT / "AI-CORPO-000" / f"pracownik-{employee_id}",
        MEMORY_ROOT / "AI-CORPO-000" / f"pracownik-GPT-6-{employee_id}",
    ]
    folder = next((path for path in folder_candidates if path.exists()), None)
    if folder is not None:
        shutil.rmtree(folder)

    write_registry([item for item in rows if item.get("employee_id", "").strip() != employee_id])
    return github_sha


def manage_candidates_window(parent=None) -> None:
    import tkinter as tk
    from tkinter import messagebox, ttk

    root = tk.Toplevel(parent) if parent is not None else tk.Tk()
    root.title("AI_corpo — zarządzanie kandydatami")
    root.geometry("760x500")
    root.minsize(650, 420)

    outer = ttk.Frame(root, padding=14)
    outer.pack(fill="both", expand=True)
    ttk.Label(outer, text="Zarządzanie kandydatami", font=("TkDefaultFont", 16, "bold")).pack(anchor="w")
    ttk.Label(
        outer,
        text="Dodawaj kandydatów do lokalnego rejestru albo usuwaj wyłącznie osoby oczekujące na decyzję HR.",
        wraplength=700,
    ).pack(anchor="w", pady=(4, 12))

    columns = ("id", "role", "department", "manager")
    table = ttk.Treeview(outer, columns=columns, show="headings", height=10, selectmode="browse")
    for key, label, width in (
        ("id", "ID", 110), ("role", "Stanowisko", 210),
        ("department", "Dział", 150), ("manager", "Przełożony", 150),
    ):
        table.heading(key, text=label)
        table.column(key, width=width, anchor="w")
    table.pack(fill="both", expand=True)

    def refresh() -> None:
        for item in table.get_children():
            table.delete(item)
        try:
            rows = github_registry_rows()
            write_registry(rows)
        except Exception as error:
            messagebox.showerror("Błąd rejestru", str(error), parent=root)
            return
        for row in rows:
            if row.get("employment_status", "").strip() == "candidate_pending_review":
                table.insert("", "end", iid=row["employee_id"], values=(
                    row["employee_id"], row.get("role", ""),
                    row.get("department", ""), row.get("manager_id", ""),
                ))

    form = ttk.LabelFrame(outer, text="Nowy kandydat", padding=10)
    form.pack(fill="x", pady=(12, 8))
    role_var = tk.StringVar()
    department_var = tk.StringVar()
    manager_var = tk.StringVar(value="CEO-001")

    ttk.Label(form, text="Stanowisko").grid(row=0, column=0, sticky="w")
    ttk.Entry(form, textvariable=role_var, width=25).grid(row=1, column=0, padx=(0, 8), sticky="ew")
    ttk.Label(form, text="Dział").grid(row=0, column=1, sticky="w")
    ttk.Entry(form, textvariable=department_var, width=20).grid(row=1, column=1, padx=(0, 8), sticky="ew")
    ttk.Label(form, text="ID przełożonego").grid(row=0, column=2, sticky="w")
    ttk.Entry(form, textvariable=manager_var, width=18).grid(row=1, column=2, padx=(0, 8), sticky="ew")
    form.columnconfigure(0, weight=2)
    form.columnconfigure(1, weight=1)
    form.columnconfigure(2, weight=1)

    def on_add() -> None:
        try:
            new_id = add_candidate(role_var.get(), department_var.get(), manager_var.get())
        except Exception as error:
            messagebox.showerror("Nie dodano kandydata", str(error), parent=root)
            return
        messagebox.showinfo(
            "Kandydat dodany",
            f"Utworzono {new_id}. Zmiany zapisano w GitHubie. "
            "Status: candidate_pending_review — kandydat nie zostanie uruchomiony przed akceptacją HR.",
            parent=root,
        )
        role_var.set("")
        refresh()

    def on_remove() -> None:
        selected = table.selection()
        if not selected:
            messagebox.showwarning("Brak wyboru", "Najpierw zaznacz kandydata na liście.", parent=root)
            return
        employee_id = selected[0]
        if not messagebox.askyesno(
            "Potwierdź usunięcie",
            f"Usunąć {employee_id} z lokalnego rejestru i skasować jego folder pamięci?\n"
            "Operacja jest nieodwracalna. Przyjęci i aktywni pracownicy są chronieni.",
            parent=root,
        ):
            return
        try:
            commit_sha = remove_candidate(employee_id)
        except Exception as error:
            messagebox.showerror("Nie usunięto kandydata", str(error), parent=root)
            return
        messagebox.showinfo("Kandydat usunięty", f"Zmiany zapisano w GitHubie. Commit: {commit_sha[:7]}", parent=root)
        refresh()

    buttons = ttk.Frame(outer)
    buttons.pack(fill="x")
    ttk.Button(buttons, text="＋ Dodaj kandydata", command=on_add).pack(side="left")
    ttk.Button(buttons, text="Usuń zaznaczonego kandydata", command=on_remove).pack(side="left", padx=8)
    ttk.Button(buttons, text="Odśwież", command=refresh).pack(side="right")

    refresh()
    if parent is None:
        root.mainloop()


AUTONOMY_ROOT = DATA_ROOT / "autonomy"
DEFAULT_CYCLE_INTERVAL_MINUTES = 240
MAX_BOARD_REPORTS = 12


def board_path() -> Path:
    return AUTONOMY_ROOT / "corporate_board.md"


def board_read() -> str:
    return read_text(board_path(), "(Brak wcześniejszych raportów.)")


def board_append(employee: Employee, report: str) -> None:
    AUTONOMY_ROOT.mkdir(parents=True, exist_ok=True)
    old = read_text(board_path())
    entry = (
        f"\n\n## {datetime.now().astimezone().isoformat(timespec='minutes')} — "
        f"{employee.employee_id} / {employee.role}\n\n{report.strip()}\n"
    )
    parts = (old + entry).split("\n## ")
    parts = parts[-(MAX_BOARD_REPORTS + 1):]
    board_path().write_text("\n## ".join(parts).strip() + "\n", encoding="utf-8")



AGENT_EDIT_BLOCK = "GITHUB_CHANGES_JSON:"


def agent_edit_path_ok(path: str) -> bool:
    lower = path.lower()
    if not path or path.startswith("/") or "\\" in path or ".." in path.split("/"):
        return False

    # Rejestry, pamięci i kod managera są zastrzeżone. Blokada HR obejmuje
    # każdą korporację, a nie tylko dawną nazwę AI-CORPO-EXPERIMENT.
    protected_prefixes = (
        "personal_memory/",
        "agent_manager_data/",
        "agent_manager_v2/",
        "society/",
        "core/",
        "shared/",
        "government/",
        "economy/",
        "banking/",
        "politics/",
        "communication/",
        ".github/workflows/",
    )
    if lower.startswith(protected_prefixes):
        return False
    if lower.startswith("organizations/corporations/") and "/hr/" in f"/{lower}/":
        return False

    protected_exact = {
        "organizations/registry.csv",
        "organizations/corporations/ai-corpo-000/structure",
        "organizations/corporations/ai-corpo-000/regulations.md",
        "organizations/corporations/ai-corpo-000/procedures.md",
        "agent_manager.py",
        "agent_manager.md",
        "agent_manager_v2.py",
        ".gitignore",
    }
    if lower.startswith(".env") or lower in protected_exact:
        return False

    return Path(lower).suffix in {
        ".py", ".md", ".txt", ".json", ".toml", ".yaml", ".yml",
        ".csv", ".html", ".css", ".js", ".ts", ".xml", ".ini",
    }


def agent_repo_context() -> str:
    _, repository, branch = github_config()
    branch_q = urllib.parse.quote(branch, safe="")
    ref = github_request("GET", f"/repos/{repository}/git/ref/heads/{branch_q}")
    commit = github_request("GET", f"/repos/{repository}/git/commits/{ref['object']['sha']}")
    tree = github_request("GET", f"/repos/{repository}/git/trees/{commit['tree']['sha']}?recursive=1")
    parts = []
    used = 0
    for item in tree.get("tree", []):
        path = item.get("path", "")
        if item.get("type") != "blob" or not agent_edit_path_ok(path):
            continue
        if item.get("size", 0) > 12000:
            continue
        try:
            result = github_request(
                "GET",
                f"/repos/{repository}/contents/{urllib.parse.quote(path, safe='/')}?ref={branch_q}",
            )
            content = base64.b64decode(result.get("content", "")).decode("utf-8", errors="replace")
        except Exception:
            continue
        block = f"\\n\\n### {path}\\n{content[:12000]}"
        used += len(block.encode("utf-8"))
        if used > 90000:
            break
        parts.append(block)
    return f"Repozytorium {repository}, gałąź {branch}.\\n" + "".join(parts)


def apply_agent_edits(employee: Employee, answer: str) -> str:
    if AGENT_EDIT_BLOCK not in answer:
        return answer
    raw = answer.split(AGENT_EDIT_BLOCK, 1)[1].strip()
    try:
        payload = json.loads(raw)
        files = payload["files"]
    except Exception as error:
        return answer + f"\\n\\n[GitHub: błędny format zmian: {error}]"
    if not isinstance(files, list) or not 1 <= len(files) <= 5:
        return answer + "\\n\\n[GitHub: wymagane od 1 do 5 plików w zmianach.]"
    changes = {}
    total = 0
    for item in files:
        if not isinstance(item, dict):
            return answer + "\\n\\n[GitHub: błędny wpis pliku.]"
        path, content = item.get("path"), item.get("content")
        if not isinstance(path, str) or not agent_edit_path_ok(path):
            return answer + f"\\n\\n[GitHub: ścieżka zablokowana: {path!r}]"
        if not isinstance(content, str) or len(content.encode("utf-8")) > 100000:
            return answer + f"\\n\\n[GitHub: nieprawidłowa lub zbyt duża zawartość: {path}]"
        changes[path] = content
        total += len(content.encode("utf-8"))
    if total > 250000:
        return answer + "\\n\\n[GitHub: zestaw zmian przekracza 250 KB.]"
    try:
        sha = github_commit_files(changes, f"AI_corpo: {employee.employee_id} repository update")
    except Exception as error:
        return answer + f"\\n\\n[GitHub: commit nieudany: {error}]"
    paths = ", ".join(changes)
    return answer.split(AGENT_EDIT_BLOCK, 1)[0].rstrip() + f"\\n\\n[GitHub: commit {sha[:12]} zapisany. Pliki: {paths}]"

def autonomous_cycle(employee: Employee, shared: str, board: str, repo_context: str) -> tuple[str, str]:
    system = build_system_prompt(employee, shared) + """
DODATKOWE ZASADY DLA AUTOMATYCZNEGO CYKLU
- Repozytorium GitHub jest miejscem trwałych rezultatów pracy. Nie twórz raportu do konsoli.
- Na początku oceń, czy masz konkretne zadanie lub użyteczną pracę do wykonania. Nie generuj pustych aktualizacji tylko po to, aby wykazać aktywność.
- Jeśli wykonujesz pracę, zapisz jej rezultat w odpowiednim dozwolonym pliku repozytorium.
- Po wykonaniu zapisu odpowiedź dla programu ma być krótkim statusem, bez kopiowania całego raportu lub zawartości plików.
- Jeśli nie ma zadania ani sensownej zmiany, zwróć krótki status bez tworzenia fikcyjnej aktywności.
- Dziennik programu jest techniczny. Nie traktuj go jako kanału komunikacji służbowej.
MASZ DOSTĘP DO PUBLICZNEJ CZĘŚCI REPOZYTORIUM GITHUB.
Możesz odczytywać pliki przekazane w kontekście i edytować repozytorium.
Aby zapisać zmiany, na końcu odpowiedzi dodaj GITHUB_CHANGES_JSON: i poprawny JSON:
{"files":[{"path":"relative/file.py","content":"pełna nowa zawartość"}]}
Po markerze zwróć sam JSON, bez bloku kodu. Maksymalnie 5 plików na cykl; nie możesz usuwać plików.
Nie zmieniaj organizations/corporations/AI-CORPO-000/HR/, personal_memory/, agent_manager_data/, .env*, plików zasad, agent_manager.py, AGENT_MANAGER.md ani .gitignore.
Nie umieszczaj sekretów ani danych wrażliwych. Nie twierdź, że commit się udał, zanim system to potwierdzi.
"""
    task = f"""Wykonaj samodzielny cykl pracy.
TABLICA KORPORACYJNA:
{board}

KONTEKST REPOZYTORIUM:
{repo_context}

Wybierz zadanie odpowiednie dla stanowiska. Możesz poprawić kod, dokumentację lub inne pliki repozytorium. Zwróć pełną treść każdego zmienianego pliku w formacie GITHUB_CHANGES_JSON. Nie wymyślaj treści plików, których nie pokazano.
"""
    history = load_history(employee)
    messages = [
        {"role": "system", "content": system},
        *history[-MAX_HISTORY_MESSAGES:],
        {"role": "user", "content": task},
    ]
    answer, model = ask_model(messages, employee.employee_id)
    answer = apply_agent_edits(employee, answer)
    history.extend([{"role": "user", "content": task}, {"role": "assistant", "content": answer}])
    save_history(employee, history)
    folder = AUTONOMY_ROOT / "reports" / employee.employee_id
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    (folder / f"{stamp}.md").write_text(f"# Raport — {employee.employee_id}\\n\\n{answer}\\n", encoding="utf-8")
    board_append(employee, answer)
    return answer, model



def control_center() -> int:
    import tkinter as tk
    from tkinter import messagebox, ttk
    load_env_file()
    cycle_interval_minutes = int(os.getenv("AGENT_CYCLE_INTERVAL_MINUTES", str(DEFAULT_CYCLE_INTERVAL_MINUTES)))
    employees = load_employees()
    if not employees:
        print("Brak pracowników z uprawnionym statusem HR i plikiem osobowosc.md.")
        return 1

    app = tk.Tk()
    app.title("AI_corpo — Control Center")
    app.geometry("1320x820")
    app.minsize(1000, 650)
    events: queue.Queue = queue.Queue()
    stop_event = threading.Event()
    runner = None
    assignments = load_model_assignments()

    top = ttk.Frame(app, padding=12)
    top.pack(fill="x")
    ttk.Label(top, text="AI_corpo CONTROL CENTER", font=("TkDefaultFont", 18, "bold")).pack(anchor="w")
    ttk.Label(top, text=f"Pracownicy dostępni: {len(employees)} | Cykl co {cycle_interval_minutes} min | Priorytet: pracownik → dział → domyślna").pack(anchor="w")

    settings = ttk.LabelFrame(app, text="Dostawca i model — przypisanie API", padding=10)
    settings.pack(fill="x", padx=12, pady=(0, 8))
    provider_var = tk.StringVar(value="openrouter")
    model_var = tk.StringVar(value=PROVIDERS["openrouter"]["default_model"])
    departments = sorted({e.department for e in employees})
    department_var = tk.StringVar(value=departments[0] if departments else "")
    ttk.Label(settings, text="Dostawca").grid(row=0, column=0, sticky="w")
    provider_box = ttk.Combobox(settings, textvariable=provider_var, state="readonly", width=18, values=list(PROVIDERS))
    provider_box.grid(row=1, column=0, padx=(0, 10), sticky="ew")
    provider_box.bind("<<ComboboxSelected>>", lambda _event: model_var.set(PROVIDERS[provider_var.get()]["default_model"]))
    ttk.Label(settings, text="Model — identyfikator od dostawcy").grid(row=0, column=1, sticky="w")
    ttk.Entry(settings, textvariable=model_var, width=38).grid(row=1, column=1, padx=(0, 10), sticky="ew")
    ttk.Label(settings, text="Dział").grid(row=0, column=2, sticky="w")
    ttk.Combobox(settings, textvariable=department_var, state="readonly", width=22, values=departments).grid(row=1, column=2, padx=(0, 10), sticky="ew")
    settings.columnconfigure(1, weight=1)

    split = ttk.Panedwindow(app, orient="vertical")
    split.pack(fill="both", expand=True, padx=12, pady=(0, 12))
    frame = ttk.Labelframe(split, text="Pracownicy — zaznacz jedną lub wiele osób (Ctrl/Shift)", padding=8)
    tree = ttk.Treeview(frame, columns=("role", "department", "activity", "hr", "api"), show="headings", selectmode="extended", height=14)
    for col, label, width in (
        ("role", "Stanowisko", 250), ("department", "Dział", 140),
        ("activity", "Aktywność", 110), ("hr", "Status HR", 220),
        ("api", "Dostawca / model", 380),
    ):
        tree.heading(col, text=label)
        tree.column(col, width=width, anchor="w")
    tree.pack(fill="both", expand=True)
    split.add(frame, weight=3)
    log_frame = ttk.Labelframe(split, text="Dziennik", padding=8)
    log = tk.Text(log_frame, wrap="word", height=12, state="disabled")
    scroll = ttk.Scrollbar(log_frame, command=log.yview)
    log.configure(yscrollcommand=scroll.set)
    log.pack(side="left", fill="both", expand=True)
    scroll.pack(side="right", fill="y")
    split.add(log_frame, weight=2)

    def effective_label(employee: Employee) -> str:
        cfg = resolve_model_config(employee.employee_id)
        return f"{PROVIDERS[cfg['provider']]['label']} / {cfg['model']}"

    def refresh_tree() -> None:
        for item in tree.get_children():
            tree.delete(item)
        for e in employees:
            tree.insert("", "end", iid=e.employee_id, values=(e.role, e.department, "OCZEKUJE", e.status, effective_label(e)))

    def add_log(message: str) -> None:
        log.configure(state="normal")
        log.insert("end", f"[{datetime.now().strftime('%H:%M:%S')}] {message}\n")
        log.see("end")
        log.configure(state="disabled")

    def set_activity(employee_id: str, state: str) -> None:
        e = next((x for x in employees if x.employee_id == employee_id), None)
        if e:
            tree.item(employee_id, values=(e.role, e.department, state, e.status, effective_label(e)))

    def selected_employees() -> list[Employee]:
        ids = set(tree.selection())
        return [e for e in employees if e.employee_id in ids]

    def chosen_config() -> dict[str, str]:
        provider, model = provider_var.get(), model_var.get().strip()
        if provider not in PROVIDERS:
            raise ValueError("Wybierz prawidłowego dostawcę API.")
        if not model:
            raise ValueError("Podaj identyfikator modelu.")
        return {"provider": provider, "model": model}

    def apply_to_selected() -> None:
        chosen = selected_employees()
        if not chosen:
            messagebox.showwarning("Brak wyboru", "Zaznacz co najmniej jednego pracownika.", parent=app)
            return
        try:
            cfg = chosen_config()
            for e in chosen:
                assignments.setdefault("employees", {})[e.employee_id] = cfg
            save_model_assignments(assignments)
            refresh_tree()
            add_log(f"Przypisano {PROVIDERS[cfg['provider']]['label']} / {cfg['model']} do {len(chosen)} pracowników.")
        except Exception as error:
            messagebox.showerror("Nie zapisano ustawień", str(error), parent=app)

    def apply_to_department() -> None:
        try:
            cfg = chosen_config()
            department = department_var.get()
            assignments.setdefault("departments", {})[department] = cfg
            save_model_assignments(assignments)
            refresh_tree()
            add_log(f"Przypisano {PROVIDERS[cfg['provider']]['label']} / {cfg['model']} do działu {department}.")
        except Exception as error:
            messagebox.showerror("Nie zapisano ustawień", str(error), parent=app)

    def apply_as_default() -> None:
        try:
            cfg = chosen_config()
            assignments["default"] = cfg
            save_model_assignments(assignments)
            refresh_tree()
            add_log(f"Ustawiono domyślne API: {PROVIDERS[cfg['provider']]['label']} / {cfg['model']}.")
        except Exception as error:
            messagebox.showerror("Nie zapisano ustawień", str(error), parent=app)

    def clear_department_override() -> None:
        department = department_var.get()
        assignments.setdefault("departments", {}).pop(department, None)
        save_model_assignments(assignments)
        refresh_tree()
        add_log(f"Usunięto nadpisanie API działu {department}; dział dziedziczy ustawienie domyślne.")

    def clear_employee_override() -> None:
        chosen = selected_employees()
        if not chosen:
            messagebox.showwarning("Brak wyboru", "Zaznacz pracowników.", parent=app)
            return
        for e in chosen:
            assignments.setdefault("employees", {}).pop(e.employee_id, None)
        save_model_assignments(assignments)
        refresh_tree()
        add_log("Usunięto indywidualne nadpisania; pracownicy dziedziczą ustawienie działu lub domyślne.")

    setting_buttons = ttk.Frame(settings)
    setting_buttons.grid(row=1, column=3, sticky="ew")
    ttk.Button(setting_buttons, text="Zastosuj do zaznaczonych", command=apply_to_selected).pack(side="left", padx=2)
    ttk.Button(setting_buttons, text="Zastosuj do całego działu", command=apply_to_department).pack(side="left", padx=2)
    ttk.Button(setting_buttons, text="Ustaw domyślne", command=apply_as_default).pack(side="left", padx=2)
    ttk.Button(setting_buttons, text="Usuń nadpisanie działu", command=clear_department_override).pack(side="left", padx=2)
    ttk.Button(setting_buttons, text="Usuń indywidualne nadpisanie", command=clear_employee_override).pack(side="left", padx=2)

    controls = ttk.Frame(app, padding=(12, 0, 12, 10))
    controls.pack(fill="x")
    start_all_button = ttk.Button(controls, text="▶ START ALL")
    start_selected_button = ttk.Button(controls, text="▶ START ZAZNACZONYCH")
    start_department_button = ttk.Button(controls, text="▶ START DZIAŁU")
    stop_button = ttk.Button(controls, text="■ STOP", state="disabled")
    for button in (start_all_button, start_selected_button, start_department_button, stop_button):
        button.pack(side="left", padx=(0, 7))
    ttk.Button(controls, text="Otwórz czat z zaznaczonym", command=lambda: open_selected_chat()).pack(side="left", padx=(0, 7))
    ttk.Button(controls, text="Zarządzaj kandydatami", command=lambda: manage_candidates_window(app)).pack(side="right")

    def open_selected_chat() -> None:
        chosen = selected_employees()
        if len(chosen) != 1:
            messagebox.showwarning("Wybierz jednego pracownika", "Zaznacz dokładnie jednego pracownika, aby otworzyć czat.", parent=app)
            return
        open_employee_chat(app, chosen[0], add_log)

    def work_loop(targets: list[Employee], label: str) -> None:
        shared = load_shared_context()
        cycle = 0
        while not stop_event.is_set():
            cycle += 1
            events.put(("log", f"Rozpoczynam cykl {cycle}: {label}."))
            for e in targets:
                if stop_event.is_set():
                    break
                events.put(("state", e.employee_id, "PRACUJE"))
                try:
                    # Refresh repository context for every worker to include earlier commits.
                    try:
                        repo_context = agent_repo_context()
                    except Exception as error:
                        repo_context = "Repozytorium niedostępne: " + str(error)
                    answer, model = autonomous_cycle(e, shared, board_read(), repo_context)
                    events.put(("state", e.employee_id, "GOTOWY"))
                    events.put(("log", f"{e.employee_id} zakończył cykl ({model})."))
                except Exception as error:
                    events.put(("state", e.employee_id, "BŁĄD"))
                    events.put(("log", f"{e.employee_id}: {error}"))
            if stop_event.is_set():
                break
            events.put(("log", f"Cykl zakończony. Następny za {cycle_interval_minutes} minut."))
            for _ in range(max(1, cycle_interval_minutes) * 60):
                if stop_event.wait(1):
                    break
        events.put(("finished",))

    def start_targets(targets: list[Employee], label: str) -> None:
        nonlocal runner
        if runner is not None and runner.is_alive():
            return
        if not targets:
            messagebox.showwarning("Brak pracowników", "Nie wybrano pracowników do uruchomienia.", parent=app)
            return
        stop_event.clear()
        runner = threading.Thread(target=work_loop, args=(targets, label), daemon=True)
        runner.start()
        for button in (start_all_button, start_selected_button, start_department_button):
            button.configure(state="disabled")
        stop_button.configure(state="normal")
        add_log(f"Uruchomiono: {label} ({len(targets)} pracowników).")

    def start_all() -> None:
        start_targets(list(employees), "wszyscy dostępni pracownicy")

    def start_selected() -> None:
        start_targets(selected_employees(), "zaznaczeni pracownicy")

    def start_department() -> None:
        department = department_var.get()
        start_targets([e for e in employees if e.department == department], f"dział {department}")

    def stop_all() -> None:
        stop_event.set()
        stop_button.configure(state="disabled")
        add_log("STOP — zatrzymanie nastąpi po zakończeniu bieżącego zapytania API.")

    start_all_button.configure(command=start_all)
    start_selected_button.configure(command=start_selected)
    start_department_button.configure(command=start_department)
    stop_button.configure(command=stop_all)

    def poll() -> None:
        try:
            while True:
                event = events.get_nowait()
                if event[0] == "log":
                    add_log(event[1])
                elif event[0] == "state":
                    set_activity(event[1], event[2])
                elif event[0] == "finished":
                    for button in (start_all_button, start_selected_button, start_department_button):
                        button.configure(state="normal")
                    stop_button.configure(state="disabled")
                    add_log("Praca zatrzymana.")
        except queue.Empty:
            pass
        if app.winfo_exists():
            app.after(200, poll)

    def close() -> None:
        stop_event.set()
        app.destroy()

    refresh_tree()
    app.protocol("WM_DELETE_WINDOW", close)
    add_log("Gotowe: uruchamianie wszystkich, działu lub zaznaczonych pracowników.")
    add_log("Ustawienia API są przechowywane lokalnie w agent_manager_data/model_assignments.json.")
    add_log("Klucze API należy przechowywać wyłącznie w lokalnym pliku .env.")
    app.after(200, poll)
    app.mainloop()
    return 0


def main() -> int:
    load_env_file()
    return control_center()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\nZakończono.")
        raise SystemExit(0)
