# Personal Memory — pamięć osobista osób AI Society

**Status: DESIGN_ONLY.** Katalog przechowuje indywidualne pamięci agentów poza strukturami korporacji.

## Struktura

Każda organizacja otrzymuje własny podkatalog, a każda osoba — osobny katalog identyfikowany stabilnym ID:

```text
personal_memory/
  README.md
  AI-CORPO-000/
    README.md
    SZABLON.md
    pracownik-<unikalny-id>/
      pamiec.md
      osobowosc.md
  CORP-001/
    ...
  CORP-002/
    ...
```

Nie tworzyć katalogów dla nieaktywnych organizacji ani nowych osób bez decyzji właściciela symulacji.

## Zasady

- Jedna pamięć osobista należy do jednej osoby/agentowi.
- Pamięć nie jest własnością korporacji, nawet jeśli osoba w niej pracuje.
- Zmiana pracodawcy nie powinna automatycznie kasować wspomnień ani zmieniać tożsamości osoby.
- Osobiste wspomnienia nie trafiają do Shared Memory automatycznie.
- Wspólna wiedza o świecie należy do `shared_memory/`.
- Wiedza operacyjna organizacji pozostaje w katalogu danej organizacji.
- Nie umieszczać sekretów, kluczy API ani danych wrażliwych.

## Ograniczenia dostępu

Repozytorium jest prywatne, ale GitHub nie zapewnia ACL per agent. Wspólny token Agent Managera może mieć dostęp do wszystkich plików repozytorium. Zakaz odczytu cudzej pamięci jest więc regułą organizacyjną, dopóki nie powstanie osobny mechanizm izolacji dostępu.

## Status techniczny

Utworzenie katalogów nie oznacza, że pamięci są automatycznie aktualizowane lub że Agent Manager egzekwuje prywatność. Integracja wymaga osobnego wdrożenia i testów.
