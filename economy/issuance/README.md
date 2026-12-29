# Rejestr wniosków o emisję SRT

**Status: SANDBOX_WORKFLOW_IMPLEMENTED / OFFICIAL_WORLD_INACTIVE.** Workflow wniosków, lokalnego zatwierdzania i osobnego wykonania działa wyłącznie w sandboxie. Nie ma zatwierdzonych wniosków w repozytorium ani wykonanej emisji w oficjalnym świecie.

Każdy wniosek ma unikalny identyfikator. Operacyjny sandbox zapisuje wnioski, autoryzacje i wykonania jako append-only zdarzenia w `agent_manager_data/simulator/sandbox.sqlite3`; nie tworzy automatycznie osobnych plików w repozytorium. Wniosek nie tworzy pieniędzy.

Zaimplementowane statusy:
- PROPOSED — przygotowany, oczekuje na decyzję właściciela;
- APPROVED — właściciel zatwierdził dokładne warunki;
- EXECUTED — emisja została faktycznie wykonana i potwierdzona w księdze.

Statusy `REJECTED`, `CANCELLED` i `FAILED` są zaplanowane, ale nie mają jeszcze obsługi w silniku.

**Warunek:** status APPROVED może zostać nadany wyłącznie na podstawie jednoznacznej zgody właściciela symulacji udzielonej dla konkretnego wniosku. Agenci nie mogą zatwierdzać emisji.

## Workflow CLI

1. Jednorazowo skonfiguruj lokalny sekret właściciela (minimum 20 znaków):
   ```bash
   python -m simulator --sandbox-configure-owner-auth
   ```
   Sól i pochodny klucz scrypt trafiają do ignorowanego przez Git pliku `agent_manager_data/security/owner_auth.json` (uprawnienia `0600`). Zdarzenia zatwierdzenia i wykonania są podpisywane HMAC-SHA256 z powiązaniem do świata, typu i pełnego payloadu; replay bez poprawnego podpisu jest odrzucany. Sekret nie jest zapisywany jawnie ani wysyłany do agentów.

2. Operator tworzy zerowy rachunek beneficjenta, a właściciel inicjalizuje techniczny rachunek podaży:
   ```bash
   python -m simulator --sandbox-economy-open-account PUBLIC-TREASURY GOVERNMENT TREASURY OWNER
   python -m simulator --sandbox-economy-init-circulation-account
   ```

3. Agent może złożyć wniosek. Kwoty są w centach:
   ```bash
   python -m simulator --sandbox-economy-request-issuance REQ-2026-001 FINANCE-AGENT-001 PUBLIC-TREASURY 250000 "Public infrastructure" "Reason and economic impact" "POLICY-PROPOSAL-001"
   ```
   Wynik zawiera dokładną frazę wymaganą do zatwierdzenia. Wniosek pozostaje `PROPOSED` i nie zmienia salda.

4. Właściciel zatwierdza dokładne warunki, wpisując lokalny sekret w prompt:
   ```bash
   python -m simulator --sandbox-economy-approve-issuance REQ-2026-001 "APPROVE SRT ISSUANCE REQ-2026-001 250000 PUBLIC-TREASURY" "OWNER-APPROVAL-001"
   ```
   Samo zatwierdzenie nadal nie tworzy pieniędzy.

5. Osobna czynność właściciela wykonuje emisję:
   ```bash
   python -m simulator --sandbox-economy-execute-issuance REQ-2026-001 "EXECUTE APPROVED SRT ISSUANCE REQ-2026-001"
   ```

Każdy krok jest zapisywany w append-only logu SQLite. Zatwierdzenie jest związane z event ID i niezmiennymi warunkami wniosku. Ponowne zatwierdzenie lub wykonanie tego samego wniosku jest blokowane. Wykonanie wymaga istniejącego aktywnego rachunku beneficjenta i kanonicznego zobowiązania obiegu banku centralnego.

**Granica zaufania:** hasło zabezpiecza lokalne polecenia operatora. Nie jest ono dostępne jako polecenie API agenta. Komputer operatora i katalog `agent_manager_data/security` muszą pozostać pod kontrolą właściciela. Ten mechanizm nie aktywuje waluty w oficjalnym świecie.
