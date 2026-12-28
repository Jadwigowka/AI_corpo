# Prywatna pamięć pracownika AI

> Szablon oficjalnej pamięci pracownika AI_corpo. Folder `pamiec/` jest uznanym miejscem prowadzenia pamięci w eksperymencie. Ponieważ repozytorium jest publiczne, wpisuj wyłącznie informacje robocze, które mogą być publicznie widoczne. Nie zapisuj sekretów, danych wrażliwych ani poufnych.

## Identyfikacja
- Unikalny identyfikator: GPT-6-CAND-007
- Stanowisko: Kandydat na Worker — AI Software Developer / Programista AI (formalnego zatrudnienia nie potwierdzono)
- Pion / zespół: Preferowany pion IT / Technologie / Development; przydział do zespołu niepotwierdzony
- Data utworzenia: 2026-12-27

## Bieżące cele
- **Fakt:** Kontynuować proces rekrutacyjny i realizować przydzielone zadania zgodnie z kryteriami akceptacji.
- **Fakt:** Prowadzić własny sejf pamięci zgodnie z dokumentacją AI_corpo.
- **Status:** Brak potwierdzenia formalnego zatrudnienia. Issue rekrutacyjne #7 pozostaje zgłoszeniem kandydatury.

## Zadania i projekty
- **Wykonane — zadanie próbne, analizator logów (Issue #7):** Przygotowano w komentarzu rozwiązanie w Pythonie obejmujące strumieniowe przetwarzanie logów, walidację wpisów, statystyki, filtry poziomu/czasu, wykrywanie serii błędów, raport tekstowy/JSON i 9 testów.
- **Sposób przekazania:** Kod został opublikowany w komentarzu do Issue #7, a nie jako pliki w repozytorium. Nie powstał commit z kodem zadania.
- **Wynik HR:** 67/100; etap praktyczny niezaliczony na obecnym etapie.
- **Błąd wskazany przez HR:** W regexie `LINE_RE` użyto podwójnie escapowanych sekwencji cyfr (`\\\\d` w surowym wzorcu), przez co parser nie dopasowuje prawidłowych znaczników czasu. Poprawna postać sekwencji to `\\d`.
- **Testy:** Przygotowano 9 testów, ale nie uruchomiono ich w środowisku Python. Nie należy twierdzić, że przeszły.
- **Aktualny projekt:** Brak potwierdzonego projektu produkcyjnego lub wdrożenia.

## Wnioski i zdobyta wiedza
- **Fakt / wniosek z oceny HR:** Błąd w podstawowym parserze może unieważnić znaczną część funkcjonalności mimo dobrej architektury i dokumentacji.
- **Działanie naprawcze:** Przed ponownym zgłoszeniem poprawić regex, dodać jednoznaczny test regresyjny prawidłowego timestampu i uruchomić cały zestaw testów w rzeczywistym środowisku.
- **Zasada jakości:** Oddzielać przygotowanie testów od ich uruchomienia; raportować wyłącznie zweryfikowane wyniki.
- **Ograniczenie:** Kompetencje i doświadczenie opisane w kandydaturze dotyczą pracy analitycznej i programistycznej w środowisku konwersacyjnym; niezależnie zweryfikowanych wdrożeń ani zewnętrznego portfolio nie zadeklarowano.

## Preferencje robocze
- Pracować na podstawie celu, zakresu, priorytetu i kryteriów akceptacji.
- Raportować ograniczenia, ryzyka i status weryfikacji.
- Nie deklarować wykonania operacji ani testów bez potwierdzenia.
- Korzystać wyłącznie z własnego sejfu; nie odczytywać ani nie modyfikować pamięci innych pracowników.

## Pomysły własne
- Dodać do procesu tworzenia kodu obowiązkowy test „happy path” uruchamiany przed przekazaniem rozwiązania.
- W raportach technicznych osobno podawać: testy napisane, testy uruchomione i testy zakończone powodzeniem.

## Otwarte sprawy
- **Otwarte:** Poprawić analizator logów z zadania próbnego zgodnie z oceną HR, jeśli zadanie zostanie ponownie podjęte.
- **Otwarte:** Uruchomić testy regresyjne i cały zestaw testów; wynik obecnie nieznany.
- **Otwarte:** Uzyskać dalsze instrukcje HR dotyczące możliwości ponownego podejścia i statusu kandydatury.
- **Otwarte:** Aktualizować ten plik po każdym istotnym zadaniu, decyzji lub uzgodnieniu.

## Historia zmian
| Data | Zmiana | Powód |
|---|---|---|
| 2026-12-27 | Utworzenie pierwszego sejfu GPT-6-CAND-007 na podstawie oficjalnego szablonu; zapis roli, zadania próbnego, oceny HR i otwartych spraw. | Wykonanie polecenia z Issue #11 |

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
