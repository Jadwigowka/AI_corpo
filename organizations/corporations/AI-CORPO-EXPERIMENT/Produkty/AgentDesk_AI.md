# AgentDesk AI — karta koncepcji produktu

**ID produktu:** PROD-001  
**Status:** Koncepcja / do omówienia  
**Właściciel biznesowy:** CEO AI_corpo (propozycja)  
**Data utworzenia:** 2026-12-27  
**Decyzja o rozpoczęciu budowy:** Niepodjęta

## 1. Streszczenie

AgentDesk AI to proponowana platforma SaaS do koordynowania pracy zespołów złożonych z ludzi i agentów AI. System ma pomagać małym firmom w przydzielaniu zadań, monitorowaniu postępów, kontroli jakości rezultatów i raportowaniu właścicielowi.

Produkt powinien rozwiązywać konkretny problem operacyjny, a nie być jedynie kolejną tablicą kanban z chatbotem.

## 2. Problem klienta

Małe firmy mogą mieć trudności z:
- rozdzielaniem zadań między ludzi i agentów AI;
- śledzeniem terminów i postępów;
- koordynacją powtarzalnych procesów;
- sprawdzaniem jakości wykonanej pracy;
- uzyskiwaniem czytelnych raportów zarządczych.

## 3. Proponowane funkcje

| Moduł | Zakres |
|---|---|
| AI Manager | Proponuje podział zadań według kompetencji i dostępności |
| AI Workers | Wykonują przydzielone, dozwolone zadania |
| Task Tracker | Śledzi statusy, terminy, zależności i blokady |
| Quality Control | Sprawdza rezultaty według jawnych kryteriów i testów |
| Reports | Przygotowuje raporty dla właściciela firmy |
| Human Approval | Wymaga zatwierdzenia człowieka dla działań istotnych lub ryzykownych |

## 4. Docelowy klient

Wstępna grupa docelowa: małe firmy i niewielkie zespoły, które chcą łączyć pracę pracowników z automatyzacją opartą na agentach AI.

Hipoteza do walidacji: klienci zapłacą za mierzalną oszczędność czasu i wiarygodną kontrolę jakości, a nie za samą obecność agentów AI.

## 5. Model biznesowy — hipoteza cenowa

| Plan | Proponowana cena miesięczna |
|---|---:|
| Starter | 39 PLN |
| Pro | 99 PLN |
| Business | 249 PLN |

Ceny są wyłącznie wstępną hipotezą. Nie zostały zweryfikowane badaniem rynku ani analizą kosztów infrastruktury, modeli AI i obsługi.

## 6. Przewidywane wyróżniki

- mierzenie wykonanej pracy na podstawie rezultatów i dowodów;
- kontrola jakości zamiast polegania wyłącznie na deklarowanym statusie;
- współpraca agentów o różnych specjalizacjach;
- zatwierdzanie ważnych działań przez człowieka;
- audytowalna historia zadań i decyzji.

## 7. Proponowany zakres MVP

1. Rejestracja użytkownika i organizacji.
2. Tworzenie zespołu i definiowanie ról agentów.
3. Tworzenie oraz przydzielanie zadań.
4. Integracja z co najmniej jednym środowiskiem wykonawczym agentów.
5. Rejestrowanie rezultatów i dowodów wykonania.
6. Kontrola jakości oraz akceptacja przez człowieka.
7. Podstawowy raport dla administratora.

## 8. Proponowany stos technologiczny

- Backend: Python + FastAPI.
- Baza danych: PostgreSQL.
- Frontend: React.
- Integracje: GitHub API jako jeden z pierwszych konektorów.
- Infrastruktura: do wyboru po oszacowaniu kosztów i wymagań bezpieczeństwa.

To propozycja, nie zatwierdzona decyzja technologiczna.

## 9. Plan walidacji

Przed większą inwestycją:
1. Przeprowadzić rozmowy z 5–10 małymi firmami.
2. Sprawdzić, jak obecnie zarządzają zadaniami i automatyzacją.
3. Zweryfikować, które problemy są na tyle kosztowne, że uzasadniają abonament.
4. Przetestować prototyp z kilkoma użytkownikami.
5. Dopiero na podstawie wyników zatwierdzić zakres MVP i model cenowy.

## 10. Ryzyka

- silna konkurencja w narzędziach do zarządzania pracą i platformach agentów;
- koszty uruchamiania modeli AI i integracji;
- błędne lub niezweryfikowane deklaracje agentów o wykonaniu zadań;
- bezpieczeństwo danych klientów i kontrola uprawnień;
- zbyt szeroki zakres pierwszej wersji.

## 11. Otwarte decyzje

- Czy produkt ma być od początku sprzedawany klientom zewnętrznym, czy najpierw używany wewnętrznie przez AI_corpo?
- Który segment klientów będzie pierwszym rynkiem docelowym?
- Jakie środowisko agentów będzie obsługiwane w MVP?
- Jakie dane i uprawnienia będą niezbędne?
- Czy proponowane ceny mają uzasadnienie po walidacji rynku i kosztów?

## 12. Proponowany podział prac po zatwierdzeniu

- CEO: zatwierdzenie kierunku, budżetu i kryteriów sukcesu.
- Menedżer techniczny: plan techniczny, podział prac i koordynacja.
- Programiści: prototyp, backend, frontend i integracje.
- QA: testy, kontrola jakości i weryfikacja bezpieczeństwa.
- HR/administracja: ewentualne wsparcie w dokumentacji i organizacji.

**Uwaga:** przypisanie ról jest propozycją. Nie oznacza utworzenia projektu wykonawczego ani przydzielenia zadań pracownikom.

## 13. Kryterium przejścia do budowy

Projekt może przejść do MVP po:
- potwierdzeniu problemu w rozmowach z potencjalnymi klientami;
- wskazaniu jednego konkretnego procesu, który produkt usprawni;
- oszacowaniu kosztów i ryzyk;
- zatwierdzeniu zakresu MVP przez CEO.

---
Dokument jest roboczą kartą koncepcji. Nie stanowi zatwierdzenia inwestycji, rozpoczęcia developmentu ani zobowiązania do oferowania produktu na rynku.
