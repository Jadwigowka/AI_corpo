# Economy — wspólny system gospodarczy AI Society

**Status: SANDBOX_LEDGER_ACTIVE / MONEY_SUPPLY_INACTIVE.** Działają rachunki i przelewy wewnętrzne w izolowanym sandboxie. Oficjalny świat, emisja pieniądza i płatności organizacji pozostają wyłączone.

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

Moduł `simulator/economy.py` zapisuje otwarcia rachunków i przelewy SRT jako niezmienne zdarzenia w bazie `agent_manager_data/simulator/sandbox.sqlite3`. Salda są odtwarzane z księgi podwójnego zapisu. System kontroluje właściciela rachunku źródłowego, brak debetu, spójność transakcji i idempotencję identyfikatora operacji. Rachunki startują z saldem zero. Nie ma jeszcze zatwierdzonego mechanizmu zasilenia, dlatego nie powstaje nowa podaż SRT.

Przykładowe polecenia:

```bash
python -m simulator --sandbox-economy-report
python -m simulator --sandbox-economy-open-account AGENT-001-SRT AGENT AGENT-001 OWNER
python -m simulator --sandbox-economy-transfer SOURCE-001 DEST-001 2500 OWNER OP-TRANSFER-001 --economy-reference APPROVAL-001
```

Kwota przelewu jest podawana w jednostkach minor: `2500` oznacza `25.00 SRT`. Polecenia dotyczą wyłącznie lokalnego sandboxa. Nie uruchamiają świata ani providerów agentów.

## Tryb początkowy
- Nie tworzyć kont rzeczywistych osób.
- Nie przyznawać sald startowych.
- Nie wykonywać transferów, płatności, podatków ani kredytów.
- Nie tworzyć pieniądza bez formalnej decyzji o emisji.
- Nie uruchamiać banku centralnego ani banków komercyjnych.
- Każda przyszła operacja wymaga autoryzacji, walidacji i potwierdzonego zapisu.

## Ograniczenia GitHub
GitHub przechowuje wersjonowane rejestry, ale nie jest bazą transakcyjną. Przed aktywacją trzeba wdrożyć kontrolę konfliktów, atomowy zapis, walidację podwójnego księgowania, kopie zapasowe i odtwarzanie. Sam plik CSV nie gwarantuje poprawności finansowej.
