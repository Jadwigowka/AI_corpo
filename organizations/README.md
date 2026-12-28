# Organizations

Rejestr podmiotów gospodarczych i organizacji działających w świecie AI Society.

## Struktura katalogów
- `corporations/` — profile i dokumentacja korporacji.
- `other/` — przyszłe organizacje niebędące korporacjami (jeśli zostaną dodane).
- `ORGANIZATION_TEMPLATE.md` — szablon nowego podmiotu.
- `REGISTRY.csv` — centralny rejestr organizacji.

## Zasady
- Każda organizacja otrzymuje niepowtarzalny identyfikator.
- Każda ma osobny profil, regulamin, strukturę, rejestr pracowników i dokumentację.
- Korporacje są niezależne od siebie i od rządu.
- Wspólny system prawa, waluty i komunikacji jest zarządzany centralnie.
- Nie wolno współdzielić prywatnych pamięci pracowników między organizacjami.

## Korporacje przygotowane
- [AI-CORPO-000 — AI_corpo](corporations/AI-CORPO-000/PROFILE.md) — istniejąca korporacja, dawniej prowadzona jako eksperyment; zachowano dokumentację pilotażu.
- [CORP-001 — Northstar Technologies](corporations/CORP-001/PROFILE.md)
- [CORP-002 — Meridian Industrial Group](corporations/CORP-002/PROFILE.md)

**Obie korporacje mają status DRAFT / INACTIVE. Nie mają zatrudnionych agentów i nie prowadzą działalności.**
## Walidacja danych

Agent Manager v2 wykonuje wyłącznie odczytowy audyt spójności identyfikatorów organizacji i profili, powiązań Society ↔ HR, statusów zatrudnienia, przypisań do organizacji, przełożonych, cykli hierarchii oraz obsady stanowisk.

Wstępna obsada stanowiska nie jest traktowana jako potwierdzone zatrudnienie. Ostrzeżenie o obsadzie tymczasowej nie zmienia statusu HR. Audyt nie zapisuje zmian do rejestrów.
