# Cykl życia i aktywacja modułów

**Status: projekt procedury. Cały świat pozostaje DESIGN_ONLY.**

## Stany świata
- DRAFT — koncepcja.
- DESIGN_ONLY — architektura i dokumentacja.
- READY_FOR_REVIEW — dokumentacja kompletna, oczekuje na kontrolę.
- APPROVED_FOR_IMPLEMENTATION — właściciel zgodził się na implementację.
- IMPLEMENTED — kod wdrożony.
- TESTED — testy zakończone z udokumentowanym wynikiem.
- ACTIVE — moduł jawnie uruchomiony.
- SUSPENDED — zatrzymany.
- RETIRED — wycofany.

## Procedura aktywacji
1. Opisać cel, zakres, zależności i ryzyka.
2. Uzupełnić regulaminy i schematy danych.
3. Określić role, uprawnienia, prywatność i procedurę audytu.
4. Przygotować implementację i testy.
5. Przedstawić właścicielowi zakres uruchomienia.
6. Uzyskać wyraźną zgodę na konkretną aktywację.
7. Uruchomić wyłącznie zatwierdzony zakres.
8. Zweryfikować działanie i zapisać wynik.

## Zasada braku domniemanej zgody
Zgoda na architekturę nie jest zgodą na implementację. Zgoda na implementację nie jest zgodą na uruchomienie. Zgoda na uruchomienie jednego modułu nie aktywuje innych.

## Moduły wymagające odrębnej decyzji
- rząd i instytucje;
- każda nowa korporacja;
- bankowość i operacje finansowe;
- emisja SRT;
- obywatelstwo i rejestr obywateli;
- partie i wybory;
- komunikacja prywatna;
- zdarzenia wywołujące skutki w stanie świata.

## Zatrzymanie
Każdy moduł musi mieć procedurę STOP, zapis ostatniego poprawnego stanu, kontrolę operacji w toku i możliwość wznowienia bez duplikowania zdarzeń.