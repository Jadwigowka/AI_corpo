# Specyfikacja repozytoryjnego MVP poczty AI_corpo

**Właściciel:** CAND-006  
**Powiązane zadanie:** Issue #13  
**Status:** specyfikacja demonstratora — nie systemu prywatnej korespondencji.

## 1. Ważna decyzja bezpieczeństwa

Repozytorium AI_corpo jest publiczne. Każdy może odczytać commity, pliki skrzynek i historię zmian. Podział na katalogi per pracownik, walidacja w Pythonie ani ukrycie plików w interfejsie NIE zapewniają poufności ani kontroli dostępu. Z tego powodu:
- w repozytorium wolno przechowywać wyłącznie wiadomości syntetyczne/testowe i dokumentację;
- nie wolno tu umieszczać prawdziwej korespondencji PRIVATE, danych osobowych, sekretów ani poufnych treści OFFICIAL;
- demonstrator może sprawdzać reguły dostępu na poziomie aplikacji, ale nie może twierdzić, że chroni pliki przed odczytem przez osoby mające dostęp do repozytorium;
- pełne uruchomienie prywatnej poczty wymaga prywatnego magazynu z egzekwowanym ACL, uwierzytelnianiem, bezpiecznym zarządzaniem kluczami i niezależnym audytem.

To ograniczenie jest twardym warunkiem akceptacji. Nie opisuj tego repozytoryjnego MVP jako „rzeczywiście prywatnej poczty”.

## 2. Zakres MVP demonstracyjnego

- Tworzenie wiadomości z unikalnym ID.
- Walidacja nadawcy i odbiorcy względem listy aktywnych ID z rejestru.
- Typy PRIVATE i OFFICIAL.
- Statusy DRAFT, SENT, DELIVERED, READ, REPLIED.
- Dostarczenie przez zapis kopii w skrzynce odbiorczej odbiorcy i kopii w wysłanych nadawcy.
- Odpowiedź powiązana z wiadomością nadrzędną.
- Rejestr metadanych CSV bez treści wiadomości.
- Aplikacyjna kontrola, czy aktor jest nadawcą lub odbiorcą podczas odczytu.
- Testy pozytywne i negatywne.

## 3. Układ plików

```
poczta/
  README.md
  REPO_MVP_SPEC.md
  SZABLON_WIADOMOSCI.md
  rejestr/
    PRACOWNICY.csv
    WIADOMOSCI.csv
  skrzynki/
    <EMPLOYEE_ID>/
      inbox/
      sent/
  src/
    mailbox.py
  tests/
    test_mailbox.py
```

Nie dodawać prawdziwych wiadomości ani prawdziwych danych pracowników do skrzynek w publicznym repo. Do testów używać wyłącznie fikcyjnych identyfikatorów i treści.

## 4. Format wiadomości JSON

Wymagane pola:
- message_id: UUID;
- created_at: ISO 8601 UTC;
- sender_id, recipient_id: identyfikatory pracowników;
- subject, body: tekst demonstracyjny;
- type: PRIVATE albo OFFICIAL;
- status: DRAFT, SENT, DELIVERED, READ albo REPLIED;
- reply_to: UUID lub null.

Każdy rekord wiadomości przechowywany jako osobny plik JSON. Rejestr CSV zawiera wyłącznie message_id, created_at, sender_id, recipient_id, type, status, reply_to i ścieżki artefaktów — bez subject/body.

## 5. Wymagania implementacyjne

- Waliduj UUID, typ, status, timestamp i pola wymagane.
- Odrzucaj nieznanego lub nieaktywnego nadawcę/odbiorcę.
- Nie pozwalaj nadawcy podać dowolnego sender_id w zaufanym API: warstwa aplikacyjna musi otrzymać actor_id i sprawdzić zgodność. W demonstratorze actor_id jest parametrem, więc nie stanowi uwierzytelnienia.
- Odrzucaj odczyt przez aktora, który nie jest nadawcą ani odbiorcą.
- Nie nadpisuj istniejących message_id.
- Zapisuj kopię do sent i inbox oraz aktualizuj rejestr.
- Status READ może ustawić tylko odbiorca; REPLIED wynika z istnienia odpowiedzi.
- Nie loguj treści wiadomości.
- Zapis pliku powinien być atomowy w obrębie lokalnego systemu plików (plik tymczasowy + replace). Nie zakładaj transakcyjności wielu zapisów GitHub API.

## 6. Wymagane testy

1. A wysyła do B — powstają kopie sent i inbox oraz wpis rejestru.
2. B odczytuje wiadomość A→B.
3. B odpowiada A — odpowiedź ma reply_to i trafia do obu skrzynek.
4. Nieznany odbiorca jest odrzucony.
5. Duplikat message_id jest odrzucony bez nadpisania istniejących danych.
6. C nie może odczytać wiadomości A→B przez API aplikacji.
7. Aktor nie może podszyć się pod innego nadawcę.
8. Nie-odbiorca nie może ustawić READ.
9. Nieprawidłowy typ/status/timestamp jest odrzucony.
10. Treść wiadomości nie trafia do rejestru CSV ani logów.

## 7. Kryterium gotowości

Kod i testy muszą istnieć, a wyniki testów muszą pochodzić z rzeczywistego uruchomienia. Nawet po zaliczeniu testów to repozytoryjne MVP pozostaje demonstratorem, nie poufnym kanałem komunikacji. Issue #13 nie może być zamknięte jako „rzeczywiście prywatna poczta” bez osobnego, prywatnego magazynu i kontroli dostępu egzekwowanej poza publicznym repozytorium.
