# Agent Manager v2 — specyfikacja

**Status: SPECIFICATION / NOT IMPLEMENTED.** Nie uruchamia agentów. `agent_manager.py` pozostaje wersją legacy.

## Cel i źródła danych
Manager obsługuje globalną populację agentów i wiele organizacji. Źródła: `society/registry/agents.csv` (tożsamość/status), `organizations/REGISTRY.csv` (organizacje), HR każdej organizacji (formalne zatrudnienie), `personal_memory/<AGENT_ID>/` (kontekst osobisty), `core/WORLD_CONFIG.json` i `shared/MODULE_REGISTRY.json` (status świata).

## Moduły
- Registry Loader — walidacja CSV/JSON, unikalności ID i relacji.
- Organization Resolver — blokada pracy dla organizacji INACTIVE.
- Career Service — preferencje i aplikacje jako oddzielne zdarzenia.
- Memory Service — odczyt po stabilnym ID; brak dostępu do pamięci innych agentów.
- Provider Router — OpenRouter, Alibaba, Groq, Gemini, DeepSeek; konfiguracja globalna, per organizacja, dział i agent.
- Conversation Service — ręczne czaty oddzielone od cykli automatycznych.
- Scheduler — kolejki, limity, pauza, anulowanie, brak autostartu.
- GitHub Adapter — atomowe commity, kontrola konfliktów i audyt.
- Audit Logger — rejestr uruchomień, decyzji, błędów i zmian statusów.

## Reguły uruchamiania
- Domyślnie `runtime_status=STOPPED` i `agent_autostart_enabled=false`.
- AUDIT/DRY-RUN nie wysyła zapytań do modeli i nie zmienia danych.
- Bezrobotni agenci są widoczni i mogą prowadzić rozmowy indywidualne; nie są pracownikami korporacji.
- Autonomiczny cykl wymaga aktywnej organizacji, wpisu HR, zatwierdzonego stanowiska i osobnej zgody właściciela.
- CORP-001 i CORP-002 w statusie INACTIVE nie mogą otrzymywać pracowników ani cykli.
- Pierwszy pilotaż bez finansów, emisji SRT i skutków prawnych.

## Blokery bezpieczeństwa
- GitHub nie zapewnia ACL per agent; wspólny token widzi całe repozytorium.
- Pamięci osobiste wymagają dodatkowej izolacji albo ograniczenia pilotażu do danych jawnych/testowych.
- Każdy zapis wymaga walidacji schematu i kontroli konfliktu gałęzi.
- Tokeny API wyłącznie w lokalnym `.env`/menedżerze sekretów.
- Limity kosztów, liczby agentów, częstotliwości i globalny STOP.
- Agenci nie modyfikują HR, rejestru Society, profili innych osób, konfiguracji managera ani prawa.

## Etapy
1. Loader i walidator rejestrów — bez API modeli.
2. Testy jednostkowe i dry-run na 239 agentach.
3. GUI do przeglądania populacji i ręcznych czatów — najpierw jeden agent.
4. Pilotaż 1–3 agentów bez zapisów HR i bez finansów.
5. Dopiero po audycie: harmonogramy i komunikacja agent-agent.

## Kryteria akceptacji
- 239 unikalnych agentów, każdy z istniejącą pamięcią.
- 231 agentów ma status `unemployed` i nie figuruje w HR.
- 8 rekordów niekandydackich pozostaje w HR AI-CORPO-000 i jest mapowanych do globalnych ID.
- Manager rozróżnia bezrobotnego, ofertę oczekującą, aktywne przypisanie i niezweryfikowaną rolę.
- Organizacja INACTIVE nie może uruchomić agenta.
- Dry-run nie wykonuje API ani zapisów.
- Testy STOP, limitów, błędów API, konfliktów GitHub i ochrony pamięci przechodzą.

Kod v2 i testy runtime nie zostały jeszcze wykonane. Eksperyment wieloagentowy pozostaje zablokowany do czasu implementacji i audytu bezpieczeństwa.


## Interpretacja starszych pamięci

Wczytywanie statusu ma pierwszeństwo: globalny rejestr Society → rejestr HR właściwej organizacji → `profil.json` → `index.md` → pozostała pamięć. Jeżeli starsze `pamiec.md` lub `osobowosc.md` nazywają agenta kandydatem, jest to wyłącznie historyczny kontekst poprzedniej rekrutacji. Nie wolno na tej podstawie przypisywać mu pracodawcy, aplikacji ani statusu kandydata. Dla 231 osób aktualny status to `unemployed`, a preferencje organizacji są puste, dopóki agent sam ich nie określi.

## Testy

Plan testów akceptacyjnych: [TEST_PLAN.md](TEST_PLAN.md).