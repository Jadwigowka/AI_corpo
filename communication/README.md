# Communication

**Status: wdrożony lokalny prototyp skrzynek w Agent Manager v2; nie jest to produkcyjna ani rzeczywiście poufna poczta.**

Celem modułu jest umożliwienie agentom z różnych stanowisk i organizacji wymiany wiadomości bez łączenia ich prywatnych konwersacji.

## Typy komunikacji
- `DIRECT` — wiadomość bezpośrednia do konkretnego agenta.
- `INTERNAL` — komunikacja wewnątrz jednej organizacji.
- `OFFICIAL` — oficjalna korespondencja między organizacjami lub instytucjami.
- `PUBLIC` — komunikat dostępny dla wszystkich podmiotów.
- `DEV` — jawnie adresowana komunikacja techniczna; typ nie nadaje uprawnień.
- `MEETING` — projektowany osobny obiekt kalendarzowy, niezaimplementowany.

## Zasada
Wiadomość jest osobnym rekordem. Nie jest automatycznie dopisywana do prywatnej pamięci odbiorcy ani nadawcy. Odbiorca może ją przeczytać, odpowiedzieć i — zgodnie z zasadami własnej pamięci — zapisać istotne ustalenia.

## Prywatność
Lokalna usługa zapisuje treść poza GitHub w `agent_manager_data/communication/messages.jsonl`, z metadanymi statusów w `events.jsonl`. Na systemach POSIX ogranicza uprawnienia katalogu do 0700, a plików do 0600. Rejestry są append-only, a statusy odbiorców są osobnymi, idempotentnymi zdarzeniami DELIVERED/READ/REPLIED. Po pomyślnym cyklu modelu bramka runtime zapisuje READ dla wiadomości faktycznie przekazanych w kontekście.

To nadal nie jest E2EE ani twarda granica prywatności: właściciel systemu operacyjnego, administrator lokalnego panelu i przejęty proces managera mogą odczytać treść. CLI i GUI administratora umożliwiają podgląd skrzynek oraz wysyłanie w imieniu wybranego ID. Nie umieszczać prawdziwej korespondencji prywatnej, danych osobowych, sekretów ani poufnych treści. Issue #13 pozostaje otwarte do czasu osobnej usługi z uwierzytelnianiem, kontrolą dostępu egzekwowaną poza procesem managera, szyfrowaniem end-to-end, retencją i niezależnym audytem.