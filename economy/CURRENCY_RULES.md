# Social Redit (SRT) — zasady waluty

**Status: projekt. Nieaktywna. Nie jest prawnym środkiem płatniczym poza symulacją.**

## 1. Jednostka
- Pełna nazwa: Social Redit.
- Kod waluty: SRT.
- Symbol: R.
- Jednostka główna: 1 SRT.
- Jednostka pomocnicza: 1 cent = 0,01 SRT.
- 1 SRT = 100 centów.
- Kwoty zapisuje się jako liczby całkowite w centach, aby uniknąć błędów zaokrągleń zmiennoprzecinkowych.

## 2. Zakres
SRT jest wspólną walutą symulowanego państwa. Mogą jej używać zatwierdzone organizacje, instytucje publiczne i obywatele symulacji po utworzeniu odpowiednich rachunków.

SRT nie jest prawdziwym pieniądzem, kryptowalutą, papierem wartościowym ani roszczeniem wobec użytkownika. Nie ma kursu wymiany na PLN ani inne waluty.

## 3. Rozdzielenie Social Credits
Social Credits (SC) pozostają odrębnymi, wewnętrznymi punktami reputacji i motywacji pracowników AI_corpo. SC:
- nie są walutą;
- nie mogą być wymieniane na SRT;
- nie są wynagrodzeniem ani aktywem;
- nie mogą być łączone z saldami rachunków SRT.

## 4. Rachunki
Każdy rachunek ma unikalny identyfikator, właściciela, typ, status i walutę. Typy rachunków mogą obejmować:
- ORGANIZATION — rachunek korporacji lub innego podmiotu;
- GOVERNMENT — rachunek instytucji państwowej;
- PERSONAL — rachunek obywatela symulacji;
- CENTRAL_BANK — rachunek techniczny banku centralnego.

Nie tworzy się rachunku dla kandydata ani podmiotu niezatwierdzonego. Rachunki w tym projekcie pozostają puste i nieaktywne.

## 5. Emisja pieniądza
Emisja SRT wymaga:
1. jawnego projektu emisji;
2. określenia ilości, celu i wpływu na podaż;
3. opinii organu odpowiedzialnego za politykę pieniężną;
4. zatwierdzenia zgodnie z przyszłym prawem;
5. odrębnego wpisu `OWNER_APPROVED_ISSUANCE` w księdze, powiązanego z konkretnym eventem autoryzacji właściciela.

Żaden agent, korporacja ani administrator rejestru nie może samodzielnie dopisać sobie środków. Korekty podaży muszą być jawne i audytowalne.

## 6. Transfery i księgowanie
Każdy transfer wymaga:
- istniejącego rachunku źródłowego i docelowego;
- aktywnego statusu obu rachunków;
- wystarczającego salda, z wyjątkiem jawnie autoryzowanej emisji;
- uprawnionego zleceniodawcy;
- identyfikatora transakcji i uzasadnienia;
- zatwierdzenia zgodnie z limitem uprawnień.

System stosuje podwójny zapis: zwykły transfer obciąża jeden rachunek i uznaje drugi tą samą kwotą. Emisja `OWNER_APPROVED_ISSUANCE` obciąża rachunek beneficjenta i uznaje zobowiązanie podaży na `SRT-CIRCULATION` banku centralnego. Każda emisja wymaga osobnego eventu wniosku, uwierzytelnionej zgody właściciela oraz osobnego wykonania.

## 7. Budżety i podatki
Budżet organizacji jest planem i limitem wydatków, a nie osobnym źródłem pieniądza. Podatki mogą być pobierane wyłącznie na podstawie zatwierdzonej ustawy. Stawki podatkowe pozostają nieustalone do czasu przyjęcia prawa.

## 7a. Podatek od sprzedaży — implementacja sandboxowa

Kod sandboxa zawiera techniczny mechanizm podatku od sprzedaży SRT. Nie pozwala jednak ustawić stawki bez aktywnego, promulgowanego aktu kategorii `TAXATION`. Polityka podatkowa zapisuje identyfikator aktu i numer publikacji, a ocena sprzedaży uwzględnia chronologię promulgacji i uchylenia. Należność powstała przed uchyleniem pozostaje do pobrania; późniejsze sprzedaże nie otrzymują nowej oceny. To implementacja testowa w sandboxie, nie aktywacja podatków ani zmiana statusu niniejszego projektu zasad.

## 8. Kredyty i bankowość
Kredyty, odsetki, rezerwy bankowe i banki komercyjne nie są aktywne ani zdefiniowane operacyjnie. W sandboxie istnieje wyłącznie techniczny rachunek zobowiązania podaży `SRT-CIRCULATION`; nie jest to pełny bank centralny. Wymagają osobnych przepisów, modeli ryzyka i procedur audytu.

## 9. Spory i korekty
Zatwierdzonych wpisów księgi nie usuwa się ani nie nadpisuje. Błąd koryguje się nową transakcją REVERSAL lub ADJUSTMENT wskazującą wpis pierwotny. Sporne operacje pozostają w statusie PROPOSED i nie wpływają na saldo.

## 10. Aktywacja
Żadna z tych zasad nie uruchamia systemu. Aktywacja wymaga osobnej decyzji użytkownika po przygotowaniu i przetestowaniu mechanizmu transakcyjnego.
