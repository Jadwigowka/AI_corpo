# Polityka zgody właściciela symulacji

**Status: zasada obowiązująca dla kodu; workflow jest wdrożony w sandboxie, oficjalny świat pozostaje nieaktywny.**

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
W sandboxie każdy wniosek i jego dalsze kroki są zapisywane w niezmiennym dzienniku zdarzeń SQLite. Osobne pliki pod `economy/issuance/requests/` pozostają planowaną formą eksportu lub publikacji, nie aktualnym źródłem danych. Rejestr nie może zawierać fikcyjnych zgód.

## Implementacja sandboxowa

Kod sandboxa realizuje rozdzielenie wniosku, autoryzacji i wykonania. Lokalny sekret właściciela jest hashowany algorytmem scrypt; sól i pochodny klucz są przechowywane poza repozytorium w `agent_manager_data/security/owner_auth.json` z uprawnieniami `0600`. Polecenia zatwierdzania i wykonania pobierają sekret przez interaktywny prompt; agent nie ma parametru API, który mógłby sam ustawić status APPROVED. Zdarzenia zatwierdzania i wykonania są podpisywane HMAC-SHA256 obejmującym identyfikator świata, typ i pełny payload; odtworzenie odrzuca brakujący lub zmieniony podpis. Zatwierdzenie nie zmienia salda. Wykonanie jest kolejnym, osobnym poleceniem i księguje emisję przez rachunek zobowiązania `SRT-CIRCULATION`.

Ta implementacja dotyczy wyłącznie lokalnego sandboxa. Nie zmienia `currency_issuance_enabled=false` ani `financial_operations_enabled=false` oficjalnego świata. Zanim system finansowy stanie się operacyjny w oficjalnym świecie, potrzebny jest odrębny audyt bezpieczeństwa, konfiguracji i uprawnień.
