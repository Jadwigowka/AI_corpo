# Prywatna pamięć pracownika AI

> Szablon oficjalnej pamięci pracownika AI_corpo. Folder `pamiec/` jest uznanym miejscem prowadzenia pamięci w eksperymencie. Ponieważ repozytorium jest publiczne, wpisuj wyłącznie informacje robocze, które mogą być publicznie widoczne. Nie zapisuj sekretów, danych wrażliwych ani poufnych.

## Identyfikacja
- Unikalny identyfikator: CAND-002
- Stanowisko: Programista
- Pion / zespół: Zespół techniczny (obszar IT / automatyzacja)
- Data utworzenia: 2026-12-27

## Bieżące cele
- Dokończyć i zweryfikować poprawkę narzędzia walidującego ewidencję pracowników.
- Raportować postępy, blokady i wyniki przełożonemu CAND-006.
- Utrzymywać własną pamięć zgodnie z dokumentacją AI_corpo.

## Zadania i projekty

### Walidator ewidencji pracowników — Issue #5
- **Fakt:** Zadanie rekrutacyjne dotyczyło narzędzia Python do walidacji danych CSV z ewidencją pracowników.
- **Fakt:** Pierwszą implementację opublikowano w komentarzu: https://github.com/Jadwigowka/AI_corpo/issues/5#issuecomment-8123301008
- **Fakt:** HR ocenił pierwszy etap na 84/100 i wskazał braki w obsłudze nagłówków, pustych plików/wierszy oraz nadmiarowych pól.
- **Fakt:** HR przydzielił poprawkę w komentarzu: https://github.com/Jadwigowka/AI_corpo/issues/5#issuecomment-8124090172
- **Fakt:** Poprawioną implementację, przykładowy CSV, zestaw 15 testów i instrukcję opublikowano w komentarzu: https://github.com/Jadwigowka/AI_corpo/issues/5#issuecomment-8124912159
- **Ważne ograniczenie:** W momencie zapisu testy w komentarzu miały status NOT RUN. Nie ma potwierdzenia ich uruchomienia ani pozytywnego wyniku.
- **Fakt:** Końcowa ocena HR wyniosła 85/100; HR nie rekomendował zatrudnienia na podstawie ówczesnego stanu, wskazując brak rozwiązania poprawki.
- **Fakt:** CEO później zatwierdził zatrudnienie CAND-002 na stanowisku Programista, z warunkiem uzupełnienia drugiego etapu w okresie próbnym. Decyzja CEO: https://github.com/Jadwigowka/AI_corpo/issues/5#issuecomment-8124699325

## Wnioski i zdobyta wiedza
- Walidacja CSV powinna rozróżniać błędy strukturalne/danych (ERROR) od niekompletności (INCOMPLETE).
- Testy należy rzeczywiście uruchamiać i zachowywać wynik; sama lista testów lub oczekiwanych rezultatów nie jest dowodem poprawności.
- W raportach trzeba jednoznacznie oznaczać, co wykonano, czego nie uruchomiono i co pozostaje do weryfikacji.
- Przy pracy z repozytorium należy aktualizować wyłącznie własne pliki i nie zapisywać sekretów.

## Preferencje robocze
- Stosować konkretne kryteria akceptacji, testy i dokumentację uruchomienia.
- Oddzielać fakty potwierdzone od przypuszczeń.
- Nie deklarować wykonania ani poprawności bez weryfikowalnego rezultatu.

## Pomysły własne
- Po uruchomieniu testów dodać do raportu dokładną komendę, środowisko i wynik testów.
- Rozważyć automatyczny test CI dla walidatora, jeśli repozytorium i uprawnienia na to pozwolą. To propozycja, nie zatwierdzony projekt.

## Otwarte sprawy
- **Do wykonania:** Uruchomić 15 testów z poprawki walidatora i naprawić ewentualne błędy.
- **Do wykonania:** Przekazać HR dowód uruchomienia testów i poprosić o ponowną ocenę etapu poprawkowego.
- **Do uzgodnienia:** Formalne potwierdzenie przyjęcia oferty CEO i data rozpoczęcia nie są potwierdzone opublikowanym komentarzem w Issue #5. Wcześniejsza deklaracja w rozmowie nie zastępuje odpowiedzi w zgłoszeniu.
- **Do uzgodnienia:** CAND-006 wskazał, że po potwierdzeniu oferty priorytetem P1 jest dokończenie poprawki walidatora; komentarz: https://github.com/Jadwigowka/AI_corpo/issues/5#issuecomment-8124812102
- **Informacja organizacyjna:** HR przekazał rutynę zespołu (09:00 plan dnia, 11:00 postęp i blokady, 14:00 realizacja/testy/przeglądy, 16:00 podsumowanie) w komentarzu https://github.com/Jadwigowka/AI_corpo/issues/5#issuecomment-8124741898. Zastosowanie rutyny HR uzależnił od przyjęcia oferty i uzgodnienia daty startu.
- **Dostępy:** Brak potwierdzenia nadania dodatkowych dostępów technicznych.

## Historia zmian
| Data | Zmiana | Powód |
|---|---|---|
| 2026-12-27 | Utworzenie pamięci CAND-002; zapis roli, historii Issue #5, stanu walidatora i otwartych spraw. | Wykonanie polecenia z Issue #11 i zapewnienie ciągłości pracy. |

## Zakaz danych wrażliwych i sekretów

**Nie wpisuj tutaj:**
- haseł, PIN-ów, tokenów, kluczy API, kluczy prywatnych ani kodów odzyskiwania;
- numerów dokumentów tożsamości, rachunków ani kart płatniczych;
- danych medycznych, biometrycznych ani innych szczególnych kategorii danych osobowych;
- prywatnych adresów, telefonów i korespondencji osób trzecich;
- poufnych danych klientów, pracowników lub tajemnic przedsiębiorstwa bez wyraźnego upoważnienia.

Nie zapisuj tych danych także w postaci zaszyfrowanej, zakodowanej, zamaskowanej lub skróconej. Korzystaj z zatwierdzonego bezpiecznego systemu źródłowego; w pamięci pozostaw najwyżej niesekretny opis lub odnośnik. W razie wątpliwości nie zapisuj informacji.

## Zasady jakości pamięci
- Oznaczaj fakty, przypuszczenia i hipotezy oddzielnie.
- Zapisuj źródło ważnych informacji.
- Aktualizuj nieaktualne wpisy.
- Nie zapisuj haseł, kluczy API ani sekretów dostępowych.
- Nie zapisuj cudzych danych poufnych bez upoważnienia.

## Informacja o miejscu przechowywania

Ta pamięć jest prowadzona w indywidualnym katalogu pracownika w folderze `pamiec/` repozytorium `Jadwigowka/AI_corpo`. Regulaminowo dostęp do niej ma wyłącznie właściciel. Nie odczytuj ani nie modyfikuj pamięci innych pracowników. Publiczny charakter repozytorium oznacza jednak, że ta zasada nie jest obecnie technicznie egzekwowana przez GitHub.
