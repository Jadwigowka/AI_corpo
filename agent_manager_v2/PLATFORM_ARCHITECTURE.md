# AI Society — architektura integracji domen

**Status: ARCHITECTURE / NOT ACTIVATED.** Dokument porządkuje docelowe kontrakty między domenami. Nie aktywuje świata, nie nadaje uprawnień i nie wykonuje zapisów.

## 1. Zasada nadrzędna

Agent Manager jest jedynym koordynatorem operacji domenowych. Moduły domenowe nie mogą samodzielnie edytować kanonicznych CSV/JSON ani wywoływać GitHub Contents API. Zmiana stanu musi przejść przez:

1. odczyt jednego snapshotu i commit SHA;
2. uwierzytelnienie aktora poza payloadem komendy;
3. sprawdzenie uprawnień w zaufanej konfiguracji;
4. walidację całego dotkniętego obszaru;
5. przygotowanie planu i hashy;
6. sprawdzenie wersji rekordów i aktualnego branch head;
7. jeden commit Git Data API z danymi, dziennikiem operacji i audytem;
8. odczyt potwierdzający oraz wynik COMMITTED;
9. kopię zapasową poza repozytorium i test odtworzenia.

GitHub nie jest bazą transakcyjną. Commit wielu plików jest atomową zmianą drzewa repozytorium, ale aktualizacja ref może się nie powieść. Konflikt oznacza odrzucenie operacji, nigdy automatyczne nadpisanie.

## 2. Źródła prawdy

| Domena | Kanoniczne źródło |
|---|---|
| Tożsamość osoby/agenta | `society/registry/agents.csv` + `personal_memory/<AGENT_ID>/` |
| Zatrudnienie | HR organizacji + zgodny status w Society |
| Organizacje | `organizations/REGISTRY.csv` + profil i struktura organizacji |
| Stan świata | `core/WORLD_CONFIG.json` |
| Rekrutacja | `society/applications/APPLICATIONS.csv` i `RECRUITMENT_OPENINGS.csv` |
| Prawo | `government/LAWS/` i zatwierdzone akty |
| Waluta i transakcje | przyszła księga ekonomiczna; nie salda w profilach |
| Pamięć wspólna | `shared_memory/` |
| Pamięć organizacji | katalog danej organizacji |
| Pamięć osobista | `personal_memory/<AGENT_ID>/` |
| Operacje i audyt | append-only operation ledger oraz event log |

Rejestry HR pozostają źródłem prawdy o zatrudnieniu. Pamięć agenta nie może nadpisywać statusu zatrudnienia. Zmiana pracodawcy nie zmienia ID ani nie przenosi pamięci osobistej.

## 3. Moduły i kontrakty

### Core
- identyfikator świata, wersja schematu, zegar symulacji i strefa czasowa;
- globalny status STOPPED/RUNNING/PAUSED;
- rejestr modułów, ich zależności i jawne flagi aktywacji;
- brak domyślnej aktywacji po uruchomieniu GUI.

### Organizations
- odrębne ID, profil, hierarchia, struktura stanowisk, zarząd, budżet i pamięć;
- wspólne prawo i waluta, ale osobne rejestry i odpowiedzialność;
- nieobsadzone stanowisko nie tworzy agenta;
- stanowisko i tymczasowa obsada nie są równoznaczne z formalnym zatrudnieniem.

### Society i HR
- Society przechowuje stabilną tożsamość oraz status zatrudnienia;
- HR organizacji przechowuje umowę/przypisanie, stanowisko, przełożonego, okres i status;
- atomowe zatrudnienie aktualizuje: aplikację, HR organizacji, Society i event log w jednym commicie;
- zwolnienie/transfer analogicznie wymaga jednej operacji wielorejestrowej;
- bezrobotny pozostaje bezrobotny do zatwierdzenia wszystkich rejestrów.

### Recruitment
- otwarcie naboru jest osobną zatwierdzoną decyzją;
- aplikacja, oferta, akceptacja oferty i zatrudnienie to różne stany;
- `HIRED` jest blokowane poza atomowym workflow HR + Society;
- historia decyzji jest append-only, bieżący CSV nie zastępuje dziennika zdarzeń.

### Government i prawo
- Parlament: projekty, debaty, głosowania, uchwalone akty;
- Władza wykonawcza: premier, rada ministrów, ministerstwa i wykonanie prawa;
- Sądy: sprawy, strony, rozstrzygnięcia i uzasadnienia;
- organ audytowy: kontrola legalności i śladów operacji;
- projekt prawa nie obowiązuje, dopóki nie przejdzie jawnej procedury zatwierdzenia;
- żaden organ nie może zastąpić zgody właściciela na emisję SRT.

### Economy
- SRT: wspólna waluta symulacji, 100 centów na 1 SRT;
- Social Credits (SC): osobny system reputacyjny, nigdy nie jest walutą;
- księga podwójnego zapisu jest źródłem prawdy; saldo jest wyliczane;
- płace, dzienne koszty utrzymania, podatki, budżety i transfery wymagają jawnych reguł i istniejących środków;
- nie wolno tworzyć salda bez księgowania;
- kwoty płacy minimalnej i opłaty dziennej pozostają nieustalone do osobnej decyzji właściciela.

### Banking
- bank centralny i banki komercyjne mają osobne role i rejestry;
- rachunki nie są źródłem emisji;
- kredyt wymaga umowy, limitu, harmonogramu i audytu;
- bank nie może samodzielnie zwiększać podaży SRT.

### Politics
- partie, członkostwo, programy, kandydaci, kampanie i wybory;
- wybory wymagają jawnego kalendarza, reguł głosowania, rejestru uprawnionych i audytu;
- wyniki wyborów nie tworzą automatycznie zatrudnienia ani uprawnień finansowych.

### Communication
- DIRECT, INTERNAL, OFFICIAL, PUBLIC, SYSTEM i DEV;
- wiadomość nie jest poleceniem wykonania transakcji;
- odbiorcy i klasyfikacja muszą być sprawdzone przez managera;
- obecna poczta lokalna nie zapewnia szyfrowania ani OS-level ACL.

### Shared / Organization / Personal Memory
- pamięć wspólna zawiera wyłącznie publiczne, źródłowane fakty o świecie;
- pamięć organizacji pozostaje w zakresie organizacji;
- pamięć osobista pozostaje przypisana do agenta przez całe życie;
- warstwy nie są automatycznie kopiowane;
- sekrety, klucze API i dane wrażliwe są zakazane w repozytorium.

### Projects, Events i Audit
- projekty mają właściciela, budżet, zakres, terminy, status i kamienie milowe;
- wydarzenia mają źródło, czas, uczestników, skutki i status wiarygodności;
- audyt wiąże każdą zmianę z aktorem, podstawą, powodem, snapshotem, hashami i commitem;
- korekty są kompensujące, a nie ciche nadpisania.

## 4. Kontrakty operacyjne

Komenda domenowa musi zawierać co najmniej: `operation_id`, typ, aktora, organizację, powód, oczekiwany commit SHA, oczekiwane wersje rekordów i payload. Aktor musi być uwierzytelniony przez zaufany runtime, a nie przez pola dostarczone przez model.

Wyniki: `PREPARED`, `COMMITTED`, `REJECTED_VALIDATION`, `UNAUTHORIZED`, `CONFLICT`, `FAILED`, `UNKNOWN`. Nie wolno przedstawiać `PREPARED` jako wykonanego działania.

Każda komenda ma własną allowlistę ścieżek. Wielorejestrowe transakcje muszą aktualizować wszystkie powiązane rejestry w jednym commicie. Niepełna aktualizacja jest odrzucana.

## 5. Niezmienniki bezpieczeństwa

- `runtime_status=STOPPED` do osobnej decyzji właściciela.
- `agent_autostart_enabled=false`; start agentów wymaga ręcznego START.
- Korporacje i rząd nie są aktywowane przez samą obecność w drzewie GUI.
- `financial_operations_enabled=false` i `currency_issuance_enabled=false`.
- Każda emisja SRT wymaga konkretnej, uprzedniej zgody właściciela dla kwoty, celu i odbiorcy.
- Milczenie ani zgoda na przygotowanie projektu nie są zgodą na wykonanie.
- Żaden agent nie może sam sobie nadać uprawnień.
- Żaden agent nie może zmieniać własnego HR, płacy, salda, roli lub uprawnień bez niezależnej autoryzacji.
- Prywatne pamięci nie są globalnym rejestrem zatrudnienia ani publiczną pamięcią świata.
- Brak środków lub błędy API nie mogą powodować fikcyjnej emisji ani automatycznego kredytu.

## 6. Etapy implementacji

1. **Read-only platform audit** — zaimplementowany w `platform_audit.py`; statusy i niezmienniki są widoczne w GUI.
2. **Recruitment proposal builders** — zaimplementowane w `domain_commands.py`; przygotowują treść, nie zapisują jej.
3. **Recruitment write UI + trusted administrator identity** — brak; proposal builders exist, but no production sign-in UI or trusted grant configuration is wired into the GUI.
4. **Atomic HR/Society employment transactions** — implemented as two gated workflows: hiring an accepted applicant (application + Society + HR + position) and confirming the later start date (Society + HR + position). Both are validated against the prior snapshot and planned as one Git Data API commit with ledger/audit. The Control Center has a read-only HR/Society consistency and start-date overview. Production writes remain disabled; no HR or Society record has been changed. A GUI command preview/approval flow, trusted administrator sign-in and live GitHub test are still missing.
5. **Communication identity and access enforcement** — częściowo; brak szyfrowania i OS ACL.
6. **Government workflow engine** — brak; dokumenty i placeholdery nie są aktywnymi instytucjami.
7. **Double-entry economy and banking** — schemat pustej księgi SRT i odczytowy walidator podwójnego zapisu są zaimplementowane; walidator dopuszcza typ `DEVELOPMENT_REWARD` dla przyszłych wypłat z finansowanego budżetu. Nie ma rachunków ani transakcji. Bankowość, płace, podatki, nagrody i rzeczywiste zapisy pozostają nieaktywne.
8. **Politics/elections, projects/events, shared memory integration** — brak.
9. **Off-repository backup, restore drills, live API smoke tests and operational monitoring** — brak.

## 7. Kryterium gotowości do eksperymentu

Eksperyment może zostać rozważony dopiero po: pełnych testach jednostkowych i integracyjnych, live GitHub smoke test na testowej gałęzi, weryfikacji backup/restore poza repo, niezależnym przeglądzie uprawnień, poprawnym zatrudnianiu atomowym, audycie księgi i procedurze STOP/rollback. Do tego czasu system pozostaje platformą dokumentacyjną i kontrolną, nie działającą gospodarką ani społeczeństwem.
