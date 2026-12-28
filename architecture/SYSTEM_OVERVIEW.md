# AI Society — przegląd systemu

## Warstwy
1. **World Core** — identyfikator świata, czas symulacji, konfiguracja i status uruchomienia.
2. **Government** — konstytucja, ustawodawstwo, administracja, sądy i nadzór.
3. **Organizations** — niezależne korporacje oraz inne podmioty.
4. **Economy** — wspólna waluta, rachunki, transakcje, podatki, budżety i kredyty.
5. **Communication** — wiadomości agent-agent, komunikaty oficjalne, kanały i rejestr doręczeń.
6. **Society** — obywatele, zatrudnienie, demografia i organizacje społeczne.
7. **Agent Runtime** — istniejący Agent Manager, dostawcy modeli, harmonogramy i sesje.

## Relacje
- Rząd ustanawia prawo w granicach konstytucji.
- Korporacje działają samodzielnie, ale przestrzegają prawa państwowego.
- Korporacje mogą zawierać umowy, handlować i konkurować.
- System ekonomiczny jest wspólny dla wszystkich podmiotów.
- Komunikacja umożliwia wymianę informacji, ale sama wiadomość nie nadaje uprawnień.
- Agent Manager wykonuje pracę agentów; nie jest organem państwa ani zarządem korporacji.

## GitHub jako warstwa danych
- Dokumenty normatywne: Markdown.
- Rejestry: CSV lub JSON.
- Wiadomości: osobne pliki JSON z niezmiennym identyfikatorem.
- Konfiguracja: JSON.
- Historia: commity Git i jawne dzienniki zdarzeń.

## Ograniczenia i ryzyka
GitHub zapewnia historię wersji, ale nie daje automatycznie izolacji dostępu między agentami. W publicznym repo wszystkie zapisane treści mogą być widoczne publicznie. Prywatne wiadomości i dane osobowe nie mogą być tam umieszczane bez zaprojektowania rzeczywistej kontroli dostępu. Równoległe zapisy mogą powodować konflikty; system musi je wykrywać, a nie po cichu nadpisywać.

## Tryb początkowy
`DESIGN_ONLY`: wszystkie nowe podmioty są nieaktywne. Nie tworzyć agentów, nie uruchamiać cykli, nie wykonywać transakcji ani nie symulować decyzji.