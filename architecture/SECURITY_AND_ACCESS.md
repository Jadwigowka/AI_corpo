# Bezpieczeństwo, prywatność i uprawnienia

**Status: częściowo wdrożone. ACL jest egzekwowany przy budowaniu kontekstu pamięci osobistej w runtime; pozostałe punkty dostępu nadal wymagają integracji.**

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

## Aktualnie wdrożone zabezpieczenia
- `agent_manager_v2/data_access.py`: klasyfikacje PUBLIC, ORGANIZATION, CONFIDENTIAL, PRIVATE i SECRET; jawne granty lokalne, izolacja organizacji, dostęp do pamięci PRIVATE wyłącznie dla właściciela, odmowa dostępu do SECRET.
- Konfiguracja grantów: `agent_manager_data/data_access_permissions.json`; brak pliku oznacza brak grantów, a błędny format jest odrzucany.
- Manualne czaty: katalogi agenta z uprawnieniami 0700, pliki z uprawnieniami 0600, odrzucanie symlinków i atomowy zapis.

Ograniczenie: ACL jest obecnie osobnym, testowanym prymitywem polityki. Nie oznacza to jeszcze, że każdy widok GUI, CLI, raport i proces administratora przechodzi przez ten sam punkt autoryzacji. Lokalny właściciel systemu operacyjnego nadal może odczytać lokalne pliki. Przed aktywacją produkcyjną należy podłączyć ACL do wszystkich ścieżek odczytu i zapisu oraz dodać audyt dostępu.


## Runtime ACL enforcement
- Budowanie kontekstu agenta autoryzuje odczyt jego katalogu pamięci jako PRIVATE; właściciel zasobu musi odpowiadać tożsamości agenta.
- Każda udana i odrzucona próba jest zapisywana do `agent_manager_data/data_access_audit.jsonl` (aktor, czas, zasób, klasyfikacja, operacja, decyzja; bez treści pamięci).
- Błąd zapisu audytu blokuje odczyt (fail-closed).
- Runtime odrzuca dowiązania symboliczne i pliki profilu, których tożsamość nie odpowiada agentowi.
- Ograniczenie: lokalny proces Agent Managera pozostaje zaufanym punktem wykonawczym. GUI administratora, raporty i odczyty mailboxa nie są jeszcze wszystkie objęte jednym audytowanym kontrolerem ACL.
