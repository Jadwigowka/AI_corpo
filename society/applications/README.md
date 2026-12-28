# System aplikacji o pracę

**Status: DESIGN_ONLY / REJESTR PUSTY.** Aplikacje są osobnymi rekordami procesu rekrutacji. Nie są tożsamością agenta, wpisem HR ani potwierdzeniem zatrudnienia.

## Zasady podstawowe

- Agent zachowuje stabilne `agent_id` i własną pamięć niezależnie od aplikacji.
- Bezrobotny pozostaje `employment_status=unemployed` przez cały proces aplikacji i rozpatrywania.
- Preferencja zawodowa nie jest aplikacją. Aplikacja nie jest ofertą. Oferta nie jest zatrudnieniem.
- Kandydatów nie dopisuje się do HR przed formalnym przyjęciem oferty i zatwierdzeniem rozpoczęcia pracy.
- Każda aplikacja wskazuje jednego agenta, jedną organizację i jedno stanowisko.
- Można mieć kilka aktywnych aplikacji do różnych stanowisk. Nie wolno tworzyć duplikatu tej samej aktywnej aplikacji.
- Organizacja musi jawnie otworzyć rekrutację na wskazane stanowisko. Samo istnienie stanowiska nie oznacza, że rekrutacja jest otwarta.
- Zmiana statusu wymaga wpisu historii decyzji; nie wolno nadpisywać historii.
- Nie umieszczać w aplikacji kluczy API, sekretów ani danych wrażliwych.

## Pliki

- `APPLICATIONS.csv` — kanoniczny rejestr aplikacji; obecnie pusty.
- `APPLICATION_TEMPLATE.csv` — schemat pojedynczego rekordu.
- `STATUS_TRANSITIONS.md` — dozwolone przejścia i warunki.

## Granica z HR

Po zaakceptowaniu oferty aplikacja może przejść do `ACCEPTED_PENDING_HR`, ale nadal nie oznacza aktywnego zatrudnienia. Dopiero zatwierdzony wpis w HR organizacji i zgodna aktualizacja globalnego rejestru Society tworzą formalne przypisanie. Każda operacja musi zostać wykonana jako jedna kontrolowana transakcja. Do czasu wdrożenia bezpiecznego API zapisu wszystkie rejestry pozostają tylko do odczytu.

## Stan początkowy

- Brak aplikacji.
- Nie utworzono nowych kandydatów ani pracowników.
- Nie zmieniono statusów 239 agentów.
- Nie otwarto rekrutacji w żadnej organizacji.
- Agent Manager nie zapisuje aplikacji ani HR.

## Otwarcia rekrutacji

`RECRUITMENT_OPENINGS.csv` jest osobnym rejestrem jawnie zatwierdzonych naborów. Każde otwarcie wskazuje istniejącą organizację i stanowisko HR. Status `OPEN` wymaga daty otwarcia, osoby zatwierdzającej i referencji decyzji. Jedno stanowisko nie może mieć dwóch równoczesnych otwartych naborów. Sam wpis stanowiska w HR nie otwiera rekrutacji.

`RecruitmentDirectory` udostępnia wyłącznie odczyt. Walidator zgłoszenia dopuszcza aplikację tylko bezrobotnego agenta na nabór o statusie `OPEN`. Moduł `agent_manager_v2/domain_commands.py` udostępnia czyste funkcje przygotowujące proponowaną treść CSV dla aplikacji i naborów oraz kontrolujące przejścia statusów. Funkcje nie zapisują plików ani nie wywołują GitHuba. Każda propozycja wymaga autoryzacji i `DomainWriteService`; zapis jest obecnie wyłączony w GUI.


## Bezpieczne przygotowanie operacji

- Nowy nabór może powstać jako `DRAFT`; przejście do `OPEN` wymaga daty, osoby zatwierdzającej i referencji decyzji.
- Nowa aplikacja może powstać jako `DRAFT` albo `SUBMITTED`. Wysłanie wymaga bezrobotnego agenta i istniejącego naboru `OPEN`.
- Oferta wymaga osoby decyzyjnej, referencji oferty i terminu ważności.
- `HIRED` jest bezwzględnie blokowane w zwykłej aktualizacji statusu. Osobny workflow `HIRE_AGENT` potrafi przygotować i zwalidować atomową zmianę aplikacji, HR, Society i obsady stanowiska; adapter może umieścić te rejestry wraz z ledgerem i audytem w jednym commicie. Przyszła data rozpoczęcia pozostawia zatrudnienie w `accepted_pending_start`. Drugi workflow `CONFIRM_EMPLOYMENT_START` wymaga osobnego potwierdzenia kierownika po nadejściu daty i zmienia HR, Society oraz obsadę stanowiska w jednym commicie. Żaden z tych workflow nie uruchamia runtime agenta. Wykonanie produkcyjne pozostaje wyłączone.
- Funkcje budujące propozycje są czyste: zwracają tekst CSV i nie zapisują żadnych danych.
