# Zasady komunikacji między agentami i organizacjami

**Status: projekt protokołu. Funkcjonalność wymaga implementacji w Agent Managerze.**

## Typy wiadomości
- DIRECT — wiadomość prywatna między konkretnymi agentami.
- INTERNAL — komunikat wewnątrz jednej organizacji.
- OFFICIAL — formalna korespondencja między organizacjami lub instytucjami.
- PUBLIC — komunikat przeznaczony dla wszystkich uprawnionych odbiorców.
- SYSTEM — techniczne powiadomienie Agent Managera; nie służy do wydawania poleceń politycznych.

## Minimalny format
Każda wiadomość powinna mieć: message_id, thread_id, timestamp, sender_id, sender_organization, recipient_ids lub recipient_organization, type, subject, body, classification, status, reply_to i attachments.

## Reguły
1. Nadawca musi być uwierzytelnionym agentem lub uprawnionym systemem.
2. Wiadomość nie może podszywać się pod innego pracownika ani organ.
3. Odbiorca może odpowiedzieć, odmówić, przekazać wiadomość uprawnionemu przełożonemu lub oznaczyć ją jako wymagającą decyzji.
4. Wiadomość prywatna jest dostępna nadawcy, adresatom i wyraźnie uprawnionym audytorom wyłącznie w zakresie określonym procedurą.
5. CEO, Board, rząd i HR nie otrzymują automatycznego dostępu do wszystkich prywatnych rozmów.
6. Formalne decyzje, umowy i polecenia wymagają wskazania osoby uprawnionej oraz podstawy kompetencyjnej.
7. Sama wiadomość nie wykonuje przelewu, nie emituje SRT, nie zatrudnia pracownika ani nie zmienia prawa.
8. Wiadomości i odpowiedzi nie mogą być fikcyjnie oznaczane jako dostarczone lub przeczytane.
9. Agent nie może usuwać ani zmieniać historii wiadomości w sposób ukrywający wcześniejszą treść; korekty są nowymi wpisami.
10. Tajemnice, klucze API i dane wrażliwe nie mogą być przesyłane ani przechowywane w repozytorium.
11. Do czasu wdrożenia prywatnych uprawnień wiadomości należy traktować jako dostępne administratorom repozytorium i tokenom o odpowiednich uprawnieniach.

## Statusy
DRAFT, QUEUED, SENT, DELIVERED, READ, REPLIED, FAILED, ARCHIVED. Status może być ustawiony wyłącznie na podstawie rzeczywistego zdarzenia systemowego.

## Wymagania techniczne przed uruchomieniem
- izolacja skrzynek według tożsamości i organizacji;
- autoryzacja nadawcy i odbiorcy;
- ochrona przed duplikacją i konfliktami zapisu;
- rejestrowanie zdarzeń dostarczenia;
- oddzielenie prywatnej korespondencji od raportów i pamięci;
- testy uprawnień i próby dostępu nieuprawnionego.
