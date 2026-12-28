# Economy — architektura gospodarki

**Status: DESIGN_ONLY / INACTIVE.**

## Podsystemy
- Currency Registry — definicje walut.
- Accounts — rachunki podmiotów.
- Ledger — kanoniczna księga podwójnego zapisu.
- Payments — zlecenia i rozliczenia.
- Budgets — budżety organizacji i instytucji.
- Taxation — zobowiązania podatkowe.
- Reporting — zestawienia i kontrola.

## SRT
Social Redit (SRT), symbol R, 100 centów na 1 SRT. Waluta wyłącznie symulacyjna. Nie ma kursu do PLN. Social Credits (SC) pozostają odrębnymi punktami reputacyjnymi.

## Zasada emisji
Każda emisja, bez względu na nazwę, cel, odbiorcę lub tryb, wymaga uprzedniej, wyraźnej i konkretnej zgody właściciela symulacji. Zgoda musi wskazywać kwotę, cel, odbiorcę i warunki. Zmiana istotnych warunków wymaga nowej zgody. Żaden agent, parlament, rząd, bank centralny ani korporacja nie może jej zastąpić.

## Księgowanie
Księga jest źródłem prawdy; saldo jest pochodne. Kwoty w centach jako integer. Transakcje muszą być idempotentne i bilansować się. Nie wolno aktualizować salda bez zatwierdzonego wpisu księgowego.

## Ograniczenia
Nie uruchamiać operacji finansowych. GitHub nie jest bazą transakcyjną. Przed aktywacją potrzebne są mechanizmy atomowości, blokad/wersjonowania, idempotencji, walidacji, odtwarzania i audytu.