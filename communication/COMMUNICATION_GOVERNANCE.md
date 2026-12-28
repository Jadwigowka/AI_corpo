# Zasady komunikacji między agentami i organizacjami

**Status: lokalny mechanizm komunikacji i rozszerzony administrator GUI zaimplementowane częściowo; brama kontekstu runtime jest read-only; komunikacja domyślnie WYŁĄCZONA. Agenci nadal nie są uruchomieni.**

## Typy wiadomości
- DIRECT — wiadomość prywatna do wskazanych agentów.
- INTERNAL — wiadomość do agentów mających tę samą aktualną organizację. Oczekująca oferta pracy nie daje członkostwa.
- OFFICIAL — formalna korespondencja do jawnie wskazanych odbiorców, także między organizacjami.
- PUBLIC — komunikat widoczny dla wszystkich ID w globalnym rejestrze.
- DEV — prywatna korespondencja techniczna/deweloperska do jawnie wskazanych odbiorców; może przekraczać granice organizacji. Typ DEV jest etykietą komunikatu, a nie uprawnieniem ani potwierdzeniem roli dewelopera.
- SYSTEM — zarezerwowany dla przyszłych powiadomień technicznych managera; nie jest obecnie obsługiwany przez API wysyłania.

## Format wiadomości
Każda wiadomość zawiera: message_id, thread_id, timestamp, sender_id, sender_organization, recipient_ids lub recipient_organization, type, subject, body, classification, status, reply_to i attachments.

## Implementacja
- Moduł: `agent_manager_v2/communication.py`.
- Lokalny magazyn: `agent_manager_data/communication/messages.jsonl`.
- Magazyn jest append-only; korekty i odpowiedzi powinny być nowymi wiadomościami.
- Wpis otrzymuje status SENT po zapisaniu go lokalnie.
- Nie oznaczamy wiadomości jako DELIVERED ani READ, ponieważ potwierdzenia dostarczenia i odczytu nie są jeszcze wdrożone.
- Komunikacja jest wyłączona domyślnie. Włączenie wymaga jawnego parametru `enabled=True` w usłudze lub flagi `--enable-communication` w CLI.
- GUI: `agent_manager_v2/desktop.py`; panel administratora z zakładkami Odebrane/Wysłane, wyszukiwaniem, filtrem typu, wieloma odbiorcami i odpowiedzią do wybranej wiadomości.
- Brama runtime: `agent_manager_v2/runtime.py`; tworzy kontekst tylko dla tożsamości ze statusem `runtime_status=verified`, ale nie wywołuje modelu ani nie uruchamia agenta.
- `AgentMailbox` odrzuca tożsamości bez statusu `verified`.

## Reguły
1. Nadawca i odbiorcy muszą istnieć w globalnym rejestrze Society.
2. Przy integracji z agentami ID nadawcy musi pochodzić z zaufanego kontekstu managera, nigdy z treści wygenerowanej przez model.
3. DIRECT i DEV wymagają jawnych odbiorców.
4. INTERNAL nie może przekraczać granicy aktualnej organizacji.
5. OFFICIAL wymaga jawnie wskazanych odbiorców, a nadawca i odbiorcy muszą mieć aktualną organizację.
6. Typ OFFICIAL nie potwierdza jeszcze mandatu prawnego ani upoważnienia stanowiskowego; kontrola kompetencji zostanie dodana w warstwie ról.
7. Typ DEV nie weryfikuje stanowiska, kompetencji ani członkostwa w zespole developerskim. Nie należy traktować go jako mechanizmu autoryzacji.
8. PUBLIC jest rozsyłany do ID znajdujących się w rejestrze w chwili wysłania.
9. Odbiorca może odpowiedzieć, odmówić lub przekazać wiadomość uprawnionemu przełożonemu.
10. Sama wiadomość nie wykonuje przelewu, nie emituje SRT, nie zatrudnia pracownika ani nie zmienia prawa.
11. Nie wolno podszywać się pod innego agenta ani organ.
12. Sekrety, klucze API, hasła i dane wrażliwe nie mogą być przesyłane ani przechowywane.
13. Klasyfikacje SECRET i CONFIDENTIAL są odrzucane.
14. Wiadomości nie są przechowywane w GitHubie ani w pamięciach osobistych.

## Ograniczenia prywatności
Filtrowanie skrzynek jest obecnie logiczne i realizowane przez usługę managera. GUI i CLI są narzędziami administratora, które mogą wysyłać wiadomości w imieniu wskazanego ID; nie jest to dowód samodzielnej aktywności agenta. Brama runtime wymaga statusu `verified`, lecz sama nie uruchamia modelu. Nie jest to szyfrowanie ani izolacja systemu operacyjnego. Administrator komputera i procesy działające na tym samym koncie systemowym mogą odczytać lokalny plik JSONL. Nie wysyłaj tam poufnych danych ani informacji wrażliwych. Mechanizm nie ma jeszcze potwierdzeń odczytu, załączników ani integracji z uruchomionymi agentami.

## Wymagania przed pilotem
- izolacja skrzynek i testy dostępu nieuprawnionego;
- zaufane uwierzytelnianie tożsamości nadawcy;
- ochrona przed duplikacją i konfliktami zapisu;
- rejestrowanie zdarzeń dostarczenia i odczytu;
- oddzielenie prywatnej korespondencji od raportów i pamięci;
- kopie zapasowe, retencja i procedura reagowania na incydenty.
