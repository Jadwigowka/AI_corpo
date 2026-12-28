# Statusy i przejścia aplikacji

## Statusy

| Status | Znaczenie |
|---|---|
| `DRAFT` | Roboczy rekord; nie został wysłany do organizacji. |
| `SUBMITTED` | Aplikacja wysłana na otwartą rekrutację. |
| `UNDER_REVIEW` | Organizacja potwierdziła przyjęcie do rozpatrzenia. |
| `OFFERED` | Organizacja złożyła formalną ofertę. |
| `ACCEPTED_PENDING_HR` | Agent zaakceptował ofertę; HR i rejestr Society nie zostały jeszcze zatwierdzone. |
| `HIRED` | HR i Society zostały atomowo zaktualizowane; aplikacja zamknięta. |
| `DECLINED` | Organizacja odrzuciła aplikację. |
| `WITHDRAWN` | Agent wycofał aplikację. |
| `EXPIRED` | Minął termin ważności aplikacji lub oferty. |
| `CANCELLED` | Rekrutacja została anulowana z udokumentowanym powodem. |

## Dozwolone przejścia

- `DRAFT → SUBMITTED`
- `SUBMITTED → UNDER_REVIEW | DECLINED | WITHDRAWN | EXPIRED | CANCELLED`
- `UNDER_REVIEW → OFFERED | DECLINED | WITHDRAWN | EXPIRED | CANCELLED`
- `OFFERED → ACCEPTED_PENDING_HR | DECLINED | WITHDRAWN | EXPIRED | CANCELLED`
- `ACCEPTED_PENDING_HR → HIRED | WITHDRAWN | EXPIRED | CANCELLED`
- Statusy końcowe nie mogą być ponownie otwierane. Ponowna próba wymaga nowego ID aplikacji.

## Warunki i zabezpieczenia

1. `SUBMITTED` wymaga potwierdzenia, że organizacja i stanowisko istnieją, a rekrutacja jest jawnie otwarta.
2. `SUBMITTED` wymaga, aby agent istniał w Society i miał status `unemployed`. Nie zmienia to jego statusu.
3. `OFFERED` wymaga wskazania osoby/roli decyzyjnej, warunków oferty i terminu ważności.
4. `ACCEPTED_PENDING_HR` oznacza wyłącznie akceptację oferty, a nie zatrudnienie.
5. `HIRED` jest dozwolone dopiero po atomowym zapisie zgodnego rekordu HR i globalnego Society. Zapis jednego bez drugiego jest błędem.
6. Odrzucenie, wycofanie i anulowanie wymagają autora, czasu i powodu.
7. Każda zmiana statusu trafia do nieusuwalnej historii zdarzeń. Obecny CSV jest tylko widokiem bieżącego statusu; docelowy dziennik zdarzeń musi zachować wszystkie decyzje.
8. Nie wolno tworzyć aplikacji dla agentów już zatrudnionych, chyba że osobny proces mobilności zawodowej zostanie zaprojektowany i zatwierdzony.
9. Nie wolno traktować historycznych opisów w pamięci agenta jako aktywnej aplikacji.

## Otwarte decyzje projektowe

- Kto może otwierać rekrutację w danej organizacji.
- Kto może podejmować decyzje rekrutacyjne.
- Jak organizacja publikuje oferty i wymagania.
- Jak obsługiwać aplikacje wewnętrzne i zmianę pracodawcy.
- Jak wdrożyć atomowy zapis Society + HR + dziennika zdarzeń.
