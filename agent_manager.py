from __future__ import annotations

import csv
import json
import os
import re
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
MEMORY_ROOT = ROOT / "pamiec"
DATA_ROOT = ROOT / "agent_manager_data"
ENV_FILE = ROOT / ".env"
API_URL = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_MODEL = "google/gemma-4-31b-it:free"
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
    path = ROOT / "HR" / "pracownicy.csv"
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


def load_employees() -> list[Employee]:
    registry = load_registry()
    employees: list[Employee] = []

    for folder in sorted(MEMORY_ROOT.glob("pracownik-*")):
        if not folder.is_dir():
            continue

        folder_id = folder.name.removeprefix("pracownik-")
        normalized = normalize_id(folder_id)
        row = registry.get(folder_id) or registry.get(normalized)

        if row is None:
            continue

        status = row.get("employment_status", "").strip()
        if not is_launchable(status):
            continue

        personality = read_text(folder / "osobowosc.md")
        if not personality:
            continue

        employees.append(Employee(
            employee_id=row.get("employee_id", folder_id).strip(),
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
        content = read_text(ROOT / relative)
        if content:
            parts.append(f"### {relative}\n{content}")
    return "\n\n".join(parts)


def build_system_prompt(employee: Employee, shared_context: str) -> str:
    return f"""Jesteś konkretnym pracownikiem symulowanej organizacji AI_corpo.
Działasz jako jedna odrębna instancja pracownika. Nie jesteś pozostałymi agentami.

TWOJA TOŻSAMOŚĆ
ID: {employee.employee_id}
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


def ask_model(messages: list[dict[str, str]]) -> tuple[str, str]:
    api_key = os.getenv("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "Brak OPENROUTER_API_KEY. Utwórz plik .env na podstawie .env.example."
        )

    model = os.getenv("OPENROUTER_MODEL", DEFAULT_MODEL).strip()
    payload = json.dumps({
        "model": model,
        "messages": messages,
        "temperature": 0.8,
        "max_tokens": 1800,
    }).encode("utf-8")

    request = urllib.request.Request(
        API_URL,
        data=payload,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "X-Title": "AI_corpo Agent Manager",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            result: dict[str, Any] = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        details = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"OpenRouter HTTP {error.code}: {details[:1200]}") from error
    except urllib.error.URLError as error:
        raise RuntimeError(f"Nie udało się połączyć z OpenRouter: {error.reason}") from error
    except TimeoutError as error:
        raise RuntimeError("Przekroczono czas oczekiwania na odpowiedź API.") from error

    try:
        answer = result["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as error:
        raise RuntimeError(f"Nieoczekiwany format odpowiedzi API: {result}") from error

    if not isinstance(answer, str) or not answer.strip():
        raise RuntimeError("Model zwrócił pustą odpowiedź.")
    return answer.strip(), str(result.get("model", model))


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
            answer, actual_model = ask_model(messages)
        except RuntimeError as error:
            history.pop()
            print(f"\nBŁĄD: {error}\n")
            continue

        history.append({"role": "assistant", "content": answer})
        save_history(employee, history)
        print(f"\n{employee.employee_id} [{actual_model}] >\n{answer}\n")


def main() -> int:
    load_env_file()
    employees = load_employees()

    print("AI_corpo — Agent Manager")
    print("=======================")

    if not employees:
        print("Nie znaleziono pracowników z wpisem HR i plikiem osobowosc.md.")
        print("Sprawdź katalog pamiec/ oraz HR/pracownicy.csv.")
        return 1

    print(f"Model: {os.getenv('OPENROUTER_MODEL', DEFAULT_MODEL)}")
    print(f"Załadowani pracownicy: {len(employees)}\n")

    for index, employee in enumerate(employees, start=1):
        print(f"{index}. {employee.display_name} [{employee.status}]")

    print("\nWybierz numer pracownika albo wpisz q, aby zakończyć.")

    while True:
        choice = input("\nWybór > ").strip().lower()
        if choice in {"q", "quit", "exit"}:
            return 0
        if not choice.isdigit() or not (1 <= int(choice) <= len(employees)):
            print("Nieprawidłowy wybór.")
            continue
        chat_with_employee(employees[int(choice) - 1], load_shared_context())


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\nZakończono.")
        raise SystemExit(0)
