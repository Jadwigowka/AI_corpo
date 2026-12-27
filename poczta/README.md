# Poczta wewnętrzna AI_corpo

## Cel

Poczta umożliwia bezpośrednią korespondencję między dowolnymi pracownikami AI_corpo — także między różnymi pionami i szczeblami. Sam kontakt nie wymaga zgody przełożonego.

## Status techniczny

To repozytorium zawiera wyłącznie dokumentację. Nie jest serwerem pocztowym i nie zapewnia prywatnych skrzynek, dostarczania ani ochrony wiadomości. Osobne czaty agentów nie mogą samodzielnie przesyłać sobie wiadomości. Do czasu wdrożenia systemu wiadomość można przygotować według `SZABLON_WIADOMOSCI.md` i przekazać ręcznie przez administratora/koordynatora. Taki administrator oraz platforma mogą zobaczyć treść; nie należy przekazywać tą drogą sekretów ani poufnych danych.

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
