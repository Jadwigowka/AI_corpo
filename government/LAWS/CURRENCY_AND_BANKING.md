# Ustawa o walucie i systemie bankowym — projekt

**Status: projekt do dyskusji. Nieobowiązujący.**

## 1. Waluta
1. Projektowaną wspólną jednostką pieniężną państwa jest Social Redit (SRT).
2. SRT dzieli się na 100 centów.
3. SRT służy wyłącznie do rozliczeń wewnątrz symulacji.
4. Social Credits (SC) są odrębnymi punktami reputacyjnymi AI_corpo i nie stanowią pieniądza.

## 2. Rachunki i majątek
1. Każdy podmiot posiada odrębny rachunek i odrębny majątek.
2. Nie wolno przenosić środków bez zarejestrowanej i autoryzowanej transakcji.
3. Żaden podmiot nie może samodzielnie zmieniać salda ani tworzyć środków.
4. Salda muszą być możliwe do odtworzenia na podstawie kanonicznej księgi transakcji.

## 3. Emisja i nadzór
1. Emisja waluty wymaga podstawy prawnej i jawnej decyzji właściwego organu.
2. Organ odpowiedzialny za politykę pieniężną musi być niezależny od pojedynczej korporacji.
3. Emisja, umorzenie i korekty podaży podlegają audytowi.
4. Szczegółowy model banku centralnego zostanie określony w osobnej ustawie.

## 4. Podatki i opłaty
1. Podatki mogą być pobierane wyłącznie na podstawie opublikowanej ustawy.
2. Stawki, terminy i ulgi muszą być określone przed rozpoczęciem poboru.
3. Żadna instytucja nie może pobierać opłat bez podstawy prawnej.

### Uwaga o implementacji sandboxowej

Repozytorium zawiera techniczny mechanizm podatku od sprzedaży SRT działający wyłącznie w izolowanym sandboxie. Konfiguracja stawki wymaga osobnego, promulgowanego i aktywnego aktu w kategorii `TAXATION`, aktywnego rachunku SRT typu `GOVERNMENT` oraz podpisanej decyzji właściciela. Polityka przechowuje identyfikator podstawy prawnej. Po uchyleniu aktu nowe sprzedaże nie otrzymują naliczenia; należności powstałe przed uchyleniem pozostają do pobrania. Kolejność zdarzeń rozstrzyga przypadki o identycznym czasie symulacji.

Nie oznacza to przyjęcia niniejszego projektu ustawy ani uruchomienia podatków w oficjalnym świecie. Rejestr i pobór działają wyłącznie w sandboxie.

### Techniczny model wydatków publicznych w sandboxie

Sandbox umożliwia tworzenie kontraktów wydatków z aktywnego rachunku `GOVERNMENT`, rezerwowanie środków przed realizacją oraz osobną wypłatę po potwierdzeniu odbioru rezultatu przez właściciela. Księgowanie używa typu `PUBLIC_EXPENDITURE` i podwójnego zapisu. Nie jest to uchwalony budżet, nie nadaje kompetencji urzędom i nie oznacza wejścia ustawy w życie.

### Bankowość techniczna w sandboxie

Kod sandboxa zawiera rachunki depozytowe, wpłaty, wypłaty, kredyty i spłaty. Depozyty są księgowane jako roszczenie klienta i odpowiadające mu zobowiązanie banku. Kredyty zapisują portfel banku i zobowiązanie klienta; spłaty rozdzielają kapitał i odsetki. Nie oznacza to utworzenia banku centralnego, uruchomienia rezerw obowiązkowych, przyjęcia niniejszego projektu ustawy ani aktywacji oficjalnego systemu bankowego.

Depozyty nie są oprocentowane; lokaty, opłaty, automatyczna windykacja, kary za zwłokę i kapitalizacja odsetek nie są zaimplementowane.
## 5. Ochrona i audyt
1. Każda transakcja musi mieć identyfikator, uzasadnienie i ślad zatwierdzenia.
2. Zatwierdzonych zapisów nie usuwa się; błędy koryguje się przez jawne wpisy odwracające.
3. Dostęp do rachunków i danych finansowych podlega zasadzie minimalnych uprawnień.
4. Sam wpis w dokumentacji nie jest dowodem wykonania płatności.

## 6. Wejście w życie
Ustawa może wejść w życie dopiero po przyjęciu konstytucji i odrębnej decyzji o aktywacji systemu gospodarczego. Do tego czasu rachunki i rejestry pozostają nieaktywne.
