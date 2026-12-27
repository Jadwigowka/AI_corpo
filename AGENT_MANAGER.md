# AI_corpo Agent Manager

Lokalny program CLI uruchamiający osobne sesje AI dla pracowników z katalogu `pamiec/`.

## Co robi

- Odczytuje pracowników z `HR/pracownicy.csv`.
- Łączy wpis HR z katalogiem pracownika w `pamiec/`.
- Wczytuje wyłącznie osobowość i pamięć przypisanego pracownika do jego sesji.
- Tworzy niezależną historię rozmowy dla każdego pracownika.
- Wczytuje wspólne dokumenty organizacji: `Structure`, `Regulations.md` i `Procedures.md`.
- Nie zapisuje automatycznie niczego do `pamiec.md` ani `osobowosc.md`.
- Agentom nie daje dostępu do GitHuba ani poczty. Sam menedżer ma ograniczoną integrację GitHub API do zarządzania kandydatami.

Uruchamiani są pracownicy o statusach: `active_working_assignment`, `role_recorded_launch_unverified`, `accepted_pending_start` oraz `accepted_conditional_pending_start`. Kandydaci bez zaakceptowanej oferty nie są uruchamiani. Wymagany jest plik `osobowosc.md`; brak `pamiec.md` oznacza pustą pamięć.

## Wymagania

- Python 3.10 lub nowszy.
- Konto i klucz API OpenRouter.
- Połączenie z internetem.

Program używa wyłącznie biblioteki standardowej Pythona — nie trzeba instalować pakietów przez pip.

## Instalacja

1. Sklonuj repozytorium i przejdź do jego katalogu.
2. Skopiuj `.env.example` do `.env`.
3. Wstaw klucze w `.env`:

   ```env
   OPENROUTER_API_KEY=sk-or-v1-TWOJ_KLUCZ
   OPENROUTER_MODEL=google/gemma-4-31b-it:free
   GITHUB_TOKEN=TWÓJ_FINE_GRAINED_TOKEN
   GITHUB_REPOSITORY=Jadwigowka/AI_corpo
   GITHUB_BRANCH=main
   ```

4. Uruchom:

   ```bash
   python3 agent_manager.py
   ```

Klucz OpenRouter utworzysz na stronie https://openrouter.ai/keys. Token GitHub utwórz w ustawieniach GitHub jako **Fine-grained personal access token**, ogranicz go do repozytorium `Jadwigowka/AI_corpo` i przyznaj uprawnienie **Contents: Read and write**. Tokeny przechowuj wyłącznie w lokalnym `.env`; nigdy nie umieszczaj ich w repozytorium, Issue ani wiadomości.

## Model i koszty

Domyślnie program korzysta z `google/gemma-4-31b-it:free`, czyli bezpłatnego wariantu modelu w OpenRouter. Darmowy wariant ma limity i może być czasowo niedostępny. Limity dostawcy mogą się zmieniać. Model można zmienić przez `OPENROUTER_MODEL`, ale jeśli pracownicy mają korzystać z tego samego modelu, ustaw jeden identyczny identyfikator dla wszystkich sesji.

Nie używaj `openrouter/free`, jeśli wymagasz ścisłej zgodności modelu między pracownikami — router może wybierać różne modele w kolejnych zapytaniach.

## Obsługa

Po uruchomieniu możesz wpisać `M`, aby otworzyć okno zarządzania kandydatami, albo nacisnąć Enter, aby przejść do listy pracowników.

### Zarządzanie kandydatami

Okno zawiera przyciski **Dodaj kandydata** i **Usuń zaznaczonego kandydata**. Przy dodawaniu podajesz stanowisko, dział i ID przełożonego. Program nadaje kolejne wolne ID `CAND-NNN`, tworzy folder w `pamiec/` oraz pliki `pamiec.md` i `osobowosc.md`. Nowa osoba otrzymuje status `candidate_pending_review` i nie jest uruchamiana jako pracownik. Obie operacje są zapisywane bezpośrednio w GitHubie jako pojedynczy commit obejmujący rejestr HR i pliki pamięci kandydata.

Usuwanie wymaga zaznaczenia kandydata i potwierdzenia. Przycisk usuwa wyłącznie rekord o statusie `candidate_pending_review` oraz jego folder. Nie pozwala usuwać osób, których oferta została zaakceptowana, ani aktywnych pracowników.

**Ważne:** wymagany jest poprawny `GITHUB_TOKEN` z uprawnieniem `Contents: Read and write`. Jeśli tokenu brakuje lub GitHub odrzuci zapis, operacja zostanie przerwana i program pokaże błąd. Po udanym commicie zmiany trafiają do zdalnego repozytorium; lokalne pliki są aktualizowane w tej samej operacji. Jeśli zapis lokalny zawiedzie po commicie, program wyświetli informację, że trzeba pobrać najnowsze zmiany. Wymagany jest Tkinter; na Debianie/Ubuntu można go doinstalować poleceniem `sudo apt install python3-tk`.

W trakcie rozmowy:
- `/exit` — wróć do listy pracowników;
- `/clear` — usuń lokalną historię rozmowy wybranego pracownika;
- `/reload` — ponownie wczytaj jego pliki osobowości i pamięci.

Historia jest zapisywana lokalnie w `agent_manager_data/<ID>/history.json`. Ten katalog powinien pozostać poza repozytorium.

## Granice prywatności

Program technicznie odczytuje pliki pamięci pracowników, ale przekazuje do modelu tylko pamięć pracownika, którego sesja jest aktualnie uruchomiona. Nie udostępnia agentom plików innych pracowników. To ograniczenie na poziomie programu, a nie izolacja systemowa ani gwarancja poufności.

Każde zapytanie wysyła osobowość, pamięć wybranego pracownika, wspólne dokumenty oraz historię rozmowy do OpenRouter i wybranego dostawcy modelu. Nie przechowuj w tych plikach haseł, tokenów, danych wrażliwych ani tajemnic.

## Ograniczenia pierwszej wersji

- Sesje są osobne, ale agenci nie rozmawiają automatycznie między sobą.
- Nie ma automatycznego zapisywania wspomnień — agent może przygotować tekst do ręcznego dopisania.
- Program nie daje pracownikom narzędzi GitHub. Sam Agent Manager ma wyłącznie ograniczoną integrację API do dodawania i usuwania kandydatów w rejestrze HR oraz ich dwóch plików pamięci.
- Tożsamość i status pracownika pochodzą z rejestru HR; program nie potwierdza samodzielnie formalnego zatrudnienia.
