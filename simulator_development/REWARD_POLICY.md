# Polityka wynagradzania za rozwój AI Society Simulator

**Status: DESIGN_ONLY / PAYMENTS_DISABLED.** Ta polityka określa docelowe wynagradzanie agentów za zaakceptowane funkcje symulatora. Nie uruchamia wypłat.

## Zasada

Agent, którego funkcja lub inny konkretny rezultat rozwoju symulatora zostanie zaakceptowany przez właściciela AI Society, otrzymuje wynagrodzenie w Social Redit (SRT) zgodnie z kontraktem nagrody zatwierdzonym przed rozpoczęciem zadania.

Wynagrodzenie jest przypisane do konkretnego agenta i konkretnej zaakceptowanej funkcji. Nie jest wypłacane za samo zgłoszenie pomysłu, wygenerowanie kodu, utworzenie propozycji, zgodę na zapis kodu na gałęzi ani samo przejście CI.

## Warunki nagrody

Przed rozpoczęciem płatnego zadania musi istnieć kontrakt nagrody zawierający:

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

Po akceptacji funkcji zatwierdzona kwota staje się należną nagrodą dla wskazanego agenta. Wypłata jest księgowana jako transakcja `DEVELOPMENT_REWARD`:

- debet rachunku aktywnego budżetu rozwoju symulatora;
- kredyt rachunku SRT agenta;
- referencja do proposal_id, reward_id i decyzji akceptacyjnej;
- jeden niepowtarzalny operation_id oraz wpis w audycie.

Wypłata musi nastąpić z istniejących, dostępnych środków budżetu. Nie wolno tworzyć salda, używać debetu, pożyczki bez odrębnej zgody ani emitować SRT w celu wypłacenia nagrody.

Jeżeli funkcja została zaakceptowana, lecz budżet nie ma wystarczających środków, status nagrody zmienia się na `ACCEPTED_AWAITING_FUNDS`. Nagroda pozostaje należna, ale nie jest pozornie oznaczana jako wypłacona. Po zatwierdzeniu i zasileniu budżetu może zostać opłacona przez osobną, księgowaną transakcję.

## Statusy rejestru nagród

- `CONTRACT_APPROVED` — właściciel zatwierdził zakres i kwotę przed rozpoczęciem pracy.
- `IN_PROGRESS` — agent pracuje nad zadaniem.
- `SUBMITTED_FOR_ACCEPTANCE` — funkcja czeka na testy i decyzję właściciela.
- `REJECTED` — funkcja nie spełnia kryteriów; brak nagrody.
- `ACCEPTED_AWAITING_FUNDS` — funkcja zaakceptowana, nagroda należna, ale brak środków.
- `PAID` — przelew SRT został faktycznie zaksięgowany.
- `CANCELLED` — zadanie anulowane przed akceptacją.

Każda nagroda może być wypłacona tylko raz. Ponowienie tej samej operacji musi być idempotentne. `PAID` wolno ustawić wyłącznie po potwierdzonym wpisie w księdze podwójnego zapisu.

## Granice obecnego systemu

Obecnie gospodarka i SRT są wyłączone, rejestry kont, transakcji i journal są puste, a system zapisu domenowego ma `writes_enabled=False`. Z tego powodu:

- nie ma jeszcze rzeczywistych wypłat ani sald SRT;
- nie istnieje jeszcze aktywny budżet rozwoju symulatora;
- sama akceptacja funkcji nie tworzy pieniędzy;
- przed uruchomieniem wynagrodzeń trzeba wdrożyć i osobno zatwierdzić bezpieczny workflow wypłat z księgi SRT.

**Reguła docelowa:** zaakceptowana funkcja oznacza należne wynagrodzenie dla jej autora, a nie automatyczną emisję pieniądza.
