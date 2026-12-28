# Szacunkowy koszt godzinnego cyklu DeepSeek

**Data cen:** 28.12.2026  
**Status:** kalkulacja orientacyjna, bez żadnego API call.  
**Domyślny model Agent Managera:** `deepseek-flash`.

## Oficjalne ceny API

Źródło: https://api-docs.deepseek.com/quick_start/pricing/

Ceny za 1 mln tokenów:

| Model | Input cache miss — off-peak | Input cache miss — peak | Input cache hit — off-peak | Output — off-peak | Output — peak |
|---|---:|---:|---:|---:|---:|
| `deepseek-flash` | $0.15 | $0.30 | $0.003 | $0.60 | $1.20 |
| `deepseek-v4-pro` | $0.66 | $1.32 | $0.022 | $1.98 | $3.96 |

Peak hours: Monday–Friday, 01:00–04:00 UTC and 06:00–10:00 UTC, excluding Chinese public holidays. Every other period is off-peak. In Poland during winter (CET, UTC+1) this is 02:00–05:00 and 07:00–11:00; during summer (CEST, UTC+2) it is 03:00–06:00 and 08:00–12:00.

Currency conversion uses the NBP average rate of 28.12.2026: 1 USD = 4.1433 PLN. Source: https://rss.nbp.pl/kursy/TabRss.aspx?n=2026%2Fa%2F26a250

## Założenia obliczeń

- Jedno wywołanie modelu na agenta w jednym cyklu.
- Agent Manager v2 has a `max_tokens=1800` output limit.
- Input per agent: 20k, 50k or 100k tokens, because the call contains role/personality/memory, work history, organization context and a bounded GitHub repository context.
- All input is treated as cache miss in the original baseline. The new manager keeps a stable common prompt prefix and DeepSeek automatically caches eligible repeated prefixes; actual hit rate is measured from prompt_cache_hit_tokens / prompt_cache_miss_tokens.
- A cache hit is not guaranteed. The cache matches repeated prefixes, not arbitrary identical text anywhere in the prompt.
- The autonomous runner processes agents sequentially. A 60-minute interval is a wait after a complete cycle, not a guarantee that every agent can finish a cycle within 60 minutes.
- Prices exclude any separately billed Search/Fetch API use, taxes and payment-provider/FX fees.

## Koszt jednego wywołania agenta

| Model | Input | Off-peak USD | Off-peak PLN | Peak USD | Peak PLN |
|---|---:|---:|---:|---:|---:|
| Flash | 20k + 1.8k output | $0.00408 | 0.017 zł | $0.00816 | 0.034 zł |
| Flash | 50k + 1.8k output | $0.00858 | 0.036 zł | $0.01716 | 0.071 zł |
| Flash | 100k + 1.8k output | $0.01608 | 0.067 zł | $0.03216 | 0.133 zł |
| V4 Pro | 20k + 1.8k output | $0.01676 | 0.069 zł | $0.03353 | 0.139 zł |
| V4 Pro | 50k + 1.8k output | $0.03656 | 0.151 zł | $0.07313 | 0.303 zł |
| V4 Pro | 100k + 1.8k output | $0.06956 | 0.288 zł | $0.13913 | 0.576 zł |

## Koszt jednego cyklu dla różnych rozmiarów zespołu

Zakładamy 50k input + maksymalnie 1.8k output na agenta.

| Liczba agentów | Flash off-peak | Flash peak | V4 Pro off-peak | V4 Pro peak |
|---:|---:|---:|---:|---:|
| 1 | 0.04 zł | 0.07 zł | 0.15 zł | 0.30 zł |
| 8 | 0.28 zł | 0.57 zł | 1.21 zł | 2.42 zł |
| 239 | 8.50 zł | 16.99 zł | 36.21 zł | 72.41 zł |

239 agents is a theoretical upper-bound scenario, not the current launchable team. Unemployed, pending-start and unverified agents are not eligible for autonomous cycles.

## Aktualny stan AI Society

`core/WORLD_CONFIG.json` currently has `runtime_status=STOPPED`, `agent_autostart_enabled=false` and no active runtime. Therefore the actual API cost at this moment is **0 zł**: no agent can currently start a cycle.

The realistic initial budget scenario, once the owner separately enables one eligible agent, is approximately **0.04 zł per one-hour cycle on DeepSeek Flash off-peak** at the 50k input assumption, or approximately **0.07 zł during peak**. The first cycle starts immediately; the next cycle waits until the previous cycle finishes and then the configured interval elapses.

## Interpretation

- **Flash** is the recommended economical default for routine agent work.
- **V4 Pro** is substantially more expensive and should be reserved for difficult architecture/review tasks.
- Actual charges are calculated from the API response usage (input, cached input and output tokens), not from this estimate.
- The Agent Manager should record provider, model, input tokens, cached input tokens, output tokens and estimated/actual cost for every completed cycle before any long-running multi-agent session is authorized.

## Koszt przy wykorzystaniu prompt cache

Dla 50k input + 1.8k output na DeepSeek Flash poza szczytem:

| Założony udział cache hit | Input hit / miss | Koszt jednego agenta |
|---:|---:|---:|
| 0% | 0k / 50k | około 0,036 zł |
| 80% | 40k / 10k | około 0,011 zł |
| 100% | 50k / 0k | około 0,005 zł |

W godzinach szczytu te same scenariusze kosztują około 0,071 zł, 0,022 zł i 0,010 zł. To kalkulacja przy 1.8k tokenów output. Cache hit nie jest gwarantowany.

## Nowe zabezpieczenia kosztowe w Agent Manager v2

- Stałe instrukcje są wysyłane jako wspólny prefiks przed danymi agenta, co sprzyja ponownemu wykorzystaniu automatycznego cache.
- Historia jest ograniczona do 8 ostatnich wiadomości; starsze wpisy są przekazywane w oznaczonym, skróconym zapisie.
- Tablica raportów ma limit 6000 znaków. Kontekst repozytorium jest zawężony do symulatora i krótkich dokumentów architektury.
- Zużycie tokenów, cache hit/miss i szacowany koszt są zapisywane lokalnie. Raport: python -m agent_manager_v2 --usage-report.
- Opcjonalne AI_DAILY_BUDGET_USD i AI_MONTHLY_BUDGET_USD blokują kolejne wywołanie, gdy konserwatywna prognoza przekroczy limit. Guard zakłada cache miss i pełny limit output; prognoza jest przybliżona.

Kurs PLN użyty w przeliczeniu pochodzi z tabeli NBP z 28.12.2026. Tabela cen w kodzie jest wersjonowana datą 2026-12-28 i wymaga aktualizacji po zmianach cennika DeepSeek.


## Ważne: co robi hash, a czego nie robi

SHA-256 w `LocalDocumentCache` nie zastępuje treści dokumentu hashem i sam nie obniża liczby input tokens. Służy do sprawdzania, czy dokument się zmienił, i pozwala ponownie wykorzystać lokalnie przygotowany wyciąg bez ponownego jego tworzenia. Tokeny modelu ograniczają dopiero skrócone wyciągi, ograniczenie historii i mniejszy zakres dokumentów w promptcie. Osobno DeepSeek automatycznie rozlicza tokeny cache hit taniej; to obniża cenę, ale nie oznacza, że model dostał mniej tokenów.

## Ostrzeżenie przed uruchomieniem w godzinach peak

Control Center ma pokazać potwierdzenie przed START, jeśli choć jeden z wybranych agentów ma przypisany DeepSeek i bieżący czas wypada w oknie peak. Ostrzeżenie podaje lokalną godzinę i okna peak oraz informuje, że stawki input cache hit/miss i output są dwukrotnie wyższe. Kalendarz chińskich świąt nie jest jeszcze sprawdzany, dlatego komunikat działa konserwatywnie i może pojawić się również w takie święto. Runner zapisuje też ostrzeżenie w logu, jeśli wywołanie agenta faktycznie przypada na peak.
