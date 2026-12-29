from __future__ import annotations

from copy import deepcopy
from typing import Any


TRAINING_PROGRAMS: tuple[dict[str, Any], ...] = (
    {
        "program_id": "python-foundations",
        "title": "Python — praktyka programistyczna",
        "skill_keys": ("python", "programowanie w pythonie"),
        "target_levels": [1, 2, 3],
        "estimated_hours": 6,
        "modules": [
            {
                "module_id": "python-basics",
                "title": "Czytelny kod i podstawowe struktury",
                "learning_material": "Przypomnienie typów, kolekcji, warunków, pętli i funkcji; nacisk na małe, testowalne funkcje.",
                "exercise": "Napisz funkcję walidującą dane wejściowe i zwracającą uporządkowany wynik bez modyfikowania danych źródłowych.",
                "acceptance_criteria": [
                    "Funkcja obsługuje poprawne i błędne dane.",
                    "Wynik jest deterministyczny.",
                    "Kod nie zmienia argumentów wejściowych.",
                ],
            },
            {
                "module_id": "python-tests",
                "title": "Testowanie i obsługa błędów",
                "learning_material": "Testy jednostkowe, przypadki brzegowe, wyjątki i diagnostyczne komunikaty błędów.",
                "exercise": "Dodaj testy dla przypadków poprawnych, pustych, granicznych i niepoprawnych.",
                "acceptance_criteria": [
                    "Testy obejmują co najmniej trzy klasy przypadków.",
                    "Błędy są obsługiwane jawnie.",
                    "Testy można uruchomić wielokrotnie z tym samym wynikiem.",
                ],
            },
        ],
    },
    {
        "program_id": "sql-foundations",
        "title": "SQL — zapytania i integralność danych",
        "skill_keys": ("sql", "bazy danych", "database"),
        "target_levels": [1, 2, 3],
        "estimated_hours": 5,
        "modules": [
            {
                "module_id": "sql-queries",
                "title": "Filtrowanie i łączenie danych",
                "learning_material": "SELECT, WHERE, ORDER BY, agregacje i JOIN; dobór kolumn zamiast SELECT *.",
                "exercise": "Przygotuj raport łączący pracowników z zadaniami i grupujący liczbę zadań według działu.",
                "acceptance_criteria": [
                    "Zapytanie poprawnie łączy rekordy po kluczach.",
                    "Agregacje nie dublują rekordów.",
                    "Wynik ma stabilne sortowanie.",
                ],
            },
            {
                "module_id": "sql-integrity",
                "title": "Transakcje i ograniczenia",
                "learning_material": "Klucze główne i obce, ograniczenia NOT NULL, transakcje i rollback.",
                "exercise": "Zaprojektuj zapis powiązanych rekordów, który w razie błędu nie pozostawia częściowych zmian.",
                "acceptance_criteria": [
                    "Relacje mają jawne klucze.",
                    "Niepoprawny zapis jest odrzucany.",
                    "Rollback przywraca spójny stan.",
                ],
            },
        ],
    },
    {
        "program_id": "quality-assurance",
        "title": "Zapewnienie jakości i przegląd zmian",
        "skill_keys": ("qa", "testowanie", "quality assurance", "kontrola jakości"),
        "target_levels": [1, 2, 3, 4],
        "estimated_hours": 4,
        "modules": [
            {
                "module_id": "qa-test-design",
                "title": "Projektowanie przypadków testowych",
                "learning_material": "Testy pozytywne, negatywne, graniczne, regresyjne i kryteria akceptacji.",
                "exercise": "Opracuj zestaw testów dla formularza tworzącego rekord z polami wymaganymi i opcjonalnymi.",
                "acceptance_criteria": [
                    "Każde wymaganie ma co najmniej jeden test.",
                    "Uwzględniono błędne i graniczne dane.",
                    "Każdy test ma jednoznaczny oczekiwany wynik.",
                ],
            },
            {
                "module_id": "qa-review",
                "title": "Przegląd i raportowanie błędów",
                "learning_material": "Odtwarzalność błędów, minimalne kroki reprodukcji, priorytet i regresja.",
                "exercise": "Przygotuj raport błędu z warunkami początkowymi, krokami, wynikiem oczekiwanym i rzeczywistym.",
                "acceptance_criteria": [
                    "Raport pozwala odtworzyć problem.",
                    "Oddzielono obserwacje od przypuszczeń.",
                    "Dodano test regresyjny lub uzasadniono jego brak.",
                ],
            },
        ],
    },
    {
        "program_id": "project-delivery",
        "title": "Realizacja zadań i zarządzanie projektem",
        "skill_keys": ("zarządzanie projektami", "project management", "planowanie projektów"),
        "target_levels": [1, 2, 3, 4],
        "estimated_hours": 4,
        "modules": [
            {
                "module_id": "project-breakdown",
                "title": "Podział celu na zadania",
                "learning_material": "Zakres, kryteria ukończenia, zależności, ryzyka i estymacja.",
                "exercise": "Rozbij przykładowy cel projektu na zadania z zależnościami i mierzalnymi kryteriami akceptacji.",
                "acceptance_criteria": [
                    "Każde zadanie ma konkretny rezultat.",
                    "Zależności nie tworzą cyklu.",
                    "Kryteria akceptacji są sprawdzalne.",
                ],
            },
            {
                "module_id": "project-reporting",
                "title": "Raportowanie postępu i ryzyka",
                "learning_material": "Statusy, blokery, zmiany zakresu, rejestr ryzyk i raportowanie odchyleń.",
                "exercise": "Przygotuj raport statusu projektu na podstawie listy ukończonych zadań i dwóch blokerów.",
                "acceptance_criteria": [
                    "Raport rozróżnia wykonane i planowane prace.",
                    "Każdy bloker ma właściciela lub wymagane działanie.",
                    "Ryzyka mają opis wpływu i prawdopodobieństwa.",
                ],
            },
        ],
    },
)


def list_training_programs(skill_name: str | None = None) -> list[dict[str, Any]]:
    """Return a detached catalogue; an optional skill filters by normalized alias."""
    programs = deepcopy(list(TRAINING_PROGRAMS))
    if skill_name is None:
        return programs
    if not isinstance(skill_name, str) or not skill_name.strip():
        return []
    key = " ".join(skill_name.casefold().split())
    return [
        program for program in programs
        if key in program["skill_keys"]
    ]


def get_training_program(program_id: str) -> dict[str, Any] | None:
    for program in TRAINING_PROGRAMS:
        if program["program_id"] == program_id:
            return deepcopy(program)
    return None
