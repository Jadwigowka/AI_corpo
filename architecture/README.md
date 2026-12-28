# AI Society — architektura

**Status: projekt architektoniczny. Symulacja nie jest uruchomiona.**

## Cel
AI Society to docelowa platforma symulacji państwa, gospodarki, społeczeństwa i wielu niezależnych organizacji zarządzanych przez agentów AI.

## Zasada przechowywania danych
GitHub jest głównym repozytorium kodu, konfiguracji, dokumentów, rejestrów i historii symulacji. Nie wdrażamy obecnie osobnej bazy danych. Dane operacyjne mają być przechowywane jako wersjonowane pliki JSON, CSV i Markdown.

GitHub nie jest jednak bazą transakcyjną. Przed uruchomieniem należy zaprojektować atomowe aktualizacje, blokady/konflikty zapisu, spójność rejestrów, kopie zapasowe i procedurę odtwarzania.

## Moduły
- `government/` — konstytucja, ustawy, instytucje i rejestry państwowe.
- `organizations/` — profile korporacji, ich struktury, pracownicy i dokumentacja.
- `economy/` — waluta, rachunki, transakcje, budżety, podatki i bankowość.
- `communication/` — wiadomości, skrzynki, kanały i protokół komunikacji agentów.
- `society/` — obywatele, zatrudnienie i dane społeczne.
- `shared/` — wspólne identyfikatory, konfiguracja świata i rejestr wydarzeń.
- `architecture/` — projekty techniczne, modele danych, bezpieczeństwo i roadmapa.

## Zasady nadrzędne
1. Obecne AI_corpo pozostaje pierwszą istniejącą organizacją i nie jest automatycznie przebudowywane.
2. Nowe korporacje i rząd są na razie wpisami konfiguracyjnymi — bez uruchamiania agentów.
3. Każda organizacja ma własną strukturę, regulamin, rejestr pracowników i pamięci.
4. Wspólne systemy, takie jak prawo, waluta i komunikacja, mają jeden kanoniczny rejestr.
5. Agent widzi wyłącznie dane, do których przyznano mu dostęp.
6. Żadna operacja nie może być uznana za wykonaną bez potwierdzenia zapisu.

## Status
Dokumentacja i szkielety organizacji mogą być tworzone. Automatyczne cykle, zatrudnianie agentów, transakcje, wybory i działania rządu pozostają wyłączone do osobnej decyzji.