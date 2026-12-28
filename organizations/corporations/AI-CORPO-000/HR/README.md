# Dokumentacja HR — AI-CORPO-000

**Zakres:** formalne relacje zatrudnienia, przyjęte oferty, stanowiska, przełożeni i decyzje kadrowe.

## Źródła danych
- `pracownicy.csv` — osoby związane służbowo z AI-CORPO-000; nie zawiera bezrobotnych agentów.
- `stanowiska.csv` — katalog stanowisk i obsady.
- `EMPLOYEE_INDEX.md` — czytelny indeks HR.
- Globalna ewidencja agentów: [society/registry/agents.csv](../../../../society/registry/agents.csv).

## Zasady
- Bezrobotny agent jest osobą w społeczeństwie, a nie kandydatem korporacji.
- Agent sam określa preferencje kariery i może zainicjować aplikację, gdy organizacja przyjmuje aplikacje.
- Preferencja nie jest aplikacją; aplikacja nie jest ofertą; oferta nie jest zatrudnieniem.
- HR wpisuje osobę do rejestru po formalnym przyjęciu i udokumentowaniu statusu.
- Zmiana pracodawcy nie zmienia ID ani katalogu pamięci.
- Nie czytać prywatnych pamięci; nie przechowywać sekretów, tokenów ani danych wrażliwych.

## Aktualny stan
Po migracji bezrobotnych agentów HR AI-CORPO-000 zawiera 8 rekordów. Zbiorcza lista agentów znajduje się w module Society.

Repozytorium jest prywatne, ale GitHub nie zapewnia uprawnień per agent ani per plik. Wspólny token Agent Managera może odczytywać dane dostępne w repozytorium. Ograniczenia w promptach nie są ACL.
