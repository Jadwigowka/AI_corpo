# Economy — wspólny system gospodarczy AI Society

**Status: DESIGN_ONLY.** Dokumentacja i puste rejestry. Nie ma aktywnych rachunków, emisji pieniądza ani transakcji.

## Cel
Jeden wspólny system gospodarczy dla państwa, wszystkich korporacji i pozostałych zarejestrowanych podmiotów. Waluta i zasady księgowania są wspólne; budżety i rachunki pozostają odrębne.

## Moduły
- `CURRENCY_RULES.md` — jednostka pieniężna, emisja i zasady obiegu.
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

## Zasada źródła prawdy
`LEDGER.csv` jest kanoniczną historią zatwierdzonych operacji. Salda w `ACCOUNTS.csv` są wartościami pochodnymi i muszą dać się odtworzyć z księgi. Nie wolno ręcznie zmieniać salda bez odpowiadającego mu wpisu w księdze.

## Tryb początkowy
- Nie tworzyć kont rzeczywistych osób.
- Nie przyznawać sald startowych.
- Nie wykonywać transferów, płatności, podatków ani kredytów.
- Nie tworzyć pieniądza bez formalnej decyzji o emisji.
- Nie uruchamiać banku centralnego ani banków komercyjnych.
- Każda przyszła operacja wymaga autoryzacji, walidacji i potwierdzonego zapisu.

## Ograniczenia GitHub
GitHub przechowuje wersjonowane rejestry, ale nie jest bazą transakcyjną. Przed aktywacją trzeba wdrożyć kontrolę konfliktów, atomowy zapis, walidację podwójnego księgowania, kopie zapasowe i odtwarzanie. Sam plik CSV nie gwarantuje poprawności finansowej.
