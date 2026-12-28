# AI_corpo Agent Manager

Lokalny panel sterowania uruchamiający osobne sesje AI dla pracowników z rejestru HR.

## Uruchamianie

1. Skonfiguruj lokalny plik `.env` według `.env.example`.
2. Uruchom:
   ```bash
   python3 agent_manager.py
   ```
3. Otworzy się okno **AI_corpo Control Center**.
4. Wybierz dostawcę i dokładny identyfikator modelu, a następnie przypisz go domyślnie, do działu albo do zaznaczonych pracowników.
5. Uruchom wszystkich pracowników, cały dział albo tylko zaznaczone osoby.
6. **STOP** zatrzymuje kolejne cykle; bieżące zapytanie API może zakończyć się przed zatrzymaniem.

## Co robi Control Center

- Odczytuje pracowników z `organizations/corporations/AI-CORPO-000/HR/pracownicy.csv`, ich indywidualne pliki `osobowosc.md` i `pamiec.md` z `personal_memory/<AGENT_ID>/` (w okresie przejściowym obsługiwana jest też stara ścieżka), oraz wspólne dokumenty organizacji.
- Uruchamia osobną historię rozmowy dla każdego pracownika.
- Pracownicy wybierają zadania odpowiednie do stanowiska i przygotowują raporty/rezultaty.
- Pracownicy są obsługiwani kolejno. Raport poprzednika trafia na wspólną tablicę korporacyjną, którą widzą następni pracownicy w cyklu.
- Statusy, postęp i błędy są widoczne w dzienniku panelu.
- Dostawcę i model można ustawić globalnie, osobno dla działu lub dla pojedynczego pracownika. Indywidualne ustawienie ma najwyższy priorytet.
- Konfiguracja przypisań jest zapisywana lokalnie w `agent_manager_data/model_assignments.json`; nie jest wysyłana do GitHuba.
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
- Zablokowane ścieżki obejmują `organizations/corporations/AI-CORPO-000/HR/`, całe `personal_memory/`, `agent_manager_data/`, `.env*`, `organizations/corporations/AI-CORPO-000/Structure`, `organizations/corporations/AI-CORPO-000/Regulations.md`, `organizations/corporations/AI-CORPO-000/Procedures.md`, `agent_manager.py`, `AGENT_MANAGER.md`, `.gitignore` i `.github/workflows/`. Pracownicy nie mogą usuwać plików. Dozwolone są wybrane typy plików tekstowych i źródłowych.
- Limit pojedynczego pliku wynosi 100 KB, limit zestawu zmian 250 KB, maksymalnie 5 plików na cykl.
- Nie deklaruj, że agent wykonał operację zewnętrzną, jeśli program nie ma odpowiedniego narzędzia.

## Dostawcy API i przypisywanie modeli

Panel obsługuje zgodne z formatem OpenAI API punkty końcowe:
- OpenRouter — `OPENROUTER_API_KEY`; domyślny model z `OPENROUTER_MODEL`.
- Alibaba Cloud Model Studio / Qwen — `ALIBABA_API_KEY`; endpoint kompatybilny z OpenAI w regionie Singapur.
- Groq — `GROQ_API_KEY`.
- Google Gemini — `GEMINI_API_KEY`; endpoint OpenAI-compatible.

Identyfikator modelu wpisuje użytkownik zgodnie z aktualną ofertą i dostępnością u dostawcy. Domyślne nazwy w GUI są jedynie propozycjami startowymi; nie gwarantują darmowego dostępu ani aktywnego modelu.

Kolejność rozstrzygania ustawień:
1. Indywidualne przypisanie pracownika.
2. Przypisanie jego działu.
3. Ustawienie domyślne.
4. Wartość `OPENROUTER_MODEL` dla domyślnego OpenRouter albo model domyślny danego dostawcy.

Klucze należy dodać do lokalnego pliku `.env`. Nie wpisuj ich do `agent_manager_data/model_assignments.json`, repozytorium ani pamięci pracowników. Sprawdź limity, zasady retencji danych i warunki darmowego planu u dostawcy przed uruchomieniem większej liczby agentów. Brak klucza wybranego dostawcy powoduje błąd danego pracownika; program nie przełącza go po cichu na inny model.

### Plik `.env`

Przykład:
```env
OPENROUTER_API_KEY=
OPENROUTER_MODEL=google/gemma-4-31b-it:free
ALIBABA_API_KEY=
GROQ_API_KEY=
GEMINI_API_KEY=
GITHUB_TOKEN=
GITHUB_REPOSITORY=Jadwigowka/AI_corpo
GITHUB_BRANCH=main
AGENT_CYCLE_INTERVAL_MINUTES=240
```

## Zarządzanie kandydatami

Dotychczasowe GUI zarządzania kandydatami pozostaje w kodzie, ale głównym ekranem uruchamiania jest teraz Control Center. Operacje dodawania i usuwania kandydatów nadal korzystają z GitHub API i ograniczeń statusu opisanych w kodzie.

## Wymagania

- Python 3.10+
- Tkinter
- Połączenie z internetem
- Klucz OpenRouter
- GitHub token tylko wtedy, gdy korzystasz z operacji zarządzania kandydatami


## Pamięć osobista i kariera agenta

Każda osoba ma jeden katalog pamięci `personal_memory/<AGENT_ID>/`, niezależny od korporacji, w której aktualnie pracuje lub do której aplikuje. Zmiana pracodawcy nie przenosi, nie kasuje i nie zmienia identyfikatora pamięci. Rejestr HR właściwej organizacji jest źródłem prawdy o aktualnym zatrudnieniu i statusie aplikacji; Agent Manager przekazuje agentowi nazwę organizacji, stanowisko, dział i status z rejestru. `profil.json` może przechowywać niesekretne dane identyfikacyjne i skrót kariery, ale nie zastępuje rejestru HR.

Nowe katalogi mają nazwę dokładnie taką jak stabilne ID agenta, bez prefiksu `pracownik-` i bez katalogu organizacji. Skrypt `migrate_personal_memory.py` przenosi istniejące katalogi do tego układu. Uruchom go najpierw bez argumentów w trybie podglądu, a następnie z `--apply`, aby wykonać atomową migrację w GitHubie. Agent Manager zachowuje zgodność ze starą ścieżką do czasu migracji.

## Ręczne rozmowy z pracownikami

Zaznacz dokładnie jednego pracownika na liście i kliknij **Otwórz czat z zaznaczonym**. Możesz prowadzić kilka oddzielnych rozmów z tym samym pracownikiem, wracać do zapisanych sesji i tworzyć nowe rozmowy. Każdy ręczny wątek jest zapisywany osobno w `agent_manager_data/<ID>/chats/<CHAT_ID>.json`.

Ręczne rozmowy nie dopisują wiadomości do historii cykli automatycznych (`history.json`). Oba tryby korzystają jednak z aktualnego `pamiec.md` i `osobowosc.md` z `personal_memory/<AGENT_ID>/` (z obsługą starej ścieżki do czasu migracji) oraz wspólnych dokumentów organizacji. Zmiany pamięci są tylko odczytywane — czat nie zapisuje samodzielnie pliku `pamiec.md`.

## Dodatkowy dostawca

- DeepSeek — `DEEPSEEK_API_KEY`, endpoint `https://api.deepseek.com/chat/completions`, domyślna propozycja modelu `deepseek-chat`. Nazwę modelu można zmienić w panelu zgodnie z aktualną ofertą DeepSeek.

Domyślną propozycję modelu Gemini zmieniono na `gemini-3.5-flash-lite` po błędzie niedostępności identyfikatora `gemini-2.5-flash` zgłoszonym przez API.
