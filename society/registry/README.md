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
