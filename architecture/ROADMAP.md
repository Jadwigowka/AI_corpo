# AI Society — roadmapa

**Status: plan. Nie oznacza zgody na uruchomienie kolejnych etapów.**

## Analiza luk kompetencyjnych

- [x] Porównać wymagania kompetencyjne otwartych zadań z profilami aktywnych pracowników.
- [x] Rozróżnić brak kompetencji w profilu, brak weryfikacji i zbyt niski poziom.
- [x] Agregować luki według działu, kompetencji i pracownika.
- [x] Udostępnić raport w CLI i GUI.
- [x] Potwierdzić testem, że raport nie zapisuje zdarzeń ani nie zmienia danych.
- [x] Dodać odczytowe propozycje szkoleń i oddzielne sugestie weryfikacji kompetencji; dalszy krok wymaga decyzji operatora.

## Raport efektywności działów i pokrycia kompetencji

- [x] Dodać odczytowy raport działów: przydzielone/przesłane/zaakceptowane zadania, poprawki, błędy i terminowość.
- [x] Pokazać bieżący backlog i zaległości jako migawkę oddzieloną od metryk okresowych.
- [x] Pokazać liczbę zweryfikowanych kompetencji i udział pracowników z co najmniej jedną zweryfikowaną kompetencją.
- [x] Udostępnić raport przez CLI i desktop GUI.
- [x] Dodać testy granic okresu i charakteru odczytowego.

Ograniczenie interpretacyjne: raport nie wylicza zbiorczego wyniku produktywności. Liczby zadań zależą od wolumenu i trudności pracy, a obecność zweryfikowanej kompetencji nie dowodzi jej wykorzystania w danym okresie.

## Etap 1 — architektura i dokumentacja
- [x] Określić moduły i ich zależności.
- [x] Opisać prawo, walutę, organizacje i komunikację.
- [x] Zdefiniować zasady bezpieczeństwa i aktywacji.
- [x] Przygotować rejestry startowe jako puste lub nieaktywne.
- [ ] Przegląd spójności dokumentacji i identyfikatorów.

## Etap 2 — projekt techniczny Agent Managera
- [x] Odczytowy audyt powiązań Society ↔ HR ↔ Organizations oraz stanowisk i przełożonych.
- [x] Typowane modele AgentIdentity, Organization, EmploymentRecord i Position oraz odczytowe API SocietyDirectory.
- [x] Wspólne API zapisu domenowego z transakcyjnym dziennikiem i kontrolą konfliktów — zaimplementowana baza, pozostaje weryfikacja kompletności integracji domen.
- [x] ACL i separacja danych — poziomy PUBLIC/ORGANIZATION/CONFIDENTIAL/PRIVATE/SECRET, PRIVATE owner-only i SECRET niedostępny przez store; audytowany runtime, skrzynki, Shared Memory, rejestr agentów/HR, raporty i propozycje rozwoju; role organizacyjne i jawne role GLOBAL; fail-closed, ochrona symlinków oraz testy izolacji, GUI i CLI. Granica: lokalny właściciel OS i zaufany proces Agent Manager pozostają poza modelem zagrożeń (PR #56–#58, #62–#63).
- [x] Skrzynki, wątki i komunikacja agent-agent — odczyty uczestników i administratorów, wątki, odpowiedzi i ograniczenia organizacyjne (PR #58, #64).
- [x] Walidacja konfiguracji świata i rejestru modułów w audycie Agent Managera.
- [x] Wspólne API modułów i walidacja schematów danych domenowych (PR #67).
- [x] Bezpieczny zapis GitHub z kontrolą konfliktów — warstwa domenowa używa nie-force aktualizacji i odrzuca konflikty; agentowe propozycje mają osobne ograniczenia.
- [x] Testy jednostkowe i integracyjne — istnieją testy modułów, integracji i odtwarzania; nie oznacza to pełnego pokrycia wszystkich domen.

## Etap 3 — pilotaż bez gospodarki
- [ ] Wyłącznie po osobnej zgodzie właściciela.
- [ ] Ograniczony test komunikacji na danych fikcyjnych.
- [ ] Brak prawdziwych transakcji, sald i emisji.

## Etap 4 — instytucje i organizacje
- [x] Osobna decyzja o aktywacji rządu.
- [ ] Osobna decyzja o aktywacji każdej korporacji.
- [ ] Zatwierdzone statuty, role i rejestry.

## Etap 5 — gospodarka i społeczeństwo
- [ ] Najpierw bezpieczny silnik księgowy i testy.
- [ ] Audyt podwójnego zapisu, konfliktów i odtwarzania.
- [ ] Odrębna zgoda na aktywację rachunków i transakcji.
- [ ] Emisja SRT tylko na podstawie konkretnej zgody właściciela.

## Zasada priorytetu
Nie rozpoczynać równolegle wielu etapów. Najpierw zakończyć i zweryfikować etap bieżący.

## Etap 2A — rekrutacja i aplikacje
- [x] Oddzielić aplikacje od tożsamości i statusu zatrudnienia.
- [x] Zdefiniować statusy i dozwolone przejścia aplikacji.
- [x] Przygotować pusty rejestr oraz odczytowy ApplicationDirectory.
- [x] Dodać odczytowy audyt otwartych rekrutacji, limitów aplikacji i zgodności stanowisk z HR; raport wykrywa również aplikacje przypisane do innej organizacji (PR #68, #73, #74).
- [x] Zbudować transakcyjny zapis aplikacji i dziennik decyzji — fundament zapisu istnieje; nie wszystkie procesy rekrutacyjne są jeszcze zintegrowane.
- [x] Połączyć zaakceptowaną ofertę z atomową aktualizacją HR i Society.
- [x] Rejestr otwarć rekrutacji z jawną decyzją i walidacją stanowiska.
- [x] Append-only historia statusów naborów, walidacja łańcucha i zgodności z rejestrem oraz audytowany podgląd GUI tylko do odczytu; rzeczywiste zapisy nadal wyłączone (PR #84 i viewer).
- [x] Związać aplikację z konkretnym otwartym naborem.
- [ ] Dokończyć bezpieczny zapis i historię zmian statusu aplikacji — istnieją walidowane rejestry, audyt historii, GUI do przygotowania planu i test integracyjny dry-run; rzeczywisty przepływ wykonania i zapisów pozostaje wyłączony.

## Etap 2B — silnik symulacji i operacje firmowe
- [x] Deterministyczny zegar UTC, kolejka zdarzeń i odtwarzanie stanu.
- [x] Niezmienny dziennik zdarzeń SQLite z łańcuchem SHA-256 i snapshotami.
- [x] Izolowany sandbox importujący kopię rejestrów Society, HR i stanowisk.
- [x] Raporty zatrudnienia, struktur działów i wakatów dla firm.
- [x] Raporty operacyjne pracowników i działów: przydziały, akceptacje, błędy, poprawki, terminowość i średni czas realizacji zadań.
- [x] Rekomendacje przydziału zadań na podstawie zgodności działu, obciążenia i zaległości; wyłącznie zweryfikowani pracownicy, bez automatycznego przydziału.
- [x] Profile kompetencji pracowników i wymagane kompetencje zadań; ranking uwzględnia wyłącznie zweryfikowane umiejętności, ich poziom i dopasowanie.
- [x] Szkolenia pracowników w sandboxie: odtwarzalny cykl planowania, rozpoczęcia, zgłoszenia i niezależnej akceptacji; aktualizacja zweryfikowanego poziomu kompetencji dopiero po akceptacji, z GUI, CLI i testami replay.
- [x] Kryteria ścieżek kariery, ranking kandydatów do wolnych stanowisk i zatwierdzane propozycje awansów; akceptacja przekazuje wniosek do HR bez automatycznej zmiany zatrudnienia lub danych źródłowych. GUI, CLI, dziennik zdarzeń i testy replay.
- [x] Oceny okresowe pracowników w sandboxie: migawki wyników zadań, terminowości, szkoleń i zweryfikowanego rozwoju kompetencji; zatwierdzanie przez OWNER bez automatycznych zmian HR. GUI, CLI, dziennik zdarzeń i testy replay.
- [x] Zdarzenia współpracy pracowników: ręcznie rejestrowane przekazania, prośby o pomoc i odpowiedzi, recenzje oraz wspólne wkłady; agregacja dowodów do ocen okresowych, GUI, CLI i testy odtwarzania.
- [x] Raporty współpracy za zamknięte okresy: agregacja zdarzeń na poziomie pracownika, działu i korporacji oraz porównanie dwóch okresów z deltami; CLI i testy. Raport pozostaje odczytowy i nie ocenia jakości współpracy.
- [x] Integracja raportów współpracy z GUI desktopowym: widok działów i pracowników oraz porównanie okresów, bez zmian danych operacyjnych.
- [x] Cykl dnia firmy i kolejka zadań z walidacją statusów pracowników.
- [x] Panel Symulator firm z widokami firm, zatrudnienia, zadań, projektów, zasobów i produktów.
- [x] Projekty, kamienie milowe i zadania powiązane z etapami.
- [x] Akceptacja wyników, prośba o poprawę i ponawianie zadań po błędzie.
- [x] Katalog produktów i usług z warunkiem wydania.
- [x] Ewidencja ilościowa zasobów, rezerwacje, zużycie i zwolnienia.
- [x] Receptury produktów fizycznych, atomowe rezerwacje materiałów i zlecenia produkcyjne z przyjęciem gotowego produktu.
- [x] Zamówienia klientów dla dostępnych produktów fizycznych, rezerwacja gotowego stanu, dostawa i anulowanie bez płatności.
- [x] Backend zamówień międzyfirmowych: akceptacja/odrzucenie dostawcy, rezerwacja stanu, wysyłka, odbiór i ewidencja przyjętego towaru bez płatności.
- [x] Integracja zamówień międzyfirmowych z GUI i CLI.
- [x] Atomowy odbiór przesyłki międzyfirmowej: zużycie stanu dostawcy, przyjęcie u odbiorcy i zamknięcie dokumentów w jednym zdarzeniu.
- [x] Test przerwania zapisu odbioru bez częściowej zmiany stanu.
- [x] Backend zwrotów międzyfirmowych: zgłoszenie, decyzja dostawcy, przesyłka zwrotna i atomowe przyjęcie zwrotu.
- [x] Testy limitów ilości zwrotów, odrzuceń i odtwarzania stanu magazynu.
- [x] CLI sandboxa dla pełnego obiegu zwrotu.
- [x] Integracja zwrotów z GUI: osobna zakładka do zgłoszeń, decyzji dostawcy i przesyłek zwrotnych.
- [x] Test odporności na przerwanie atomowego odbioru zwrotu.
- [x] Integracja cykli agentów z przypisanymi zadaniami i kontekstem projektu/zasobów; bramka verified pozostaje wymagana.
- [x] Podstawowy katalog magazynów i wewnętrzne przesunięcia zapasów w sandboxie.
- [x] Atomowe zdarzenia wysyłki i przyjęcia przesunięcia oraz odtwarzanie stanu magazynowego.
- [x] GUI i CLI dla magazynów i przesunięć.
- [x] Integracja stanów lokalizacyjnych z rezerwacją, dostawą i anulowaniem zamówień klientów.
- [x] Atomowe przyjęcie ukończonej produkcji do wskazanego lub domyślnego magazynu.
- [x] Integracja lokalnych stanów z wysyłką i odbiorem zamówień międzyfirmowych (rezerwacja FIFO u dostawcy, wydanie przy wysyłce, przyjęcie do magazynu kupującego).
- [x] Integracja zwrotów międzyfirmowych z lokalnymi stanami magazynowymi: rezerwacja FIFO u kupującego, rozchód przy wysyłce i przyjęcie u dostawcy z kontrolą pojemności.
- [x] Backend sandboxowy przewoźników, pojazdów, tras, ETA, opóźnień, incydentów i reklamacji bez rozliczeń finansowych.
- [x] Podstawowe komendy CLI do rejestracji floty, tras, obsługi przewozów i reklamacji.
- [x] Integracja przewozów z wewnętrznymi przesunięciami magazynowymi: jedno zdarzenie wysyłki, jedno zdarzenie odbioru, kwarantanna uszkodzonych sztuk i korekta utraconego stanu.
- [x] Panel GUI transportu: przewoźnicy, flota, trasy, przypisywanie przesunięć, ETA, incydenty i reklamacje.
- [x] Integracja przewoźników i ETA z dostawami oraz zwrotami międzyfirmowymi: wspólne zdarzenia wysyłki/odbioru, aktualizacja magazynów i kwarantanna uszkodzeń.
- [x] Walidacja, czy trasa przewozu łączy lokalizację magazynu źródłowego z docelową.
- [x] GUI i CLI do przypisywania przewoźnika, pojazdu i trasy do dostawy lub zwrotu międzyfirmowego.
- [x] Scenariusze błędów transportu międzyfirmowego: ograniczona pojemność, anulowanie i ponowne przypisanie przewoźnika, częściowa strata zwrotu, kwarantanna oraz odporność na przerwanie zapisu.
- [x] Rekomendacje uzupełniania zapasów produktów gotowych na podstawie progu i poziomu docelowego, z uwzględnieniem aktywnej produkcji, rezerwacji i dostępności materiałów.
- [x] Alerty niskiego stanu produktu gotowego oraz GUI/CLI do ustawiania polityki i tworzenia sugerowanych zleceń bez automatycznego uruchamiania.
- [ ] Osobna, bezpieczna implementacja gospodarki; bez uruchamiania SRT na tym etapie.

Sandbox nie aktywuje istniejących korporacji, nie uruchamia agentów i nie wykonuje transakcji.
