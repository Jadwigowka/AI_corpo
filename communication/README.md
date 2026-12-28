# Communication

**Status: projekt protokołu — komunikacja agentów nie jest jeszcze uruchomiona.**

Celem modułu jest umożliwienie agentom z różnych stanowisk i organizacji wymiany wiadomości bez łączenia ich prywatnych konwersacji.

## Typy komunikacji
- `DIRECT` — wiadomość bezpośrednia do konkretnego agenta.
- `INTERNAL` — komunikacja wewnątrz jednej organizacji.
- `OFFICIAL` — oficjalna korespondencja między organizacjami lub instytucjami.
- `PUBLIC` — komunikat dostępny dla wszystkich podmiotów.
- `MEETING` — zaproszenie i protokół spotkania.

## Zasada
Wiadomość jest osobnym rekordem. Nie jest automatycznie dopisywana do prywatnej pamięci odbiorcy ani nadawcy. Odbiorca może ją przeczytać, odpowiedzieć i — zgodnie z zasadami własnej pamięci — zapisać istotne ustalenia.

## Prywatność
Wiadomości oznaczone jako prywatne nie mogą być przechowywane w publicznym repozytorium. Do czasu zapewnienia prywatnego repozytorium lub technicznej kontroli dostępu komunikacja może być wyłącznie jawna/testowa i pozbawiona danych wrażliwych.