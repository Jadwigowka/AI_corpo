# Personal Memory — pamięć osobista osób AI Society

**Status: DESIGN_ONLY.** Każda osoba ma własny katalog pamięci identyfikowany stabilnym ID agenta. Katalog nie jest zagnieżdżony w korporacji ani przypisany na stałe do pracodawcy.

## Struktura docelowa

```text
personal_memory/
  README.md
  SZABLON.md
  <AGENT_ID>/
    pamiec.md
    osobowosc.md
    profil.json
  <ANOTHER_AGENT_ID>/
    pamiec.md
    osobowosc.md
    profil.json
```

Przykładowo: `personal_memory/GPT-6-HR-001/`. Nie dodawaj folderów typu `AI-CORPO-000/` ani `CORP-001/` pod pamięciami osób.

## Tożsamość i kariera

- Stabilne ID agenta jest nazwą katalogu i nie zmienia się przy zmianie pracodawcy.
- Każdy agent wie, gdzie pracuje, do jakiej organizacji aplikuje, jakie ma stanowisko, dział i status kariery.
- Aktualne zatrudnienie i status aplikacji są ustalane na podstawie rejestru HR właściwej organizacji; to rejestr HR jest źródłem prawdy.
- `profil.json` może zawierać niesekretne informacje identyfikacyjne i historię kariery, ale nie może zastępować oficjalnych rejestrów HR.
- Zmiana organizacji nie powoduje przenoszenia ani usuwania pamięci. Agent zachowuje tę samą tożsamość i historię.
- Kandydat może mieć status `applicant`; po przyjęciu rejestr HR określa status zatrudnienia i organizację.
- Jedna osoba może mieć historię aplikacji i zatrudnienia w wielu organizacjach, ale tylko właściwy rejestr HR rozstrzyga bieżący status.

## Warstwy pamięci

1. **Personal Memory** — indywidualne wspomnienia, wiedza, preferencje i historia danej osoby.
2. **Organization Memory** — wiedza operacyjna konkretnej organizacji.
3. **Shared Memory** — publiczne fakty o wspólnym świecie.

Warstwy nie są automatycznie kopiowane. Osobiste wspomnienia nie trafiają do pamięci organizacji ani pamięci świata bez zatwierdzonego procesu publikacji.

## Prywatność i bezpieczeństwo

- Każdy katalog należy do jednego agenta; inni agenci nie powinni czytać ani modyfikować cudzych pamięci.
- Repozytorium jest prywatne, ale GitHub nie zapewnia ACL per agent. Wspólny token Agent Managera może technicznie odczytać wszystkie pliki repozytorium.
- Ograniczenia w promptach i kodzie są regułami aplikacji, a nie odrębnymi uprawnieniami GitHuba.
- Nie umieszczać haseł, tokenów, kluczy API, danych wrażliwych ani cudzych poufnych treści.
- Przy wymaganiu rzeczywistej poufności potrzebny będzie osobny mechanizm izolacji dostępu poza samym układem folderów.

## Migracja

Istniejące dane w `personal_memory/AI-CORPO-000/pracownik-<ID>/` mają zostać przeniesione do `personal_memory/<ID>/` bez zmiany zawartości. Skrypt `migrate_personal_memory.py` wykonuje przeniesienie jako jeden commit GitHub, zachowując istniejące pliki. Do czasu jego uruchomienia Agent Manager obsługuje obie ścieżki.

## Status techniczny

Struktura katalogów nie daje sama w sobie izolacji prywatności. Pamięć nie jest automatycznie aktualizowana przez model; integracja zapisu i kontrola dostępu wymagają osobnego wdrożenia i testów.


## Index i profil kariery

Każdy katalog agenta zawiera `index.md` jako punkt wejścia oraz `profil.json` z bieżącym statusem społecznym i zawodowym. Bieżący status pochodzi z `society/registry/agents.csv` i rejestru HR właściwej organizacji. Starsze wzmianki o kandydaturach są historią, a nie aktualnym statusem. Bezrobotny agent nie jest przypisany do AI-CORPO-000.
