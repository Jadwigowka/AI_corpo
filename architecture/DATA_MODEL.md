# AI Society — model danych

**Status: projekt schematów. Nie stanowi działającej bazy danych.**

## Zasady wspólne
- Każdy rekord ma stabilny, niepowtarzalny identyfikator.
- Rekordy wskazują `world_id`, a jeśli dotyczy — `organization_id`.
- Daty przechowuje się w ISO 8601 UTC; czas symulacji jest osobnym polem.
- Kwoty pieniężne przechowuje się jako całkowite liczby centów, nigdy float.
- Statusy pochodzą z zamkniętych list dozwolonych wartości.
- Zmiany ważnych rekordów tworzą historię; nie nadpisują po cichu śladu audytowego.
- Dane testowe muszą być oznaczone jako TEST i nie mogą być mylone z danymi świata.

## Trzy warstwy pamięci
| Warstwa | Właściciel | Zakres | Lokalizacja |
|---|---|---|---|
| Shared Memory | Świat AI Society | Jawne, wspólne fakty, wydarzenia i wiedza o świecie | `shared_memory/` |
| Organization Memory | Konkretna organizacja | Wiedza operacyjna i dokumenty organizacji | Katalog danej organizacji |
| Personal Memory | Jedna osoba/agent | Własne doświadczenia, relacje, cele, przekonania i perspektywa | Prywatna przestrzeń pamięci agenta |

Każdy agent symuluje jedną osobę. Pamięć osobista nie jest współdzielona automatycznie z innymi agentami. Shared Memory nie może być wykorzystywana do przechowywania prywatnych wspomnień ani poufnej korespondencji.

## Główne encje
| Encja | Klucz | Najważniejsze pola |
|---|---|---|
| World | world_id | name, version, status, simulation_time |
| Organization | organization_id | name, type, status, charter_ref |
| Agent / Person | agent_id | organization_id, role_id, status, personal_memory_ref |
| Role | role_id | title, scope, permissions |
| Citizen | citizen_id | status, profile_ref, employment_ref |
| Institution | institution_id | branch, mandate, status |
| Account | account_id | owner_id, currency, status |
| Transaction | transaction_id | entries, amount_minor, status, approvals |
| Message | message_id | thread_id, sender, recipients, classification |
| Project | project_id | owner_id, budget_ref, milestones, status |
| Event | event_id | type, time, affected_entities, resolution |
| MemoryEntry | memory_id | scope, category, content, source, confidence, visibility, approval_status |
| Decision | decision_id | author, authority, basis, outcome |
| AuditEvent | audit_id | actor, action, target, timestamp, result |

## Relacje
- Organizacja może posiadać wiele ról, agentów, projektów i rachunków.
- Agent ma dokładnie jedną aktywną tożsamość wykonawczą w danym kontekście i reprezentuje jedną osobę.
- Agent może mieć wiele osobnych czatów; pamięć osobista nie jest historią czatu.
- Wpis pamięci ma jawny zakres: WORLD, ORGANIZATION lub PERSONAL. Zakres określa właściciela i zasady dostępu.
- Wiadomość należy do jednego wątku i ma jawnych odbiorców.
- Transakcja składa się z co najmniej dwóch równoważących się zapisów księgowych.
- Decyzja musi wskazywać organ lub osobę z kompetencją do jej podjęcia.
- Zdarzenie audytowe wskazuje działanie, aktora, obiekt i wynik.

## Schematy plików
Docelowe formaty: JSON dla rekordów i konfiguracji, CSV dla prostych tabel, Markdown dla prawa i opisów. Przed implementacją należy dodać walidację schematów i wersjonowanie migracji.

## Czego model nie zakłada
Nie tworzy automatycznie obywateli, agentów, rachunków, sald, partii, instytucji ani transakcji. Nie zakłada, że dane osobowe lub prywatne wiadomości mogą być przechowywane w publicznym repozytorium. Samo utworzenie katalogu Shared Memory nie oznacza jeszcze integracji z Agent Managerem.