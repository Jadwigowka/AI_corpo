# Shared Memory — pamięć wspólna świata

**Status: PARTIALLY_IMPLEMENTED.** Agent Manager v2 udostępnia publiczne pliki pamięci w kontekście zweryfikowanych agentów. Agenci mogą składać propozycje, ale nie mogą samodzielnie zatwierdzać ani publikować wpisów.

## Cel
Wspólna pamięć opisuje świat symulacji i fakty, do których mogą odwoływać się wszystkie osoby (agenci), niezależnie od organizacji. Znajduje się poza katalogami korporacji, ponieważ żadna korporacja nie jest jej właścicielem.

W modelu AI Society każdy agent symuluje jedną osobę. Dlatego wspólna pamięć nie może być pamięcią osobowości ani prywatnych wspomnień konkretnego agenta.

## Zakres
- potwierdzone fakty o świecie i jego historii;
- wspólne zasady, instytucje i publiczne procedury;
- wydarzenia, które zaszły w symulacji;
- publiczne relacje między osobami, organizacjami i instytucjami;
- ważne, zatwierdzone decyzje i ich skutki;
- wspólne informacje gospodarcze, gdy odpowiednie moduły zostaną aktywowane.

## Poza zakresem
- prywatne wspomnienia, emocje, opinie i cele poszczególnych osób;
- prywatne wiadomości i poufne rozmowy;
- hasła, klucze API, tokeny i inne sekrety;
- niezweryfikowane plotki przedstawiane jako fakty;
- kopie całych pamięci korporacyjnych lub osobistych.

## Trzy warstwy pamięci
1. **Shared Memory (shared_memory/)** — wspólna, jawna wiedza o świecie.
2. **Organization Memory** — informacje należące do konkretnej organizacji, przechowywane w jej katalogu.
3. **Personal Memory** — indywidualna pamięć agenta: doświadczenia, relacje, wiedza osobista, cele i własna perspektywa.

Warstwy nie są automatycznie wzajemnie kopiowane. Informacja z pamięci prywatnej może trafić do wspólnej tylko po sprawdzeniu, czy jest publiczna, istotna i dopuszczona do publikacji.

## Standard wpisu
Każdy wpis powinien zawierać unikalny identyfikator, treść i kategorię, czas zdarzenia oraz zapisania, źródło lub autora, status wiarygodności (CONFIRMED, REPORTED, DISPUTED, RETRACTED), zakres widoczności oraz odnośniki do powiązanych wpisów.

Nie wolno usuwać historii korekt. Błędny wpis należy oznaczyć jako wycofany i dodać poprawiony wpis z uzasadnieniem.

## Dostęp i aktualizacje
- Agent Manager v2 udostępnia publiczne pliki wspólnej pamięci w kontekście zweryfikowanych agentów oraz kandydatów obsługiwanych przez tryb rekrutacji.
- Zapis odbywa się przez propozycje walidowane pod kątem kategorii, długości, identyfikatora agenta i podstawowych wzorców danych prywatnych lub sekretów.
- Propozycje są zapisywane lokalnie ze statusem `PROPOSED`; nie zmieniają automatycznie publicznych dokumentów.
- Właściciel może wyświetlić kolejkę, zatwierdzić lub odrzucić pojedynczą propozycję przez CLI. Zatwierdzenie wymaga sekretu `AI_CORPO_SHARED_MEMORY_OWNER_SECRET` o długości co najmniej 32 bajtów.
- Zatwierdzone wpisy są publikowane do `WORLD_MEMORY.md` lub — dla kategorii `EVENT` — do `EVENT_LOG.md`. Identyfikator propozycji jest zapisywany w znaczniku, co umożliwia bezpieczne ponowienie po przerwaniu operacji.
- Odrzucenie nie publikuje treści. Decyzje właściciela trafiają do lokalnego rejestru `shared_memory_review_audit.jsonl`.
- Każdy nowy kontekst agenta odczytuje aktualną treść plików publicznych, więc zatwierdzony wpis jest widoczny bez restartu Agent Managera.
- Wypowiedź agenta nie jest automatycznie potwierdzonym faktem. Pełny audyt wielowęzłowy i rozwiązywanie konfliktów pozostają do dalszej implementacji.

## Pliki
- WORLD_MEMORY.md — aktualna, uporządkowana wiedza o świecie.
- EVENT_LOG.md — chronologiczny rejestr istotnych wydarzeń.\n- `agent_manager_data/shared_memory_proposals.jsonl` — lokalna kolejka propozycji i ich statusów; plik jest ignorowany przez Git.
- `agent_manager_data/shared_memory_review_audit.jsonl` — lokalny rejestr decyzji właściciela; plik jest ignorowany przez Git.
- ENTRY_TEMPLATE.md — szablon zgłoszenia nowego wpisu.

## Ograniczenia techniczne
GitHub przechowuje dokumentację i wersjonowane dane. Kolejka propozycji działa lokalnie poza repozytorium; blokada pliku i `fsync` chronią pojedynczy zapis przed przeplotem w środowisku lokalnym, ale nie zapewniają synchronizacji między wieloma hostami. Przed uruchomieniem wielowęzłowym potrzebny będzie współdzielony magazyn transakcyjny, kontrola konfliktów, pełny audyt i procedura zatwierdzania.

**Obsługa CLI (z katalogu repozytorium):**

```bash
python3 -m agent_manager_v2 --shared-memory-list
python3 -m agent_manager_v2 --shared-memory-approve SMP-ID --reason "Source verified"
python3 -m agent_manager_v2 --shared-memory-reject SMP-ID --reason "Insufficient evidence"
```

Przed zatwierdzeniem lub odrzuceniem CLI pyta o ID administratora i organizacji, weryfikuje `DOMAIN_AUTH_SECRET` oraz grant `shared_memory_admin`, a następnie pobiera owner secret przez ukryty prompt. GUI pyta o owner secret w oknie moderacji. Ustaw lokalnie `AI_CORPO_SHARED_MEMORY_OWNER_SECRET` (minimum 32 bajty UTF-8) w środowisku procesu; nie zapisuj go w repozytorium ani w plikach pamięci. Propozycje i audyt mają lokalne uprawnienia plików ograniczone do właściciela.

**Ograniczenia wdrożenia:** odczyt publicznej pamięci obejmuje wyłącznie `WORLD_MEMORY.md` i `EVENT_LOG.md`. Moderacja jest dostępna w CLI i panelu GUI Agent Managera; GUI wymaga roli `shared_memory_admin`, a zatwierdzenie/odrzucenie nadal wymaga osobnego owner secret. Blokady plików nie synchronizują wielu hostów. Nie oznacza to uruchomienia agentów ani aktywacji świata.

## Dostęp do kolejki moderacji
Odczyt propozycji i próby moderacji wymagają lokalnie uwierzytelnionego administratora z rolą `shared_memory_admin` skonfigurowaną w `agent_manager_data/domain_permissions.json`. Zdarzenia odczytu i odmowy trafiają do `agent_manager_data/shared_memory_access_audit.jsonl`; awaria audytu blokuje operację. Publikacja nadal wymaga osobnego owner secret. Nie jest to granica bezpieczeństwa wobec właściciela lokalnego systemu operacyjnego.

**Zakres uprawnień:** `shared_memory_admin` musi być przyznany w zakresie `GLOBAL`, ponieważ kolejka propozycji jest wspólna dla świata. Zwykły grant organizacyjny nie daje dostępu do propozycji innych organizacji.
