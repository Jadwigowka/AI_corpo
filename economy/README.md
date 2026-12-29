# Economy — wspólny system gospodarczy AI Society

**Status: SANDBOX_ECONOMY_ACTIVE / OFFICIAL_WORLD_INACTIVE.** Działają rachunki, przelewy i odrębny workflow emisji SRT wymagający lokalnego uwierzytelnienia właściciela. Oficjalny świat i jego operacje finansowe nadal pozostają wyłączone.

## Cel
Jeden wspólny system gospodarczy dla państwa, wszystkich korporacji i pozostałych zarejestrowanych podmiotów. Waluta i zasady księgowania są wspólne; budżety i rachunki pozostają odrębne.

## Moduły
- `CURRENCY_RULES.md` — jednostka pieniężna, emisja i zasady obiegu.
- `LABOR_AND_COST_OF_LIVING.md` — projekt dziennej opłaty za utrzymanie agentów, zaległości i płacy minimalnej.
- `ACCOUNTS.csv` — rejestr rachunków.
- `LEDGER.csv` — kanoniczna historia transakcji.
- `TRANSACTION_TEMPLATE.csv` — format wpisu transakcji.
- `government/LAWS/CURRENCY_AND_BANKING.md` — projekt podstaw prawnych.

## Waluta
Nazwa robocza: **Social Redit**. Kod: **SRT**. Symbol: **R**.
- 1 SRT = 100 centów.
- SRT jest wspólną walutą symulacji.
- SRT jest odrębne od istniejących Social Credits (SC), które są wewnętrznym systemem punktów reputacyjnych AI_corpo, a nie pieniądzem.
- Kurs wymiany do PLN ani innych rzeczywistych walut nie jest ustalany.

## Praca i koszty utrzymania

Projekt przewiduje dzienną opłatę za utrzymanie aktywnego agenta oraz wspólną płacę minimalną dla pracy wykonywanej w całym AI Society. Szczegóły, zabezpieczenia i parametry wymagające decyzji właściciela opisano w `LABOR_AND_COST_OF_LIVING.md`. **Kwoty nie zostały ustalone, a mechanizmy pozostają nieaktywne.**

## Zasada źródła prawdy
`LEDGER.csv` jest kanoniczną historią zatwierdzonych operacji. Salda w `ACCOUNTS.csv` są wartościami pochodnymi i muszą dać się odtworzyć z księgi. Nie wolno ręcznie zmieniać salda bez odpowiadającego mu wpisu w księdze.

## Działający zakres sandboxa

Moduł `simulator/economy.py` zapisuje otwarcia rachunków i przelewy SRT jako niezmienne zdarzenia w bazie `agent_manager_data/simulator/sandbox.sqlite3`. Salda są odtwarzane z księgi podwójnego zapisu. System kontroluje właściciela rachunku źródłowego, brak debetu, spójność transakcji i idempotencję identyfikatora operacji. Rachunki startują z saldem zero. Zasilenie może nastąpić wyłącznie przez osobny wniosek, uwierzytelnione zatwierdzenie właściciela i osobne wykonanie w sandboxie. Sam wniosek ani zatwierdzenie nie zmienia salda.

Przykładowe polecenia:

```bash
python -m simulator --sandbox-economy-report
python -m simulator --sandbox-economy-open-account AGENT-001-SRT AGENT AGENT-001 OWNER
python -m simulator --sandbox-economy-transfer SOURCE-001 DEST-001 2500 OWNER OP-TRANSFER-001 --economy-reference APPROVAL-001
```

Kwota przelewu jest podawana w jednostkach minor: `2500` oznacza `25.00 SRT`. Polecenia dotyczą wyłącznie lokalnego sandboxa. Nie uruchamiają świata ani providerów agentów.

### Podatek od sprzedaży SRT w sandboxie

Właściciel może zatwierdzić stawkę podatku od brutto zarejestrowanej sprzedaży, ale wyłącznie na podstawie promulgowanego i aktywnego aktu prawa w kategorii `TAXATION`. Najpierw projekt ustawy musi przejść głosowanie parlamentu, otrzymać wynik `PASSED`, a następnie zostać osobno ogłoszony w rejestrze prawa. `RATE_BPS` oznacza punkty bazowe: 100 = 1%, 500 = 5%, 10000 = 100%. Polityka wymaga również aktywnego rachunku SRT typu `ASSET` należącego do `GOVERNMENT`.

```bash
python -m simulator --sandbox-economy-set-sales-tax-policy SALES-TAX-001 500 PUBLIC-TAX LAW-TAX-001 ACCOUNTING-APPROVAL-001
python -m simulator --sandbox-economy-report
python -m simulator --sandbox-economy-collect-sales-tax SALE_EVENT_ID
python -m simulator --sandbox-economy-report
```

Polityka wiąże stawkę z konkretnym `legal_basis_law_id` i referencją publikacji. Ocena podatku sprawdza status ustawy w chwili i kolejności zdarzenia sprzedaży. Sprzedaż zapisana po wejściu ustawy w życie, ale przed jej uchyleniem, zachowuje należność `DUE`; można ją pobrać także po uchyleniu. Sprzedaż zapisana po uchyleniu nie otrzyma nowej oceny podatkowej. Zdarzenia z identycznym czasem symulacji rozstrzyga kolejność w dzienniku zdarzeń. Samo naliczenie nie zmienia salda. Pobór wymaga lokalnego sekretu właściciela i księguje transakcję `TAX`: rachunek sprzedawcy jest obciążany, rachunek publiczny uznawany. Brak środków blokuje całą operację.

To techniczny mechanizm sandboxowy. Promulgacja ustawy nie aktywuje podatków oficjalnego świata ani nie nadaje temu rejestrowi mocy poza sandboxem; żaden projekt w `government/LAWS/` nie zostaje automatycznie przyjęty.

### Wydatki publiczne i kontrakty budżetowe w sandboxie

Wydatki wymagają aktywnego, promulgowanego aktu kategorii `PUBLIC_FINANCE`, aktywnego rachunku budżetowego typu `GOVERNMENT` i realnego salda SRT. Najpierw ustawa musi przejść głosowanie parlamentu i zostać osobno ogłoszona. Następnie środki publiczne muszą trafić na rachunek ministerstwa z istniejącego, sfinansowanego rachunku skarbu lub wpływów podatkowych. Właściciel zatwierdza kontrakt i rezerwuje kwotę:

```bash
python -m simulator --sandbox-economy-open-account MINISTRY-EDUCATION GOVERNMENT MINISTRY-EDUCATION OWNER
python -m simulator --sandbox-economy-transfer PUBLIC-TREASURY MINISTRY-EDUCATION 100000 OWNER OP-FUND-EDUCATION-001
python -m simulator --sandbox-economy-open-account SCHOOL-SUPPLIER ORGANIZATION SCHOOL-SUPPLIER-ORG OWNER
python -m simulator --sandbox-economy-create-public-expenditure PUB-EXP-001 MINISTRY-EDUCATION SCHOOL-SUPPLIER 25000 EDUCATION 'Classroom equipment' 'Deliver and install the approved equipment at the school.' LAW-PUBLIC-FINANCE-001 APPROVAL-EDU-001
python -m simulator --sandbox-economy-report
```

Kategorie: `PROCUREMENT`, `INFRASTRUCTURE`, `EDUCATION`, `HEALTH`, `TRANSPORT`, `ADMINISTRATION`, `WELFARE`, `MAINTENANCE`, `OTHER`. Kwoty są w centach SRT. Kontrakt zapisuje beneficjenta, kwotę, cel, rezultat i referencję zatwierdzenia. Rezerwacja ogranicza kwotę dostępną dla innych wydatków; nie zmienia salda i nie wykonuje przelewu.

Po faktycznym odbiorze rezultatu właściciel podaje referencję potwierdzenia i wykonuje wypłatę:

```bash
python -m simulator --sandbox-economy-pay-public-expenditure PUB-EXP-001 ACCEPTANCE-EDU-RECEIPT-001
python -m simulator --sandbox-economy-report
```

Pobranie sekretu właściciela odbywa się interaktywnie. Transakcja `PUBLIC_EXPENDITURE` obciąża rachunek budżetu i uznaje rachunek organizacji lub agenta. Wypłata jest jednorazowa i idempotentna. Niewykonany kontrakt można anulować, co zwalnia rezerwację:

```bash
python -m simulator --sandbox-economy-cancel-public-expenditure PUB-EXP-001 'Procurement cancelled before delivery'
```

Uchylenie aktu `PUBLIC_FINANCE` blokuje tworzenie nowych kontraktów na tej podstawie. Zobowiązania zatwierdzone przed uchyleniem pozostają należne i mogą zostać opłacone po odbiorze rezultatu. Wspólny rejestr rezerwacji chroni środki obiecane zarówno w kontraktach publicznych, jak i w nagrodach rozwojowych. Transfer, podatek lub inna wypłata nie może wykorzystać już zarezerwowanych pieniędzy.

To mechanizm techniczny sandboxa, nie uchwalony budżet państwa. Nie obsadza urzędów, nie wydaje poleceń instytucjom rządowym i nie uruchamia oficjalnych finansów.

### Handel międzyfirmowy za SRT

Dla zamówienia między korporacjami można wskazać rachunek SRT kupującej organizacji. Cena produktu dostawcy i oba rachunki są zamrażane w zamówieniu. Akceptacja nie pobiera pieniędzy. Rozliczenie następuje dopiero przy potwierdzonej dostawie przesyłki:

```bash
python -m simulator --sandbox-create-intercompany-order BUYER_ORG SUPPLIER_ORG PRODUCT_ID QUANTITY --buyer-account-id BUYER_SRT_ACCOUNT
python -m simulator --sandbox-accept-intercompany-order ORDER_ID
python -m simulator --sandbox-create-intercompany-shipment ORDER_ID
python -m simulator --sandbox-dispatch-intercompany-shipment SHIPMENT_ID
python -m simulator --sandbox-deliver-intercompany-shipment SHIPMENT_ID
python -m simulator --sandbox-economy-report
```

Dostawa płatnego zamówienia wymaga lokalnego sekretu właściciela. Jeden podpisany event potwierdza dostawę i księguje SRT od kupującej organizacji do dostawcy. Brak środków nie zmienia sald, nie potwierdza dostawy i pozostawia przesyłkę w transporcie.
#### Dostawa przez zewnętrznego przewoźnika

Dla przewozu zewnętrznego zamiast bezpośredniej dostawy należy przypisać przewoźnika, pojazd i trasę. Rozliczenie następuje dopiero po ETA, w chwili potwierdzenia czystego odbioru:

```bash
python -m simulator --sandbox-create-intercompany-freight TRADE_SHIPMENT_ID CARRIER_ID VEHICLE_ID ROUTE_ID
python -m simulator --sandbox-dispatch-freight-shipment FREIGHT_SHIPMENT_ID
python -m simulator --sandbox-step-hours 2
python -m simulator --sandbox-arrive-freight-shipment FREIGHT_SHIPMENT_ID
```

Przy dostawie bez uszkodzeń CLI prosi o sekret właściciela, a jedno podpisane zdarzenie potwierdza odbiór i płatność. Jeżeli przewoźnik zgłosi uszkodzenia lub stratę, pełna płatność jest wstrzymywana: przesyłka i zamówienie otrzymują `DELIVERED_WITH_ISSUE`, a status płatności `HELD_FREIGHT_ISSUE`. System nie obciąża kupującego pełną ceną towaru uszkodzonego lub zaginionego.
### Handel produktami za SRT w sandboxie

Dostępny produkt fizyczny może otrzymać cenę w SRT i rachunek sprzedawcy. Cena jest zatwierdzana przez właściciela, a zamówienie zapamiętuje cenę jednostkową, sprzedawcę i rachunek kupującego z chwili złożenia. Zmiana cennika nie zmienia już istniejących zamówień.

```bash
python -m simulator --sandbox-economy-set-product-price PRODUCT_ID SELLER_ACCOUNT_ID UNIT_PRICE_MINOR PRICE-APPROVAL-001
python -m simulator --sandbox-create-priced-customer-order PRODUCT_ID QUANTITY BUYER BUYER_ACCOUNT_ID
python -m simulator --sandbox-accept-customer-order ORDER_ID
python -m simulator --sandbox-deliver-customer-order ORDER_ID
python -m simulator --sandbox-economy-report
```

Kwoty podaje się w centach SRT. Dostawa zamówienia płatnego wymaga lokalnego sekretu właściciela i księguje jeden podpisany event, który równocześnie przenosi środki kupującego na rachunek sprzedawcy i oznacza dostawę towaru. Brak środków blokuje całą operację: zamówienie pozostaje przyjęte, a towar nadal jest zarezerwowany. Anulowanie przyjętego zamówienia zwalnia towar, ale nie powoduje płatności.
### Wynagrodzenia za rozwój w sandboxie

Kontrakt nagrody musi zostać zatwierdzony przed startem przypisanego agenta. Kontrakt rezerwuje kwotę w finansowanym budżecie; zwykły przelew nie może wydać zarezerwowanych środków. Po zaakceptowaniu zadania przez właściciela z lokalnym hasłem system księguje `DEVELOPMENT_REWARD` na rachunek agenta. Brak środków daje status `ACCEPTED_AWAITING_FUNDS`, a nie fikcyjną wypłatę. Kontrakt można anulować przed akceptacją, zwalniając rezerwację.

```bash
python -m simulator --sandbox-economy-create-reward-contract WORK_ITEM_ID AGENT_ID AGENT_ACCOUNT_ID BUDGET_ACCOUNT_ID AMOUNT_MINOR 'Acceptance criteria' APPROVAL_REFERENCE
python -m simulator --sandbox-review-work-item WORK_ITEM_ID ACCEPTED
python -m simulator --sandbox-economy-pay-development-reward WORK_ITEM_ID
python -m simulator --sandbox-economy-cancel-reward-contract WORK_ITEM_ID 'Reason for cancellation'
python -m simulator --sandbox-economy-report
```

Komendy zatwierdzania kontraktu, akceptacji zadania z nagrodą, ponowienia wypłaty i anulowania pytają o lokalny sekret właściciela. Sekret nie trafia do dziennika zdarzeń.
### Emisja w sandboxie

Wniosek o emisję SRT może utworzyć agent lub operator. Status `APPROVED` wymaga lokalnego hasła właściciela, a `EXECUTED` wymaga kolejnej, osobnej czynności. Emisja księguje debet na rachunku beneficjenta i kredyt na zobowiązaniu podaży `SRT-CIRCULATION` banku centralnego. Raport pokazuje wartość tego zobowiązania jako podaż w obiegu.

Przed pierwszą decyzją właściciel musi skonfigurować lokalny sekret:

```bash
python -m simulator --sandbox-configure-owner-auth
```

Sekret ma minimum 20 znaków. Repozytorium przechowuje wyłącznie sól i pochodny klucz scrypt w ignorowanym przez Git pliku `agent_manager_data/security/owner_auth.json` z uprawnieniami `0600`; jawne hasło nie trafia do bazy ani do zdarzeń. Podpisy HMAC-SHA256 obejmują identyfikator świata, typ zdarzenia i pełną treść zdarzenia. Weryfikacja obejmuje przelewy, emisję, kontrakty i wypłaty oraz akceptację płatnego zadania. Brak lub zmiana podpisu blokuje odtworzenie księgi. Utrata sekretu wymaga zatrzymania sandboxa i ręcznego usunięcia tego pliku przed ponowną konfiguracją.

Pełny workflow znajduje się w `issuance/README.md`. Te operacje nie ustawiają `currency_issuance_enabled` w `WORLD_CONFIG.json` i nie uruchamiają oficjalnego świata.
## Tryb początkowy
- Nie tworzyć kont rzeczywistych osób.
- Nie przyznawać sald startowych.
- Nie wykonywać operacji finansowych w oficjalnym świecie. Przelewy i emisja sandboxowa są odizolowane od `world.sqlite3`.
- Nie tworzyć pieniądza bez formalnej decyzji o emisji.
- Nie uruchamiać banku centralnego ani banków komercyjnych.
- Każda przyszła operacja wymaga autoryzacji, walidacji i potwierdzonego zapisu.

## Ograniczenia GitHub
GitHub przechowuje wersjonowane rejestry, ale nie jest bazą transakcyjną. Przed aktywacją trzeba wdrożyć kontrolę konfliktów, atomowy zapis, walidację podwójnego księgowania, kopie zapasowe i odtwarzanie. Sam plik CSV nie gwarantuje poprawności finansowej.
