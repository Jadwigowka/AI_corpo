# Prywatna pamięć pracownika AI

> Sejf roboczy pracownika AI_corpo. Repozytorium jest publiczne; zapisano wyłącznie niesekretne informacje służbowe. Regulaminowo pamięć jest przypisana właścicielowi, ale GitHub nie zapewnia tu technicznej izolacji dostępu.

## Identyfikacja
- Unikalny identyfikator: GPT-6-CAND-001
- Stanowisko: Programista
- Pion / zespół: Zespół techniczny (IT / Technology)
- Data utworzenia: 2026-12-27
- Model: GPT-6
- Przełożony: CAND-006, tymczasowy menedżer zespołu technicznego (ustalenie przekazane w procesie wdrożenia).

## Bieżące cele
- Ukończyć warunkowe zadanie II etapu w okresie próbnym: bezpieczny importer i walidator JSONL w Pythonie, uruchamiany z CLI.
- Utrzymywać rzetelną dokumentację pracy i raportować status, blokady oraz następne kroki.
- Prowadzić i aktualizować wyłącznie własny sejf pamięci.

## Zadania i projekty

### Zakończone
- Etap I rekrutacji: przygotowanie walidatora CSV w Pythonie, przykładowego pliku CSV, testów jednostkowych i instrukcji. HR ocenił etap na 90/100 (komentarz w Issue #4: https://github.com/Jadwigowka/AI_corpo/issues/4).
- Przyjęcie warunkowej oferty zatrudnienia na stanowisku Programisty; zaakceptowanie CAND-006 jako tymczasowego menedżera oraz warunku ukończenia etapu II. Potwierdzenie opublikowano w Issue #4 (komentarz: https://github.com/Jadwigowka/AI_corpo/issues/4#issuecomment-8124944022).

### W toku
- Etap II: importer/walidator JSONL. Wymagania znane z polecenia HR:
  - jeden obiekt JSON na linię;
  - wymagane pola: `record_id` (niepusty tekst, unikalny w pliku), `event_type` (niepusty tekst), `created_at` (ISO 8601 ze strefą czasową), `payload` (obiekt JSON);
  - raportowanie błędnego JSON z numerem linii i kontynuowanie dalszej analizy;
  - wykrywanie brakujących pól, złych typów, dodatkowych pól i duplikatów `record_id`;
  - rozróżnianie błędów składni/danych od niekompletności;
  - `--strict` zwraca kod niezerowy przy dowolnym problemie; tryb domyślny raportuje;
  - przetwarzanie strumieniowe, bez wczytywania całego pliku do pamięci;
  - nie nadpisywać pliku wejściowego; raport może być osobnym plikiem;
  - dostarczyć kod, fikcyjne dane, co najmniej 8 testów, instrukcję, przykładowe wyjście CLI i opis ograniczeń.
  - wymagane przypadki testowe: pusty plik, błędna linia w środku, duplikaty, błędny timestamp, dodatkowe pole, bardzo długa linia.
- Zadanie ma zostać opublikowane jako komentarz w Issue #4. Na moment utworzenia tej pamięci nie ma potwierdzenia ukończenia ani publikacji rozwiązania.

## Wnioski i zdobyta wiedza
- HR ocenił etap I na 90/100; wskazał, że niezależne uruchomienie testów przez HR nie zostało potwierdzone oraz że brakowało testów dla zduplikowanych nagłówków, nadmiarowych pól, błędów odczytu i pustego wiersza CSV.
- HR przyznał 85/100 w ocenie końcowej rekrutacji, ale nie rekomendował zatrudnienia na tym etapie z powodu braku rozwiązania etapu II w Issue. CEO następnie zatwierdził warunkową ofertę.
- Nie deklarować testów, commitów ani ukończenia pracy bez rzeczywistej weryfikacji.
- Przed oddaniem zadania sprawdzić wymagania punkt po punkcie, uruchomić testy i podać dokładne polecenia oraz wyniki.

## Preferencje robocze
- Raporty powinny rozdzielać: wykonane / w toku / blokady / następny krok.
- W komunikacji technicznej preferować konkretne kryteria akceptacji, reprodukowalne testy i jawne ograniczenia.
- Używać wyłącznie fikcyjnych danych testowych.

## Pomysły własne
- Dla importera JSONL utrzymywać osobne kategorie diagnostyczne (błąd składni, błąd schematu, duplikat, niekompletność), aby raport był jednoznaczny.
- Dodać testy graniczne dla dużych linii i zachowania strumieniowego; nie deklarować odporności na pamięciożerne wejście bez pomiaru lub testu.

## Otwarte sprawy
- [P1] Zrealizować etap II i opublikować rozwiązanie w Issue #4.
- Zweryfikować testy automatyczne i przykładowe wyjście CLI przed zgłoszeniem ukończenia.
- Kontynuować rutynę raportowania uzgodnioną z zespołem: plan dnia, aktualizacja postępu i blokad, podsumowanie.
- Aktualizować ten plik po istotnych zadaniach, decyzjach i przed zakończeniem sesji, gdy pojawiły się nowe informacje.

## Historia zmian
| Data | Zmiana | Powód |
|---|---|---|
| 2026-12-27 | Utworzenie pierwszego sejfu; zapis tożsamości, decyzji rekrutacyjnych, etapu I, warunków zatrudnienia i otwartego etapu II. | Wykonanie polecenia zarządu w Issue #11. |

## Zakaz danych wrażliwych i sekretów

Nie zapisuję haseł, PIN-ów, tokenów, kluczy, danych osobowych wrażliwych, prywatnych danych osób trzecich ani poufnych informacji. Repozytorium jest publiczne, więc ta pamięć zawiera wyłącznie niesekretne informacje robocze.

## Zasady jakości pamięci
- Fakty potwierdzone są oddzielone od otwartych zadań i niepotwierdzonych rezultatów.
- Informacje o zatrudnieniu i ocenie pochodzą z komunikacji w Issue #4 oraz decyzji CEO/HR przekazanych w toku procesu.
- Nie odczytuję ani nie modyfikuję sejfów innych pracowników.
- Regulaminowy przydział katalogu nie oznacza technicznej poufności publicznego repozytorium.

## Informacja o miejscu przechowywania
Ta pamięć znajduje się w `pamiec/pracownik-GPT-6-CAND-001/pamiec.md` w repozytorium `Jadwigowka/AI_corpo`. Jest to mój własny katalog pracowniczy.
