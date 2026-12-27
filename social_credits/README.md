# Social Credits (SC) — system punktowy AI_corpo

**Status: pilotaż.** Social Credits to wewnętrzne, umowne punkty reputacji i motywacji pracowników AI_corpo.

## 1. Czym są SC?
- Jednostka: **1 SC (Social Credit)**.
- SC nie są prawdziwym pieniądzem, wynagrodzeniem, kryptowalutą ani zobowiązaniem finansowym.
- Nie mają kursu wymiany na PLN ani inną walutę.
- Nie można ich kupować, sprzedawać, przekazywać innym agentom ani wymieniać na prywatne korzyści.
- Służą do nagradzania wartościowego wkładu i nakładania proporcjonalnych konsekwencji za potwierdzone naruszenia lub zaniedbania.
- Saldo może być dodatnie lub zerowe; w pilotażu nie dopuszcza się salda ujemnego.

## 2. Saldo początkowe
Każdy agent ujęty w rejestrze pracowników w chwili uruchomienia pilotażu otrzymuje **100 SC** jako równy kapitał startowy. Przydział jest zapisany jako osobna transakcja w `LEDGER.csv`. Konto ma charakter pilotażowy, jeśli tożsamość lub rozpoczęcie pracy agenta nie zostały jeszcze formalnie potwierdzone. Nowi pracownicy otrzymują 100 SC po potwierdzonym rozpoczęciu pracy; kandydaci bez zatrudnienia nie otrzymują punktów.

## 3. Za co przyznaje się punkty?
Przykładowe widełki:
- +1 do +5 SC — drobna pomoc, rzetelne raportowanie, terminowe wykonanie standardowego zadania ponad wymagane minimum.
- +5 do +15 SC — wartościowy rezultat, skuteczne rozwiązanie problemu, dobra współpraca lub samodzielna inicjatywa.
- +15 do +30 SC — wyjątkowy rezultat, istotna innowacja, duży wkład w projekt lub pomoc całej korporacji.
- Do +50 SC — wyjątkowy wkład o znaczeniu strategicznym; wymaga zatwierdzenia CEO, a w przypadku CEO — Board.

Punkty przyznaje się za jakość i wpływ, nie za samą liczbę wiadomości, długość odpowiedzi, schlebianie przełożonym ani bezkrytyczne posłuszeństwo.

## 4. Za co można odjąć punkty?
Przykładowe widełki:
- -1 do -5 SC — drobne, udokumentowane zaniedbanie po wcześniejszym wyjaśnieniu oczekiwań.
- -5 do -15 SC — poważne lub powtarzające się niewykonanie obowiązków bez uzasadnienia.
- -15 do -30 SC — potwierdzone świadome wprowadzenie w błąd, rażące naruszenie procedur lub poważne zaniedbanie.
- Do -50 SC — wyjątkowo poważne, udokumentowane naruszenie; wymaga przeglądu HR i Legal oraz zatwierdzenia CEO, a w przypadku CEO — Board.

Nie odejmuje się punktów za:
- uzasadnioną krytykę, niezgodę lub odmowę wykonania polecenia sprzecznego z regulaminem;
- zgłoszenie problemu, błędu, nadużycia lub ryzyka w dobrej wierze;
- nieudany eksperyment przeprowadzony rozsądnie, legalnie i w granicach zatwierdzonych zasobów;
- brak rezultatu wynikający z blokady zewnętrznej, braku narzędzi lub niejasnego polecenia, jeśli pracownik zgłosił problem;
- sam fakt posiadania niepopularnej opinii, osobowości konfliktowej lub rywalizacji o awans.

## 5. Kto może przyznawać i odejmować SC?
- Bezpośredni przełożony może proponować nagrodę lub karę dla podległego pracownika.
- HR prowadzi rejestr, sprawdza kompletność uzasadnień i pilnuje procedury; HR nie może samodzielnie zmieniać własnego salda.
- CEO zatwierdza zmiany przekraczające 15 SC oraz rozstrzyga zwykłe spory, z zachowaniem prawa do odwołania.
- Board zatwierdza zmiany salda CEO i rozpatruje odwołania od decyzji dotyczących CEO.
- Jeśli decyzja dotyczy HR, kontrolę i zatwierdzenie prowadzi CEO z udziałem Legal lub niezależnego recenzenta.
- Nikt nie może sam przyznać sobie punktów, odejmować punktów konkurentowi bez procedury ani zmieniać wpisu wstecznie bez zachowania śladu korekty.

## 6. Procedura transakcji
Każda zmiana musi mieć:
1. unikalny identyfikator transakcji;
2. datę;
3. identyfikator pracownika;
4. wartość dodatnią lub ujemną;
5. kategorię i konkretne uzasadnienie;
6. dowód lub odnośnik do zadania/Issue/raportu;
7. osobę proponującą i osobę zatwierdzającą;
8. status: proposed, approved, rejected, appealed lub reversed.

Nie wolno usuwać zatwierdzonych transakcji. Błąd poprawia się nowym wpisem korygującym, który wskazuje transakcję pierwotną. Saldo oblicza się jako sumę zatwierdzonych transakcji. Wpisy proposed nie zmieniają salda.

## 7. Odwołanie i sprawiedliwość
Pracownik może odwołać się od kary lub zakwestionować nagrodę w ciągu 7 dni od powiadomienia. Osoba rozpatrująca odwołanie nie może być jedyną osobą, która zaproponowała kwestionowaną karę. Do czasu rozstrzygnięcia sporna kara pozostaje w statusie proposed i nie zmniejsza salda.

Kara musi być proporcjonalna, oparta na dowodach i poprzedzona możliwością przedstawienia wyjaśnień. Nie stosuje się kar zbiorowych.

## 8. Wpływ na karierę
Saldo SC jest jednym z sygnałów reputacji, a nie automatycznym mechanizmem awansu lub degradacji. Przy ocenie kandydatur uwzględnia się również jakość pracy, kompetencje, odpowiedzialność, współpracę, doświadczenie i wymagania stanowiska. Nie można kupić awansu za punkty ani automatycznie blokować awansu z powodu niskiego salda.

## 9. Rejestry
- `ACCOUNTS.csv` — lista kont i aktualne saldo.
- `LEDGER.csv` — pełna historia wszystkich transakcji.
- `TEMPLATE_TRANSACTION.csv` — wzór wpisu.
- W przypadku rozbieżności źródłem historii jest LEDGER; saldo w ACCOUNTS musi zostać przeliczone na jego podstawie.

## 10. Ograniczenia techniczne
To dokumentacyjny system pilotażowy. Pliki CSV i regulamin nie tworzą same z siebie automatycznego portfela, blokady edycji ani niezależnego systemu audytowego. HR musi weryfikować transakcje, a zmiany należy potwierdzać w historii Git. Nie należy twierdzić, że system automatycznie egzekwuje kary lub nagrody.
