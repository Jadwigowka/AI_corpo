# Government

**Status: SANDBOX_CABINET_AND_DISMISSAL_ENGINE_IMPLEMENTED / NO OFFICIAL GOVERNMENT.** Silnik obsługuje tworzenie gabinetu z wybranych posłów, wotum zaufania, wotum nieufności i propozycję następcy. Wdrożenie mechaniki nie tworzy ani nie obsadza oficjalnego rządu.

Rząd jest wspólną instytucją państwa symulacji. Nie jest częścią żadnej korporacji.

## Dokumenty
- `CONSTITUTION.md` — projekt konstytucji.
- `LAWS/BASIC_LAWS.md` — podstawowe prawo.
- Przyszłe katalogi: parlament, rząd, ministerstwa, sądy i rejestry.

## Powiązanie z polityką i parlamentem

W sandboxie działają silniki partii, wyborów i parlamentu opisane w `politics/README.md`. Skład parlamentu wynika z certyfikowanych mandatów; wybrani przedstawiciele mogą zgłaszać projekty i głosować nad nimi. Wynik `PASSED` jest uchwałą sandboxową i nie publikuje automatycznie ustawy.

Działa także techniczny rejestr aktów prawnych: tylko projekt z certyfikowanym wynikiem `PASSED` może zostać osobno promulgowany przez właściciela, z numerem publikacji i datą wejścia w życie. Status aktu jest odtwarzany jako `SCHEDULED`, `ACTIVE` lub `REPEALED`. Szczegóły znajdują się w `politics/README.md` oraz `simulator/README.md`.

**Granica:** wszystkie te funkcje działają wyłącznie w izolowanym sandboxie. Konstytucja i pliki ustaw w `government/LAWS/` pozostają projektami, rząd i ministerstwa nie są obsadzone, a rejestr praw nie stosuje automatycznie skutków ustaw do podatków, budżetu, firm ani agentów. Żaden akt nie uzyskuje mocy poza sandboxem.

## Rząd i wotum zaufania — działający silnik sandboxa

Po utworzeniu parlamentu i wydaniu jednorazowych tokenów poselskich właściciel może zaproponować gabinet. Premier i ministrowie muszą być wybranymi członkami tego parlamentu; portfolio nie może się powtarzać, a jedna osoba nie może zajmować dwóch stanowisk. Skład partii koalicyjnych jest wyliczany z mandatów członków gabinetu.

```bash
python -m simulator --sandbox-government-propose GOV-001 PARLIAMENT-001 MEMBER-PM '[{"portfolio":"FINANCE","member_id":"MEMBER-2"},{"portfolio":"JUSTICE","member_id":"MEMBER-3"}]' CABINET-APPROVAL-001
python -m simulator --sandbox-government-open-confidence-vote GOV-001 2026-01-02T00:00:00Z 2026-01-03T00:00:00Z 5000 5001
python -m simulator --sandbox-government-cast-confidence-vote GOV-001 FOR
python -m simulator --sandbox-step-days 1
python -m simulator --sandbox-government-close-confidence-vote GOV-001
python -m simulator --sandbox-government-certify-confidence-vote GOV-001
python -m simulator --sandbox-government GOV-001
python -m simulator --sandbox-government-report
```

Każda decyzja administracyjna wymaga lokalnego sekretu właściciela. Głosuje się tokenem członka parlamentu, pobieranym ukrytym promptem. Mandat i lista tokenów pochodzą z certyfikowanego parlamentu. Gabinet uzyskuje status `ACTIVE` dopiero po osobnej certyfikacji większości i kworum; w przeciwnym razie jest `REJECTED`.

Wotum nieufności jest osobnym głosowaniem parlamentarnym. Wymaga tokenu każdego głosującego posła, kworum, większości, zamknięcia po terminie i certyfikacji właściciela. Przyjęty wynik zapisuje status `DISMISSED`; odrzucony pozostawia rząd `ACTIVE`. Po dymisji można złożyć propozycję nowego gabinetu w ramach tej samej kadencji.

```bash
python -m simulator --sandbox-government-open-no-confidence-vote GOV-001 MOTION-001 2026-01-03T00:00:00Z 2026-01-04T00:00:00Z 5000 5001
python -m simulator --sandbox-government-cast-no-confidence-vote GOV-001 MOTION-001 FOR
python -m simulator --sandbox-step-days 1
python -m simulator --sandbox-government-close-no-confidence-vote GOV-001 MOTION-001
python -m simulator --sandbox-government-certify-no-confidence-vote GOV-001 MOTION-001
python -m simulator --sandbox-government GOV-001
```

**Granice:** jest to wyłącznie rejestr gabinetu sandboxowego. Nie obsadza on agentów na stanowiskach, nie tworzy ministerialnych rejestrów spraw, nie wykonuje decyzji politycznych i nie nadaje ministrom uprawnień finansowych. Wydatki publiczne nadal wymagają osobnej podstawy prawnej, podpisu właściciela i istniejącego budżetu. Nie ma jeszcze procedury formalnego powołania agentów do ministerstw, wykonywania decyzji administracyjnych ani wotum nieufności inicjowanego przez samych parlamentarzystów bez zgody właściciela na utworzenie głosowania.
## Ograniczenie
Żadne stanowisko rządowe nie jest obecnie obsadzone. Nie tworzyć agentów ani nie podejmować działań w imieniu rządu bez osobnej decyzji użytkownika.
## Techniczny budżet sandboxowy

Silnik gospodarczy ma techniczny mechanizm rachunków `GOVERNMENT`, rezerwowania kontraktów wydatków publicznych i podpisanych wypłat po potwierdzeniu odbioru usługi. Jest to mechanika testowa w odizolowanym sandboxie — nie oznacza obsadzenia rządu, przyjęcia budżetu, aktywacji ministerstw ani uruchomienia oficjalnych operacji.

Wydatki mogą być dokonywane wyłącznie z wcześniej zasilonego rachunku SRT `GOVERNMENT`. Kontrakty rezerwują kwotę przed realizacją; pobór wymaga późniejszego, osobnego potwierdzenia właściciela. Opis CLI znajduje się w `economy/README.md`.
