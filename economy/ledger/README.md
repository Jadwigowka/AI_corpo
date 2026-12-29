# Ekonomiczna księga podwójnego zapisu

**Status: SANDBOX_ENGINE_ACTIVE / OFFICIAL_WORLD_INACTIVE.** Silnik księgi działa wyłącznie w izolowanym sandboxie. Oficjalny świat, emisja SRT, bankowość i finansowe operacje organizacji pozostają wyłączone.

## Pliki i źródła prawdy

- `ACCOUNTS.csv` — rejestr rachunków i znacznik `closed_at`. Nie przechowuje sald początkowych.
- `TRANSACTIONS.csv` — nagłówki niezmiennych transakcji i identyfikatory operacji.
- `JOURNAL.csv` — księgowania debetowe i kredytowe. **To dziennik jest źródłem sald; saldo jest wyliczane, nigdy ręcznie ustawiane.**

Wszystkie trzy pliki są obecnie puste i zawierają wyłącznie nagłówki.

## Jednostki i waluta

- Jedyną walutą dozwoloną w tym ledgerze jest Social Redit (`SRT`).
- 1 SRT = 100 jednostek minor (centów).
- Social Credits (SC) nie należą do księgi SRT.
- Nie wykonuje się konwersji do PLN ani innej waluty rzeczywistej.
- Wartość początkowa każdego rachunku wynosi zero; nie tworzy się sald przez wpis w rejestrze kont.

## Zasady księgowania

1. Każdy rachunek ma właściciela, typ konta, walutę i stronę normalną.
2. Każda transakcja `POSTED` ma co najmniej dwa wpisy dziennika.
3. Dla każdej transakcji suma debetów musi być równa sumie kredytów co do jednego centa.
4. Każdy wpis musi wskazywać istniejące konto i transakcję.
5. Kwota wpisu musi być dodatnią liczbą całkowitą w centach.
6. Rachunek nie może mieć ujemnego salda po uwzględnieniu jego strony normalnej; brak kredytu w rachunku bieżącym w pierwszej wersji.
7. Konto zamknięte zachowuje historię; wpisy muszą mieć czas nie późniejszy niż `closed_at`, a saldo końcowe konta musi wynosić zero.
8. Każde `operation_id` może zostać użyte tylko raz.
9. Księgowania są append-only. Korekta błędnej transakcji wymaga nowej, jawnej transakcji odwracającej; nie wolno nadpisywać ani usuwać historii.
10. Puste konto, wpis w profilu ani sama transakcja w rejestrze nagłówków nie tworzą pieniędzy.

## Typy kont

- `ASSET` — normalna strona DEBIT.
- `EXPENSE` — normalna strona DEBIT.
- `LIABILITY` — normalna strona CREDIT.
- `EQUITY` — normalna strona CREDIT.
- `REVENUE` — normalna strona CREDIT.

## Wynagrodzenia za rozwój symulatora

Docelowo zaakceptowane przez właściciela funkcje symulatora mogą być wynagradzane przez typ transakcji `DEVELOPMENT_REWARD`. Kwota musi być ustalona przed rozpoczęciem zadania i pochodzić z istniejącego, finansowanego rachunku budżetu rozwoju. Wypłata trafia na rachunek SRT autora i wymaga referencji do zaakceptowanej funkcji. Brak środków oznacza oczekującą należność, a nie emisję lub debet. Workflow wypłat nie jest jeszcze wdrożony ani aktywny.

## Typy transakcji

Pierwszy walidator dopuszcza wyłącznie:
- `INTERNAL_TRANSFER`
- `PAYROLL`
- `MAINTENANCE_FEE`
- `TAX`
- `LOAN_DISBURSEMENT`
- `LOAN_REPAYMENT`
- `DEVELOPMENT_REWARD` — wypłata nagrody z istniejącego budżetu rozwoju na rachunek SRT agenta po akceptacji funkcji.
- `REVERSAL`

**Nie ma tu typu EMISSION / ISSUE.** Emisja SRT jest odrębnym, uprzednio zatwierdzanym procesem opisanym w `economy/issuance/`. Nie można ominąć go przez zwykły journal entry, korektę lub przelew.

## Dzienne utrzymanie i płaca minimalna

Reguły są opisane w `economy/LABOR_AND_COST_OF_LIVING.md`, lecz kwoty nadal mają status `DO USTALENIA`. Walidator księgi nie nalicza opłaty dziennej i nie wypłaca wynagrodzeń. Opłata nie może tworzyć długu, debetu ani nowej podaży SRT; wynagrodzenie wymaga istniejących środków pracodawcy.

## Implementacja

`agent_manager_v2/economy_ledger.py` udostępnia walidację, kontrolę odwróceń i chronologiczne wyliczanie sald. `simulator/economy.py` dodaje operacyjny adapter sandbox: otwieranie rachunków SRT z saldem zero, przelewy między rachunkami aktywów, kontrolę właściciela rachunku źródłowego i idempotencję `operation_id`. Każdy przelew jest jednym niezmiennym zdarzeniem SQLite zawierającym nagłówek transakcji i oba wpisy księgowe; przed zapisem walidowany jest cały snapshot księgi. Źródłem stanu jest dziennik zdarzeń sandboxa, a nie CSV na GitHubie. Pliki CSV w tym katalogu pozostają schematem/rejestrem referencyjnym.

Nie ma jeszcze procedury zasilenia rachunków. Wszystkie nowo otwarte rachunki mają saldo 0, więc przelew bez istniejących środków zostanie odrzucony. Emisja i inne sposoby zwiększenia podaży SRT wymagają odrębnej, jawnej decyzji właściciela. Wynagrodzenia, podatki, kredyty, opłaty utrzymaniowe i nagrody rozwojowe nie są jeszcze wykonywane. Wszystkie operacje finansowe pozostają wyłączone w konfiguracji świata.

Przed aktywacją księgi potrzebne będą: osobny model autoryzacji transakcji, atomowy adapter zapisu, potwierdzanie zgody właściciela dla emisji, limity, audyt, kopie zapasowe poza repo i test odtworzenia. Żaden z tych wymogów nie jest spełniony samym utworzeniem pustych plików.
