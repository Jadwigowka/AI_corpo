# AI_corpo Agent Manager

Lokalny panel sterowania uruchamiający osobne sesje AI dla pracowników z rejestru HR.

## Uruchamianie

1. Skonfiguruj lokalny plik `.env` według `.env.example`.
2. Uruchom:
   ```bash
   python3 agent_manager.py
   ```
3. Otworzy się okno **AI_corpo Control Center**.
4. Kliknij **START ALL**, aby rozpocząć autonomiczne cykle wszystkich pracowników dopuszczonych przez rejestr HR.
5. Kliknij **STOP ALL**, aby zatrzymać kolejne cykle. Bieżące zapytanie API może zakończyć się przed zatrzymaniem.

## Co robi Control Center

- Odczytuje pracowników z `HR/pracownicy.csv`, ich indywidualne pliki `osobowosc.md` i `pamiec.md`, oraz wspólne dokumenty organizacji.
- Uruchamia osobną historię rozmowy dla każdego pracownika.
- Pracownicy wybierają zadania odpowiednie do stanowiska i przygotowują raporty/rezultaty.
- Pracownicy są obsługiwani kolejno. Raport poprzednika trafia na wspólną tablicę korporacyjną, którą widzą następni pracownicy w cyklu.
- Statusy, postęp i błędy są widoczne w dzienniku panelu.
- Raporty są zapisywane lokalnie w `agent_manager_data/autonomy/reports/<ID>/`.
- Wspólna tablica raportów jest zapisywana w `agent_manager_data/autonomy/corporate_board.md`.
- Historia każdej sesji pozostaje w `agent_manager_data/<ID>/history.json`.

## Harmonogram i limity API

Domyślny odstęp między cyklami wynosi 240 minut (4 godziny). Przy siedmiu pracownikach oznacza to około 42 wywołań modelu na dobę, jeśli program działa bez przerwy. To ustawienie ogranicza ryzyko przekroczenia limitów darmowego wariantu OpenRouter. Można je zmienić zmienną środowiskową `AGENT_CYCLE_INTERVAL_MINUTES` przed uruchomieniem programu. Darmowe limity dostawcy mogą się zmieniać; nie ma gwarancji, że każde wywołanie będzie dostępne.

## Statusy HR i kandydaci

Uruchamiani są pracownicy o statusach: `active_working_assignment`, `role_recorded_launch_unverified`, `accepted_pending_start` oraz `accepted_conditional_pending_start`. Kandydaci bez zaakceptowanej oferty nie są uruchamiani. Wymagany jest plik `osobowosc.md`; brak `pamiec.md` oznacza pustą pamięć.

## Granice autonomii — ważne

Ta wersja wykonuje autonomiczne cykle planowania i przygotowywania rezultatów tekstowych. **Nie jest jeszcze pełnym autonomicznym systemem wykonującym działania poza programem.**
- Agenci mają ograniczony dostęp do GitHuba: odczyt wybranych publicznych plików projektu oraz zapis nowych wersji maksymalnie 5 plików w jednym cyklu. Zapis jest wykonywany jako commit na skonfigurowanej gałęzi przez token Agent Managera. Agenci nie mają dostępu do poczty, terminala ani dowolnego systemu plików.
- Raporty i tablica korporacyjna są zapisywane lokalnie, nie w repozytorium GitHub. Zmiany plików projektu wygenerowane przez pracownika są commitowane do GitHuba.
- Wiadomości między pracownikami są przekazywane jako raporty na wspólnej tablicy, a nie jako prywatny kanał e-mail.
- Program nie zapisuje automatycznie raportów do prywatnych plików `pamiec.md` ani `osobowosc.md`.
- Zablokowane ścieżki obejmują `HR/`, `pamiec/`, `agent_manager_data/`, `.env*`, `Structure`, `Regulations.md`, `Procedures.md`, `agent_manager.py`, `AGENT_MANAGER.md`, `.gitignore` i `.github/workflows/`. Pracownicy nie mogą usuwać plików. Dozwolone są wybrane typy plików tekstowych i źródłowych.
- Limit pojedynczego pliku wynosi 100 KB, limit zestawu zmian 250 KB, maksymalnie 5 plików na cykl.
- Nie deklaruj, że agent wykonał operację zewnętrzną, jeśli program nie ma odpowiedniego narzędzia.

## Model i koszty

Domyślny model: `google/gemma-4-31b-it:free`. Identyczny identyfikator modelu jest używany dla wszystkich pracowników. Darmowy wariant ma limity i może być czasowo niedostępny.

## Konfiguracja

Plik `.env`:
```env
OPENROUTER_API_KEY=sk-or-v1-TWOJ_KLUCZ
OPENROUTER_MODEL=google/gemma-4-31b-it:free
GITHUB_TOKEN=TWÓJ_FINE_GRAINED_TOKEN
GITHUB_REPOSITORY=Jadwigowka/AI_corpo
GITHUB_BRANCH=main
AGENT_CYCLE_INTERVAL_MINUTES=240
```

OpenRouter: https://openrouter.ai/keys

GitHub token jest używany tylko przez funkcje zarządzania kandydatami. Utwórz Fine-grained PAT ograniczony do `Jadwigowka/AI_corpo` z uprawnieniem `Contents: Read and write`. Przechowuj tokeny wyłącznie w lokalnym `.env`; nigdy nie commituj sekretów.

## Zarządzanie kandydatami

Dotychczasowe GUI zarządzania kandydatami pozostaje w kodzie, ale głównym ekranem uruchamiania jest teraz Control Center. Operacje dodawania i usuwania kandydatów nadal korzystają z GitHub API i ograniczeń statusu opisanych w kodzie.

## Wymagania

- Python 3.10+
- Tkinter
- Połączenie z internetem
- Klucz OpenRouter
- GitHub token tylko wtedy, gdy korzystasz z operacji zarządzania kandydatami
