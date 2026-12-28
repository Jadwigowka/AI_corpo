# AI Society — architektura

**Status: DESIGN_ONLY. Symulacja nie jest uruchomiona.**

## Cel
Wielopodmiotowa symulacja państwa, gospodarki, społeczeństwa, polityki i niezależnych organizacji zarządzanych przez agentów AI.

## Moduły
- `core/` — tożsamość świata, czas, konfiguracja i statusy.
- `government/` — konstytucja, prawo, parlament, rząd, sądy i audyt publiczny.
- `organizations/` — profile, statuty, struktury i rejestry niezależnych organizacji.
- `economy/` — wspólna waluta SRT, rachunki, księga, podatki i budżety.
- `banking/` — bank centralny i banki komercyjne; projekt nieaktywny.
- `society/` — obywatele, zatrudnienie i dane społeczne.
- `politics/` — partie, kampanie i wybory.
- `communication/` — wiadomości, skrzynki, wątki i dostarczanie agent-agent.
- `projekty/` — inicjatywy i inwestycje.
- `events/` — zdarzenia świata i kryzysy.
- `audit/` — ślad decyzji, kontrola i zgodność.
- `shared/` — wspólne identyfikatory, słowniki i rejestr modułów.
- `agent_manager.py` — istniejący runtime agentów AI_corpo; nie jest całym silnikiem AI Society.

## Dokumenty architektury
- `ARCHITECTURE_MAP.md` — mapa modułów i zależności.
- `SYSTEM_OVERVIEW.md` — przepływ odpowiedzialności.
- `DATA_MODEL.md` — encje i relacje.
- `SECURITY_AND_ACCESS.md` — prywatność i uprawnienia.
- `LIFECYCLE_AND_ACTIVATION.md` — statusy i procedura aktywacji.
- `ROADMAP.md` — kolejność prac.

## Zasady nadrzędne
1. Obecne AI_corpo pozostaje istniejącą organizacją i nie jest automatycznie przebudowywane.
2. Northstar Technologies i Meridian Industrial Group są profilami koncepcyjnymi INACTIVE.
3. Rząd i nowe moduły nie są uruchomione.
4. Nie tworzyć pracowników ani agentów dla nowych podmiotów bez osobnej decyzji właściciela.
5. SRT pozostaje nieaktywne. Każda emisja wymaga uprzedniej, konkretnej i osobistej zgody właściciela.
6. Social Credits (SC) są odrębne od SRT i nie są pieniądzem.
7. Nie umieszczać sekretów, kluczy API ani danych wrażliwych w repozytorium.
8. GitHub jest głównym repozytorium wersjonowanych danych, ale nie jest bazą transakcyjną ani ACL per agent.

## Ograniczenia
Dokumentacja nie oznacza implementacji. Każda funkcja wymaga kodu, testów, audytu i jawnej aktywacji. GitHub nie gwarantuje transakcyjności ACID ani prywatności per agent.