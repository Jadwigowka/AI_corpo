# Polityka zgody właściciela symulacji

**Status: obowiązkowa zasada projektowa; system pozostaje nieaktywny do wdrożenia i zatwierdzenia.**

## Zasada nadrzędna
Każda emisja Social Redit (SRT) wymaga uprzedniej, wyraźnej i konkretnej zgody właściciela symulacji — użytkownika.

## Co jest emisją
Zasadę stosuje się do:
- utworzenia nowych SRT;
- zwiększenia podaży przez dopisanie środków na rachunku;
- emisji na rachunek państwa, banku centralnego, korporacji lub osoby;
- emisji awaryjnej lub korekty, która faktycznie zwiększa podaż;
- operacji nazwanej inaczej, jeżeli jej skutkiem jest zwiększenie podaży SRT.

Nie jest emisją transfer istniejących środków między rachunkami, o ile nie zwiększa podaży.

## Wniosek
Wniosek musi zawierać:
- unikalny identyfikator;
- wnioskodawcę i organizację;
- kwotę w SRT i centach;
- cel i uzasadnienie;
- odbiorcę emisji;
- przewidywany wpływ na podaż i gospodarkę;
- ryzyka i alternatywy;
- proponowany termin;
- odniesienie do podstawy prawnej.

## Autoryzacja
1. Wniosek pozostaje PROPOSED do czasu otrzymania zgody.
2. Zgoda musi być udzielona przez właściciela symulacji w sposób jednoznaczny i odnosić się do konkretnego wniosku.
3. Agent nie może udzielić zgody w imieniu właściciela, nawet jeśli pełni funkcję głowy państwa, ministra finansów, prezesa banku centralnego lub administratora.
4. Zgoda na określoną kwotę nie obejmuje kwoty wyższej ani kolejnych emisji.
5. Nie wolno interpretować ciszy, braku sprzeciwu, ogólnej wypowiedzi ani zgody na przygotowanie projektu jako zgody na emisję.
6. Zmiana kwoty, celu, odbiorcy lub istotnych warunków wymaga ponownej zgody.

## Wykonanie i audyt
1. Po zgodzie wniosek otrzymuje status APPROVED, ale środki nadal nie są dostępne.
2. Wykonanie musi być osobnym krokiem przez kontrolowany mechanizm, po ponownej walidacji.
3. Po wykonaniu zapisuje się status EXECUTED, identyfikator operacji, czas, kwotę i potwierdzenie księgowania.
4. Nieudana operacja pozostaje niewykonana; nie wolno raportować jej jako emisji.
5. Wniosek odrzucony lub anulowany nie może zostać wykonany.
6. Każda próba obejścia tej procedury jest naruszeniem zasad systemu.

## Rozdzielenie uprawnień
- Agent może przygotować analizę i wniosek.
- Organ państwowy może wydać opinię lub rekomendację.
- Właściciel symulacji jako jedyny może wyrazić wymaganą zgodę na emisję.
- Mechanizm finansowy może wykonać wyłącznie dokładnie zatwierdzony wniosek.
- Audyt może sprawdzić zgodność i potwierdzenie wykonania, ale nie może zatwierdzić emisji.

## Rejestr
Każdy wniosek powinien być zapisany w osobnym pliku pod `economy/issuance/requests/` i wskazany w księdze. Rejestr nie może zawierać fikcyjnych zgód.
