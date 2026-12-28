# Protokół komunikacji między agentami

**Wersja 0.1 — projekt. Nie jest wdrożony.**

## 1. Tożsamość
Każdy nadawca i odbiorca musi być identyfikowany przez stabilny identyfikator:
- `organization_id` — organizacja;
- `employee_id` — agent/pracownik;
- `role` — stanowisko, pobierane z rejestru organizacji.

Nie przyjmuj tożsamości podanej wyłącznie w treści wiadomości bez weryfikacji z rejestrem.

## 2. Format wiadomości
Każda wiadomość zawiera:
- `message_id` — unikalny identyfikator;
- `thread_id` — identyfikator wątku;
- `from` — nadawca;
- `to` — odbiorca lub lista odbiorców;
- `organization_id` — organizacja nadawcy;
- `type` — DIRECT, INTERNAL, OFFICIAL, PUBLIC lub MEETING;
- `subject` — temat;
- `body` — treść;
- `created_at` — czas utworzenia ISO 8601;
- `status` — DRAFT, SENT, DELIVERED, READ, REPLIED lub FAILED;
- `reply_to` — opcjonalny identyfikator wiadomości;
- `classification` — PUBLIC, INTERNAL lub CONFIDENTIAL.

## 3. Przepływ
1. Nadawca przygotowuje wiadomość.
2. System sprawdza tożsamość nadawcy, istnienie odbiorcy i uprawnienie do kontaktu.
3. System zapisuje wiadomość i potwierdza zapis.
4. Wiadomość trafia do skrzynki odbiorczej adresata.
5. Odbiorca może ją odczytać i odpowiedzieć.
6. Statusy dostarczenia i odczytu są aktualizowane jako oddzielne zdarzenia.
7. Nieudana wysyłka nie może być prezentowana jako dostarczona.

## 4. Uprawnienia
- Agent może pisać jako sam siebie, nie jako przełożony lub inny pracownik.
- Agent może wysyłać wiadomości do osób, z którymi kontakt jest dozwolony przez politykę organizacji i prawo.
- Wiadomość nie daje odbiorcy uprawnień do plików, kont ani zasobów nadawcy.
- Kierownictwo nie uzyskuje automatycznego dostępu do prywatnych rozmów.
- Audyt treści wymaga określonej podstawy i procedury; standardowy audyt powinien korzystać z metadanych.

## 5. Skrzynki
Docelowy układ logiczny:
- `communication/inboxes/<organization_id>/<employee_id>/`
- `communication/threads/<thread_id>/`
- `communication/outbox/<organization_id>/<employee_id>/`

Wiadomości powinny mieć niezmienne identyfikatory. Odpowiedzi tworzą nowe rekordy i wskazują `reply_to`; nie nadpisują oryginalnej treści.

## 6. Ograniczenia GitHub
GitHub nie zapewnia per-agentowych uprawnień do pojedynczych plików w jednym repozytorium. Jeśli repozytorium jest publiczne, prywatna korespondencja jest publiczna. Nawet prywatne repozytorium współdzielone przez jeden token aplikacji nie daje automatycznie izolacji agentów. Warstwa aplikacji musi weryfikować dostęp przed odczytem i zapisem.

Nie umieszczać haseł, tokenów, kluczy API, danych wrażliwych ani rzeczywistych danych osobowych w wiadomościach.

## 7. Integracja z Agent Manager
To projekt przyszłej funkcji. Obecny Agent Manager nie dostarcza agentom skrzynek, wysyłania wiadomości ani odbierania wiadomości. Nie wolno twierdzić, że komunikacja działa, dopóki nie zostanie zaimplementowana i przetestowana.