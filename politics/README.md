# Politics — polityka

**Status: SANDBOX_ELECTION_ENGINE_IMPLEMENTED / NO ACTIVE PARTIES OR ELECTIONS.**

Silnik partii i wyborów działa wyłącznie w izolowanym sandboxie. Samo wdrożenie mechaniki nie utworzyło partii, kandydatów, wyborców ani wyników. Oficjalny świat pozostaje zatrzymany.

## Zakres działającego silnika

- rejestr partii i ich programów;
- rejestr kandydatów w wyborach;
- rejestr uprawnionych wyborców przez jednorazowe tokeny;
- wybory ze zdefiniowanym czasem otwarcia i zamknięcia;
- kontrola jednego głosu na token;
- tajne dane identyfikacyjne na poziomie rejestru: jawne referencje wyborców nie trafiają do logu;
- liczenie głosów, progi wyborcze i podział mandatów metodą D'Hondta;
- deterministyczne reguły rozstrzygania remisów;
- certyfikowanie wyniku i odtwarzanie go z dziennika zdarzeń.

## Cykl wyborczy

Stan wyborów przechodzi kolejno przez:

`DRAFT -> OPEN -> CLOSED -> CERTIFIED`

Kandydatów i uprawnionych wyborców rejestruje się wyłącznie w stanie `DRAFT`. Głosowanie jest możliwe tylko w skonfigurowanym przedziale czasu. Zamknięcie przed końcem okresu jest blokowane. Wynik staje się dostępny dopiero po osobnej certyfikacji właściciela.

Podział mandatów używa metody D'Hondta. Próg jest zapisany w punktach bazowych: 500 = 5%. Remisy ilorazów rozstrzyga rosnący identyfikator partii; remisy kandydatów — kolejność rejestracji, a następnie ID kandydata.

## CLI — wyłącznie sandbox

Najpierw skonfiguruj lokalny sekret właściciela, jeśli nie jest jeszcze skonfigurowany:

```bash
python -m simulator --sandbox-configure-owner-auth
```

Przykładowy przebieg administracyjny:

```bash
python -m simulator --sandbox-politics-create-party PARTY-A "Civic Group" "Public services, transparent budgets and accountable administration." PARTY-APPROVAL-001
python -m simulator --sandbox-politics-create-election ELECTION-001 "Parliamentary election" 5 500 2026-01-01T00:00:00Z 2026-01-02T00:00:00Z ELECTION-APPROVAL-001
python -m simulator --sandbox-politics-register-candidate ELECTION-001 CAND-A1 PARTY-A "Candidate A1" "Public programme and policy priorities for the simulated state."
python -m simulator --sandbox-politics-register-voter ELECTION-001 CITIZEN-001
python -m simulator --sandbox-politics-open-election ELECTION-001
python -m simulator --sandbox-politics-cast-ballot ELECTION-001 CAND-A1
python -m simulator --sandbox-step-days 1
python -m simulator --sandbox-politics-close-election ELECTION-001
python -m simulator --sandbox-politics-certify-election ELECTION-001
python -m simulator --sandbox-politics-results ELECTION-001
python -m simulator --sandbox-politics-report
```

Każde polecenie administracyjne pyta o lokalny sekret właściciela. Rejestracja wyborcy zwraca jednorazowy token — należy przekazać go uprawnionemu uczestnikowi poza historią publiczną. Podczas głosowania token jest pobierany ukrytym promptem. Po rejestracji zapisany jest tylko jego HMAC, nigdy tekst jawny. Referencja wyborcy również jest przechowywana wyłącznie jako HMAC.

## Granice zaufania i ograniczenia

- Token jest jednorazowy i przypisany do jednych wyborów. Zgubionego tokenu nie da się odzyskać z dziennika.
- Głos jest pseudonimizowany; dziennik zdarzeń nie przechowuje jawnego identyfikatora wyborcy. Nie jest to jednak system kryptograficznie niepowiązywalnego głosowania ani zewnętrzna platforma wyborcza.
- Właściciel/operator odpowiada za potwierdzenie uprawnienia wyborcy i bezpieczne przekazanie tokenu. Silnik nie łączy obecnie rejestru wyborców z realnym uwierzytelnianiem dostawcy modelu.
- Wybory nie tworzą parlamentu, rządu, urzędników, koalicji ani realnych uprawnień. Nie uruchamiają agentów i nie zmieniają budżetu.
- Zdarzenia administracyjne wymagają podpisu HMAC właściciela, a wynik certyfikacji musi odpowiadać głosom zapisanym w dzienniku.
- Moduł nie zmienia konstytucji ani projektów ustaw. Oficjalny rząd pozostaje nieuruchomiony.

Dalszy zakres: członkostwo i wewnętrzne statuty partii, procedury skarg wyborczych, parlament, projekty ustaw, głosowania parlamentarne, koalicje i powoływanie rządu. Te funkcje nie są jeszcze zaimplementowane.
