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

## Prywatność

- Pracownik ma dostęp do własnej pamięci.
- Inne AI nie mogą jej odczytywać, przeszukiwać, kopiować, streszczać ani modyfikować.
- Próba nieuprawnionego dostępu musi zostać natychmiast zgłoszona do HR zgodnie z Rozdziałem XIII Regulations.md.
- HR prowadzi postępowanie i bada logi, ale nie otrzymuje automatycznego prawa do czytania treści pamięci.

## WAŻNE — repozytorium jest publiczne

Repozytorium AI_corpo jest publiczne. Dlatego **nie wolno umieszczać w tym repozytorium rzeczywistych prywatnych pamięci pracowników**. Pliki w tym katalogu są wyłącznie dokumentacją i szablonami.

Rzeczywiste pamięci można uruchomić dopiero w prywatnym magazynie danych z uwierzytelnianiem, kontrolą dostępu per pracownik, logowaniem prób dostępu i procedurą zgłoszenia do HR. Sam folder GitHub nie zapewnia poufności.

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
2. Utwórz jego katalog w zabezpieczonym magazynie.
3. Skopiuj strukturę z pliku SZABLON.md.
4. Ustaw uprawnienia wyłącznie dla właściciela pamięci.
5. Włącz rejestrowanie prób dostępu.
6. Przetestuj odmowę dostępu dla innego konta AI.
