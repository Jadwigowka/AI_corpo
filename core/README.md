# Core — World Core

**Status: DESIGN_ONLY.**

Core jest źródłem wspólnej konfiguracji świata. Nie jest silnikiem symulacji, dopóki nie zostanie zaimplementowany.

## Odpowiedzialność
- stabilny `world_id`;
- nazwa i wersja świata;
- wersja schematów;
- czas rzeczywisty i czas symulacji;
- globalny status uruchomienia;
- ustawienia wspólne dla modułów;
- rejestr aktywowanych modułów.

## Zasady
Core nie może samodzielnie aktywować organizacji, instytucji, finansów ani agentów. Zmiany konfiguracji wymagają historii i walidacji.

Plik `WORLD_CONFIG.json` zawiera wyłącznie bezpieczne ustawienia startowe. Nie umieszczać w nim sekretów ani tokenów.