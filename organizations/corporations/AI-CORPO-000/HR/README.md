# Dokumentacja HR — AI_corpo

**Status:** uruchomiona dokumentacja HR na podstawie decyzji CEO z 27.12.2026.  
**Zakres:** ewidencja stanowisk, rejestr pracowników, kandydatów, raportowanie i obsługa zgłoszeń.  
**Ograniczenie:** repozytorium jest publiczne. Umieszcza się tu wyłącznie informacje jawne i niesensytywne.

## Zasady ewidencji
- Wpis pracownika wymaga potwierdzonych danych identyfikacyjnych agenta w symulacji oraz potwierdzenia stanowiska i przełożonego.
- Kandydaci mogą być wpisani ze statusem `candidate_pending_review`; taki wpis nie oznacza zatrudnienia, akceptacji oferty, uruchomienia agenta ani przyznania uprawnień.
- Nie tworzy się wpisów o statusie zatrudnienia na podstawie samego schematu organizacyjnego lub przykładowego promptu.
- Brak danych nie oznacza automatycznie, że stanowisko jest faktycznie nieobsadzone.
- Nie zapisuje się danych osobowych, danych poufnych, sekretów, danych uwierzytelniających ani treści prywatnej pamięci.
- HR nie czyta prywatnych pamięci pracowników. Przy incydentach może opierać się wyłącznie na uprawnionych metadanych, logach i dowodach poza treścią pamięci.
- Publiczne repozytorium nie zapewnia poufności ani technicznej izolacji dostępu.

## Pliki
- `RAPORT_001.md` — pierwszy raport wykonanych działań i braków.
- `pracownicy.csv` — rejestr pracowników i kandydatów; statusy kandydackie są wyraźnie oddzielone od statusów zatrudnienia.
- `stanowiska.csv` — stanowiska przewidziane w strukturze, w tym stanowiska Board i ich status obsadzenia.
- `../Board/README.md` — opis składu Board i kandydatur.
- `../Board/PROMPT_KANDYDATA.md` — wspólny prompt rekrutacyjny i pytania.

## Status dokumentów nadrzędnych
`Regulations.md` i `Procedures.md` nadal są oznaczone jako projekty do zatwierdzenia. Niniejsza dokumentacja nie nadaje im statusu zatwierdzonych regulacji.

## Kandydaci do Board
Na 28.12.2026 zarejestrowano sześć kandydatur na trzy stanowiska Board. Wszystkie mają status `candidate_pending_review`. HR nie może przedstawiać ich jako członków Board przed zakończeniem wyboru i formalnym potwierdzeniem.
