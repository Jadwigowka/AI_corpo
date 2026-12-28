# Domain Write API — projekt v1

**Status: IMPLEMENTED FOUNDATION / WRITES DISABLED BY DEFAULT.** Dokument opisuje wymagania i granice warstwy zapisu. Kod obsługuje ograniczone operacje rekrutacyjne, ale nie odblokowuje HR, zatrudnienia, finansów, emisji SRT ani pamięci agentów.

## 1. Cel

Warstwa zapisu ma być jedyną dozwoloną drogą zmiany danych domenowych. Moduły aplikacji nie mogą samodzielnie edytować CSV/JSON ani wykonywać bezpośrednich zapisów do GitHub.

Pierwszy zakres:
- tworzenie i aktualizacja aplikacji o pracę;
- otwieranie, wstrzymywanie i zamykanie naborów;
- decyzje rekrutacyjne i składanie ofert;
- zatrudnienie jako jedna operacja obejmująca aplikację, HR i rejestr Society.

Poza zakresem: finanse i emisja SRT, uruchamianie agentów, zmiany konfiguracji świata oraz edycja prywatnych pamięci.

## 2. Ograniczenie GitHub

GitHub Contents API zapisuje pojedynczy plik. Sekwencja kilku wywołań nie jest transakcją: awaria lub konflikt w połowie może pozostawić niespójny stan.

Git Data API pozwala przygotować wiele blobów, jeden tree i jeden commit obejmujący wszystkie zmienione pliki. Aktualizacja referencji gałęzi musi używać kontroli oczekiwanego SHA (compare-and-swap / lease). Dopiero wtedy cały zestaw plików pojawia się jako jeden commit. Nie wolno implementować wieloplikowej transakcji przez serię niezależnych zapisów Contents API.

GitHub nadal nie zapewnia blokady transakcyjnej dla całej domeny. Przy konflikcie należy ponownie pobrać stan, zwalidować go od początku i świadomie ponowić operację. Jeśli atomowości i kontroli SHA nie da się potwierdzić, zapis musi zostać odrzucony.

## 3. Kontrakt API

Warstwa powinna udostępniać:
- read_snapshot() — pobiera spójny zestaw danych i SHA bazowego commita;
- validate(command, snapshot) — sprawdza uprawnienia, reguły i niezmienniki;
- plan(command, snapshot) — buduje komplet zmian bez zapisu;
- commit(plan, expected_head_sha) — zapisuje jeden commit i aktualizuje ref z kontrolą SHA;
- get_operation(operation_id) — ustala wynik po timeout lub ponowieniu;
- audit_log() — odczytuje dziennik zdarzeń.

Każda komenda zapisu zawiera unikalne operation_id, typ i wersję operacji, aktora, uzasadnienie, oczekiwany stan rekordu oraz dane wejściowe.

Wynik jest jednym z: COMMITTED, REJECTED_VALIDATION, CONFLICT, FAILED albo UNKNOWN. UNKNOWN wymaga sprawdzenia operation_id; nie wolno w ciemno wykonywać nowej operacji.

## 4. Niezmienniki

1. Walidacja całego docelowego snapshotu odbywa się przed commitem.
2. Zmiana rekordu nie może naruszyć integralności powiązanych rejestrów.
3. Nie wolno nadpisywać zmian wprowadzonych po pobraniu bazowego SHA.
4. To samo operation_id nie może wykonać operacji drugi raz.
5. Każda zmiana ma zdarzenie audytowe z aktorem, czasem, typem, referencją i skrótami stanu przed/po.
6. Zdarzenia audytowe są dopisywane; korekta jest nowym zdarzeniem kompensującym.
7. Brak potwierdzenia commitu/ref oznacza blokadę dalszych operacji zależnych.
8. Nie zapisuje się sekretów, kluczy API ani zbędnych danych wrażliwych.
9. Komenda ma jawnie dozwolone ścieżki; agent nie może wskazać dowolnego pliku.
10. Tylko kontrolowana warstwa zapisu otrzymuje uprawnienie do aktualizacji domenowej.

## 5. Idempotencja i konflikty

- operation_id powstaje przed rozpoczęciem operacji i pozostaje taki sam przy ponowieniu.
- Dziennik przechowuje identyfikator, wynik, commit SHA i hash komendy.
- Ponowienie identycznej komendy z tym samym ID zwraca poprzedni wynik.
- To samo ID z inną treścią jest odrzucane.
- Każdy rekord ma wersję lub updated_event_id; komenda podaje oczekiwaną wersję.
- Konflikt wersji lub head SHA kończy operację bez zapisu. Nie stosować last-write-wins.

## 6. Zatrudnienie — transakcja wielorejestrowa

Zatrudnienie jest jednym przypadkiem użycia, nie trzema niezależnymi zapisami. Jeden commit musi obejmować:
1. zmianę aplikacji z ACCEPTED_PENDING_HR na HIRED;
2. utworzenie formalnego rekordu zatrudnienia w HR organizacji;
3. zgodną aktualizację statusu i przypisania agenta w rejestrze Society;
4. zdarzenie audytowe z jednym operation_id i listą zmienionych rekordów.

Warunki przed zapisem:
- aplikacja istnieje i ma status ACCEPTED_PENDING_HR;
- oferta jest ważna i nie wygasła;
- agent nadal jest unemployed;
- organizacja i stanowisko istnieją;
- stanowisko ma dostępny limit/obsadę według reguł HR;
- aktor ma uprawnienie do zatrudnienia;
- wymagane zatwierdzenie istnieje i jest weryfikowalne;
- nie istnieje sprzeczny aktywny wpis zatrudnienia.

Jeśli dowolny warunek nie przejdzie walidacji, żaden z trzech rejestrów nie może się zmienić. Sam status aplikacji HIRED nie jest dowodem poprawnego zatrudnienia.

## 7. Audyt i korekty

Dziennik przechowuje event_id, operation_id, typ i wersję zdarzenia, czas, aktora i organizację, identyfikatory rekordów, skróty stanu przed/po, referencję do commita oraz wynik walidacji.

Nie przechowuje sekretów ani prywatnych rozmów. Korekty wykonuje się przez nowe zdarzenie kompensujące. Historia Git nie jest sama w sobie nieusuwalnym audytem: potrzebne są branch protection, ograniczone uprawnienia, kopia poza repozytorium i kontrola integralności.

## 8. Backup i odtwarzanie

Przed pierwszym zapisem wymagane są:
- snapshot wszystkich rejestrów objętych operacją;
- SHA commita, manifest ścieżek i SHA-256 każdego pliku;
- okresowa kopia poza głównym repozytorium;
- test odtworzenia do osobnej gałęzi/środowiska;
- pełny audyt niezmienników po odtworzeniu.

Kopia nie jest uznana za sprawdzoną, dopóki odtworzenie i walidacja nie zakończą się sukcesem.

## 9. Testy przed aktywacją

Testować: zapis poprawny, awarie przed commitem, konflikt SHA, timeout po commicie, ponowienie operation_id, ID z inną treścią, niedozwolone ścieżki, brak uprawnień, naruszenie niezmienników, wszystkie ścieżki zatrudnienia, równoległe zmiany tego samego rekordu oraz backup/restore.

Testy muszą używać tymczasowego repozytorium/gałęzi albo atrap transportu. Nie wolno testować przez modyfikację prawdziwych danych Society/HR.

## 10. Etapy wdrożenia

1. Czysty model komend, walidacji i planowania — bez zapisu.
2. Testy niezmienników i symulacji konfliktów.
3. Adapter Git Data API z CAS i ograniczonymi ścieżkami.
4. Dziennik operacji i audyt.
5. Backup/restore i testy awarii.
6. Tryb dry-run w Control Center.
7. Ograniczony zapis wyłącznie do pustych rejestrów aplikacji/rekrutacji.
8. Dopiero po osobnej akceptacji: operacje HR i zatrudnienie.

**Warunek końcowy:** dopóki etapy 1–6 nie przejdą testów, rejestry domenowe pozostają tylko do odczytu. Dokument nie stanowi zgody na aktywację ani na operacje finansowe.


## 11. Stan implementacji

W gałęzi `feature/domain-write-platform-v1` wdrożono:
- niezmienne modele komend i planów oraz hash planu obejmujący ścieżki i treści zmian;
- fail-closed authorization oparte na uwierzytelnionym kontekście i jawnych grantach;
- walidację pełnych rejestrów aplikacji i naborów;
- append-only operation ledger oraz dziennik audytowy;
- odczyt spójnego snapshotu z jednego commita Git;
- adapter Git Data API: blobs → tree → commit → non-force ref update;
- obsługę konfliktu przez odrzucenie zapisu, bez last-write-wins;
- kopię zapasową z SHA-256 i odtworzenie wyłącznie do pustego katalogu;
- orkiestrację usługi z idempotentnym rozpoznawaniem ponowienia po timeout.

### Granice wdrożenia

1. Usługa zapisująca ma `writes_enabled=False` jako wartość domyślną. Domyślna ścieżka nie zapisuje danych.
2. Adapter dopuszcza wyłącznie `APPLICATIONS.csv`, `RECRUITMENT_OPENINGS.csv` oraz dwa pliki audytu systemowego.
3. Nie ma ścieżki zapisu do HR, Society employment, profili, prywatnych pamięci, konfiguracji świata ani finansów.
4. Uwierzytelniony aktor i granty muszą pochodzić z zaufanej konfiguracji/runtime; nie wolno przyjmować roli podanej przez agenta jako dowodu uprawnień.
5. GitHub non-force ref update odrzuca commit oparty na nieaktualnym rodzicu, gdy gałąź została przesunięta. Operacja konfliktowa wymaga ponownego odczytu i ponownej walidacji.
6. GitHub commit jest punktem atomowego opublikowania danych domenowych, operation ledger i audit event. Samo przygotowanie blobów/tree nie zmienia gałęzi.
7. Timeout po publikacji należy rozstrzygać przez ponowny odczyt operation ledger. Nie wolno generować nowego operation_id dla tej samej próby.
8. Backup jest narzędziem lokalnym; automatyczne harmonogramy, kopia poza repo i test przywracania w osobnym środowisku wymagają konfiguracji operacyjnej.
9. Nie przeprowadzono rzeczywistego testu zapisu na GitHub. Testy adaptera używają transportu zastępczego.

**Ważne:** implementacja tej warstwy nie jest zgodą na uruchomienie zapisów. Przed aktywacją wymagane są zielone CI, przegląd kodu, test odtworzenia i osobna decyzja właściciela symulacji.
