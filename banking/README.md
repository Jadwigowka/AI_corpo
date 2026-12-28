# Banking — bankowość

**Status: DESIGN_ONLY / INACTIVE.**

## Docelowe elementy
- bank centralny;
- banki komercyjne;
- rachunki i usługi płatnicze;
- kredyty i harmonogramy spłat;
- rezerwy i polityka pieniężna;
- raporty ryzyka i audyt.

## Granice kompetencji
Bank centralny nie może emitować SRT bez uprzedniej, wyraźnej i konkretnej zgody właściciela symulacji. Żaden organ ani agent nie może jej zastąpić. Banki nie mogą tworzyć sald poza księgą.

## Warunki przed implementacją
Najpierw należy zaprojektować księgę podwójnego zapisu, idempotencję, blokady/wersjonowanie, kontrolę sald, audyt, kopie zapasowe i odtwarzanie. GitHub nie zapewnia transakcyjności ACID. Nie wykonywać żadnych operacji bankowych w obecnym stanie.