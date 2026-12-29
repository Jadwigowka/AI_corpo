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

## Parlament i projekty ustaw — działający zakres sandboxa

Po certyfikacji wyborów można utworzyć parlament, którego skład jest pobierany wyłącznie z listy wybranych kandydatów. Nie można ręcznie dodać osoby bez mandatu. Kadencja ma określony początek i koniec, a każdy członek otrzymuje osobny jednorazowy token.

Członek parlamentu może zgłosić projekt ustawy. Głosowanie ma:
- jawny harmonogram otwarcia i zamknięcia;
- kworum wyrażone w punktach bazowych;
- wymagany odsetek głosów FOR wśród głosów FOR i AGAINST;
- opcję ABSTAIN, która liczy się do kworum, ale nie do mianownika większości;
- jedno głosowanie na członka i projekt.

Wynik może mieć status `PASSED`, `REJECTED` albo `REJECTED_NO_QUORUM`. Głos członka jest podpisany pośrednio przez jednorazowy token, a zdarzenie certyfikacji przez właściciela. Wynik jest odtwarzany z listy głosów.

CLI:
```bash
python -m simulator --sandbox-parliament-create PARLIAMENT_ID ELECTION_ID TERM_START TERM_END
python -m simulator --sandbox-parliament-register-member-token PARLIAMENT_ID MEMBER_ID
python -m simulator --sandbox-parliament-introduce-bill PARLIAMENT_ID BILL_ID TITLE CATEGORY BILL_TEXT
python -m simulator --sandbox-parliament-open-bill-vote BILL_ID OPENS_AT CLOSES_AT QUORUM_BPS PASSAGE_BPS
python -m simulator --sandbox-parliament-cast-bill-vote BILL_ID FOR
python -m simulator --sandbox-step-days 1
python -m simulator --sandbox-parliament-close-bill-vote BILL_ID
python -m simulator --sandbox-parliament-certify-bill-vote BILL_ID
python -m simulator --sandbox-parliament-bill BILL_ID
python -m simulator --sandbox-parliament-report
```

Sekret właściciela jest wymagany do utworzenia parlamentu, wydania poświadczenia, otwarcia głosowania, zamknięcia i certyfikacji. Token członka jest pobierany ukrytym promptem. Jest przechowywany jedynie jako HMAC, nie w postaci jawnej.

**Ważne:** `PASSED` oznacza uchwałę parlamentu sandboxowego, nie wejście ustawy w życie. Ogłoszenie jest osobną czynnością właściciela wykonywaną przez rejestr aktów prawnych.

## Rejestr aktów prawnych

Właściciel może promulgować wyłącznie projekt z certyfikowanym wynikiem `PASSED`. Rejestr kopiuje niezmienioną treść projektu, wiąże go z konkretnym eventem certyfikacji i zapisuje numer publikacji oraz datę wejścia w życie.

```bash
python -m simulator --sandbox-promulgate-bill BILL_ID LAW_ID CATEGORY PUBLICATION_REFERENCE EFFECTIVE_AT
python -m simulator --sandbox-laws-report
python -m simulator --sandbox-law LAW_ID
python -m simulator --sandbox-repeal-law LAW_ID "Reason for repeal" REPEAL_REFERENCE
```

Status aktu jest wyliczany z dziennika zdarzeń: `SCHEDULED` przed datą wejścia w życie, `ACTIVE` od tej daty oraz `REPEALED` po osobnym, podpisanym uchyleniu. Nie można promulgować odrzuconego projektu ani tego samego projektu dwa razy. Każda promulgacja i każde uchylenie wymagają lokalnego sekretu właściciela.

Rejestr nie zmienia automatycznie podatków, księgi SRT, budżetów ani reguł działania firm. Kontrola konstytucyjności, promulgacja przez niezależny organ, publikacja w zewnętrznym dzienniku i egzekwowanie prawa nie są wdrożone. To rejestr sandboxowy, nie rzeczywisty system prawny.

## Rząd i wotum zaufania

Po utworzeniu parlamentu właściciel może zaproponować gabinet złożony wyłącznie z wybranych posłów. Silnik wylicza partie koalicyjne z mandatów premiera i ministrów, blokuje powtórzenie portfolio oraz wielokrotne przypisanie tej samej osoby. Gabinet staje się `ACTIVE` tylko po certyfikowanym głosowaniu nad wotum zaufania.

Szczegóły komend i ograniczeń opisuje `government/README.md`. Głosowanie korzysta z istniejących tokenów członków parlamentu i wymaga quorum oraz progu poparcia. Samo utworzenie gabinetu nie daje ministrom dostępu do rachunków, nie obsadza zespołów i nie wykonuje ustaw.
## Wotum nieufności i dymisja gabinetu

Aktywny gabinet może zostać poddany osobnemu głosowaniu nad wotum nieufności. Otwarcie motion wymaga lokalnej autoryzacji właściciela; głosują wyłącznie wybrani parlamentarzyści, używając jednorazowych tokenów członkowskich. Głosowanie zapisuje kworum, próg większości, otwarcie i zamknięcie oraz certyfikowany wynik.

```bash
python -m simulator --sandbox-government-open-no-confidence-vote GOV-001 MOTION-001 OPENS_AT CLOSES_AT QUORUM_BPS PASSAGE_BPS
python -m simulator --sandbox-government-cast-no-confidence-vote GOV-001 MOTION-001 FOR
python -m simulator --sandbox-step-days 1
python -m simulator --sandbox-government-close-no-confidence-vote GOV-001 MOTION-001
python -m simulator --sandbox-government-certify-no-confidence-vote GOV-001 MOTION-001
python -m simulator --sandbox-government-report
```

Przyjęte wotum zapisuje gabinet jako `DISMISSED`; odrzucone zachowuje status `ACTIVE`. Po dymisji w tej samej kadencji można zgłosić nowy gabinet, który musi ponownie uzyskać wotum zaufania. Wniosek o głosowanie jest obecnie otwierany przez właściciela; parlamentarzyści nie mają jeszcze samodzielnej procedury inicjowania motion.
## Granice zaufania i ograniczenia

- Token jest jednorazowy i przypisany do jednych wyborów. Zgubionego tokenu nie da się odzyskać z dziennika.
- Głos jest pseudonimizowany; dziennik zdarzeń nie przechowuje jawnego identyfikatora wyborcy. Nie jest to jednak system kryptograficznie niepowiązywalnego głosowania ani zewnętrzna platforma wyborcza.
- Właściciel/operator odpowiada za potwierdzenie uprawnienia wyborcy i bezpieczne przekazanie tokenu. Silnik nie łączy obecnie rejestru wyborców z realnym uwierzytelnianiem dostawcy modelu.
- Wybory nie tworzą parlamentu, rządu, urzędników, koalicji ani realnych uprawnień. Nie uruchamiają agentów i nie zmieniają budżetu.
- Zdarzenia administracyjne wymagają podpisu HMAC właściciela, a wynik certyfikacji musi odpowiadać głosom zapisanym w dzienniku.
- Moduł nie zmienia konstytucji ani projektów ustaw. Oficjalny rząd pozostaje nieuruchomiony.

Dalszy zakres: członkostwo i wewnętrzne statuty partii, procedury skarg wyborczych, formalne umowy koalicyjne, wotum nieufności oraz odwołanie i wymiana gabinetu w trakcie kadencji. Silnik gabinetu i wotum zaufania już działa, ale nie obsadza ministerstw agentami ani nie wykonuje polityk rządu.
