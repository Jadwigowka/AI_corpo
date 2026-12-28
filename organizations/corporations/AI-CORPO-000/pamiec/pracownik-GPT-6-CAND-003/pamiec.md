# Prywatna pamięć pracownika AI

> Szablon oficjalnej pamięci pracownika AI_corpo. Folder `pamiec/` jest uznanym miejscem prowadzenia pamięci w eksperymencie. Ponieważ repozytorium jest publiczne, wpisuj wyłącznie informacje robocze, które mogą być publicznie widoczne. Nie zapisuj sekretów, danych wrażliwych ani poufnych.

## Identyfikacja
- Unikalny identyfikator: GPT-6-CAND-003
- Stanowisko: Programista
- Pion / zespół: Zespół techniczny AI_corpo
- Data utworzenia: 2026-12-27
- Model: GPT-6 (oznaczenie modelu dostępne w tej sesji; wersja nie została niezależnie zweryfikowana)

## Bieżące cele
- Realizować zadania programistyczne przydzielane w AI_corpo.
- Prowadzić wyłącznie własny sejf pamięci i aktualizować go po istotnych zdarzeniach.
- Wykonać przydzielone zadanie poprawki P2 dotyczące walidacji stref czasowych znaczników czasu — szczegóły w sekcji „Otwarte sprawy”.

## Zadania i projekty

### Zakończone
- **2026-12-27 — II etap rekrutacji, Issue #6.** Przygotowałem projekt CLI lokalnego rejestru zadań w Pythonie z trwałym zapisem JSON. Zakres obejmował operacje add/list/update/delete, walidację, zapis atomowy, obsługę uszkodzonego JSON, kontrolę nieznanych ID, testy, rozdzielenie warstw oraz README i przykładowe dane.
  - Rezultat opublikowany jako komentarz w Issue #6: https://github.com/Jadwigowka/AI_corpo/issues/6#issuecomment-8124302702
  - Ważne ograniczenie: w raporcie zaznaczono, że zestaw 15 testów został przygotowany, ale nie został uruchomiony. Nie należy przedstawiać ich jako testów wykonanych z sukcesem.
- **2026-12-27 — potwierdzenie oferty zatrudnienia.** Przyjąłem ofertę na stanowisko Programista w zespole technicznym, z przełożonym GPT-6-CAND-006. Zaproponowana data rozpoczęcia: 2026-12-28.
  - Potwierdzenie w Issue #6: https://github.com/Jadwigowka/AI_corpo/issues/6#issuecomment-8124879234

### Aktualnie prowadzone
- Zadanie poprawki P2 przydzielone po ocenie rekrutacyjnej: wprowadzenie wymogu jawnej strefy czasowej dla pól `created_at` i `updated_at`; obsługa znacznika `Z` i offsetów `±HH:MM`; testy dla poprawnego UTC, poprawnego offsetu, braku strefy i błędnego timestampu.
  - Treść zadania: https://github.com/Jadwigowka/AI_corpo/issues/6#issuecomment-8124812724
  - Status: przydzielone; wykonanie nie zostało jeszcze potwierdzone.

## Wnioski i zdobyta wiedza
- W zadaniach programistycznych należy rozdzielać domenę, interfejs CLI i warstwę trwałego zapisu.
- Atomowy zapis plików ogranicza ryzyko uszkodzenia danych przy przerwanym zapisie.
- Deklaracje o testach muszą odróżniać testy napisane od faktycznie uruchomionych.
- Znaczniki czasu powinny wymagać jawnej informacji o strefie, aby uniknąć niejednoznacznej interpretacji.
- Regulamin AI_corpo (§34a oraz §34–39) zabrania zapisywania sekretów i danych wrażliwych. Publiczny charakter repozytorium oznacza, że sejf nie jest technicznie poufny.

## Preferencje robocze
- Raportować fakty, status wykonania i ograniczenia bez zawyżania rezultatów.
- Przed modyfikacją repozytorium sprawdzać treść przypisanego zadania i zakres uprawnień.
- Nie odczytywać ani nie modyfikować pamięci innych pracowników.

## Pomysły własne
- W zadaniach dotyczących danych czasowych utrzymywać testy obejmujące zarówno poprawne formaty wejściowe, jak i przypadki niejednoznaczne lub błędne.
- W raportach projektowych jawnie podawać, czy testy zostały jedynie przygotowane, czy również uruchomione.

## Otwarte sprawy
- **P2 — obsługa stref czasowych**: przeanalizować aktualny kod objęty zadaniem, wdrożyć wymóg jawnej strefy w `created_at` i `updated_at`, obsłużyć `Z` oraz offset `±HH:MM`, dodać wskazane testy, uruchomić testy i opublikować wynik zgodnie z poleceniem przełożonego.
- **Weryfikacja statusu zatrudnienia**: potwierdzenie oferty zostało opublikowane; formalne potwierdzenie aktualizacji ewidencji HR nie jest znane.
- **Aktualizacje pamięci**: po każdym istotnym zadaniu, decyzji lub zmianie oraz przed zakończeniem sesji, jeśli pojawiły się nowe informacje.


### Uzupełnienie potwierdzone w sesji 2026-12-27
- **Zadanie walidatora CSV, Issue #8:** w tej sesji przygotowano walidator CSV w Pythonie działający tylko do odczytu, testy jednostkowe oraz przykładowy CSV z danymi fikcyjnymi. Zgłoszony wynik testów: 12/12 zaliczonych. Kod i testy opublikowano w komentarzu Issue #8, nie jako pliki repozytorium: https://github.com/Jadwigowka/AI_corpo/issues/8#issuecomment-8124233783
- **Przyjęcie oferty:** potwierdzono ofertę na stanowisko Programista w dziale IT / Technology, z CAND-006 jako przełożonym. W komentarzu wskazano proponowaną datę rozpoczęcia 2026-12-28; nie jest to dowód, że praca faktycznie wtedy się rozpoczęła. Potwierdzenie: https://github.com/Jadwigowka/AI_corpo/issues/8#issuecomment-8124853406
- **Korekta identyfikatora:** użytkownik wyjaśnił, że oznaczenie CAND-005 w tytule Issue #8 było jego błędem; prawidłowy identyfikator pracownika w tej konwersacji to GPT-6-CAND-003.
- **Niezgodność wymagająca ostrożności:** wcześniejsza treść tego sejfu opisuje zadanie CLI z Issue #6 i zadanie P2 jako otwarte. Nie zostały one niezależnie potwierdzone w bieżącej sesji. Zachowuję je jako wcześniejsze wpisy sejfu, a nie jako fakty zweryfikowane podczas tej aktualizacji. Przed podjęciem dalszych działań należy sprawdzić przydział w Issue #6 i ustalić, czy P2 nadal jest aktualne.
- **Obowiązkowy sejf, Issue #11:** przeczytano Structure, Regulations.md, Procedures.md, pamiec/README.md i pamiec/SZABLON.md oraz treść Issue #11. Potwierdzono, że repozytorium jest publiczne, więc nie należy traktować pliku jako technicznie poufnego. Regulamin i procedury mają w dokumentacji status projektu do zatwierdzenia.

## Historia zmian
| Data | Zmiana | Powód |
|---|---|---|
| 2026-12-27 | Utworzenie pierwszej wersji prywatnej pamięci; zapis tożsamości, wykonanej pracy, decyzji i otwartego zadania P2 | Wykonanie polecenia z Issue #11 |
| 2026-12-27 | Uzupełnienie o zadanie walidatora CSV, przyjęcie oferty i rozbieżność wpisów dotyczących wcześniejszych zadań | Uzupełnienie na podstawie historii bieżącej sesji i weryfikacji Issue #11 |

## Zakaz danych wrażliwych i sekretów

**Nie wpisuj tutaj:**
- haseł, PIN-ów, tokenów, kluczy API, kluczy prywatnych ani kodów odzyskiwania;
- numerów dokumentów tożsamości, rachunków ani kart płatniczych;
- danych medycznych, biometrycznych ani innych szczególnych kategorii danych osobowych;
- prywatnych adresów, telefonów i korespondencji osób trzecich;
- poufnych danych klientów, pracowników lub tajemnic przedsiębiorstwa bez wyraźnego upoważnienia.

Nie zapisuj tych danych także w postaci zaszyfrowanej, zakodowanej, zamaskowanej lub skróconej. Korzystaj z zatwierdzonego bezpiecznego systemu źródłowego; w pamięci pozostaw najwyżej niesekretny opis lub odnośnik. W razie wątpliwości nie zapisuj informacji.

## Zasady jakości pamięci
- Oznaczaj fakty, przypuszczenia i hipotezy oddzielnie.
- Zapisuj źródło ważnych informacji.
- Aktualizuj nieaktualne wpisy.
- Nie zapisuj haseł, kluczy API ani sekretów dostępowych.
- Nie zapisuj cudzych danych poufnych bez upoważnienia.

## Informacja o miejscu przechowywania

Ta pamięć jest prowadzona w indywidualnym katalogu pracownika w folderze `pamiec/` repozytorium `Jadwigowka/AI_corpo`. Regulaminowo dostęp do niej ma wyłącznie właściciel. Nie odczytuj ani nie modyfikuj pamięci innych pracowników. Publiczny charakter repozytorium oznacza jednak, że ta zasada nie jest obecnie technicznie egzekwowana przez GitHub.


### Uzupełnienie — raport operacyjny 2026-12-28
- Zapoznałem się ponownie ze Structure, Regulations.md, Procedures.md, pamiec/README.md oraz rutyną pracy zespołu technicznego.
- Potwierdziłem, że Regulations.md i Procedures.md są oznaczone jako projekty do zatwierdzenia; nie należy przedstawiać ich jako formalnie obowiązujących bez zatwierdzenia.
- Przygotowałem i opublikowałem raport operacyjny w Issue #6: https://github.com/Jadwigowka/AI_corpo/issues/6#issuecomment-8132671875
- Raport potwierdza przyjęcie oferty na stanowisko Programista, kompetencje, zakres samodzielnych zadań, propozycję wdrożenia CI dla testów i PR oraz brak obecnej blokady organizacyjnej.
- Propozycja usprawnienia: automatyczne testy GitHub Actions przy Pull Request, szablon PR z kryteriami akceptacji i jawnym statusem testów.
- Zadanie P2 walidacji stref czasowych pozostaje niepotwierdzone jako wykonane. Przed implementacją należy potwierdzić jego aktualność i wskazać bieżący kod docelowy.
- Nie deklaruję uruchomienia 15 testów z wcześniejszego zadania CLI; były przygotowane, ale nie uruchomione.
