# Globalny rejestr agentów

`agents.csv` jest katalogiem tożsamości agentów niezależnym od korporacji.

- `agent_id` jest stabilnym ID powiązanym z `personal_memory/<AGENT_ID>/`.
- `employment_status=unemployed` oznacza bezrobotnego agenta, nie kandydata korporacji.
- Dawne wpisy rekrutacyjne są zachowane jako historia i zainteresowania zawodowe, nie jako aktywne aplikacje.
- Preferencje organizacji pozostają puste, dopóki agent sam ich nie określi.
- HR właściwej organizacji potwierdza formalne zatrudnienie.
- Aplikacje powinny być osobnymi rekordami; nie zmieniają automatycznie statusu zatrudnienia.
- `runtime_status` nie jest równoznaczny ze statusem zatrudnienia.

Migracja: 230 rekordów `candidate_pending_review` przeniesiono do statusu `unemployed`. Dodano też istniejący katalog `GPT-6-CAND-007`, który nie miał wpisu HR. Zachowano ID, pamięć i dawne zainteresowania rolami.

## Spójność z HR

Globalny rejestr tożsamości jest nadrzędny dla identyfikatora agenta, ale nie zastępuje rejestru zatrudnienia. Każdy rekord HR musi wskazywać dokładnie jednego agenta przez `hr_employee_id`. Status zatrudnienia i organizacja muszą być zgodne po obu stronach. Dla zatrudnienia oczekującego organizacja jest zapisana jako `pending_organization_id`; dla aktywnego przypisania jako `current_organization_id`.

Agent Manager sprawdza te zależności w trybie tylko do odczytu. Nie naprawia automatycznie rozbieżności.

## Aplikacje

Proces rekrutacji jest prowadzony poza globalnym rejestrem tożsamości w `society/applications/`. Agent może mieć wiele aplikacji do różnych stanowisk, ale nie staje się przez to kandydatem jako osobnym typem tożsamości. Preferencja zawodowa, aplikacja, oferta i zatrudnienie są odrębnymi stanami. Formalne zatrudnienie wymaga zgodnego zapisu HR i Society.
