# Agent Manager — status wersji

## Agent Manager v1 — legacy

`agent_manager.py` jest poprzednią implementacją przeznaczoną dla AI-CORPO-000. Odczytuje korporacyjny rejestr HR, nie obsługuje globalnej populacji bezrobotnych agentów ani pełnej obsługi wielu organizacji. Funkcje dodawania/usuwania kandydatów są przestarzałe i nie powinny być używane po migracji do Society.

Nie uruchamiaj wersji v1 jako managera eksperymentu AI Society. Może służyć jako punkt odniesienia do adapterów API, historii i GUI, ale wymaga przeglądu.

## Agent Manager v2

Nowa architektura: [agent_manager_v2/README.md](agent_manager_v2/README.md). Plan testów: [agent_manager_v2/TEST_PLAN.md](agent_manager_v2/TEST_PLAN.md). Status: **SPECIFICATION / NOT IMPLEMENTED**. Nie uruchomiono agentów, nie wysłano zapytań do modeli i nie wykonano eksperymentu.

Klucze API i token GitHub pozostają lokalne w `.env`; nigdy nie trafiają do repozytorium.
