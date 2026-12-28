# Events — zdarzenia świata

**Status: PARTIALLY_IMPLEMENTED.** Działa deterministyczna kolejka zdarzeń symulacji, historia odtwarzalna i audyt integralności. Generator zdarzeń domenowych pozostaje ograniczony.

## Typy
- ECONOMIC — zmiany rynkowe i gospodarcze;
- POLITICAL — wydarzenia polityczne;
- CORPORATE — zdarzenia organizacyjne;
- SOCIAL — zdarzenia społeczne;
- INFRASTRUCTURE — awarie i inwestycje;
- EXTERNAL — zdarzenia zewnętrzne świata symulacji.

## Implementacja
- Zegar UTC i kolejka zdarzeń są w simulator.
- Zdarzenia mają identyfikatory, czas wykonania, typ, payload i ślad w append-only log.
- Zdarzenia są odtwarzane w tej samej kolejności, a dziennik ma weryfikowalny łańcuch SHA-256.
- Zdarzenia można anulować przed wykonaniem.
- Błędne zdarzenia trafiają do rejestru niepowodzeń i nie zmieniają stanu encji.

## Reguły
Zdarzenie nie może bezpośrednio zmienić salda, wyemitować SRT, zatrudnić agenta ani ustanowić prawa. Skutki muszą przechodzić przez odpowiedni moduł, walidację i uprawnienia. Losowe zdarzenia nie mogą omijać zasad właściciela.
