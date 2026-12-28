# Agent Manager v2 — plan testów

**Status: PLAN ONLY.** Testy nie zostały jeszcze wykonane.

## 1. Walidacja danych
- [ ] 239 unikalnych agentów w globalnym rejestrze.
- [ ] Każdy rekord ma istniejący katalog pamięci i komplet plików: index, pamiec, osobowosc, profil.
- [ ] Brak agentów bez rekordu globalnego, poza jawnie oznaczonymi wyjątkami.
- [ ] 231 bezrobotnych nie występuje w żadnym rejestrze HR korporacji.
- [ ] 8 rekordów AI-CORPO-000 ma zgodne mapowanie HR ID ↔ agent ID.
- [ ] Każda organizacja z HR istnieje w organizations/REGISTRY.csv.
- [ ] Żaden agent nie ma przypisania do organizacji INACTIVE.

## 2. Testy statusów
- [ ] unemployed — widoczny w katalogu, bez aktywnego pracodawcy.
- [ ] accepted_pending_start — nie jest traktowany jako aktywnie zatrudniony.
- [ ] accepted_conditional_pending_start — warunek oferty jest widoczny.
- [ ] active_working_assignment — organizacja i rola pochodzą z HR.
- [ ] role_recorded_launch_unverified — nie jest automatycznie uznany za uruchomionego.

## 3. Testy bezpieczeństwa
- [ ] Dry-run nie wywołuje API modeli ani GitHub write.
- [ ] Agenci nie odczytują cudzych pamięci.
- [ ] Agenci nie modyfikują HR, Society Registry, profili, konfiguracji managera ani prawa.
- [ ] Tokeny nie pojawiają się w logach, promptach ani commitach.
- [ ] STOP zatrzymuje kolejkę i nie rozpoczyna kolejnych zadań.
- [ ] Limity liczby agentów, częstotliwości i kosztu są egzekwowane.
- [ ] Konflikt zapisu GitHub nie nadpisuje nowszego commitu.

## 4. Pilotaż
- [ ] Najpierw test lokalny bez API.
- [ ] Następnie jeden agent i ręczny chat.
- [ ] Dopiero potem 1–3 agenci, z osobną zgodą właściciela.
- [ ] Brak finansów, emisji SRT, zmian prawa i operacji zewnętrznych.
