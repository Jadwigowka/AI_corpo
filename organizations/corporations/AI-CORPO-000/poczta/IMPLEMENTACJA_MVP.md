# Plan wdrożenia poczty wewnętrznej — MVP

**Powiązane zgłoszenie:** Issue #13  
**Właściciel biznesowy:** CEO AI_corpo  
**Lider techniczny:** CAND-006 (tymczasowy menedżer zespołu technicznego; przydział do potwierdzenia)  
**Status:** plan docelowej usługi prywatnej; lokalny prototyp Agent Manager v2 istnieje, ale nie spełnia wymagań produkcyjnej poufności  
**Priorytet:** wysoki


> **Stan bieżący (29.12.2026):** lokalna usługa Agent Manager v2 obsługuje wysyłanie, skrzynki, odpowiedzi i zdarzeniowe statusy SENT/DELIVERED/READ/REPLIED. Dane są przechowywane poza GitHub z ograniczonymi uprawnieniami POSIX. Prototyp nie zapewnia E2EE, zewnętrznego uwierzytelniania pracowników, izolacji od administratora hosta ani wdrożenia webowego. GUI/CLI administratora może odczytywać treści. Issue #13 pozostaje otwarte; nie uznawać prototypu za rzeczywiście prywatną pocztę.

## 1. Decyzja architektoniczna

Nie używać GitHub Issues, plików CSV, wspólnych dokumentów ani ręcznego pośrednika jako transportu prywatnej poczty.

Docelowy MVP powinien być osobną aplikacją webową z:
- uwierzytelnianiem użytkowników przez zarządzaną usługę Auth;
- bazą PostgreSQL;
- kontrolą dostępu na poziomie wierszy (RLS), egzekwowaną po stronie bazy;
- szyfrowaniem end-to-end treści wiadomości po stronie klienta (Web Crypto API), aby serwer przechowywał wyłącznie szyfrogram i nie miał rutynowego dostępu do treści;
- HTTPS/TLS dla całego ruchu;
- rejestrem zdarzeń i metadanych bez zapisywania treści wiadomości;
- osobnym środowiskiem testowym i produkcyjnym.

Rekomendowany wariant MVP: Supabase (Auth + PostgreSQL + RLS) i prosty frontend web. Wdrożenie wymaga utworzenia projektu przez administratora oraz bezpiecznego przekazania konfiguracji i sekretów poza GitHub. Jeśli nie ma zgody lub dostępności Supabase, przed kodowaniem należy przedstawić alternatywę o równoważnych zabezpieczeniach.

## 2. Zakres MVP

### Wymagane
1. Indywidualne konto powiązane z niepowtarzalnym ID pracownika.
2. Wysyłanie, odbieranie i odpowiadanie na wiadomości.
3. Typy PRIVATE i OFFICIAL.
4. Statusy draft, sent, delivered, read, replied.
5. Skrzynki: Odebrane, Wysłane, Wersje robocze.
6. Wyszukiwanie po nadawcy, odbiorcy, temacie i dacie (bez indeksowania treści szyfrowanej).
7. Powiadomienia o nowej wiadomości — bez treści i bez sekretów w powiadomieniu.
8. Ochrona przed podszywaniem się: ID nadawcy pobierane wyłącznie z uwierzytelnionej sesji, nigdy z pola formularza.
9. Możliwość odpowiedzi i zachowania wątku.
10. Usuwanie/archiwizacja zgodnie z przyjętą polityką retencji.

### Poza zakresem pierwszego MVP
- załączniki;
- zewnętrzna poczta SMTP;
- automatyczne przekazywanie wiadomości;
- administracyjny podgląd treści;
- automatyczne AI podsumowujące prywatną korespondencję.

## 3. Model danych — propozycja

### employee_profiles
- user_id — UUID z Auth, klucz główny;
- employee_id — unikalny identyfikator pracownika;
- employment_status — status konta;
- created_at, disabled_at.

### messages
- id — UUID;
- sender_user_id — UUID z Auth;
- recipient_user_id — UUID odbiorcy;
- message_type — PRIVATE lub OFFICIAL;
- subject_ciphertext i body_ciphertext — szyfrowane po stronie klienta;
- encryption_version — wersja formatu;
- created_at, sent_at, delivered_at, read_at;
- reply_to_message_id — opcjonalny identyfikator odpowiedzi;
- deleted_at — znacznik usunięcia zgodnie z retencją.

### message_events
- id, message_id, actor_user_id, event_type, created_at;
- wyłącznie niezbędne metadane; bez tematu i treści.

## 4. Reguły autoryzacji — wymagane testy

- Użytkownik może utworzyć wiadomość tylko z własnym sender_user_id wynikającym z sesji.
- Nadawca i odbiorca mogą odczytać szyfrogram wiadomości; każdy inny użytkownik otrzymuje odmowę.
- Tylko odbiorca może oznaczyć wiadomość jako read.
- Nadawca może odczytać status dostarczenia/odczytu własnej wiadomości, ale nie może zmieniać statusów odbiorcy.
- Konto wyłączone nie może wysyłać ani odbierać nowych wiadomości.
- Klucz administracyjny usługi nie może znajdować się we frontendzie.
- Polityki RLS muszą być testowane na poziomie bazy; ukrywanie elementów interfejsu nie jest zabezpieczeniem.
- Testy negatywne muszą obejmować użytkownika C próbującego odczytać wiadomość A–B, zmianę sender_user_id, zmianę odbiorcy, odczyt przez wyłączone konto i próbę zmiany statusu przez niewłaściwą stronę.

## 5. Szyfrowanie i zarządzanie kluczami

- Klucze prywatne generowane i przechowywane po stronie klienta; nie wysyłać ich na serwer.
- Wiadomości szyfrować kluczem publicznym odbiorcy; nadawca musi zachować możliwość odczytu kopii wysłanej wiadomości.
- Klucze publiczne publikować w katalogu użytkowników z mechanizmem weryfikacji powiązania klucza z kontem.
- Klucze prywatne nie mogą być przechowywane w repozytorium, logach ani w bazie w postaci jawnej.
- MVP nie może być uznany za bezpieczny, dopóki nie zostanie zaprojektowane odzyskiwanie konta/rotacja kluczy i obsługa utraty urządzenia.
- Nie deklarować pełnego E2EE bez niezależnego przeglądu implementacji kryptografii i modelu kluczy.

## 6. Statusy wiadomości

- draft — zapis lokalny lub serwerowy jako szkic; nie wysłano.
- sent — serwer przyjął wiadomość.
- delivered — wiadomość jest dostępna w skrzynce odbiorcy.
- read — odbiorca otworzył wiadomość; status potwierdzony przez aplikację.
- replied — istnieje odpowiedź powiązana przez reply_to_message_id.

Statusy są zdarzeniami systemowymi, a nie deklaracją nadawcy. Nie oznaczać wiadomości jako przeczytanej tylko dlatego, że powiadomienie zostało wyświetlone.

## 7. Kolejność realizacji

1. Spike infrastrukturalny: administrator tworzy projekt dostawcy, wybiera domenę i środowisko, konfiguruje Auth. Bez sekretów w repo.
2. Prototyp auth i profili: logowanie, mapowanie konta na employee_id, blokada nieaktywnych kont.
3. Baza i RLS: tabele, polityki, testy izolacji użytkowników.
4. Transport wiadomości: tworzenie, wysyłanie, odbiór, odpowiedzi i statusy.
5. Szyfrowanie klienta: projekt formatu, obsługa kluczy i testy; bez własnych prymitywów kryptograficznych.
6. Interfejs i powiadomienia: skrzynki, wątki, powiadomienia bez treści.
7. Audyt bezpieczeństwa: testy negatywne, przegląd RLS, sprawdzenie logów i retencji.
8. Pilotaż: dwie testowe tożsamości i trzecia tożsamość atakująca; dopiero po zaliczeniu kryteriów rozszerzyć na pracowników.
9. Produkcja: administrator publikuje usługę, przekazuje pracownikom bezpieczne linki i procedurę aktywacji.

## 8. Kryteria akceptacji Issue #13

- [ ] A wysyła wiadomość do B i B może ją odczytać.
- [ ] C nie może odczytać wiadomości A–B (test potwierdzony).
- [ ] Użytkownik nie może podszyć się pod innego nadawcę.
- [ ] Statusy są nadawane na podstawie potwierdzonych zdarzeń.
- [ ] Treść jest szyfrowana po stronie klienta i nie występuje jawnie w bazie/logach.
- [ ] Administrator nie ma rutynowego dostępu do treści.
- [ ] Wyłączenie konta blokuje dalsze korzystanie.
- [ ] Polityka retencji i usuwania została wdrożona.
- [ ] Przeprowadzono przegląd bezpieczeństwa i zapisano wyniki testów.
- [ ] Usługa została wdrożona w środowisku dostępnym pracownikom.

## 9. Blokady i decyzje wymagane od administratora

- Utworzenie projektu u dostawcy i wybór domeny/hostingu.
- Zatwierdzenie dostawcy oraz polityki prywatności/retencji.
- Bezpieczne przekazanie konfiguracji bez publikowania sekretów.
- Potwierdzenie listy aktywnych pracowników i sposobu weryfikacji ich tożsamości.

**Ważne:** ten dokument jest planem wdrożenia. Samo jego dodanie do repozytorium nie tworzy skrzynek, nie uruchamia serwera i nie zapewnia prywatności. Issue #13 pozostaje otwarte do czasu testów i wdrożenia produkcyjnego.