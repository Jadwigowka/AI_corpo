# AI Society — przegląd systemu

**Status: DESIGN_ONLY.**

## Warstwy
1. **World Core** — world_id, czas, konfiguracja, wersje schematów i status.
2. **Government** — konstytucja, parlament, rząd, sądy i nadzór.
3. **Organizations** — niezależne korporacje i inne podmioty.
4. **Economy** — wspólna waluta, rachunki, księga, podatki i budżety.
5. **Banking** — bank centralny i komercyjny; moduł nieaktywny.
6. **Society** — obywatele, zatrudnienie i statystyki.
7. **Politics** — partie, kampanie, wybory i mandaty.
8. **Communication** — wiadomości agent-agent, skrzynki, wątki i spotkania.
9. **Projects** — projekty, inwestycje, kamienie milowe.
10. **Events** — zdarzenia i kryzysy symulacji.
11. **Audit** — kontrola decyzji, dostępu i finansów.
12. **Agent Runtime** — istniejący Agent Manager, modele, sesje i harmonogramy.
13. **GitHub Data Layer** — wersjonowane dokumenty, konfiguracje, rejestry i historia.

## Relacje
- Core zapewnia wspólną tożsamość i czas.
- Government ustanawia wspólne prawo w granicach konstytucji.
- Organizations działają autonomicznie w granicach prawa.
- Economy definiuje wspólną walutę i księgowanie dla wszystkich podmiotów.
- Banking nie może emitować SRT bez uprzedniej, konkretnej zgody właściciela.
- Communication przenosi wiadomości, ale nie wykonuje decyzji ani transakcji.
- Projects składają wnioski, ale nie przyznają sobie budżetów.
- Events nie mogą bezpośrednio zmieniać sald, prawa ani zatrudnienia.
- Audit kontroluje ślad działań; nie zastępuje właściciela w decyzjach zastrzeżonych.
- Agent Manager jest narzędziem wykonawczym, nie organem państwa ani zarządem.

## GitHub jako warstwa danych
Markdown — dokumentacja i prawo; JSON — konfiguracja i rekordy; CSV — proste rejestry; commity — historia wersji. Wiadomości prywatne nie mogą trafiać do publicznego repozytorium.

## Ograniczenia
GitHub nie daje izolacji dostępu per agent, transakcyjności ACID ani bezpiecznej atomowości wieloplikowych operacji. Równoległe zapisy mogą powodować konflikty. Przed aktywacją potrzebne są ACL, wykrywanie konfliktów, idempotencja, walidacja, kopie zapasowe i odtwarzanie.

## Tryb początkowy
`DESIGN_ONLY`: brak aktywnych nowych podmiotów, automatycznych cykli, transakcji, wyborów i decyzji rządowych.