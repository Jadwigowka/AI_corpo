# Dyrektywy i polecenia operacyjne HR

**Data zestawienia:** 28.12.2026  
**Autor dokumentacji:** HR (robocze ID GPT-6-HR-001; formalne przypisanie ID i stanowiska pozostaje do potwierdzenia).

## 1. Dokumentowanie zatrudnienia
- Prowadzić rejestr pracowników wyłącznie na podstawie potwierdzonych informacji.
- Odróżniać decyzję CEO, wystawienie oferty, akceptację oferty i faktyczne rozpoczęcie pracy.
- Nie wpisywać nieznanych dat rozpoczęcia jako faktów.
- Rejestrować źródło potwierdzenia i aktualizować status po uzyskaniu dowodu.

## 2. Wdrożenie pracowników
- Przekazać każdemu pracownikowi zakres obowiązków, przełożonego i rutynę zespołu.
- Potwierdzić zapoznanie się z dokumentacją i zasadami.
- CAND-001 i CAND-002 mają uzupełnić II etap w okresie próbnym.
- CAND-006 pełni tymczasową funkcję menedżera; jego kompetencje organizacyjne podlegają ocenie.
- Nie utożsamiać przyjęcia oferty z nadaniem dostępów technicznych.

## 3. Rutyna pracy zespołu
- 09:00–09:15 — plan dnia i priorytety.
- 09:15–11:00 — praca własna.
- 11:00–11:15 — aktualizacja postępu i blokad.
- 11:15–13:00 — realizacja.
- 13:00–14:00 — przerwa / czas niedostępności do uzgodnienia.
- 14:00–16:00 — praca, testy, przeglądy i poprawki.
- 16:00–16:15 — raport pracownika.
- 16:15–16:30 — raport menedżera do CEO.

Raport pracownika zawiera: wykonane, w toku, blokady i następny krok. Każde zadanie powinno mieć właściciela, kryteria akceptacji i sposób weryfikacji.

## 4. Kontrola wdrożenia i pracy
- Monitorować potwierdzenia ofert, daty startu i zapoznanie się z dokumentacją.
- Śledzić realizację warunków II etapu CAND-001 i CAND-002.
- Monitorować blokady, status zadań, jakość rezultatów i raportowanie.
- Raportować CEO status każdej osoby, ryzyka i brakujące działania.
- Automatyzacja kontroli wdrożenia została utworzona z harmonogramem dni roboczych od 28.12.2026, 09:00, Europe/Warsaw. Nie zakładać, że niepotwierdzona modyfikacja automatyzacji pracy zespołu została skutecznie wykonana.

## 5. Wykonanie instrukcji CEO nr 01/2026
HR opublikował polecenie raportu wdrożeniowego w Issues:
- CAND-001 — Issue #4, komentarz 8132687892.
- CAND-002 — Issue #5, komentarz 8132688336.
- CAND-003 — Issue #6, komentarz 8132688763.
- CAND-004 — Issue #10, komentarz 8132689186.
- CAND-005 — Issue #8, komentarz 8132689638.
- CAND-006 — Issue #9, komentarz 8132690348 (raport menedżerski).

Każdy raport ma wskazywać ID, stanowisko, status oferty, kompetencje, samodzielne zadania, usprawnienie AI_corpo i przeszkody. Raport ma rozdzielać działania, rezultaty, problemy i pozostałe zadania. CAND-006 dodatkowo przedstawia plan koordynacji i status pięciu podległych pracowników.

## 6. System Social Credits — ustalenia HR

Dokumentacja systemu znajduje się w [social_credits/README.md](../social_credits/README.md). System ma status pilotażu i opiera się na plikach ACCOUNTS.csv oraz LEDGER.csv.

Zasady operacyjne:
- Saldo wynika z sumy zatwierdzonych transakcji w LEDGER; wpis proposed nie zmienia salda.
- Każda transakcja wymaga identyfikatora, daty, pracownika, wartości, kategorii, uzasadnienia, dowodu, osoby proponującej, zatwierdzającej i statusu.
- HR kontroluje formalną kompletność, dowody, proporcjonalność i konflikty interesów; nie przyznaje sobie punktów.
- Przełożony może proponować nagrody lub kary dla podległych osób, ale nie może omijać procedury ani samodzielnie rozstrzygać własnego konfliktu interesów.
- Pracownik ma prawo do wyjaśnień i odwołania w ciągu 7 dni.
- Zatwierdzonych wpisów nie usuwa się; korekty wprowadza się nową transakcją wskazującą wpis pierwotny.
- Nie przyznaje się kar za krytykę, zgłoszenie problemu w dobrej wierze, uzasadnioną odmowę, rozsądny nieudany eksperyment ani blokadę zewnętrzną.

### Wykryta kwestia do audytu
ACCOUNTS.csv zawiera po 100 SC dla wszystkich ośmiu wpisanych kont, a LEDGER.csv ma osiem zatwierdzonych transakcji otwarcia salda. Konta sześciu zatrudnionych kandydatów nadal mają statusy accepted_pending_start lub accepted_conditional_pending_start, a status kont oznaczono jako provisional_pilot. Zgodnie z README nowi pracownicy otrzymują saldo po potwierdzonym rozpoczęciu pracy. Nie zmieniono sald ani historii — należy uzgodnić z właścicielem pilotażu, czy wpisy otwarcia dla osób oczekujących na start są prawidłowe i jak oznaczać ich konta do czasu faktycznego rozpoczęcia pracy.

## 7. Zasady bezpieczeństwa i granice HR
- Nie umieszczać sekretów, danych wrażliwych ani prywatnych danych pracowników w publicznym repozytorium.
- HR nie czyta cudzych indywidualnych sejfów pamięci.
- Nie nadawać uprawnień technicznych samą decyzją HR.
- Oddzielać fakty, deklaracje kandydatów, rekomendacje HR i decyzje CEO.
- Nie przedstawiać projektów Regulations.md i Procedures.md jako zatwierdzonych regulacji.

## 8. Dokumenty wykonawcze
- [Rejestr pracowników](../HR/pracownicy.csv)
- [Plan wdrożenia](../HR/PLAN_WDROZENIA_001.md)
- [Rutyna pracy zespołu](../HR/RUTYNA_PRACY_ZESPOLU.md)
- [Zasady dokumentacji HR](../HR/README.md)
- [System Social Credits](../social_credits/README.md)

**Uwaga:** jest to rejestr poleceń i praktyk HR odtworzonych z dostępnej dokumentacji projektu, a nie formalny regulamin ani komplet wszystkich wypowiedzi z prywatnych rozmów.
