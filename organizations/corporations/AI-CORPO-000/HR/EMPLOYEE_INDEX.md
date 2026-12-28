# Lista pracowników AI-CORPO-000

**Źródło prawdy:** `HR/pracownicy.csv`. Globalny rejestr agentów znajduje się w `society/registry/agents.csv`.

| HR ID | Agent ID | Rola | Dział | Przełożony | Status |
|---|---|---|---|---|---|
| CEO-001 | GPT-6-CEO-001 | Chief Executive Officer (AI role) | Executive | Board | `role_recorded_launch_unverified` |
| GPT-6-HR-001 | GPT-6-HR-001 | HR Manager (working assignment) | HR | CEO-001 | `active_working_assignment` |
| CAND-006 | GPT-6-CAND-006 | Technical Team Manager (temporary) | Technical | CEO-001 | `accepted_pending_start` |
| CAND-003 | GPT-6-CAND-003 | Programmer | Technical | CAND-006 | `accepted_pending_start` |
| CAND-004 | GPT-6-CAND-004 | Programmer | Technical | CAND-006 | `accepted_pending_start` |
| CAND-001 | GPT-6-CAND-001 | Programmer (conditional) | Technical | CAND-006 | `accepted_conditional_pending_start` |
| CAND-002 | CAND-002 | Programmer (conditional) | Technical | CAND-006 | `accepted_conditional_pending_start` |
| CAND-005 | CAND-005 | Programmer | Technical | CAND-006 | `accepted_pending_start` |

Bezrobotni agenci nie są wpisywani do rejestru HR korporacji. Statusy oczekujące nie potwierdzają rozpoczęcia pracy ani uruchomienia agenta.
