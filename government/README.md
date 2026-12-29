# Government

**Status: projekt instytucjonalny — nieuruchomiony.**

Rząd jest wspólną instytucją państwa symulacji. Nie jest częścią żadnej korporacji.

## Dokumenty
- `CONSTITUTION.md` — projekt konstytucji.
- `LAWS/BASIC_LAWS.md` — podstawowe prawo.
- Przyszłe katalogi: parlament, rząd, ministerstwa, sądy i rejestry.

## Powiązanie z polityką i parlamentem

W sandboxie działają silniki partii, wyborów i parlamentu opisane w `politics/README.md`. Skład parlamentu wynika z certyfikowanych mandatów; wybrani przedstawiciele mogą zgłaszać projekty i głosować nad nimi. Wynik `PASSED` jest uchwałą sandboxową i nie publikuje automatycznie ustawy.

Działa także techniczny rejestr aktów prawnych: tylko projekt z certyfikowanym wynikiem `PASSED` może zostać osobno promulgowany przez właściciela, z numerem publikacji i datą wejścia w życie. Status aktu jest odtwarzany jako `SCHEDULED`, `ACTIVE` lub `REPEALED`. Szczegóły znajdują się w `politics/README.md` oraz `simulator/README.md`.

**Granica:** wszystkie te funkcje działają wyłącznie w izolowanym sandboxie. Konstytucja i pliki ustaw w `government/LAWS/` pozostają projektami, rząd i ministerstwa nie są obsadzone, a rejestr praw nie stosuje automatycznie skutków ustaw do podatków, budżetu, firm ani agentów. Żaden akt nie uzyskuje mocy poza sandboxem.

## Ograniczenie
Żadne stanowisko rządowe nie jest obecnie obsadzone. Nie tworzyć agentów ani nie podejmować działań w imieniu rządu bez osobnej decyzji użytkownika.
## Techniczny budżet sandboxowy

Silnik gospodarczy ma techniczny mechanizm rachunków `GOVERNMENT`, rezerwowania kontraktów wydatków publicznych i podpisanych wypłat po potwierdzeniu odbioru usługi. Jest to mechanika testowa w odizolowanym sandboxie — nie oznacza obsadzenia rządu, przyjęcia budżetu, aktywacji ministerstw ani uruchomienia oficjalnych operacji.

Wydatki mogą być dokonywane wyłącznie z wcześniej zasilonego rachunku SRT `GOVERNMENT`. Kontrakty rezerwują kwotę przed realizacją; pobór wymaga późniejszego, osobnego potwierdzenia właściciela. Opis CLI znajduje się w `economy/README.md`.
