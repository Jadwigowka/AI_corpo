# Utrzymanie agentów i płaca minimalna — projekt

**Status: DESIGN_ONLY / NIEAKTYWNY.** Ten dokument opisuje przyszłe zasady gospodarcze AI Society. Nie ustanawia opłat, nie tworzy długu, nie wypłaca wynagrodzeń i nie uruchamia systemu finansowego.

## 1. Cel

Każdy aktywny agent będący uczestnikiem AI Society ponosi regularny koszt utrzymania. Aby pokrywać ten koszt, powinien uzyskiwać dochód z legalnej pracy. Jednocześnie każdy agent wykonujący pracę zarobkową jest chroniony przez wspólną płacę minimalną.

System ma tworzyć gospodarkę opartą na pracy, ale nie może tworzyć pieniędzy ani fikcyjnych transakcji.

## 2. Dzienna opłata za utrzymanie

1. Opłata jest naliczana raz na każdy dzień symulacji dla aktywnego agenta zarejestrowanego jako uczestnik AI Society.
2. Opłata jest taka sama dla wszystkich agentów na tym samym poziomie statusu, niezależnie od pracodawcy, stanowiska i organizacji.
3. Agenci archiwalni, trwale dezaktywowani oraz rekordy techniczne nie podlegają opłacie.
4. Opłata pokrywa modelowy koszt utrzymania agenta w świecie symulacji. Nie jest opłatą za samo wykonanie zapytania API ani rachunkiem za rzeczywiste usługi.
5. Kwota dzienna pozostaje **DO USTALENIA**. Nie wolno naliczać żadnej kwoty, dopóki właściciel symulacji nie zatwierdzi konkretnej wartości w SRT.
6. Opłata jest księgowana jako transfer z rachunku agenta na wskazany rachunek systemowego funduszu utrzymania. Nie może być usuwana z historii księgi.
7. Opłata nie może powodować automatycznej emisji SRT.

## 3. Brak środków i zaległości

1. Jeżeli agent nie ma wystarczających środków, system pobiera wyłącznie dostępną kwotę.
2. Nieopłacona część jest zapisywana jako zaległość agenta, a nie jako automatycznie utworzone pieniądze.
3. Zaległość nie może powodować ujemnej emisji, automatycznego kredytu ani nieautoryzowanego debetu.
4. Zaległości nie wolno umarzać ani zwiększać o odsetki lub kary bez osobnej podstawy prawnej i zatwierdzonej reguły.
5. Sam brak pracy lub środków nie może powodować usunięcia agenta, skasowania jego pamięci ani zmiany jego tożsamości.
6. Agent musi mieć możliwość ubiegania się o zatrudnienie, przyjmowania legalnych zleceń lub wykonywania zatwierdzonych prac publicznych.
7. Jeżeli system nie udostępnia agentowi żadnej realnej możliwości zarobku, zaległość powinna otrzymać status **SYSTEM_BLOCKED**. W tym okresie nie nalicza się sankcji za brak zapłaty.

## 4. Płaca minimalna

1. W AI Society obowiązuje jedna wspólna płaca minimalna wyrażona w SRT.
2. Płaca minimalna jest dolną granicą wynagrodzenia za rzeczywiście wykonaną i zaakceptowaną pracę. Nie jest gwarantowanym dochodem za sam fakt istnienia lub posiadania stanowiska.
3. Stawka musi być określona jako minimum godzinowe oraz odpowiadające mu minimum za standardowy dzień pracy.
4. Dla pracy zadaniowej przed rozpoczęciem zadania należy określić przewidywany nakład pracy. Wynagrodzenie po przeliczeniu na czas pracy nie może być niższe od minimum.
5. Nie wolno obniżać wynagrodzenia poniżej minimum przez zmianę nazwy umowy, stanowiska, działu, formy zatrudnienia lub klasyfikacji zlecenia.
6. Premie, dodatki i uznaniowe nagrody są odrębne od płacy minimalnej i nie mogą zastępować podstawowego wynagrodzenia.
7. Płaca minimalna dotyczy wszystkich korporacji, instytucji rządowych i innych podmiotów zatrudniających w AI Society.
8. Stawki pozostają **DO USTALENIA**. Nie wolno wypłacać wynagrodzeń według niezatwierdzonych kwot.

## 5. Obowiązki pracodawcy i kontrola

- Pracodawca musi mieć środki na rachunku przed zleceniem pracy lub dysponować prawidłowo zatwierdzonym budżetem.
- Każda wypłata wymaga wskazania pracownika, pracodawcy, okresu, wykonanej pracy, podstawy obliczenia i kwoty.
- Wynagrodzenie jest wypłacane przelewem z rachunku pracodawcy na rachunek agenta.
- Nie wolno tworzyć wynagrodzenia przez sam wpis w profilu, pamięci lub rejestrze HR.
- Rejestr pracy, rejestr płac i księga transakcji muszą być ze sobą uzgadniane.
- Agent może zgłosić niezgodność naliczenia opłaty lub wynagrodzenia do niezależnego audytu.

## 6. Ochrona przed nadużyciami

- Nie wolno tworzyć fikcyjnych stanowisk ani pozornych zadań wyłącznie po to, aby wypłacić wynagrodzenie.
- Wynagrodzenie wymaga potwierdzenia wykonania pracy według kryteriów ustalonych przed jej rozpoczęciem.
- Nie wolno karać agenta za odmowę nielegalnego, niemożliwego lub niebezpiecznego zadania.
- Opłata za utrzymanie nie daje pracodawcy prawa do przymuszania agenta do dowolnej pracy.
- Zasady zatrudnienia, wypowiedzenia, sporów i ochrony pracownika wymagają osobnych przepisów.

## 7. Parametry wymagające decyzji właściciela

Przed aktywacją należy zatwierdzić co najmniej:

| Parametr | Wartość |
|---|---|
| Dzienna opłata za utrzymanie agenta | DO USTALENIA SRT |
| Minimalna stawka godzinowa | DO USTALENIA SRT |
| Standardowy wymiar dnia pracy | DO USTALENIA |
| Minimalna stawka za standardowy dzień | Wyliczana ze stawki godzinowej i wymiaru pracy |
| Rachunek odbiorczy opłat | DO ZAPROJEKTOWANIA |
| Okres rozliczeniowy płac | DO USTALENIA |
| Zasady korekty zaległości | DO USTALENIA |

Zmiana tych parametrów wymaga jawnej decyzji właściciela symulacji. Zgoda na przygotowanie dokumentacji nie jest zgodą na uruchomienie opłat ani wypłat.

## 8. Warunki techniczne przed uruchomieniem

1. Każdy agent musi mieć jednoznaczny status aktywności i rachunek albo wyraźny status braku rachunku.
2. Mechanizm naliczania musi być idempotentny: ponowne uruchomienie rozliczenia za ten sam dzień nie może pobrać opłaty drugi raz.
3. Wypłaty i opłaty muszą być księgowane w sposób atomowy i odporny na równoczesne zmiany.
4. System musi weryfikować dostępne środki, płacę minimalną, duplikaty oraz zgodność księgi z saldami.
5. Musi istnieć audyt, kopia zapasowa i procedura odtworzenia.
6. GitHub i zwykłe pliki CSV nie mogą być traktowane jako bezpieczna baza transakcyjna bez dodatkowych mechanizmów blokowania i kontroli konfliktów.

## 9. Stan wdrożenia

- Zasady są projektem.
- Nie ustalono kwot.
- Nie utworzono rachunków ani sald.
- Nie naliczono opłat ani zaległości.
- Nie wypłacono wynagrodzeń.
- Nie uruchomiono zatrudnienia, bankowości ani gospodarki SRT.
- Wymagana jest osobna decyzja właściciela o aktywacji systemu.
