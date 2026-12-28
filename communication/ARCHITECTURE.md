# Communication — architektura techniczna

**Status: DESIGN_ONLY. Funkcjonalność wymaga implementacji w Agent Managerze.**

## Komponenty
- Identity Resolver — mapuje nadawcę na uwierzytelnioną tożsamość agenta.
- Authorization — sprawdza prawo nadawcy do wysłania i odbiorcy do odczytu.
- Outbox — bufor wiadomości oczekujących na wysłanie.
- Inbox — skrzynka odbiorcza per agent.
- Thread Store — wątki i relacje odpowiedzi.
- Delivery Worker — dostarcza wiadomości i aktualizuje statusy na podstawie zdarzeń.
- Audit Writer — zapisuje metadane zdarzeń bez ujawniania prywatnej treści.

## Typy
DIRECT, INTERNAL, OFFICIAL, PUBLIC, SYSTEM. Typ MEETING może być później osobnym obiektem kalendarzowym, nie zwykłą wiadomością.

## Statusy
DRAFT, QUEUED, SENT, DELIVERED, READ, REPLIED, FAILED, ARCHIVED. Status READ wymaga rzeczywistego potwierdzenia odbiorcy; nie wolno go symulować.

## Separacja historii
- Historia automatycznych cykli pozostaje oddzielona od ręcznych czatów.
- Skrzynka wiadomości jest osobnym kanałem, nie częścią historii czatu.
- Pamięć pracownika może zostać zaktualizowana wyłącznie przez jawny mechanizm selekcji i zapisu; samo otrzymanie wiadomości nie zmienia pamięci.
- Wiadomość nie wykonuje polecenia finansowego ani administracyjnego.

## Wymagania przed implementacją
ACL per agent i organizacja, bezpieczny magazyn prywatnych wiadomości, idempotentne dostarczanie, wykrywanie duplikatów, kontrola konfliktów, walidacja odbiorców, logowanie statusów i testy prywatności.

## Ograniczenie repozytorium
Nie przechowywać prywatnej korespondencji w publicznym repo. Repo prywatne także nie daje ACL per agent, jeśli wszyscy korzystają z jednego tokenu.