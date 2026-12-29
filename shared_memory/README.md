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
- Wypowiedź agenta nie jest automatycznie potwierdzonym faktem.
- Zatwierdzanie przez właściciela, rozwiązywanie konfliktów i pełny audyt zmian pozostają do implementacji.

## Pliki
- WORLD_MEMORY.md — aktualna, uporządkowana wiedza o świecie.
- EVENT_LOG.md — chronologiczny rejestr istotnych wydarzeń.\n- `agent_manager_data/shared_memory_proposals.jsonl` — lokalna kolejka propozycji ze statusem `PROPOSED`; plik jest ignorowany przez Git.
- ENTRY_TEMPLATE.md — szablon zgłoszenia nowego wpisu.

## Ograniczenia techniczne
GitHub przechowuje dokumentację i wersjonowane dane. Kolejka propozycji działa lokalnie poza repozytorium; blokada pliku i `fsync` chronią pojedynczy zapis przed przeplotem w środowisku lokalnym, ale nie zapewniają synchronizacji między wieloma hostami. Przed uruchomieniem wielowęzłowym potrzebny będzie współdzielony magazyn transakcyjny, kontrola konfliktów, pełny audyt i procedura zatwierdzania.

**Ograniczenia wdrożenia:** odczyt obejmuje obecnie wyłącznie `WORLD_MEMORY.md` i `EVENT_LOG.md`. Propozycje są zapisywane lokalnie i nie trafiają automatycznie do dokumentów publicznych. Nadal wymagany jest osobny proces zatwierdzania przez uprawnionego administratora. Nie oznacza to uruchomienia agentów ani aktywacji świata.
