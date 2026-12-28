# Shared Memory — pamięć wspólna świata

**Status: DESIGN_ONLY.** To projekt struktury danych; pamięć nie jest jeszcze podłączona do Agent Managera ani automatycznie odczytywana przez agentów.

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
- Odczyt wspólnej pamięci jest docelowo dostępny wszystkim aktywnym agentom.
- Zapis wymaga walidacji źródła, zakresu widoczności i uprawnień.
- Agenci mogą zgłaszać propozycje wpisów; mechanizm zatwierdzania musi być określony i zaimplementowany osobno.
- Wypowiedź agenta nie jest automatycznie potwierdzonym faktem.
- Konflikty między wpisami muszą być jawnie oznaczane.
- Każda zmiana powinna pozostawiać ślad audytowy.

## Pliki
- WORLD_MEMORY.md — aktualna, uporządkowana wiedza o świecie.
- EVENT_LOG.md — chronologiczny rejestr istotnych wydarzeń.
- ENTRY_TEMPLATE.md — szablon zgłoszenia nowego wpisu.

## Ograniczenia techniczne
GitHub jest docelowym miejscem przechowywania dokumentacji i wersjonowanych danych. Nie zapewnia sam z siebie kontroli dostępu per agent ani bezpiecznej, atomowej obsługi równoczesnych zapisów. Przed podłączeniem pamięci do Agent Managera należy wdrożyć walidację, kontrolę konfliktów, wersjonowanie, audyt oraz procedurę zatwierdzania zmian.

**Utworzenie tych plików nie aktywuje pamięci i nie oznacza, że agenci już ją odczytują lub aktualizują.**
