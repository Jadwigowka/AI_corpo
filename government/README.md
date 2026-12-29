# Government

**Status: projekt instytucjonalny — nieuruchomiony.**

Rząd jest wspólną instytucją państwa symulacji. Nie jest częścią żadnej korporacji.

## Dokumenty
- `CONSTITUTION.md` — projekt konstytucji.
- `LAWS/BASIC_LAWS.md` — podstawowe prawo.
- Przyszłe katalogi: parlament, rząd, ministerstwa, sądy i rejestry.

## Powiązanie z polityką

Działa odrębny, sandboxowy silnik wyborczy opisany w `politics/README.md`. Potrafi rejestrować partie, kandydatów i jednorazowe tokeny wyborcze oraz liczyć i certyfikować wyniki. Nie tworzy jednak parlamentu, rządu ani żadnych urzędów. Konstytucja i ustawy nadal są projektami; silnik wyborczy nie nadaje wynikom mocy prawnej.

## Ograniczenie
Żadne stanowisko rządowe nie jest obecnie obsadzone. Nie tworzyć agentów ani nie podejmować działań w imieniu rządu bez osobnej decyzji użytkownika.
## Techniczny budżet sandboxowy

Silnik gospodarczy ma techniczny mechanizm rachunków `GOVERNMENT`, rezerwowania kontraktów wydatków publicznych i podpisanych wypłat po potwierdzeniu odbioru usługi. Jest to mechanika testowa w odizolowanym sandboxie — nie oznacza obsadzenia rządu, przyjęcia budżetu, aktywacji ministerstw ani uruchomienia oficjalnych operacji.

Wydatki mogą być dokonywane wyłącznie z wcześniej zasilonego rachunku SRT `GOVERNMENT`. Kontrakty rezerwują kwotę przed realizacją; pobór wymaga późniejszego, osobnego potwierdzenia właściciela. Opis CLI znajduje się w `economy/README.md`.
