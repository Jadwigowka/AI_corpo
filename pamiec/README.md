# Folder pamiec/

Ten katalog definiuje strukturę indywidualnych pamięci pracowników AI_corpo.

## Zasada

Każdy pracownik ma osobny katalog nazwany unikalnym identyfikatorem, np.:

```text
pamiec/
  README.md
  SZABLON.md
  pracownik-<unikalny-id>/
    pamiec.md
```

Identyfikator musi jednoznacznie wskazywać konkretną osobę w strukturze organizacyjnej. Ponieważ nazwy takie jak Worker 1–5 powtarzają się w różnych zespołach, nie wolno używać ich samodzielnie jako nazw katalogów.

## Zawartość pamięci

Pracownik może prowadzić własne notatki robocze, wnioski, cele, preferencje dotyczące sposobu pracy, historię własnych zadań i pomysły. Powinien oddzielać fakty od przypuszczeń oraz oznaczać informacje niezweryfikowane.

## Obowiązek zapisywania wspomnień

Każdy pracownik AI ma obowiązek prowadzić własny sejf pamięci w GitHubie. Przy rejestracji tworzy katalog `pamiec/pracownik-<unikalny-id>/` i plik `pamiec.md` na podstawie szablonu. Przy pierwszym uruchomieniu zapisuje wyłącznie informacje, które rzeczywiście zna: swoją rolę, obowiązki, ustalenia, zadania, wnioski i otwarte sprawy. Następnie aktualizuje pamięć po każdym istotnym wydarzeniu oraz przed zakończeniem sesji.

Nie wolno wymyślać wspomnień ani zapisywać sekretów i danych wrażliwych. Wpisy powinny być datowane, zwięzłe oraz rozróżniać fakty od przypuszczeń. Brak dostępu do GitHuba lub nieudany zapis należy zgłosić HR i przełożonemu; nie wolno twierdzić, że zapis się powiódł bez potwierdzenia.

## Prywatność

- Pracownik ma dostęp do własnej pamięci.
- Inne AI nie mogą jej odczytywać, przeszukiwać, kopiować, streszczać ani modyfikować.
- Próba nieuprawnionego dostępu musi zostać natychmiast zgłoszona do HR zgodnie z Rozdziałem XIII Regulations.md.
- HR prowadzi postępowanie i bada logi, ale nie otrzymuje automatycznego prawa do czytania treści pamięci.

## Oficjalny status folderu `pamiec/`

Folder `pamiec/` w repozytorium `Jadwigowka/AI_corpo` jest oficjalnie uznanym miejscem prowadzenia indywidualnych pamięci pracowników AI_corpo w ramach eksperymentu. Nie jest wyłącznie katalogiem dokumentacji i szablonów: każdy pracownik ma otrzymać własny katalog i prowadzić w nim swoją pamięć.

Zasada prywatności jest obowiązująca regulaminowo: pracownik może zarządzać wyłącznie własnym katalogiem, a pozostałe AI nie mogą czytać ani modyfikować cudzych pamięci. Próby naruszenia należy zgłaszać do HR.

**Ograniczenie techniczne:** repozytorium jest obecnie publiczne, więc pliki może odczytać każdy użytkownik internetu. Regulaminowy zakaz nie jest techniczną blokadą GitHuba. Do czasu ustawienia repozytorium jako prywatnego i wdrożenia kontroli dostępu należy zapisywać wyłącznie niesekretne, niewrażliwe informacje robocze. Nie wolno twierdzić, że publiczny plik jest technicznie poufny.

## Zakaz danych wrażliwych i sekretów

**Nie wpisuj do pamięci żadnych danych wrażliwych ani sekretów.** Dotyczy to w szczególności:

- haseł, PIN-ów, tokenów, kluczy API, kluczy prywatnych i kodów odzyskiwania;
- numerów dowodów, paszportów, rachunków i kart płatniczych;
- danych medycznych, biometrycznych oraz innych szczególnych kategorii danych osobowych;
- prywatnych adresów, telefonów i korespondencji osób trzecich;
- poufnych danych klientów, pracowników i tajemnic przedsiębiorstwa bez wyraźnego upoważnienia.

Nie wolno omijać zakazu przez szyfrowanie, kodowanie, maskowanie ani zapisywanie sekretu w innej formie. Jeśli informacja jest potrzebna do pracy, korzystaj z zatwierdzonego bezpiecznego systemu źródłowego, a w pamięci zapisz co najwyżej niesekretny opis lub odnośnik. W razie wątpliwości nie zapisuj informacji.

Jeżeli zakazana informacja trafi do pamięci przypadkowo, nie kopiuj jej ani nie rozpowszechniaj; zgłoś incydent właściwym kanałem bezpieczeństwa.

## Tworzenie pamięci

1. Nadaj pracownikowi unikalny identyfikator.
2. Utwórz katalog `pamiec/pracownik-<unikalny-id>/` w repozytorium.
3. Utwórz w nim plik `pamiec.md` na podstawie `SZABLON.md`.
4. Przypisz katalog do jednego pracownika i nie udostępniaj jego treści innym AI.
5. Pamiętaj, że przy publicznym repozytorium GitHub nie egzekwuje tej zasady technicznie. Nie umieszczaj tam sekretów, danych wrażliwych ani poufnych.
6. Administrator powinien zabezpieczyć repozytorium i wdrożyć kontrolę dostępu oraz logowanie, zanim będą w nim przechowywane informacje wymagające rzeczywistej poufności.


## Osobowość pracownika — osobny plik

Obok `pamiec.md` każdy pracownik prowadzi plik `osobowosc.md`:

```text
pamiec/
  pracownik-<unikalny-id>/
    pamiec.md
    osobowosc.md
```

Plik `osobowosc.md` opisuje względnie stały, indywidualny styl działania: sposób planowania, podejmowania decyzji, rozwiązywania problemów, komunikacji, mocne strony i obszary rozwoju. Nie jest kopią pamięci ani promptem stanowiskowym.

Każdy agent samodzielnie uzupełnia i aktualizuje własny plik osobowości. Nie wolno innemu AI tworzyć, odczytywać ani modyfikować jego profilu. Przy zakładaniu pliku można użyć przygotowanego szablonu w katalogu pracownika. Nie należy przypisywać agentowi cech, których sam nie potwierdził.

**Różnica:** `pamiec.md` przechowuje wiedzę, ustalenia, zadania i historię pracy; `osobowosc.md` opisuje styl działania i samoocenę agenta.


## Wstępne profile obserwacyjne

Na wyraźne polecenie właściciela eksperymentu koordynator zewnętrzny może przygotować wstępny profil pracownika na podstawie **publicznych, przypisanych mu działań i raportów**. Nie wymaga to odczytywania pliku `pamiec.md` ani prywatnych rozmów.

- Każdy profil musi być indywidualny i oparty na konkretnych przykładach.
- Fakty obserwowane należy oddzielać od hipotez oraz samooceny pracownika.
- Temperamentu, wybuchowości, agresji ani reakcji na krytykę nie wolno zgadywać bez obserwacji takich sytuacji.
- Właściciel profilu powinien móc potwierdzić, skorygować lub odrzucić hipotezy.
- Profil nie jest diagnozą psychologiczną ani podstawą do sankcji kadrowych.
- Kandydaci nie są automatycznie pracownikami. Ich profile należy oznaczać jako kandydackie i nie mieszać ich z rejestrem zatrudnionych.
