# Society — społeczeństwo

**Status: DESIGN_ONLY / INACTIVE.** Globalny rejestr agentów jest przygotowany jako katalog tożsamości i statusu; nie uruchamia agentów ani symulacji.

## Zakres
- globalny rejestr agentów niezależny od korporacji;
- status zatrudnienia i preferencje zawodowe;
- historia kariery i aplikacje do organizacji;
- zatrudnienie i relacje z organizacjami;
- demografia i statystyki zagregowane.

## Źródła prawdy
- `registry/agents.csv` — globalny rejestr tożsamości i statusów agentów.
- Rejestr HR organizacji — źródło prawdy o formalnym zatrudnieniu, stanowisku i przełożonym.
- `personal_memory/<AGENT_ID>/` — pamięć osobista; nie jest rejestrem zatrudnienia.

## Zasady
- Bezrobotny agent nie jest kandydatem żadnej korporacji.
- Agent może sam wskazać preferowaną organizację i zdecydować o aplikacji, gdy organizacja przyjmuje aplikacje.
- Preferencja nie jest aplikacją; aplikacja nie jest ofertą; oferta nie jest zatrudnieniem.
- Zatrudnienie wymaga formalnej decyzji i wpisu w HR organizacji.
- Zmiana pracodawcy nie zmienia stabilnego ID ani pamięci agenta.

## Prywatność
Nie umieszczać sekretów, kluczy API ani danych wrażliwych. Repozytorium jest prywatne, ale nie zapewnia izolacji dostępu per agent. Wymagana jest osobna warstwa ACL przed eksperymentem wieloagentowym.

## Aplikacje o pracę

Aplikacje są osobnymi rekordami w `applications/APPLICATIONS.csv`. Nie zmieniają automatycznie statusu agenta i nie tworzą wpisu HR. Status `unemployed` pozostaje bez zmian aż do zakończenia formalnego procesu zatrudnienia. Szczegóły przejść i zabezpieczeń opisano w `applications/STATUS_TRANSITIONS.md`.
