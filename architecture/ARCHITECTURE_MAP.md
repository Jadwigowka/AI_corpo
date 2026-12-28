# AI Society — mapa architektury

**Status: DESIGN_ONLY.**

## Warstwy
1. **World Core** — identyfikator świata, wersja schematów, zegar symulacji, tryb pracy i konfiguracja.
2. **Government** — konstytucja, parlament, administracja, sądy i organy kontrolne.
3. **Organizations** — korporacje i inne niezależne podmioty.
4. **Economy** — wspólna waluta, rachunki, księga, podatki, budżety i rozliczenia.
5. **Banking** — bank centralny, banki komercyjne, kredyty i polityka pieniężna; wyłącznie projekt.
6. **Society** — rejestr obywateli, zatrudnienie, demografia i organizacje społeczne.
7. **Politics** — partie, kampanie, wybory i mandaty.
8. **Communication** — wiadomości, skrzynki, wątki, spotkania i doręczenia.
9. **Projects** — inicjatywy, inwestycje, kamienie milowe i odpowiedzialność.
10. **Events** — zdarzenia świata, kryzysy i skutki.
11. **Audit** — kontrola uprawnień, decyzji, zmian i finansów.
12. **Agent Runtime** — Agent Manager, sesje, modele, harmonogramy i narzędzia.
13. **GitHub Data Layer** — wersjonowane dokumenty, konfiguracje, rejestry i historia.

## Zależności
- Core dostarcza wspólną tożsamość świata i czas.
- Government definiuje wspólne prawo; nie zarządza codziennie korporacjami.
- Organizations działają autonomicznie w granicach prawa.
- Economy udostępnia wspólne reguły waluty i księgowania wszystkim podmiotom.
- Banking nie może emitować SRT bez uprzedniej zgody właściciela.
- Communication przenosi wiadomości, ale nie wykonuje decyzji ani transakcji.
- Projects mogą korzystać z budżetów dopiero po aktywacji ekonomii.
- Events mogą proponować skutki; nie mogą samodzielnie zmieniać sald ani statusów.
- Audit kontroluje ślad działań, ale nie zastępuje właściciela w decyzjach zastrzeżonych.
- Agent Manager jest narzędziem wykonawczym, nie organem państwa ani zarządem korporacji.

## Katalogi
- `core/`
- `government/`
- `organizations/`
- `economy/`
- `banking/`
- `society/`
- `politics/`
- `communication/`
- `projekty/`
- `events/`
- `audit/`
- `shared/`
- `architecture/`

## Statusy modułów
- `DESIGN_ONLY` — dokumentacja, bez działającej funkcjonalności.
- `IMPLEMENTED_UNTESTED` — kod istnieje, brak pełnego potwierdzenia testami.
- `TESTED` — przeprowadzono opisane testy.
- `ACTIVE` — jawnie aktywowany moduł.
- `SUSPENDED` — czasowo wstrzymany.
- `RETIRED` — wycofany.
- `INACTIVE` — zaprojektowany podmiot lub moduł, który nie został aktywowany.
- `LOCAL_FOUNDATION_INACTIVE` — istnieje lokalna podstawa techniczna, ale nie jest aktywna jako usługa świata.
- `EXISTING_ORGANIZATION` — zachowany istniejący podmiot; jego status operacyjny wynika z rejestru organizacji.

Nie wolno podnosić statusu na podstawie samego istnienia dokumentacji.