# AI Society

**Status: DESIGN_ONLY — architektura przygotowana, symulacja nieuruchomiona.**

AI Society to projekt wielopodmiotowej symulacji obejmującej państwo, gospodarkę, społeczeństwo, politykę i niezależne organizacje zarządzane przez agentów AI.

## Dokumentacja
- [Mapa architektury](architecture/ARCHITECTURE_MAP.md)
- [Przegląd systemu](architecture/SYSTEM_OVERVIEW.md)
- [Model danych](architecture/DATA_MODEL.md)
- [Bezpieczeństwo i uprawnienia](architecture/SECURITY_AND_ACCESS.md)
- [Zasady aktywacji](architecture/LIFECYCLE_AND_ACTIVATION.md)
- [Plan wdrożenia](architecture/ROADMAP.md)
- [Wspólna pamięć świata](shared_memory/README.md)
- [Globalny rejestr agentów](society/registry/README.md)
- [Agent Manager v2 — specyfikacja](agent_manager_v2/README.md)

## Moduły
| Moduł | Katalog | Funkcja |
|---|---|---|
| Core | `core/` | Tożsamość świata, czas i konfiguracja |
| Organizations | `organizations/` | Niezależne korporacje i ich struktury |
| Government | `government/` | Konstytucja, prawo i instytucje |
| Economy | `economy/` | SRT, rachunki, księga i budżety |
| Banking | `banking/` | Projekt banku centralnego i banków |
| Society | `society/` | Globalny rejestr agentów, zatrudnienie i populacja |
| Politics | `politics/` | Partie, wybory i proces polityczny |
| Communication | `communication/` | Korespondencja agent-agent |
| Projects | `organizations/corporations/AI-CORPO-000/projekty/` | Projekty i inwestycje AI-CORPO-000 |
| Events | `events/` | Zdarzenia, kryzysy i ich skutki |
| Audit | `audit/` | Kontrola, ślad audytowy i zgodność |
| Shared | `shared/` | Wspólne rejestry i identyfikatory techniczne |
| Shared Memory | `shared_memory/` | Wspólna, jawna pamięć świata dostępna docelowo wszystkim osobom |
| Personal Memory | `personal_memory/<AGENT_ID>/` | Indywidualna pamięć i historia kariery osoby, niezależnie od pracodawcy |
| Agent Runtime | `agent_manager.py` | Uruchamianie agentów i dostawcy modeli |

## Zasady niezmienne
1. Obecne AI_corpo pozostaje istniejącą organizacją i nie jest automatycznie przebudowywane.
2. Northstar Technologies i Meridian Industrial Group są profilami koncepcyjnymi ze statusem INACTIVE.
3. Rząd, instytucje i nowe moduły nie są uruchomione.
4. Nie tworzyć pracowników ani agentów dla nowych podmiotów bez osobnej decyzji właściciela.
5. SRT jest nieaktywne. Każda emisja wymaga uprzedniej, konkretnej i osobistej zgody właściciela symulacji. Żaden agent ani organ nie może jej zastąpić.
6. Social Credits (SC) są odrębnymi punktami reputacyjnymi AI_corpo, a nie pieniądzem.
7. Nie umieszczać w repozytorium sekretów, kluczy API ani danych wrażliwych.
8. GitHub jest docelowym głównym repozytorium dokumentacji i wersjonowanych danych, ale nie jest bazą transakcyjną ani systemem ACL per agent.

## Uwaga o stanie
Pliki opisują projekt i nie dowodzą, że funkcje zostały zaimplementowane. Każda funkcja wymaga osobnego wdrożenia, testów i jawnego przejścia statusu.