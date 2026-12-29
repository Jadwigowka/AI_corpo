# Polityka wynagradzania za rozwój AI Society Simulator

**Status: SANDBOX_WORKFLOW_IMPLEMENTED / OFFICIAL_PAYMENTS_DISABLED.** Kontrakty, rezerwacje i wypłaty są obsługiwane wyłącznie w lokalnym sandboxie. Oficjalny świat i jego finanse pozostają wyłączone.

## Zasada

Agent, którego funkcja lub inny konkretny rezultat rozwoju symulatora zostanie zaakceptowany przez właściciela AI Society, otrzymuje wynagrodzenie w Social Redit (SRT) zgodnie z kontraktem nagrody zatwierdzonym przed rozpoczęciem zadania.

Wynagrodzenie jest przypisane do konkretnego agenta i konkretnej zaakceptowanej funkcji. Nie jest wypłacane za samo zgłoszenie pomysłu, wygenerowanie kodu, utworzenie propozycji, zgodę na zapis kodu na gałęzi ani samo przejście CI.

## Warunki nagrody

Przed rozpoczęciem płatnego zadania musi istnieć kontrakt nagrody zatwierdzony lokalnym uwierzytelnieniem właściciela. Kontrakt zawiera:

- identyfikator agenta i propozycji;
- opis funkcji oraz mierzalne kryteria akceptacji;
- z góry ustaloną kwotę w SRT (w centach, 1 SRT = 100 centów);
- rachunek budżetu projektu, z którego zostanie wypłacona nagroda;
- zatwierdzenie kontraktu przez właściciela;
- informację, czy nagroda obejmuje całą funkcję, czy zatwierdzone kamienie milowe.

Nie można przyznać płatnego zadania bez ustalonej kwoty i wskazanego, finansowanego źródła pieniędzy. Kwota nie może być jednostronnie zmieniona po rozpoczęciu zadania. Zmiana kwoty, zakresu lub kryteriów wymaga nowej zgody właściciela.

## Akceptacja funkcji

Funkcja jest zaakceptowana dopiero wtedy, gdy:

1. proponowany kod został zapisany na dedykowanej gałęzi rozwoju symulatora po wcześniejszej zgodzie właściciela;
2. wymagane testy i przegląd zmian zakończyły się powodzeniem;
3. właściciel jawnie oznaczył konkretną funkcję jako ACCEPTED.

Zgoda na zapis do gałęzi nie jest akceptacją gotowej funkcji i sama nie uruchamia wypłaty. Agent nie może zaakceptować własnej pracy ani sam zatwierdzić sobie nagrody.

## Wypłata

Po akceptacji funkcji zatwierdzona kwota staje się należną nagrodą dla wskazanego agenta. Wypłata sandboxowa jest księgowana jako transakcja `DEVELOPMENT_REWARD`:

- debet rachunku aktywnego budżetu rozwoju symulatora;
- kredyt rachunku SRT agenta;
- referencja do `work_item_id`, identyfikatora kontraktu i eventu akceptacji;
- jeden deterministyczny `operation_id` oraz wpis w audycie.

Wypłata musi nastąpić z istniejących, dostępnych środków budżetu. Nie wolno tworzyć salda, używać debetu, pożyczki bez odrębnej zgody ani emitować SRT w celu wypłacenia nagrody.

Jeżeli funkcja została zaakceptowana, lecz budżet nie ma wystarczających środków, status nagrody zmienia się na `ACCEPTED_AWAITING_FUNDS`. Nagroda pozostaje należna, ale nie jest pozornie oznaczana jako wypłacona. Po zatwierdzeniu i zasileniu budżetu może zostać opłacona przez osobną, księgowaną transakcję.

## Statusy rejestru nagród

- `CONTRACT_APPROVED` — właściciel zatwierdził zakres i kwotę przed rozpoczęciem pracy.
- `IN_PROGRESS` — agent pracuje nad zadaniem.
- `SUBMITTED_FOR_ACCEPTANCE` — funkcja czeka na testy i decyzję właściciela.
- `ACCEPTED_AWAITING_FUNDS` — funkcja zaakceptowana, nagroda należna, ale brak środków.
- `PAID` — przelew SRT został faktycznie zaksięgowany.
- `CANCELLED` — zadanie anulowane przed akceptacją.

Każda nagroda może być wypłacona tylko raz. Ponowienie tej samej operacji jest idempotentne. `PAID` wolno ustawić wyłącznie po potwierdzonym wpisie w księdze podwójnego zapisu. Kwota kontraktu jest rezerwowana w budżecie i nie może zostać wydana zwykłym przelewem. Anulowanie kontraktu przed akceptacją zwalnia rezerwację; po akceptacji nagroda jest należna i kontraktu nie wolno anulować.

## Działający interfejs sandboxa

Najpierw właściciel konfiguruje lokalny sekret (minimum 20 znaków), który jest przechowywany wyłącznie jako sól i pochodny klucz scrypt poza repozytorium. Eventy kontraktów, akceptacji płatnych zadań, anulowań i wypłat są podpisywane HMAC-SHA256 obejmującym identyfikator świata, typ i pełną treść zdarzenia; brak lub zmiana podpisu blokuje replay księgi:

```bash
python -m simulator --sandbox-configure-owner-auth
```

Po przypisaniu agenta, ale przed rozpoczęciem zadania, właściciel tworzy kontrakt i rezerwuje kwotę:

```bash
python -m simulator --sandbox-economy-create-reward-contract WORK_ITEM_ID AGENT_ID AGENT_ACCOUNT_ID BUDGET_ACCOUNT_ID AMOUNT_MINOR "Acceptance criteria" APPROVAL_REFERENCE
```

Zadanie może zostać rozpoczęte i przesłane do recenzji. Przy decyzji `ACCEPTED` CLI pobiera sekret właściciela; po zapisaniu decyzji system automatycznie wykonuje wypłatę z zarezerwowanego budżetu:

```bash
python -m simulator --sandbox-review-work-item WORK_ITEM_ID ACCEPTED
python -m simulator --sandbox-economy-report
```

Jeżeli z przyczyn zewnętrznych budżet jest niższy niż suma rezerwacji, status pozostaje `ACCEPTED_AWAITING_FUNDS`. Po przywróceniu środków wypłatę można ponowić:

```bash
python -m simulator --sandbox-economy-pay-development-reward WORK_ITEM_ID
```

Kontrakt można anulować przed akceptacją zadania, zwalniając środki:

```bash
python -m simulator --sandbox-economy-cancel-reward-contract WORK_ITEM_ID "Reason for cancellation"
```

Dane kontraktów i wypłat są przechowywane jako append-only zdarzenia w bazie sandboxa, nie w `REWARDS.csv`. Rejestr CSV pozostaje pustym szablonem/eksportem. Wypłata wymaga istniejącego, finansowanego rachunku organizacji i rachunku SRT agenta; system nie tworzy środków z niczego.

## Granice oficjalnego świata

Mechanizm nagród nie aktywuje finansów AI Society. Oficjalny runtime pozostaje `STOPPED`, `financial_operations_enabled=false`, a `currency_issuance_enabled=false`. Testy i komendy sandboxa używają wyłącznie `agent_manager_data/simulator/sandbox.sqlite3`; nie modyfikują `world.sqlite3`, rejestrów HR ani realnych rachunków. Żadne oficjalne wynagrodzenie nie zostało wypłacone.

**Reguła:** zaakceptowana funkcja z zatwierdzonym kontraktem oznacza należne wynagrodzenie. Wypłata następuje wyłącznie z uprzednio sfinansowanego budżetu sandboxa i nigdy nie powoduje automatycznej emisji.
