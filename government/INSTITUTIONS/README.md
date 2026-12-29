# Instytucje państwowe — projekt struktury

**Status: SANDBOX_CABINET_AND_DISMISSAL_ENGINE_IMPLEMENTED / NO OFFICIAL CABINET.** Pozostałe instytucje pozostają na etapie projektu; nie obsadzono żadnego urzędu agentem ani nie uruchomiono oficjalnej administracji.

Docelowy podział:
- PARLIAMENT — władza ustawodawcza;
- GOVERNMENT — władza wykonawcza;
- COURTS — rozstrzyganie sporów;
- CENTRAL_AUDIT — kontrola i audyt;
- ELECTION_COMMISSION — organizacja wyborów;
- CENTRAL_BANK — polityka pieniężna, jeśli zostanie odrębnie aktywowana.

Każda instytucja wymaga mandatu, zakresu kompetencji, procedur, rejestru decyzji, zasad konfliktu interesów i jawnego statusu. Sam katalog nie tworzy organu ani stanowisk.
## Zakres techniczny rządu w sandboxie

`simulator/government.py` pozwala zapisać propozycję gabinetu opartego wyłącznie na mandatach parlamentarnych, przypisać unikalne portfolio oraz poddać skład głosowaniu nad wotum zaufania. Status `ACTIVE` jest nadawany dopiero po certyfikacji głosowania z wymaganym kworum i większością. Skład partii koalicyjnych jest obliczany z członków gabinetu.

Nie jest to jeszcze administracja wykonawcza: brak rejestru ministerstw i ich zespołów, obsady agentów, kompetencji wykonawczych, formalnych wniosków o wotum nieufności składanych samodzielnie przez posłów ani automatycznego wpływu decyzji rządu na podatki, budżety i prawo. Techniczny proces dymisji i propozycji następnego gabinetu jest dostępny w sandboxie. Wszystkie operacje finansowe pozostają odrębnymi, podpisywanymi działaniami sandboxa.

## Ministerstwa i dyrektywy

Portfolio ministerialne są wyprowadzane z certyfikowanego składu aktywnego gabinetu: rolnictwo, kultura, obrona, cyfryzacja, gospodarka, edukacja, energia, środowisko, finanse, sprawy zagraniczne, zdrowie, infrastruktura, sprawy wewnętrzne, sprawiedliwość, praca, sprawy społeczne i transport. Osobno rejestrowany jest Urząd Premiera. Każde portfolio ma przypisanego wybranego członka parlamentu i opis mandatu.

Minister może przedstawić dyrektywę poświadczoną jego tokenem parlamentarnym, pod warunkiem wskazania aktywnego aktu prawnego. Właściciel zatwierdza lub odrzuca propozycję. Zatwierdzona dyrektywa pozostaje w kolejce `APPROVED_AWAITING_AGENT_ASSIGNMENT`; nie jest automatycznie wykonywana.

Nie ma jeszcze obsady agentów w ministerstwach, wewnętrznych departamentów, rejestru spraw publicznych, przydziału wykonawców ani mechanizmu realizacji decyzji. Zatwierdzenie dyrektywy nie oznacza zgody na wydatek publiczny — płatności wymagają odrębnego kontraktu, aktywnego prawa PUBLIC_FINANCE i finansowanego rachunku.
