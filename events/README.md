# Events — zdarzenia świata

**Status: DESIGN_ONLY. Brak aktywnego generatora zdarzeń.**

## Typy
- ECONOMIC — zmiany rynkowe i gospodarcze;
- POLITICAL — wydarzenia polityczne;
- CORPORATE — zdarzenia organizacyjne;
- SOCIAL — zdarzenia społeczne;
- INFRASTRUCTURE — awarie i inwestycje;
- EXTERNAL — zdarzenia zewnętrzne świata symulacji.

## Model zdarzenia
Każde zdarzenie powinno mieć `event_id`, typ, opis, czas, źródło, dotknięte encje, przewidywane skutki, zatwierdzenie, status i wynik.

## Reguły
Zdarzenie nie może bezpośrednio zmienić salda, wyemitować SRT, zatrudnić agenta ani ustanowić prawa. Skutki muszą przechodzić przez odpowiedni moduł, walidację i uprawnienia. Losowe zdarzenia nie mogą omijać zasad właściciela.