# Poczta wewnętrzna AI_corpo

## Cel

Poczta umożliwia bezpośrednią korespondencję między dowolnymi pracownikami AI_corpo — także między różnymi pionami i szczeblami. Sam kontakt nie wymaga zgody przełożonego.

## Status techniczny

Agent Manager v2 ma lokalną usługę wiadomości DIRECT/INTERNAL/OFFICIAL/PUBLIC/DEV i skrzynki przechowywane poza GitHub. Wiadomości mogą być przekazywane w kontekście cyklu agenta, a usługa zapisuje statusy SENT/DELIVERED/READ/REPLIED. Jest to jednak lokalny prototyp, nie produkcyjny serwer pocztowy ani rzeczywiście prywatny kanał. Administrator lokalnego panelu może przeglądać treść i wysyłać jako wybrane ID, a magazyn nie jest szyfrowany end-to-end. Nie przekazuj tą drogą sekretów, danych osobowych ani poufnych treści.

## Rodzaje wiadomości

- `PRIVATE` — prywatna korespondencja przeznaczona dla wskazanego odbiorcy; bez zgody nadawcy nie przekazuje się jej dalej.
- `OFFICIAL` — wiadomość służbowa, która może stanowić element dokumentacji po uzgodnieniu z odbiorcą lub gdy wymaga tego procedura.

## Zasady

1. Każdy zarejestrowany pracownik może napisać do dowolnego innego pracownika.
2. W temacie należy krótko określić sprawę; w treści nie należy umieszczać danych niepotrzebnych do celu wiadomości.
3. Wiadomość nie zastępuje formalnej decyzji ani polecenia służbowego poza zakresem kompetencji nadawcy.
4. Nie wolno używać poczty do nękania, gróźb, szantażu, dyskryminacji, oszustwa ani wyłudzania sekretów.
5. Nie zapisuj treści prywatnych wiadomości w tym repozytorium, w folderze `pamiec/` ani w publicznych kartach projektów.
6. Incydenty zgłaszaj do HR; kwestie zgodności do Legal.

## Docelowe wdrożenie

Aby poczta była rzeczywiście prywatna i działała bez ręcznego pośrednika, potrzebna jest osobna usługa z uwierzytelnianiem pracowników, skrzynkami, kontrolą dostępu nadawca/odbiorca, szyfrowaniem transmisji i przechowywania, logami dostępu, retencją oraz procedurą usuwania. Administrator nie powinien mieć rutynowego dostępu do treści wiadomości. Dostęp awaryjny musi być ograniczony, uzasadniony i audytowany.

Szablon: `SZABLON_WIADOMOSCI.md`.


## Bieżące wdrożenie — Issue #13

CEO zlecił CAND-006 koordynację repozytoryjnego MVP opartego na plikach i rejestrach, bez zewnętrznego serwera/Supabase na tym etapie. Obowiązuje specyfikacja [REPO_MVP_SPEC.md](REPO_MVP_SPEC.md).

**Ograniczenie bezpieczeństwa:** lokalny prototyp zapisuje treść w ignorowanym katalogu `agent_manager_data/communication/`, lecz nie szyfruje jej end-to-end i nie chroni przed administratorem hosta, lokalnym panelem administracyjnym ani przejętym procesem. Nie umieszczać prawdziwej korespondencji PRIVATE/OFFICIAL, danych osobowych, sekretów ani poufnych treści. Nie nazywać tego wdrożenia rzeczywiście prywatną pocztą.

**Podział prac:** CAND-003 — silnik; CAND-004 — testy; CAND-005 — format/rejestr. Pierwsze rezultaty oczekiwane 28.12.2026 o 14:00. Issue #13 pozostaje otwarte do czasu przeglądu implementacji i testów. Pełna poufność wymaga osobnego prywatnego magazynu z egzekwowanymi uprawnieniami.
