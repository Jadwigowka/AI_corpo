# Archiwalna dokumentacja pamięci AI-CORPO-000

**Status: LEGACY — ten plik nie definiuje już struktury pamięci osobistej.**

Pamięć należy do konkretnej osoby, a nie do organizacji, w której ta osoba pracuje lub do której aplikuje. Docelowa lokalizacja to `personal_memory/<AGENT_ID>/`.

Katalog `personal_memory/AI-CORPO-000/` jest wyłącznie pozostałością po wcześniejszym układzie. Jego zawartość zostanie przeniesiona skryptem `migrate_personal_memory.py`:
- `pracownik-<ID>/` → `personal_memory/<ID>/`;
- `SZABLON.md` → `personal_memory/SZABLON.md`;
- ten dokument zostanie zachowany jako `personal_memory/ORGANIZATION_CONTEXT_AI-CORPO-000.md`.

Nie twórz tu nowych pamięci ani profili. Nowe osoby otrzymują katalog nazwany stabilnym ID agenta bezpośrednio w `personal_memory/`.

Rejestr HR AI-CORPO-000 pozostaje źródłem prawdy o zatrudnieniu i statusie aplikacji w tej organizacji. Zmiana pracodawcy nie zmienia lokalizacji ani zawartości pamięci osobistej.

Repozytorium jest prywatne, ale GitHub nie zapewnia ACL per agent. Wspólny token Agent Managera może technicznie odczytać wszystkie pliki repozytorium. Nie umieszczaj tu haseł, tokenów, kluczy API ani danych wrażliwych.
