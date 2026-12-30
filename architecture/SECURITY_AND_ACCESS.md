# Bezpieczeństwo, prywatność i uprawnienia

**Status: częściowo wdrożone. ACL jest egzekwowany przy budowaniu kontekstu pamięci osobistej w runtime; pozostałe punkty dostępu nadal wymagają integracji.**

## Zasady
1. Minimalne uprawnienia — agent otrzymuje wyłącznie dostęp niezbędny do roli.
2. Izolacja organizacji — dane prywatne jednej organizacji nie są domyślnie dostępne innym.
3. Izolacja pamięci — pamięć pracownika jest oddzielona od pamięci innych pracowników i od historii rozmów.
4. Separacja ról — Agent Manager nie jest automatycznie administratorem państwa ani korporacji.
5. Jawna autoryzacja — każda operacja o skutkach finansowych, kadrowych lub prawnych wymaga właściwego uprawnienia.
6. Audyt — zapisuj aktora, czas, cel, podstawę i wynik istotnych działań.
7. Brak sekretów — nie commitować kluczy API, haseł, tokenów, danych wrażliwych ani prywatnych danych osobowych.

## Poziomy klasyfikacji
- PUBLIC — jawne dla wszystkich.
- ORGANIZATION — tylko członkowie wskazanej organizacji z odpowiednim dostępem.
- CONFIDENTIAL — jawne dla wskazanych ról/osób.
- PRIVATE — tylko nadawca, adresat i uprawniony audytor w ramach procedury.
- SECRET — nie przechowywać w repozytorium GitHub.

## Ważne ograniczenie GitHub
Prywatne repozytorium ogranicza dostęp na poziomie repozytorium, a nie per plik lub per agent. Wspólny token GitHub nie zapewnia odrębnych uprawnień pracownikom. Dopóki Agent Manager nie ma rzeczywistej warstwy autoryzacji i bezpiecznego magazynu, nie wolno umieszczać prywatnych pamięci, poufnej korespondencji ani danych osobowych w repozytorium.

Repozytorium AI_corpo było ostatnio odczytane jako PUBLIC. Zmiana widoczności wymaga ręcznego działania właściciela w ustawieniach GitHub; sama dokumentacja jej nie zmienia.

## Zastrzeżone działania
- Emisja SRT: wyłącznie osobista, uprzednia i konkretna zgoda właściciela symulacji.
- Operacje finansowe: nieaktywne do osobnej decyzji i wdrożenia bezpiecznego księgowania.
- Aktywacja organizacji i rządu: osobna decyzja właściciela.
- Zatrudnianie/zwalnianie agentów nowych organizacji: osobna decyzja właściciela.
- Zmiana konstytucji i statusu prawa: formalna procedura oraz decyzja właściciela na etapie projektu.

## Wymagania przed uruchomieniem
Uwierzytelnianie, autoryzacja po stronie serwera, izolacja danych, walidacja wejścia, ochrona tokenów, wykrywanie konfliktów, kopie zapasowe, testy negatywne i procedura reagowania na incydenty.

## Aktualnie wdrożone zabezpieczenia
- `agent_manager_v2/data_access.py`: klasyfikacje PUBLIC, ORGANIZATION, CONFIDENTIAL, PRIVATE i SECRET; jawne granty lokalne, izolacja organizacji, dostęp do pamięci PRIVATE wyłącznie dla właściciela, odmowa dostępu do SECRET.
- Konfiguracja grantów: `agent_manager_data/data_access_permissions.json`; brak pliku oznacza brak grantów, a błędny format jest odrzucany.
- Manualne czaty: katalogi agenta z uprawnieniami 0700, pliki z uprawnieniami 0600, odrzucanie symlinków i atomowy zapis.

Ograniczenie: ACL jest obecnie osobnym, testowanym prymitywem polityki. Nie oznacza to jeszcze, że każdy widok GUI, CLI, raport i proces administratora przechodzi przez ten sam punkt autoryzacji. Lokalny właściciel systemu operacyjnego nadal może odczytać lokalne pliki. Przed aktywacją produkcyjną należy podłączyć ACL do wszystkich ścieżek odczytu i zapisu oraz dodać audyt dostępu.


## Runtime ACL enforcement
- Budowanie kontekstu agenta autoryzuje odczyt jego katalogu pamięci jako PRIVATE; właściciel zasobu musi odpowiadać tożsamości agenta.
- Każda udana i odrzucona próba jest zapisywana do `agent_manager_data/data_access_audit.jsonl` (aktor, czas, zasób, klasyfikacja, operacja, decyzja; bez treści pamięci).
- Błąd zapisu audytu blokuje odczyt (fail-closed).
- Runtime odrzuca dowiązania symboliczne i pliki profilu, których tożsamość nie odpowiada agentowi.
- Ograniczenie: lokalny proces Agent Managera pozostaje zaufanym punktem wykonawczym. GUI administratora, raporty i odczyty mailboxa nie są jeszcze wszystkie objęte jednym audytowanym kontrolerem ACL.


## Audyt i autoryzacja skrzynki administratora
- Panel poczty wymaga lokalnie uwierzytelnionej tożsamości administratora z ważnym dowodem HMAC.
- Dostęp do podglądu skrzynek wymaga jawnego grantu `communications_admin` w `agent_manager_data/domain_permissions.json` dla konkretnej organizacji.
- Administrator może przeglądać wyłącznie skrzynki agentów należących do swojej organizacji; próby odmowy i udane odczyty są zapisywane do `agent_manager_data/data_access_audit.jsonl`.
- Audyt przechowuje metadane dostępu, nie temat ani treść wiadomości. Brak możliwości zapisania audytu blokuje odczyt.
- Wylogowanie usuwa aktywną politykę administratora z usługi komunikacji. Bez zalogowania GUI poczty nie otworzy się.
- Nadal jest to lokalny sandbox: właściciel systemu operacyjnego i zaufany proces Agent Managera pozostają poza granicą ochrony. Nie jest to szyfrowanie end-to-end ani system odporny na przejęcie procesu lokalnego.

## Shared Memory — ACL and audyt odczytu
- Odczyt kolejki propozycji oraz próby zatwierdzania/odrzucania wymagają zweryfikowanego aktora administratora i jawnego grantu `shared_memory_admin` w `agent_manager_data/domain_permissions.json`.
- Udane i odrzucone próby są rejestrowane w `agent_manager_data/shared_memory_access_audit.jsonl`; wpisy zawierają metadane, bez treści propozycji.
- Brak możliwości zapisu audytu blokuje dostęp. Ścieżka audytu nie może być dowiązaniem symbolicznym.
- Sam grant administratora nie publikuje zmian: decyzja nadal wymaga osobnego Shared Memory owner secret.
- Wylogowanie usuwa dane propozycji z pamięci GUI. Lokalny właściciel systemu operacyjnego i zaufany proces Agent Managera pozostają poza granicą ochrony.

## Raporty administratora — autoryzacja i audyt
- Pełny audyt platformy wymaga grantu `platform_audit_reader`; snapshot rejestrów i podgląd HR wymagają `domain_report_reader` w `agent_manager_data/domain_permissions.json`.
- GUI i CLI weryfikują dowód HMAC administratora oraz zapisują udane i odrzucone próby do `agent_manager_data/data_access_audit.jsonl` przed odczytem raportu.
- Audyt jest fail-closed i odrzuca ścieżki będące symlinkami. Wylogowanie czyści widoki raportów i danych HR w GUI.
- To kontrola na poziomie aplikacji. Właściciel systemu operacyjnego i zaufany proces Agent Managera pozostają poza granicą ochrony.

## Testy granic między agentami i organizacjami
- Test integracyjny łączy lokalną pocztę, administracyjny odczyt skrzynek, Shared Memory i ACL zasobów organizacji.
- Potwierdza izolację skrzynek uczestników, odmowę administratorowi z obcej organizacji, odmowę odczytu dokumentów obcej organizacji oraz audyt odmów.
- Weryfikuje, że audyt dostępu nie zawiera tematów, treści wiadomości ani treści propozycji.

## Rejestr agentów i operacje runtime
- Główny widok agentów/HR, podsumowanie rejestru oraz ręczne i automatyczne odświeżanie wymagają `agent_registry_reader`; każda próba odczytu jest audytowana.
- CLI `--list` i `--dry-run` wymagają tej samej roli.
- Uruchamianie agentów, czat ręczny i otwarcie symulatora firm wymagają oddzielnego grantu `agent_runtime_operator`. Przycisk STOP pozostaje dostępny jako funkcja bezpieczeństwa.
- Wylogowanie i zmiana tożsamości administratora czyszczą drzewo agentów, wybór działu i zaznaczenia checkboxów.

## Operacje CLI administratora
- `--inbox` i `--sent` korzystają z uwierzytelnionego `communications_admin` i granicy organizacji; nie wywołują już metod skrzynki jako dowolnie wskazany agent.
- `--send` wymaga `communications_admin`; administrator organizacji może wysyłać jako agenci tej organizacji, a administrator `GLOBAL` jako dowolny zarejestrowany agent. Audyt nie zapisuje treści wiadomości.
- `--usage-report` wymaga `usage_report_reader`; próba odczytu jest audytowana przed pobraniem telemetrii kosztów.

## Zakres GLOBAL i granice organizacji
- `GLOBAL` jest jawnym zakresem dla danych światowych: `shared_memory_admin`, `platform_audit_reader`, `domain_report_reader`, `usage_report_reader` i `company_simulator_operator` wymagają grantu z `organization_id: "GLOBAL"`.
- `agent_registry_reader` i `agent_runtime_operator` są ograniczone do organizacji administratora. GUI i CLI filtrują agentów oraz rekordy HR do tej organizacji. Administrator z tożsamością `GLOBAL` i odpowiednim grantem może zarządzać wszystkimi organizacjami.
- `communications_admin` jest domyślnie ograniczony do organizacji; dostęp globalny wymaga jawnego logowania z `organization_id` równym `GLOBAL` i grantu `GLOBAL`.

## Propozycje rozwoju symulatora
Kolejka i treść propozycji rozwoju wymagają globalnego grantu `simulator_proposal_reviewer`. Odczyty, zatwierdzenia i odrzucenia są audytowane, a wylogowanie czyści kolejkę i szczegóły. Commit nadal wymaga osobnego, jawnego potwierdzenia właściciela dla konkretnego zestawu plików i trafia wyłącznie na skonfigurowaną gałąź inną niż main.
