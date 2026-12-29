# Banking — bankowość

**Status: SANDBOX_DEPOSITS_AND_LOANS_ACTIVE / OFFICIAL_BANKING_INACTIVE.**

W sandboxie działają typowane rachunki bankowe, rachunki depozytowe klientów, wpłaty, wypłaty, kredyty, spłaty i raport portfela. Wszystkie operacje są księgowane w tej samej księdze SRT i wymagają lokalnego uwierzytelnienia właściciela. Oficjalny świat pozostaje `STOPPED`; nie ma aktywnego banku w oficjalnej gospodarce.

## Rachunki

- `ASSET` — gotówka banku, portfel kredytowy, gotówka i roszczenie depozytowe klienta.
- `LIABILITY` — zobowiązanie banku z tytułu depozytów klientów i zobowiązanie klienta z tytułu kredytu.
- `EQUITY` — kapitał.
- `REVENUE` — przychody odsetkowe banku.
- `EXPENSE` — koszty odsetkowe klienta.

Każdy typ konta ma kontrolowaną normalną stronę debetową lub kredytową. Rachunki startują z saldem zero.

## Kapitał banku

Wkład inwestora jest rejestrowany jako czterostronna transakcja `BANK_CAPITAL_CONTRIBUTION`: debet gotówki banku, kredyt gotówki inwestora, debet aktywa inwestycyjnego inwestora i kredyt kapitału własnego banku. Rachunki kapitału i inwestycji są chronione przed zwykłymi przelewami.

```bash
python -m simulator --sandbox-economy-open-account-typed BANK-EQUITY BANK BANK-001 EQUITY OWNER
python -m simulator --sandbox-economy-open-account INVESTOR-CASH ORGANIZATION INVESTOR-001 OWNER
python -m simulator --sandbox-economy-open-account INVESTOR-BANK-ASSET ORGANIZATION INVESTOR-001 OWNER
python -m simulator --sandbox-economy-open-bank-capital-account CAPITAL-001 BANK-001 BANK-CASH BANK-EQUITY ORGANIZATION INVESTOR-001 INVESTOR-CASH INVESTOR-BANK-ASSET CAPITAL-APPROVAL-001
python -m simulator --sandbox-economy-contribute-bank-capital CAPITAL-001 50000 CAPITAL-CONTRIBUTION-001
python -m simulator --sandbox-banking-report
```

Gotówka inwestora musi istnieć wcześniej na rachunku. Wkład nie jest emisją pieniądza ani dotacją z powietrza. Raport pokazuje saldo equity banku, łączny wkład i aktywo inwestora.
## Depozyty

Relacja depozytowa wiąże cztery rachunki: gotówkę banku, zobowiązanie depozytowe banku, gotówkę klienta oraz roszczenie depozytowe klienta. Wpłata i wypłata tworzą cztery wpisy dziennika w jednym podpisanym zdarzeniu. Zwykły przelew nie może bezpośrednio zmienić rachunku roszczenia klienta ani zobowiązania depozytowego banku.

CLI:

```bash
python -m simulator --sandbox-economy-open-account-typed BANK-CASH BANK BANK-001 ASSET OWNER
python -m simulator --sandbox-economy-open-account-typed BANK-DEPOSITS BANK BANK-001 LIABILITY OWNER
python -m simulator --sandbox-economy-open-account CUSTOMER-CASH AGENT AGENT-001 OWNER
python -m simulator --sandbox-economy-open-account CUSTOMER-DEPOSIT AGENT AGENT-001 OWNER
python -m simulator --sandbox-economy-open-bank-deposit-account DEP-001 BANK-001 BANK-CASH BANK-DEPOSITS AGENT AGENT-001 CUSTOMER-CASH CUSTOMER-DEPOSIT DEP-APPROVAL-001
python -m simulator --sandbox-economy-deposit DEP-001 5000 DEPOSIT-REF-001
python -m simulator --sandbox-economy-withdraw DEP-001 1500 WITHDRAW-REF-001
python -m simulator --sandbox-banking-report
```

Wpłata wymaga dostępnych środków na gotówkowym rachunku klienta. Wypłata wymaga równocześnie wystarczającego roszczenia klienta, zobowiązania depozytowego i gotówki banku. Operacje są idempotentne według referencji płatności.

## Kredyty

Bank może zatwierdzić kontrakt kredytowy tylko wtedy, gdy ma wystarczającą wolną gotówkę. Zatwierdzony kapitał jest rezerwowany. Wypłata księguje cztery pozycje: gotówka klienta (DEBIT), portfel kredytowy banku (DEBIT), gotówka banku (CREDIT) i zobowiązanie kredytowe klienta (CREDIT).

Spłata rozdziela wpłatę najpierw na naliczone odsetki, a następnie na kapitał. Odsetki są proste, liczone od pozostałego kapitału w czasie, według rocznej stawki w punktach bazowych. Nie są kapitalizowane. Nadmierna spłata jest blokowana. Raport pokazuje zobowiązania, kapitał pozostały do spłaty, szacowane odsetki i zaległość względem terminu.

CLI:

```bash
python -m simulator --sandbox-economy-create-loan-contract LOAN-001 BANK-001 BANK-CASH BANK-LOAN-PORTFOLIO BANK-INTEREST-REVENUE AGENT AGENT-001 BORROWER-CASH BORROWER-LOAN-PAYABLE BORROWER-INTEREST-EXPENSE 20000 1000 365 LOAN-APPROVAL-001
python -m simulator --sandbox-economy-disburse-loan LOAN-001
python -m simulator --sandbox-economy-repay-loan LOAN-001 21000 PAYMENT-001
python -m simulator --sandbox-banking-report
```

## Raport płynności

`python -m simulator --sandbox-banking-report` pokazuje osobno gotówkę banku, zobowiązania depozytowe, roszczenia klientów i portfel kredytowy. Diagnostyczne wskaźniki:

- `cash_to_deposits_coverage_bps` — gotówka banku podzielona przez zobowiązania depozytowe (10000 = 100%).
- `deposit_liquidity_shortfall_minor` — dodatnia różnica, gdy zobowiązania depozytowe przekraczają gotówkę.
- `loan_to_deposits_ratio_bps` — pozostały kapitał kredytów w relacji do depozytów.
- `deposit_liquidity_status` — `COVERED`, `SHORTFALL` albo `NO_DEPOSIT_LIABILITIES`.

To wskaźniki opisowe sandboxa, nie ustawowe wymagania rezerwowe, rating banku ani automatyczna blokada działalności. Raport obejmuje gotówkę rozpoznaną przez rachunki powiązane z depozytami i kredytami; nie jest pełnym sprawozdaniem bankowym ani modelem adekwatności kapitałowej.
## Ograniczenia

- Depozyty nie są jeszcze oprocentowane; nie ma lokat terminowych ani automatycznego naliczania odsetek od sald.
- Nie ma opłat bankowych, scoringu kredytowego, harmonogramów rat, automatycznego windykowania ani kar za opóźnienie.
- Nie ma rezerw obowiązkowych, banku centralnego z polityką stóp ani mechanizmu kreacji pieniądza przez banki.
- Odsetki kredytowe są prostym oprocentowaniem od pozostałego kapitału; nie ma kapitalizacji.
- Operacje wymagają lokalnego sekretu właściciela. Nie są uruchamiane przez agentów bezpośrednio.
- Wszystkie funkcje działają wyłącznie w `sandbox.sqlite3`; nie modyfikują `world.sqlite3` ani oficjalnej podaży SRT.

Bank centralny i oficjalna bankowość nie są aktywne. Ten moduł jest mechanicznym prototypem księgowym sandboxa, a nie instytucją finansową ani uchwaloną polityką pieniężną.