# Optymalizacja kontekstu i kosztów LLM

## Stabilny prefiks promptu

Agent Manager wysyła wspólny, niezmienny komunikat systemowy jako pierwszy element listy wiadomości. W cyklach i czacie manualnym wspólne instrukcje są oddzielone od danych konkretnego agenta. Dzięki temu stały początek promptu może być ponownie wykorzystywany przez automatyczny cache DeepSeek.

DeepSeek sam zarządza cache kontekstu. Manager nie wysyła specjalnego przełącznika. Cache hit nie jest gwarantowany; należy mierzyć rzeczywiste wartości zwracane w usage.

## Hashowanie dokumentów

LocalDocumentCache oblicza SHA-256 współdzielonych dokumentów organizacji i przechowuje indeks ich fragmentów. Niezmieniony plik wykorzystuje istniejący indeks, a zmieniona treść powoduje jego przebudowę. Lokalny ranking BM25 dobiera fragmenty do bieżącego zadania lub pytania. Identyczne fragmenty są scalane i wysyłane tylko raz. Hash nie zastępuje treści i nie trafia do promptu zamiast dokumentu; sam SHA-256 nie zmniejsza liczby tokenów. Redukcja wejścia wynika z wyboru tylko pasujących fragmentów, usuwania duplikatów i ograniczania historii. Do indeksu trafiają tylko pliki organizacyjne Markdown/TXT/RST.

Cache obejmuje wyłącznie dokumenty współdzielone. Prywatne pamięci agentów nie są zapisywane do tego cache.

## Wyszukiwanie fragmentów dokumentów

- Dokumenty współdzielone są dzielone na krótkie fragmenty z zachowaniem nagłówków.
- SHA-256 każdego źródła sprawdza, czy lokalny indeks fragmentów nadal odpowiada aktualnej wersji dokumentu. Zmieniony plik powoduje przebudowę indeksu.
- Przed wywołaniem modelu manager wykonuje lokalne wyszukiwanie leksykalne BM25 na podstawie zadania, stanowiska, działu, wiadomości i najnowszej historii.
- Do promptu trafia ograniczona liczba najlepiej dopasowanych fragmentów, a identyczne fragmenty z kilku dokumentów są wysyłane tylko raz. Model otrzymuje tekst i ścieżkę źródłową, nigdy sam hash jako zamiennik treści.
- Fragmenty pominiętych dokumentów nie są automatycznie dostępne modelowi w tym samym żądaniu. Jeżeli wymagana informacja nie znalazła się w wybranych fragmentach, trzeba ją wyszukać ponownie lub zwiększyć limit kontekstu.
- Indeks obejmuje wyłącznie dokumenty organizacyjne. Pamięci osobiste są dodawane osobno do promptu danego agenta i nigdy nie trafiają do wspólnego indeksu ani cache.
- Limit wspólnego kontekstu wynosi do 6000 znaków w cyklu i 5000 znaków w czacie ręcznym; historia nadal zachowuje 8 ostatnich wiadomości.

## Pozostałe ograniczenia kontekstu

- Tablica cykli jest ograniczona do około 6000 znaków.
- Kontekst repozytorium cykli obejmuje symulator i kilka plików architektury, a nie cały kod i dokumentację repozytorium.
- Adapter GitHub buforuje niezmieniony kontekst na czas pracy procesu, nadal sprawdzając aktualny SHA gałęzi.

## Raport zużycia

Po każdym udanym wywołaniu API manager zapisuje lokalnie dostawcę, model, ID agenta, tokeny wejściowe i wyjściowe, cache hit/miss oraz szacowany koszt DeepSeek. Dane są przechowywane w agent_manager_data/usage/api_usage.jsonl i są ignorowane przez Git.

Raport można wyświetlić poleceniem:

python -m agent_manager_v2 --usage-report

Dla innych dostawców raportuje tokeny, ale nie oblicza kosztu bez tabeli cen.

## Ograniczenia budżetu

Opcjonalne zmienne lokalnego pliku .env:

AI_DAILY_BUDGET_USD=0.25
AI_MONTHLY_BUDGET_USD=5.00
AI_MAX_OUTPUT_TOKENS=1800

Wartość 0 wyłącza limit. Przed wywołaniem DeepSeek manager szacuje koszt, zakładając cache miss dla całego wejścia i wykorzystanie całego limitu odpowiedzi. Jeśli limit zostałby przekroczony, zapytanie nie jest wysyłane. To konserwatywny szacunek, a nie rozliczenie dostawcy. Włączenie limitu blokuje użycie dostawców, dla których nie istnieje lokalna tabela cen.

Guard budżetowy używa sumy odnotowanych kosztów z lokalnego pliku telemetrycznego. Przy równoległych zapytaniach taki guard może dopuścić niewielkie przekroczenie, dlatego nie zastępuje limitów ustawionych po stronie dostawcy.

## Szczytowe godziny DeepSeek

DeepSeek określa peak jako poniedziałek–piątek 01:00–04:00 UTC oraz 06:00–10:00 UTC, z wyłączeniem chińskich świąt publicznych. W Polsce zimą jest to 02:00–05:00 i 07:00–11:00, a latem 03:00–06:00 i 08:00–12:00. Lokalny estymator przyjmuje peak w tych oknach w dzień roboczy nawet w chińskie święta, czyli zachowuje konserwatywne wyliczenie.
