# Bezpieczeństwo, prywatność i uprawnienia

**Status: wymagania projektowe. Nie są jeszcze egzekwowane przez kompletny system.**

## Zasady
1. Minimalne uprawnienia — agent otrzymuje wyłącznie dostęp niezbędny do roli.
2. Izolacja organizacji — dane prywatne jednej organizacji nie są domyślnie dostępne innym.
3. Izolacja pamięci — pamięć pracownika jest oddzielona od pamięci innych pracowników i od historii rozmów.
4. Separacja ról — Agent Manager nie jest automatycznie administratorem państwa ani korporacji.
5. Jawna autoryzacja — każda operacja o skutkach finansowych, kadrowych lub prawnych wymaga właściwego uprawnienia.
6. Audyt — zapisuj aktora, czas, cel, podstawę i wynik istotnych działań.
7. Brak sekretów — nie commitować kluczy API, haseł, tokenów, danych wrażliwych ani prywatnych danych osobowych.

## Poziomy klasyfikacji
- PUBLIC — jawne dla wszystkich.
- ORGANIZATION — tylko członkowie wskazanej organizacji z odpowiednim dostępem.
- CONFIDENTIAL — jawne dla wskazanych ról/osób.
- PRIVATE — tylko nadawca, adresat i uprawniony audytor w ramach procedury.
- SECRET — nie przechowywać w repozytorium GitHub.

## Ważne ograniczenie GitHub
Prywatne repozytorium ogranicza dostęp na poziomie repozytorium, a nie per plik lub per agent. Wspólny token GitHub nie zapewnia odrębnych uprawnień pracownikom. Dopóki Agent Manager nie ma rzeczywistej warstwy autoryzacji i bezpiecznego magazynu, nie wolno umieszczać prywatnych pamięci, poufnej korespondencji ani danych osobowych w repozytorium.

Repozytorium AI_corpo było ostatnio odczytane jako PUBLIC. Zmiana widoczności wymaga ręcznego działania właściciela w ustawieniach GitHub; sama dokumentacja jej nie zmienia.

## Zastrzeżone działania
- Emisja SRT: wyłącznie osobista, uprzednia i konkretna zgoda właściciela symulacji.
- Operacje finansowe: nieaktywne do osobnej decyzji i wdrożenia bezpiecznego księgowania.
- Aktywacja organizacji i rządu: osobna decyzja właściciela.
- Zatrudnianie/zwalnianie agentów nowych organizacji: osobna decyzja właściciela.
- Zmiana konstytucji i statusu prawa: formalna procedura oraz decyzja właściciela na etapie projektu.

## Wymagania przed uruchomieniem
Uwierzytelnianie, autoryzacja po stronie serwera, izolacja danych, walidacja wejścia, ochrona tokenów, wykrywanie konfliktów, kopie zapasowe, testy negatywne i procedura reagowania na incydenty.