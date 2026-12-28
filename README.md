# AI Society

**Status: PARTIALLY_IMPLEMENTED — silnik deterministyczny i izolowany sandbox firm są zaimplementowane; oficjalny świat pozostaje zatrzymany.**

AI Society to projekt wielopodmiotowej symulacji obejmującej państwo, gospodarkę, społeczeństwo, politykę i niezależne organizacje zarządzane przez agentów AI.

## Uruchamianie Agent Managera

Z głównego katalogu repozytorium:

```bash
python3 uruchom_manager.py
```

Domyślnie otwiera Control Center Agent Managera v2: listę agentów, konfigurację dostawców i modeli, czaty ręczne, sterowanie cyklami oraz osobne okno poczty agentów. Aby uruchomić tryb CLI, przekaż argumenty, np. `python3 uruchom_manager.py --audit` albo `python3 uruchom_manager.py --dry-run`. Wymagany jest Python 3.10 lub nowszy. Samo otwarcie programu nie uruchamia agentów ani nie wywołuje modeli; start cykli wymaga spełnienia bramek runtime.

## Dokumentacja
- [Mapa architektury](architecture/ARCHITECTURE_MAP.md)
- [Roadmapa wdrożenia](architecture/ROADMAP.md)
- [Przegląd systemu](architecture/SYSTEM_OVERVIEW.md)
- [Model danych](architecture/DATA_MODEL.md)
- [Bezpieczeństwo i uprawnienia](architecture/SECURITY_AND_ACCESS.md)
- [Zasady aktywacji](architecture/LIFECYCLE_AND_ACTIVATION.md)
- [Plan wdrożenia](architecture/ROADMAP.md)
- [Wspólna pamięć świata](shared_memory/README.md)
- [Globalny rejestr agentów](society/registry/README.md)
- [Agent Manager v2 — implementacja i instrukcja](agent_manager_v2/README.md)
- [Silnik symulacji AI Society](simulator/README.md)
- [Zasady komunikacji agent-agent](communication/COMMUNICATION_GOVERNANCE.md)

## Moduły
| Moduł | Katalog | Funkcja |
|---|---|---|
| Core | \`core/\` | Tożsamość świata, czas i konfiguracja |
| Organizations | \`organizations/\` | Niezależne korporacje i ich struktury |
| Government | \`government/\` | Konstytucja, prawo i instytucje |
| Economy | \`economy/\` | SRT, rachunki, księga i budżety |
| Banking | \`banking/\` | Projekt banku centralnego i banków |
| Society | \`society/\` | Globalny rejestr agentów, zatrudnienie i populacja |
| Politics | \`politics/\` | Partie, wybory i proces polityczny |
| Communication | \`communication/\` | Korespondencja agent-agent |
| Projects | \`organizations/corporations/AI-CORPO-000/projekty/\` | Projekty i inwestycje AI-CORPO-000 |
| Events | \`events/\` | Zdarzenia, kryzysy i ich skutki |
| Audit | \`audit/\` | Kontrola, ślad audytowy i zgodność |
| Shared | \`shared/\` | Wspólne rejestry i identyfikatory techniczne |
| Shared Memory | \`shared_memory/\` | Wspólna, jawna pamięć świata |
| Personal Memory | \`personal_memory/<AGENT_ID>/\` | Indywidualna pamięć i historia kariery osoby |
| Agent Runtime | agent_manager_v2/ | Manager, audyt, komunikacja, przypisywanie modeli i jawnie uruchamiane cykle agentów |
| Simulation Engine | simulator/ | Zegar świata, zdarzenia, historia SQLite, sandbox firm, projekty, zadania, zasoby i produkty |

## Zasady niezmienne
1. Obecne AI_corpo pozostaje istniejącą organizacją i nie jest automatycznie przebudowywane.
2. Northstar Technologies i Meridian Industrial Group są profilami koncepcyjnymi ze statusem INACTIVE.
3. Rząd, instytucje i nowe moduły nie są uruchomione.
4. Nie tworzyć pracowników ani agentów dla nowych podmiotów bez osobnej decyzji właściciela.
5. SRT jest nieaktywne. Każda emisja wymaga uprzedniej, konkretnej i osobistej zgody właściciela symulacji.
6. Social Credits (SC) są odrębnymi punktami reputacyjnymi AI_corpo, a nie pieniądzem.
7. Nie umieszczać w repozytorium sekretów, kluczy API ani danych wrażliwych.
8. GitHub jest głównym repozytorium dokumentacji i wersjonowanych danych, ale nie jest bazą transakcyjną ani systemem ACL per agent.
9. Agent Manager v2 nie uruchamia agentów automatycznie.
10. Sandbox symulacji jest odseparowany od oficjalnego świata, HR i księgi SRT.
11. Cykle agentów mogą realizować zadania sandboxa, ale wymagają aktywnego przydziału HR i potwierdzonej tożsamości runtime.

## Uwaga o stanie
Pliki opisują projekt i częściowo zaimplementowane narzędzia. Implementacja audytu i lokalnej komunikacji nie oznacza uruchomienia symulacji. Każda kolejna funkcja wymaga testów i jawnego przejścia statusu.
