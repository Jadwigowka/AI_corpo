# Ekonomiczna księga podwójnego zapisu

**Status: SANDBOX_ENGINE_ACTIVE / OFFICIAL_WORLD_INACTIVE.** Księga SRT obsługuje sandboxowe przelewy, emisję zatwierdzaną przez właściciela, sprzedaż, podatek, wydatki publiczne, nagrody rozwojowe, depozyty bankowe i kredyty. Oficjalny świat i jego bankowość pozostają wyłączone.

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

Sandbox obsługuje kontrakty nagród i wypłaty przez `DEVELOPMENT_REWARD`. Właściciel zatwierdza kwotę, rachunek agenta, rachunek budżetu i kryteria akceptacji przed rozpoczęciem pracy. Środki są rezerwowane i nie można ich wydać zwykłym przelewem. Po akceptacji zadania przez właściciela z lokalnym uwierzytelnieniem system księguje debet budżetu i uznanie rachunku agenta. Wypłata jest idempotentna i powiązana z eventem akceptacji oraz eventem kontraktu.

Brak dostępnych środków pozostawia status `ACCEPTED_AWAITING_FUNDS`; nie powstaje debet ani nowa podaż SRT. Kontrakt można anulować przed akceptacją zadania, co zwalnia rezerwację. Po akceptacji nie można anulować należnej nagrody. CLI i zasady opisano w `simulator_development/REWARD_POLICY.md`.

**Zakres:** mechanizm jest aktywny tylko w sandboxie. Oficjalny świat nadal nie wykonuje płatności, a w repozytorium nie ma aktywnych kont ani finansowanego budżetu rozwoju.

## Typy transakcji

Walidator dopuszcza następujące typy transakcji:
- `INTERNAL_TRANSFER`
- `PAYROLL`
- `MAINTENANCE_FEE`
- `TAX` — pobór zatwierdzonego podatku od konkretnej sprzedaży do rachunku rządowego.
- `LOAN_DISBURSEMENT` — wypłata zatwierdzonego kredytu z gotówki banku na rachunek klienta, z równoczesnym zapisem portfela kredytowego i zobowiązania klienta.
- `LOAN_REPAYMENT` — spłata dzielona na kapitał i odsetki, księgowana po obu stronach banku i klienta.
- `BANK_DEPOSIT` — wpłata klienta na powiązany rachunek depozytowy banku.
- `BANK_WITHDRAWAL` — wypłata z powiązanego rachunku depozytowego klienta.
- `BANK_CAPITAL_CONTRIBUTION` — wkład istniejących środków inwestora do banku, księgowany jako gotówka i equity banku oraz aktywo inwestora.
- `PUBLIC_EXPENDITURE` — wypłata z zatwierdzonego i zarezerwowanego rachunku budżetowego `GOVERNMENT` do organizacji lub agenta.
- `DEVELOPMENT_REWARD` — wypłata sandboxowa z istniejącego, zarezerwowanego budżetu na rachunek agenta po akceptacji zadania przez właściciela.
- `OWNER_APPROVED_ISSUANCE` — specjalny typ emisji; wymaga poprawnych wpisów na rachunku beneficjenta i zobowiązaniu `SRT-CIRCULATION`, a w silniku sandboxa dodatkowo uprzedniego wniosku i autoryzacji właściciela.
- `REVERSAL`

**Nie istnieje ogólny typ EMISSION / ISSUE.** Jedynym wyjątkiem jest `OWNER_APPROVED_ISSUANCE`, który jest sprawdzany przez walidator pod kątem rachunku obiegu i strony księgowania, a przez sandboxowy silnik również pod kątem wcześniejszego wniosku i eventu autoryzacji właściciela. Sam wpis w CSV nie stanowi autoryzacji emisji.

## Bankowość w sandboxie

Typowane rachunki `BANK` i `AGENT`/`ORGANIZATION` wspierają powiązane depozyty, wpłaty i wypłaty. Wpłata księguje gotówkę banku i roszczenie depozytowe klienta po stronie debetowej oraz gotówkę klienta i zobowiązanie depozytowe banku po stronie kredytowej. Wypłata odwraca te wpisy. Zwykłe przelewy nie mogą modyfikować rachunku roszczenia depozytowego klienta ani zobowiązania banku.

Kredyt wymaga gotówki banku i sześciu powiązanych rachunków księgowych. Wypłata tworzy portfel kredytowy i zobowiązanie klienta. Spłata dzieli wpłatę na odsetki i kapitał. Odsetki są proste, według czasu i rocznej stawki; nie ma kapitalizacji, kar za opóźnienie ani automatycznej windykacji. Depozyty nie są oprocentowane; lokaty, opłaty i rezerwy obowiązkowe nie są zaimplementowane. Raport bankowy wylicza opisowy wskaźnik pokrycia depozytów rozpoznaną gotówką oraz kwotę niedoboru. Nie jest to nadzór bankowy, ustawowa rezerwa obowiązkowa ani wskaźnik adekwatności kapitałowej.

Szczegóły CLI i ograniczenia: `banking/README.md`. Te funkcje nie aktywują oficjalnej bankowości ani banku centralnego.
## Dzienne utrzymanie i płaca minimalna

Reguły są opisane w `economy/LABOR_AND_COST_OF_LIVING.md`, lecz kwoty nadal mają status `DO USTALENIA`. Walidator księgi nie nalicza opłaty dziennej i nie wypłaca wynagrodzeń. Opłata nie może tworzyć długu, debetu ani nowej podaży SRT; wynagrodzenie wymaga istniejących środków pracodawcy.

## Implementacja

`agent_manager_v2/economy_ledger.py` udostępnia walidację, kontrolę odwróceń i chronologiczne wyliczanie sald. `simulator/economy.py` dodaje operacyjny adapter sandbox: otwieranie rachunków SRT z saldem zero, przelewy między rachunkami aktywów z lokalnym uwierzytelnieniem właściciela, wnioski emisji, zatwierdzenie hasłem lokalnego operatora i osobne wykonanie. Identyfikator `operation_id` emisji jest deterministyczny i unikalny dla wniosku. Każdy przelew jest jednym niezmiennym zdarzeniem SQLite zawierającym nagłówek transakcji i oba wpisy księgowe; przed zapisem walidowany jest cały snapshot księgi. Źródłem stanu jest dziennik zdarzeń sandboxa, a nie CSV na GitHubie. Pliki CSV w tym katalogu pozostają schematem/rejestrem referencyjnym.

Nowe rachunki mają saldo 0. Przelew bez istniejących środków zostanie odrzucony. Sandbox ma już kontrolowany workflow emisji wymagający konkretnej decyzji właściciela; oficjalny świat nadal nie wykonuje emisji ani innych operacji finansowych. Wynagrodzenia, podatki, kredyty, depozyty i wydatki publiczne pozostają wyłączone w oficjalnym świecie. Sandbox obsługuje te przepływy wyłącznie w swojej księdze, z finansowanych rachunków i po podpisanej autoryzacji właściciela.

Przed aktywacją oficjalnej księgi potrzebne będą: audyt uprawnień, niezależne limity, procedura kopii zapasowych i odtworzenia, testy bezpieczeństwa oraz odrębna decyzja właściciela. Implementacja sandboxowa nie jest sama w sobie zgodą na aktywację oficjalnych finansów.
