# AI Society Simulator

**Status: deterministyczny silnik oraz firmowy sandbox operacyjny zaimplementowane i testowane; oficjalny świat pozostaje STOPPED.**

Silnik symuluje świat AI Society i działa niezależnie od Agent Managera. Jest odseparowany od gry Orzeł – The Submarine Simulator. Rdzeń nie wymaga modelu AI; modele są opcjonalnymi wykonawcami zadań.

## Silnik świata

- zegar symulacji UTC z monotonicznym przesuwaniem czasu;
- harmonogram zdarzeń, anulowanie, obsługa błędów i wykonanie według czasu;
- baza SQLite z WAL i transakcyjnym dopisywaniem zdarzeń;
- dziennik append-only chroniony triggerami;
- łańcuch SHA-256, pełny audyt integralności i odtwarzanie stanu;
- snapshoty powiązane z hashem zdarzenia;
- odrębna baza sandbox i normalnej symulacji.

## Sandbox przedsiębiorstw

Sandbox importuje kopię publicznych metadanych z istniejących rejestrów Society, Organizations i HR. Import jest tylko do odczytu względem plików źródłowych; zmiany są zapisywane jako zdarzenia wyłącznie w lokalnej bazie sandbox.

Dostępne funkcje:

- raport firm, zatrudnienia, działów, stanowisk i wakatów;
- synchronizacja zmian statusów Society/HR do lokalnego sandboxa;
- projekty z kontrolowanymi statusami, terminami i historią;
- kamienie milowe powiązane z zadaniami;
- zadania firmowe: tworzenie, przydział, wykonanie, zgłoszenie wyniku, akceptacja, poprawki, błąd i ponowne przydzielenie;
- automatyczne zamknięcie kamienia milowego po zaakceptowaniu wszystkich powiązanych zadań;
- katalog produktów i usług z cyklem od pomysłu do prototypu i wydania;
- rejestr zasobów rzeczowych, rezerwacje, częściowe zużycie i zwolnienie;
- receptury produktów fizycznych z wersjonowaniem;
- zlecenia produkcyjne rezerwujące wszystkie składniki atomowo, z atomowym przyjęciem gotowego produktu do wybranego lub domyślnego magazynu;
- rozpoczęcie, ukończenie i anulowanie produkcji; ukończenie zużywa materiały i zwiększa stan produktu;
- raporty ilości dostępnych i zarezerwowanych zasobów, poziomów uzupełnienia oraz wielkości produkcji;
- zamówienia klientów dla dostępnych produktów fizycznych, rezerwacja gotowego stanu, dostawa i anulowanie bez obsługi płatności;\n- backend zamówień międzyfirmowych: akceptacja lub odrzucenie przez dostawcę, rezerwacja towaru, przygotowanie i wysyłka, potwierdzenie odbioru oraz ewidencja ilości przyjętej przez kupującego;
- dzienne cykle firmowe i raporty operacyjne.

## Połączenie z Agent Managerem

W Control Center dostępny jest przycisk **Symulator firm**. Przebieg zadania:

1. Utwórz projekt i przeprowadź go do statusu PLANNING lub ACTIVE.
2. Dodaj kamień milowy.
3. Utwórz zadanie i powiąż je z projektem oraz etapem.
4. Przydziel zadanie pracownikowi z aktywnym wpisem HR.
5. Uruchom zwykły, jawny cykl tego agenta w Agent Managerze.
6. Agent pobierze przypisane zadanie, otrzyma kontekst projektu, etapu, produktów i zarezerwowanych zasobów, a wynik prześle do akceptacji.
7. W oknie Symulator firm zaakceptuj wynik albo poproś o poprawę.

Zadanie może zostać przydzielone pracownikowi, którego tożsamość runtime nie jest jeszcze zweryfikowana, ale jego wykonanie jest blokowane do czasu uzyskania statusu verified. Brak weryfikacji nie jest automatycznie obchodzony.

## Tryb uruchomienia

Z katalogu repozytorium:

    python3 uruchom_manager.py
    python -m simulator --gui

Podstawowe komendy CLI sandboxa:

    python -m simulator --sandbox-seed-registries
    python -m simulator --sandbox-company-report
    python -m simulator --sandbox-company-finance-report
    python -m simulator --sandbox-company-finance-report AI-CORPO-000
    python -m simulator --sandbox-world-report
    python -m simulator --sandbox-run-days 1
    python -m simulator --sandbox-list-projects
    python -m simulator --sandbox-list-work-items
    python -m simulator --sandbox-list-products
    python -m simulator --sandbox-list-resources
    python -m simulator --sandbox-list-production-orders
    python -m simulator --audit --sandbox

Przykładowe operacje:

    python -m simulator --sandbox-create-project AI-CORPO-000 "Onboarding portal" --description "Build an internal employee onboarding portal."
    python -m simulator --sandbox-project-status PROJECT_ID PLANNING
    python -m simulator --sandbox-create-milestone PROJECT_ID "First prototype" --description "Prepare an initial prototype."
    python -m simulator --sandbox-create-work-item AI-CORPO-000 "Build login screen" --department Technical --description "Implement and test the login screen." --project-id PROJECT_ID --milestone-id MILESTONE_ID
    python -m simulator --sandbox-create-resource AI-CORPO-000 "Test server" --resource-category HARDWARE --resource-unit pcs --resource-quantity 3
    python -m simulator --sandbox-reserve-resource RESOURCE_ID 1 --project-id PROJECT_ID
    python -m simulator --sandbox-set-product-recipe PRODUCT_ID '[{"resource_id":"RESOURCE_ID","quantity_per_unit":2}]'
    python -m simulator --sandbox-create-production-order PRODUCT_ID 5
    python -m simulator --sandbox-start-production-order ORDER_ID
    python -m simulator --sandbox-complete-production-order ORDER_ID
    python -m simulator --sandbox-complete-production-order ORDER_ID --warehouse-id WAREHOUSE_ID

### Ministerial directive execution — sandbox

Zatwierdzona przez właściciela dyrektywa ministerialna może zostać przekształcona w zadanie w istniejącej kolejce pracy firmy. Zadanie zachowuje identyfikator dyrektywy, zdarzenie zatwierdzenia i podstawę prawną. Identyfikator zadania jest deterministyczny, więc ponowienie tej samej komendy nie tworzy duplikatu. Właściciel wskazuje organizację i dział docelowy; przydzielenie wymaga aktywnego zatrudnienia w tej organizacji.

Rząd i ustawa muszą być nadal aktywne przy tworzeniu i przydzielaniu zadania. Agent może pracować dopiero przez dotychczasowe mechanizmy work-item: przydział, rozpoczęcie, złożenie wyniku i przegląd. Samo wykonanie dyrektywy nie przydziela automatycznie pracownika, nie uruchamia agenta, nie wywołuje modelu AI i nie tworzy operacji finansowej.

```bash
python -m simulator --sandbox-government-execution-report
python -m simulator --sandbox-government-execute-directive DIRECTIVE-ID ORG-ID DEPARTMENT
python -m simulator --sandbox-government-assign-directive DIRECTIVE-ID EMPLOYEE-ID
python -m simulator --sandbox-government-execution-report
```

### Payroll — sandbox

Payroll obsługuje miesięczne wynagrodzenia aktywnych pracowników. Stawki są przypisywane do konkretnej osoby i miesiąca obowiązywania; nie ma domyślnych ani automatycznie wymyślanych pensji. Każda zmiana stawki wymaga lokalnej autoryzacji właściciela oraz referencji zatwierdzenia.

Przed wypłatą można wykonać podgląd. Sprawdza on aktywne zatrudnienie, brakujące stawki, saldo i środki zarezerwowane przez inne kontrakty. Wypłata jest blokowana, jeśli choć jeden aktywny pracownik nie ma zatwierdzonej stawki albo konto firmy nie ma wystarczających dostępnych środków. Konta SRT pracowników są tworzone przy pierwszej wypłacie. Każda wypłata korzysta z księgowania dwustronnego i deterministycznego identyfikatora operacji; ponowienie przerwanego batcha nie powinno wypłacić tej samej pensji drugi raz.

Konto źródłowe musi być aktywnym kontem typu ASSET należącym do wypłacającej organizacji. Kwoty w komendzie ustawiania pensji podaje się w minor units SRT (100 minor units = 1 SRT). Okres podaje się jako YYYY-MM. Wypłata wymaga lokalnego sekretu właściciela; oficjalny świat pozostaje nieaktywny.

Payroll obsługuje również zatwierdzane potrącenie od wynagrodzenia. Właściciel ustawia stawkę w basis points (100 bps = 1%), miesiąc wejścia w życie, rachunek rządowy oraz aktywny akt prawny kategorii `TAXATION`. Potrącenie jest liczone od wynagrodzenia brutto metodą całkowitoliczbową, a pracownik otrzymuje kwotę netto. Polityka jest niezmienna dla danego miesiąca; nie można jej dodać ani zmienić po rozpoczęciu lub zakończeniu wypłat w tym miesiącu. Po rozpoczęciu batcha zamrożone są również stawki wynagrodzeń wszystkich pracowników tej organizacji za ten miesiąc, aby częściowa wypłata nie zmieniała później całkowitego kosztu listy płac. Jest to mechanizm symulacyjny, nie implementacja rzeczywistego prawa podatkowego ani rozliczeń składkowych.

Każde rozpoznane wynagrodzenie księguje jednocześnie:
- wypłatę netto z aktywów pracodawcy na aktywa pracownika;
- koszt wynagrodzenia brutto pracodawcy na koncie `EXPENSE`;
- przychód brutto pracownika na koncie `REVENUE`;
- przy potrąceniu: koszt podatkowy pracownika na `EXPENSE` i zobowiązanie pracodawcy na `LIABILITY`.

Przekazanie potrącenia na rachunek rządowy rozlicza zobowiązanie pracodawcy i rozpoznaje przychód rządu na koncie `REVENUE`. Odwrócenie transferu podatkowego odwraca również te dwie pozycje, ponownie wykazując zobowiązanie pracodawcy. Wszystkie linie księgowe są częścią podpisanych zdarzeń i muszą bilansować się w ramach pojedynczej transakcji. Stare, historyczne transakcje dwuliniowe pozostają obsługiwane.

Przed użyciem payroll trzeba zaimportować rejestry do sandboxa, skonfigurować lokalny sekret właściciela oraz przygotować istniejące, aktywne i zasilone konto SRT typu `ORGANIZATION` należące do pracodawcy. Samo otwarcie konta nie tworzy pieniędzy — rachunek musi być zasilony osobną, owner-approved operacją ekonomiczną. Nie ma domyślnych pensji ani automatycznego zatrudniania.

Przykład dla uprzednio zasilonego konta `EMPLOYER-PAYROLL`:

```bash
python -m simulator --sandbox-seed-registries
python -m simulator --sandbox-configure-owner-auth
python -m simulator --sandbox-payroll-set-salary AI-CORPO-000 GPT-6-CEO-001 125000 2026-12 OWNER-SALARY-APPROVAL-001
python -m simulator --sandbox-payroll-set-salary AI-CORPO-000 GPT-6-HR-001 90000 2026-12 OWNER-SALARY-APPROVAL-002
python -m simulator --sandbox-payroll-set-tax-policy PAYROLL-TAX-2026 AI-CORPO-000 1200 2026-12 GOVERNMENT-TAX-ACCOUNT TAX-LAW-2026 OWNER-TAX-APPROVAL-001
python -m simulator --sandbox-payroll-preview AI-CORPO-000 2026-12 EMPLOYER-PAYROLL
python -m simulator --sandbox-payroll-reverse-withholding TXN-00000042 "Correct an erroneous withholding"
python -m simulator --sandbox-payroll-run AI-CORPO-000 2026-12 EMPLOYER-PAYROLL
python -m simulator --sandbox-payroll-report
```

Wypłata nie uruchamia automatycznego naliczania podatków ani składek. Potrącenie działa tylko po jawnej konfiguracji właściciela i potwierdzeniu aktywnej podstawy prawnej. Płaca minimalna, premie, urlopy, nieobecności, składki oraz automatyczny harmonogram miesięczny nadal wymagają osobnych reguł i zatwierdzonych parametrów.

## Granice sandboxa

Sandbox nie:
- uruchamia agentów ani sam nie wywołuje API LLM;
- zapisuje zmian do HR, Society ani rejestrów organizacji;
- aktywuje korporacji, rządu, bankowości ani polityki;
- wykonuje dowolnych, niezatwierdzonych płatności ani niezatwierdzonych podatków; payroll withholding wymaga osobnej polityki, aktywnego aktu TAXATION i autoryzacji właściciela;
- nie tworzy ani nie emituje SRT;
- nie zapisuje oficjalnego statusu świata w core/WORLD_CONFIG.json.

Rejestr zasobów przechowuje wyłącznie ilości i jednostki. Katalog produktów nie prowadzi sprzedaży ani przychodów. Automatyczne cykliczne uruchamianie payroll, składki, płaca minimalna i dzienne opłaty utrzymania pozostają nieaktywne. Potrącenia od wynagrodzeń są dostępne wyłącznie w opisanym wyżej, jawnie zatwierdzanym trybie. Ceny produktów i podatki od sprzedaży są obsługiwane przez odrębne przepływy SRT wymagające odpowiednich zatwierdzeń.

Lokalna baza znajduje się w ignorowanym przez Git katalogu agent_manager_data/simulator/sandbox.sqlite3. Oficjalna baza jest odrębna: agent_manager_data/simulator/world.sqlite3. Zmiana runtime_status na RUNNING nie jest wykonywana przez silnik.

## Testy

    python -m unittest discover -s tests -v

Testy używają baz tymczasowych i atrapy klienta LLM. Nie wykonują płatnych wywołań API ani nie modyfikują produkcyjnych rejestrów świata.


### Zamówienia klientów (sandbox)

Zamówienia dotyczą wyłącznie produktów fizycznych ze statusem `AVAILABLE`. Akceptacja rezerwuje gotowy stan magazynowy, dostawa zmniejsza stan, a anulowanie zwalnia rezerwację. Moduł nie obsługuje cen, płatności, faktur ani przychodów.

```bash
python -m simulator --sandbox-list-customer-orders
python -m simulator --sandbox-create-customer-order PRODUCT_ID 3 "Klient testowy"
python -m simulator --sandbox-accept-customer-order ORDER_ID
python -m simulator --sandbox-deliver-customer-order ORDER_ID
python -m simulator --sandbox-cancel-customer-order ORDER_ID --reason "Klient wycofał zamówienie"
```

W GUI wybierz produkt fizyczny w zakładce **Produkty i usługi**, a następnie przejdź do **Zamówienia** i użyj odpowiednich operacji.


### Zamówienia międzyfirmowe — backend sandbox

Moduł `simulator.intercompany.IntercompanySimulator` obsługuje niepłatne zamówienia pomiędzy dwiema różnymi organizacjami. Dostawca może zaakceptować albo odrzucić zamówienie. Akceptacja rezerwuje produkt dostawcy. Następnie można utworzyć przesyłkę, oznaczyć ją jako wysłaną i potwierdzić odbiór. Po odbiorze stan dostawcy jest pomniejszany, a ilość przyjęta jest zapisywana w ewidencji przychodzącego magazynu kupującego.

Obecnie jest to API backendowe; integracja z GUI i CLI pozostaje do wykonania. Anulowanie po wysłaniu przesyłki jest blokowane — wymaga osobnego procesu zwrotu lub obsługi wyjątku. Moduł nie obsługuje cen, faktur, płatności ani SRT.


### Handel międzyfirmowy — sandbox

Zakładka **Handel międzyfirmowy** pozwala przeprowadzić niepłatny obieg towaru pomiędzy dwiema organizacjami. Wybierz dostępny produkt fizyczny dostawcy w zakładce **Produkty i usługi**, utwórz zamówienie dla drugiej organizacji, zaakceptuj je, przygotuj przesyłkę, wyślij i potwierdź odbiór. Widok pokazuje status zamówień, przesyłek i ilości przyjętego towaru.

CLI:

```bash
python -m simulator --sandbox-list-intercompany-orders
python -m simulator --sandbox-create-intercompany-order BUYER_ORG SUPPLIER_ORG PRODUCT_ID 3
python -m simulator --sandbox-accept-intercompany-order ORDER_ID
python -m simulator --sandbox-create-intercompany-shipment ORDER_ID
python -m simulator --sandbox-list-intercompany-shipments
python -m simulator --sandbox-dispatch-intercompany-shipment SHIPMENT_ID
python -m simulator --sandbox-deliver-intercompany-shipment SHIPMENT_ID
python -m simulator --sandbox-list-incoming-inventory
python -m simulator --sandbox-cancel-intercompany-order ORDER_ID --reason "Powód anulowania"
```

Dostawa zmniejsza globalny stan dostawcy i zwiększa ewidencję przyjęć kupującego. Jeśli dostawca ma magazyny, akceptacja rezerwuje w nich ilości FIFO, wysyłka odejmuje towar z magazynów źródłowych, a odbiór księguje go w pierwszym utworzonym aktywnym magazynie kupującego. Kontrolowana jest pojemność magazynu docelowego. Bez magazynów zachowany jest dotychczasowy przepływ globalny. Po wysłaniu przesyłki anulowanie jest blokowane. Zwroty nadal nie aktualizują fizycznych stanów magazynowych. Moduł nie obsługuje cen, faktur, płatności ani SRT.


### Zwroty międzyfirmowe — sandbox

Po potwierdzeniu dostawy kupujący może zgłosić zwrot całej lub części dostawy. Dostawca jawnie akceptuje albo odrzuca zgłoszenie. Zaakceptowany zwrot przechodzi przez przygotowanie przesyłki, wysłanie i potwierdzenie odbioru przez dostawcę. Odbiór jest pojedynczym zdarzeniem: zwiększa globalny stan dostawcy i zmniejsza ilość netto przyjętą przez kupującego. Zwroty międzyfirmowe są zintegrowane z lokalnymi stanami magazynowymi. Zgłoszenie zwrotu rezerwuje ilości FIFO w magazynach kupującego, wysyłka odejmuje towar ze źródeł, a odbiór przyjmuje go do pierwszego aktywnego magazynu dostawcy z kontrolą pojemności. Jeśli dana strona nie ma aktywnych magazynów, zachowana jest dotychczasowa ewidencja globalna. Nie są wykonywane płatności, zwroty pieniędzy ani korekty finansowe.

CLI:

```bash
python -m simulator --sandbox-list-intercompany-returns
python -m simulator --sandbox-create-intercompany-return ORDER_ID 2 "Uszkodzone elementy"
python -m simulator --sandbox-accept-intercompany-return RETURN_ID
python -m simulator --sandbox-reject-intercompany-return RETURN_ID --reason "Odrzucono po inspekcji"
python -m simulator --sandbox-create-intercompany-return-shipment RETURN_ID
python -m simulator --sandbox-list-intercompany-return-shipments
python -m simulator --sandbox-dispatch-intercompany-return-shipment SHIPMENT_ID
python -m simulator --sandbox-deliver-intercompany-return-shipment SHIPMENT_ID
```

Limit zgłaszanych zwrotów uwzględnia już otwarte i zakończone zwroty, aby nie można było zwrócić większej ilości niż pierwotnie dostarczono. W GUI dostępna jest osobna zakładka **Zwroty międzyfirmowe**. Pozwala zgłaszać zwroty z wybranego dostarczonego zamówienia, akceptować lub odrzucać zgłoszenia oraz obsługiwać przesyłki zwrotne. Operacje działają wyłącznie w izolowanym sandboxie.


## Integracja magazynów z produkcją i zamówieniami klientów

Ukończenie produkcji zwiększa globalny stan produktu i jednocześnie przyjmuje gotową ilość do pierwszego utworzonego aktywnego magazynu organizacji albo do magazynu wskazanego przez operatora. Kontrola pojemności odbywa się przed zapisem. Zużycie materiałów, ukończenie zlecenia i przyjęcie magazynowe są odtwarzane z jednego zdarzenia.

Akceptacja zamówienia rezerwuje dostępne ilości w magazynach (FIFO), dostawa zmniejsza stan lokalizacyjny, a anulowanie zwalnia rezerwację. Rezerwacje zamówień klientów i przesunięć wewnętrznych współdzielą limit dostępnego stanu. Jeżeli organizacja nie ma aktywnych magazynów, produkcja zachowuje dotychczasowy globalny stan bez lokalizacji.

Dostawy międzyfirmowe aktualizują lokalizacje: akceptacja rezerwuje ilości FIFO w magazynach dostawcy, wysyłka pomniejsza stan źródłowy, a odbiór przyjmuje towar do pierwszego utworzonego aktywnego magazynu kupującego (z kontrolą pojemności). Zwroty międzyfirmowe są zintegrowane z lokalnymi stanami magazynowymi. Zgłoszenie zwrotu rezerwuje ilości FIFO w magazynach kupującego, wysyłka odejmuje towar ze źródeł, a odbiór przyjmuje go do pierwszego aktywnego magazynu dostawcy z kontrolą pojemności. Jeśli dana strona nie ma aktywnych magazynów, zachowana jest dotychczasowa ewidencja globalna.

## Magazyny i przesunięcia wewnętrzne — sandbox

Moduł `simulator.logistics.LogisticsSimulator` udostępnia katalog magazynów firmy, przydzielanie istniejącego stanu produktu do lokalizacji oraz przesunięcia między magazynami tej samej organizacji.

Cykl przesunięcia:
1. Utwórz magazyny dla organizacji.
2. Przydziel do magazynu część nieprzypisanego stanu dostępnego produktu fizycznego.
3. Utwórz przesunięcie między dwoma magazynami tej samej organizacji.
4. Wyślij przesunięcie — ilość schodzi ze źródła i jest wykazywana jako transportowana.
5. Potwierdź przyjęcie — ilość trafia do magazynu docelowego.
6. Przed wysłaniem można anulować przesunięcie.

CLI:

```bash
python -m simulator --sandbox-list-warehouses
python -m simulator --sandbox-create-warehouse ORG_ID "Magazyn centralny" "Północna strefa przemysłowa"
python -m simulator --sandbox-initialize-warehouse-stock WAREHOUSE_ID PRODUCT_ID 20
python -m simulator --sandbox-list-warehouse-inventory
python -m simulator --sandbox-create-warehouse-transfer SOURCE_ID DESTINATION_ID PRODUCT_ID 5 --reason "Uzupełnienie magazynu regionalnego"
python -m simulator --sandbox-list-warehouse-transfers
python -m simulator --sandbox-dispatch-warehouse-transfer TRANSFER_ID
python -m simulator --sandbox-receive-warehouse-transfer TRANSFER_ID
```

W GUI dostępna jest zakładka **Magazyny i logistyka**.

**Ograniczenia:** integracja stanów lokalizacyjnych obejmuje produkcję, zamówienia klientów, dostawy i zwroty międzyfirmowe oraz przesunięcia wewnętrzne. Dla stron bez aktywnych magazynów pozostaje zgodność ze starszą ewidencją globalną. Przesunięcia nie generują kosztów ani płatności.

## Przewoźnicy i transport ładunków — sandbox

Moduł `simulator.transport.TransportSimulator` dodaje ewidencję przewoźników, floty, tras i przesyłek. Przewoźnik jest przypisany do organizacji, pojazd do przewoźnika, a trasa do tego samego przewoźnika. Przy przewozach magazynowych początek i koniec trasy muszą odpowiadać lokalizacjom magazynu źródłowego i docelowego (porównanie bez uwzględniania wielkości liter). Pojemność pojazdu jest sprawdzana przed utworzeniem przesyłki, a jeden pojazd nie może obsługiwać dwóch przesyłek jednocześnie w transporcie.

Cykl przesyłki:
1. Zarejestruj przewoźnika i jego pojazd z pojemnością wyrażoną w jednostkach ładunku.
2. Zdefiniuj trasę z odległością i szacowanym czasem przejazdu.
3. Utwórz przesyłkę, opcjonalnie wiążąc ją identyfikatorem istniejącego przesunięcia magazynowego lub zamówienia.
4. Wyślij przesyłkę. Termin przyjazdu jest wyliczany z czasu symulacji i czasu trasy.
5. W razie potrzeby zarejestruj opóźnienie albo incydent z ilością uszkodzonego lub utraconego ładunku.
6. Potwierdź przyjazd po osiągnięciu terminu ETA. Przesyłka z uszkodzeniem lub stratą otrzymuje status `DELIVERED_WITH_ISSUE`.
7. Dla przesyłki z problemem można otworzyć reklamację i zapisać decyzję.

Wszystkie operacje są zdarzeniowe i odtwarzalne. Reklamacje są wyłącznie ewidencją operacyjną — nie powodują odszkodowań, płatności ani zapisów księgowych.

CLI sandboxa:
```bash
python -m simulator --sandbox-list-transport-carriers
python -m simulator --sandbox-create-transport-carrier ORG_ID "Przewoźnik"
python -m simulator --sandbox-create-transport-vehicle CARRIER_ID "Ciężarówka 01" TRUCK 100
python -m simulator --sandbox-create-transport-route CARRIER_ID Warszawa Gdańsk 340 2
python -m simulator --sandbox-list-transport-routes
python -m simulator --sandbox-create-freight-shipment CARRIER_ID VEHICLE_ID ROUTE_ID "Komponenty stalowe" 40
python -m simulator --sandbox-dispatch-freight-shipment SHIPMENT_ID
python -m simulator --sandbox-delay-freight-shipment SHIPMENT_ID 1.5 --reason "Zamknięta droga"
python -m simulator --sandbox-report-freight-incident SHIPMENT_ID 2 1 --description "Uszkodzone i brakujące sztuki"
python -m simulator --sandbox-step-hours 3.5
python -m simulator --sandbox-arrive-freight-shipment SHIPMENT_ID
python -m simulator --sandbox-create-transport-claim SHIPMENT_ID "Reklamacja uszkodzonego ładunku"
python -m simulator --sandbox-decide-transport-claim CLAIM_ID ACCEPTED --reason "Dokumentacja potwierdza incydent"
```

**Zakres obecnej wersji:** transport jest zintegrowany z wewnętrznymi przesunięciami magazynowymi. Przydzielenie przesyłki zapisuje powiązanie z transferem. Wysyłka przewoźnika i wydanie towaru są jednym zdarzeniem; przyjazd i przyjęcie są drugim zdarzeniem. Nie można równolegle wysłać ani przyjąć tego samego transferu ręcznie, ponieważ prowadziłoby to do podwójnego rozchodu lub przyjęcia. Przy dostawie uszkodzone sztuki trafiają do stanu kwarantanny i nie są dostępne do rezerwacji; utracone sztuki są wyłączane z globalnego stanu produktu. Pojemność magazynu docelowego obejmuje także kwarantannę.

W GUI dostępna jest zakładka **Transport**, która pozwala rejestrować przewoźników, pojazdy i trasy, przypisywać pojazd do wybranego przesunięcia, wysyłać przesyłki, rejestrować opóźnienia i incydenty, potwierdzać przyjazd oraz obsługiwać reklamacje.

CLI dla transportu przesunięcia:
```bash
python -m simulator --sandbox-create-transfer-freight TRANSFER_ID CARRIER_ID VEHICLE_ID ROUTE_ID
python -m simulator --sandbox-dispatch-freight-shipment SHIPMENT_ID
python -m simulator --sandbox-step-hours 8
python -m simulator --sandbox-arrive-freight-shipment SHIPMENT_ID
```

Dostawy i zwroty międzyfirmowe można również przypisywać przewoźnikom. Wysyłka przewoźnika jednocześnie zmienia status przesyłki handlowej i wydaje stan z magazynu dostawcy (lub kupującego przy zwrocie). Przyjazd przyjmuje towar do magazynu odbiorcy. Uszkodzone sztuki trafiają do kwarantanny, a utracone są wyłączane z ilości możliwej do sprzedaży. Nie można potwierdzić wysyłki ani odbioru ręcznie po przypisaniu przewoźnika, aby nie wykonać operacji dwa razy.

CLI dla dostaw i zwrotów międzyfirmowych:
```bash
python -m simulator --sandbox-create-intercompany-freight TRADE_SHIPMENT_ID CARRIER_ID VEHICLE_ID ROUTE_ID
python -m simulator --sandbox-dispatch-freight-shipment FREIGHT_SHIPMENT_ID
python -m simulator --sandbox-step-hours 8
python -m simulator --sandbox-arrive-freight-shipment FREIGHT_SHIPMENT_ID

python -m simulator --sandbox-create-intercompany-return-freight RETURN_SHIPMENT_ID CARRIER_ID VEHICLE_ID ROUTE_ID
python -m simulator --sandbox-dispatch-freight-shipment FREIGHT_SHIPMENT_ID
python -m simulator --sandbox-step-hours 8
python -m simulator --sandbox-arrive-freight-shipment FREIGHT_SHIPMENT_ID
```

W GUI przyciski **Przypisz przewóz** są dostępne w zakładkach **Handel międzyfirmowy** i **Zwroty międzyfirmowe**. Samo wysłanie, opóźnienie, incydent i przyjazd obsługuje wspólna zakładka **Transport**.

## Uzupełnianie zapasów i rekomendacje produkcji — sandbox

Dla produktu fizycznego można ustawić **próg ponownego uzupełnienia** i **docelowy stan magazynowy**. Raport firmy zgłasza alert `FINISHED_STOCK_REORDER`, gdy dostępny stan spadnie do progu lub poniżej.

Moduł rekomendacji bierze pod uwagę:
- dostępny stan produktu po odjęciu rezerwacji;
- ilości już objęte zleceniami produkcyjnymi w statusie `RESERVED` lub `IN_PROGRESS`;
- ilość brakującą do osiągnięcia stanu docelowego;
- recepturę oraz dostępność każdego surowca po odjęciu jego rezerwacji.

Rekomendacja pokazuje ilość potrzebną do osiągnięcia celu, maksymalną ilość możliwą do wyprodukowania z aktualnych materiałów i ilość, dla której można utworzyć zlecenie od razu. Przy częściowym braku materiałów zlecenie może zostać utworzone na mniejszą, wykonalną ilość. Produkt bez receptury, bez materiałów albo wycofany z produkcji nie dostanie wykonalnej rekomendacji.

CLI:

```bash
python -m simulator --sandbox-set-product-reorder-policy PRODUCT_ID 5 20
python -m simulator --sandbox-list-production-recommendations
python -m simulator --sandbox-create-recommended-production-order PRODUCT_ID
python -m simulator --sandbox-list-production-orders
```

W GUI zakładka **Produkcja** pokazuje rekomendacje i pozwala ustawić progi dla produktu wybranego w zakładce **Produkty i usługi** oraz utworzyć sugerowane zlecenie. Utworzone zlecenie pozostaje w statusie `RESERVED`; rozpoczęcie i ukończenie wymagają osobnych operacji operatora. System nie kupuje materiałów, nie uruchamia produkcji samodzielnie i nie wykonuje płatności.

## Propozycje szkoleń i weryfikacji — sandbox

`get_skill_training_recommendations` buduje odczytową listę sugestii na podstawie luk z otwartych zadań. Brak wpisu lub zbyt niski zweryfikowany poziom daje propozycję szkolenia z poziomem docelowym równym najwyższemu wymaganiu działu. Kompetencja istniejąca, ale niezweryfikowana, daje osobną sugestię weryfikacji dowodów — nie jest automatycznie traktowana jako potrzeba szkolenia.

Raport niczego nie tworzy ani nie zapisuje. Operator musi zatwierdzić dalszy krok i dopiero wtedy skorzystać z istniejącego `create_employee_training` albo procesu weryfikacji kompetencji.

CLI:
```bash
python -m simulator --sandbox-skill-training-recommendations
python -m simulator --sandbox-skill-training-recommendations ACME-001
```

W GUI zakładka **Zadania** → **Propozycje szkoleń**. Operator może zaznaczyć propozycję i jawnie zatwierdzić utworzenie szkolenia; wpis powstaje wyłącznie w stanie `PLANNED`. Dla kompetencji niezweryfikowanej GUI kieruje do ręcznego sprawdzenia dowodów. Jeśli istnieje już aktywne szkolenie dla tej kompetencji, raport pokazuje jego ID i status, a GUI blokuje utworzenie duplikatu.

## Analiza luk kompetencyjnych — sandbox

Raport `get_skill_gap_report` porównuje wymagania kompetencyjne zadań otwartych (`OPEN`, `ASSIGNED`, `FAILED`, `CHANGES_REQUESTED`) z aktualnymi profilami aktywnych pracowników w tym samym dziale. Pokazuje wymagane kompetencje, najwyższy wymagany poziom, liczbę osób spełniających wymaganie oraz braki: brak wpisu, brak weryfikacji albo zbyt niski poziom. Zawiera widok działów i pracowników.

Kwalifikacja wymaga zweryfikowanej kompetencji na poziomie co najmniej równym najwyższemu poziomowi wymaganemu przez otwarte zadania danego działu. Brak wpisu w profilu nie dowodzi braku rzeczywistej umiejętności. Raport nie przydziela zadań, nie tworzy szkoleń i nie zmienia profili, HR ani runtime. Jest odczytowy.

CLI:
```bash
python -m simulator --sandbox-skill-gap-report
python -m simulator --sandbox-skill-gap-report ACME-001
```

W GUI zakładka **Zadania** → **Luki kompetencyjne** pokazuje podsumowanie działów, kompetencje i indywidualne braki pracowników.

## Raport efektywności działów — sandbox

Raport `get_department_efficiency_report` jest odczytowy i wymaga zamkniętego okresu. Pokazuje per dział i pracownik liczbę przydzielonych, przesłanych i zaakceptowanych zadań, poprawki, nieudane próby oraz terminowość. Dodatkowo prezentuje liczbę aktualnie zweryfikowanych kompetencji i udział aktywnych pracowników z co najmniej jedną taką kompetencją.

Raport pokazuje także bieżący backlog i zaległe zadania jako migawkę na moment odczytu. W przeciwieństwie do metryk wykonania nie są one ograniczone do wybranego okresu. Pokrycie kompetencji nie dowodzi ich wykorzystania w zadaniach. Nie jest wyliczany zbiorczy wynik produktywności: liczby zależą od wolumenu i trudności zadań.

CLI:
```bash
python -m simulator --sandbox-department-efficiency-report ALL 2026-01-01 2026-01-31
python -m simulator --sandbox-department-efficiency-report ACME-001 2026-01-01 2026-01-31
```

## Raport współpracy — sandbox

Raport współpracy agreguje ręcznie udokumentowane zdarzenia w zamkniętym okresie. Pokazuje wyniki dla całej korporacji lub jednej organizacji, z podziałem na działy i pracowników: liczbę zdarzeń, liczbę osób z udokumentowaną aktywnością oraz liczniki przekazań, próśb i odpowiedzi, recenzji oraz wspólnych wkładów. Każde zdarzenie obejmuje dwie osoby, dlatego raport korporacyjny liczy zdarzenie raz, a liczniki per pracownik mogą sumować się do dwukrotności liczby zdarzeń.

Raport obejmuje aktywnych pracowników i jest wyłącznie odczytowy. Nie mierzy jakości współpracy, nie tworzy ocen, nie zmienia HR, przydziałów ani runtime. Okres musi być zamknięty względem zegara symulacji.

Porównanie dwóch okresów zwraca różnice liczników dla całej organizacji, działów i pracowników. Nowy pracownik lub dział występuje w porównaniu z zerową wartością okresu bazowego; znikający z zestawienia analogicznie ma wartość zero w drugim okresie. Wzrost liczby zdarzeń nie jest automatycznie interpretowany jako poprawa jakości.

W aplikacji desktopowej otwórz zakładkę **Wydajność** i użyj przycisków **Raport współpracy** albo **Porównaj okresy**. Widok pokazuje agregaty działów i pracowników oraz liczniki zdarzeń; oba widoki są tylko do odczytu. Daty muszą wskazywać okresy zamknięte względem zegara symulacji.

CLI:

```bash
python -m simulator --sandbox-collaboration-report ALL 2026-01-01 2026-01-31
python -m simulator --sandbox-collaboration-report ACME-001 2026-01-01 2026-01-31
python -m simulator --sandbox-compare-collaboration-periods ACME-001 2026-01-01 2026-01-31 2026-02-01 2026-02-28
```
## Oceny okresowe pracowników — sandbox

Ocena okresowa tworzy migawkę danych pracownika za wskazany, zamknięty okres (`YYYY-MM-DD` – `YYYY-MM-DD`). Migawka jest liczona z dziennika zdarzeń i obejmuje:
- przydzielone, przesłane, zaakceptowane, zwrócone do poprawy i nieudane zadania;
- terminowość zaakceptowanych zadań, dla których zapisano termin;
- zaakceptowane szkolenia i przyrost poziomów zweryfikowanych kompetencji;
- udokumentowane przekazania zadań, prośby o pomoc i odpowiedzi, wzajemne przeglądy oraz wspólne wkłady w zadanie;
- liczniki współpracy i listę dowodów z identyfikatorem zadania, drugą osobą, datą i notatką.

Każde zdarzenie współpracy musi być ręcznie zapisane przez operatora i powiązane z zadaniem oraz dwiema aktywnymi osobami z tej samej firmy. Zapis ma charakter dokumentacyjny: nie zmienia przydziału, statusu zadania, HR ani runtime. Brak zdarzeń jest raportowany wprost. Liczniki są materiałem dowodowym, nie automatyczną oceną jakości współpracy; ocenę 1–5 nadal wystawia człowiek z osobną notatką 8–1500 znaków. Średnia arytmetyczna jest informacją pomocniczą, nie automatyczną decyzją kadrową.

Cykl oceny:
1. Operator tworzy szkic dla aktywnego pracownika i dat początkowej/końcowej. Okres musi być zamknięty: jego data końcowa musi poprzedzać bieżącą datę zegara symulacji.
2. System zapisuje migawkę mierzalnych danych.
3. Oceniający uzupełnia cztery oceny i dowody.
4. Oceniającym musi być aktywny pracownik tej samej organizacji, inny niż osoba oceniana. Właściciel niezależnie zatwierdza albo odrzuca ocenę; nie może zatwierdzić własnej oceny, a decyzje końcowe są ograniczone do `OWNER`.
5. Odrzuconą ocenę można zastąpić nowym szkicem dla tego samego okresu; jednocześnie może istnieć tylko jedna nieodrzucona ocena danego pracownika za dany okres.

Ocena nie modyfikuje HR, stanowiska, zatrudnienia, wynagrodzeń, statusu runtime, kompetencji ani propozycji awansów. Wynik może być później wykorzystany jako materiał dla osobnej, jawnie zatwierdzanej procedury kadrowej.

CLI:
```bash
python -m simulator --sandbox-record-collaboration-event WORK_ITEM_ID HANDOFF ACTOR_EMPLOYEE_ID OTHER_EMPLOYEE_ID "Evidence of a documented handoff."
python -m simulator --sandbox-list-collaboration-events
python -m simulator --sandbox-get-performance-evidence ORG_ID EMPLOYEE_ID 2026-01-01 2026-01-31
python -m simulator --sandbox-create-performance-review ORG_ID EMPLOYEE_ID 2026-01-01 2026-01-31
python -m simulator --sandbox-list-performance-reviews
python -m simulator --sandbox-submit-performance-review REVIEW_ID '{"quality":4,"timeliness":5,"collaboration":3,"competency_development":4}' '{"quality":"Evidence note for quality.","timeliness":"Evidence note for timeliness.","collaboration":"Evidence note for collaboration.","competency_development":"Evidence note for skill growth."}' EMPLOYEE_REVIEWER_ID
python -m simulator --sandbox-finalize-performance-review REVIEW_ID ACCEPTED
python -m simulator --sandbox-finalize-performance-review REVIEW_ID REJECTED
```

W GUI zakładka **Zadania firmowe** udostępnia przyciski **Zapisz współpracę** i **Historia współpracy** dla wybranego zadania. Zakładka **Wydajność** pokazuje liczniki i dowody współpracy w migawce oceny. Wszystkie zapisy są ograniczone do lokalnej bazy sandboxa.

## Wydajność pracy i działów — sandbox

Raport firmy wylicza wskaźniki operacyjne z historii zadań:
- bieżące przydzielone zadania, zadania zaakceptowane, nieudane i oczekujące na ocenę;
- liczbę prób zakończonych błędem oraz liczbę próśb o poprawki;
- zaległe zadania, akceptacje terminowe i spóźnione;
- średni czas od utworzenia zadania do akceptacji;
- zestawienia analogicznych wartości na poziomie działów.

Wskaźniki są odczytowe i odtwarzane z dziennika zdarzeń. Nie tworzą ocen pracowniczych, nie zmieniają zatrudnienia, nie przypisują automatycznie zadań i nie wpływają na wynagrodzenia. W GUI znajduje się osobna zakładka **Wydajność**.

## Ścieżki kariery i propozycje awansów — sandbox

Dla każdego wakatu można zdefiniować osobne wymagania kariery. Polityka stanowiska obejmuje:
- minimalny staż w dniach liczony według zegara symulacji i daty rozpoczęcia zatrudnienia;
- minimalną liczbę zaakceptowanych zadań;
- maksymalną liczbę nieudanych prób (wartość `null` oznacza brak limitu);
- wymagane, zweryfikowane kompetencje wraz z minimalnym poziomem 1–5;
- opcjonalne dozwolone role i działy, z których pracownik może przejść na stanowisko docelowe.

Rekomendacje uwzględniają wyłącznie aktywnych pracowników z istniejącą tożsamością Society oraz stanowiska oznaczone jako wolne. Ranking jest deterministyczny: kwalifikacja, udział spełnionych wymagań kompetencyjnych, zaakceptowane zadania, liczba błędów, staż i zgodność działu. Brakujące, niezweryfikowane i zbyt niskie kompetencje są wykazywane osobno. Samo wyświetlenie rekomendacji nie zapisuje zdarzenia.

Propozycję można utworzyć tylko dla kandydata spełniającego aktualne wymagania. Właściciel może ją zaakceptować albo odrzucić. Akceptacja nadaje status `APPROVED_FOR_HR_REVIEW`: jest zgodą na dalsze rozpatrzenie przez HR, a nie wykonanym awansem. System nie zmienia roli, działu, zatrudnienia, plików HR, statusu runtime ani wynagrodzeń. Przed akceptacją wymagania i kwalifikacja kandydata są sprawdzane ponownie.

CLI:
```bash
python -m simulator --sandbox-list-promotion-positions
python -m simulator --sandbox-set-position-career-requirements POSITION_ENTITY_ID '{"min_tenure_days":30,"min_accepted_tasks":2,"max_failed_attempts":1,"required_skills":[{"name":"Python","min_level":3}],"eligible_source_departments":["Technical"],"eligible_source_roles":["Programmer"]}'
python -m simulator --sandbox-recommend-promotions
python -m simulator --sandbox-recommend-promotions POSITION_ENTITY_ID
python -m simulator --sandbox-create-promotion-proposal POSITION_ENTITY_ID EMPLOYEE_ID
python -m simulator --sandbox-list-promotion-proposals
python -m simulator --sandbox-review-promotion-proposal PROPOSAL_ID APPROVED
python -m simulator --sandbox-review-promotion-proposal PROPOSAL_ID REJECTED
```

W GUI zakładka **Kariera i awanse** pozwala skonfigurować kryteria, przeglądać kandydatów, tworzyć propozycje i je oceniać. Wszystkie zapisy są ograniczone do lokalnej bazy sandboxa.

## Szkolenia i rozwój kompetencji — sandbox

Szkolenia pracowników mają osobny, odtwarzalny cykl:
1. Operator tworzy plan szkolenia dla aktywnego pracownika i wskazuje kompetencję, poziom docelowy 1–5 oraz nazwę szkolenia.
2. Operator rozpoczyna szkolenie.
3. Pracownik zgłasza ukończenie wraz z opisem dowodów i wykonanych ćwiczeń.
4. Recenzent inny niż szkolony pracownik akceptuje albo odrzuca wynik.
5. Dopiero akceptacja aktualizuje profil kompetencji: podnosi poziom, oznacza kompetencję jako zweryfikowaną i dopisuje identyfikator szkolenia do historii.

Nie można utworzyć równoległych aktywnych szkoleń tej samej kompetencji dla tego samego pracownika. Poziom docelowy musi być wyższy od aktualnego. Odrzucone, zaplanowane i trwające szkolenia nie zmieniają profilu. Akceptacja i zmiana profilu są zapisane jednym zdarzeniem, więc odtwarzanie dziennika nie rozdziela decyzji od skutku.

CLI:
```bash
python -m simulator --sandbox-create-employee-training ORG_ID EMPLOYEE_ID "Python" 3 "Advanced Python"
python -m simulator --sandbox-list-employee-trainings
python -m simulator --sandbox-start-employee-training TRAINING_ID
python -m simulator --sandbox-submit-employee-training TRAINING_ID EMPLOYEE_ID "Opis wykonanych ćwiczeń i dowodów."
python -m simulator --sandbox-review-employee-training TRAINING_ID ACCEPTED
python -m simulator --sandbox-review-employee-training TRAINING_ID REJECTED
```

W GUI dostępna jest zakładka **Szkolenia** z tworzeniem, rozpoczynaniem, zgłaszaniem ukończenia i oceną wyników. Rejestr jest wyłącznie sandboxowy: nie uruchamia kursów ani agentów, nie zmienia HR, wynagrodzeń, zatrudnienia ani statusów runtime.

### Katalog programów szkoleniowych

Katalog zawiera wersjonowane w kodzie szablony programów z modułami, materiałem do nauki, ćwiczeniem i sprawdzalnymi kryteriami akceptacji. Aktualne programy obejmują Python, SQL, zapewnienie jakości oraz realizację projektów. Rekomendacje kompetencyjne dołączają dopasowany program, jeśli istnieje dokładny alias kompetencji; brak dopasowania nie blokuje ręcznego utworzenia szkolenia.

Katalog jest odczytowy i nie zapisuje postępu ani nie uruchamia kursów. Przy tworzeniu szkolenia system dopasowuje program po nazwie kompetencji i zapisuje jego kopię w rekordzie szkolenia. Dzięki temu późniejsza zmiana katalogu nie zmienia rozpoczętego już kursu.

Po jawnym starcie szkolenia pracownik może zaliczać moduły, przekazując dowód wykonania ćwiczenia. Każdy moduł można zaliczyć tylko raz; wymagane są wszystkie moduły programu. Dopiero wtedy można przesłać całe szkolenie do niezależnej recenzji. W GUI służy do tego przycisk **Zaliczyć moduł** w zakładce szkoleń; pokazuje on materiał, ćwiczenie i kryteria, a następnie zapisuje dowód pracownika. Przycisk **Raport dowodów** pokazuje postęp modułów, obecność dowodów i gotowość dokumentacji do recenzji. Raport nie ocenia merytorycznej poprawności ani autentyczności pracy — to nadal zadanie recenzenta. Dla szkoleń z katalogowym programem akceptacja wymaga teraz jawnej oceny każdego kryterium: `MET`, `NOT_MET` albo `NEEDS_MORE_EVIDENCE`. Każde kryterium musi mieć status `MET`; brak decyzji lub wynik inny niż `MET` blokuje akceptację. Statusy i notatki recenzenta są zapisywane w zdarzeniu i odtwarzane razem ze szkoleniem. GUI prowadzi recenzenta przez listę kryteriów. CLI może przekazać decyzje przez `--training-criteria` jako obiekt JSON, np. `{"python-basics:C1":"MET","python-basics:C2":"MET"}` — należy podać wszystkie identyfikatory z `get_employee_training_review_checklist`. Szkolenia bez dopasowanego programu zachowują dotychczasowy, zgodny wstecz tryb zgłoszenia.

CLI:
```bash
python -m simulator --sandbox-training-program-catalog
python -m simulator --sandbox-training-program-catalog Python
python -m simulator --sandbox-skill-training-recommendations
python -m simulator --sandbox-complete-employee-training-module TRAINING_ID EMPLOYEE_ID MODULE_ID "Opis dowodu wykonania ćwiczenia"
python -m simulator --sandbox-assess-employee-training TRAINING_ID
python -m simulator --sandbox-training-review-checklist TRAINING_ID
```

## Rekomendacje przydziału zadań — sandbox

Dla zadania w statusie `OPEN`, `ASSIGNED`, `FAILED` lub `CHANGES_REQUESTED` można wyświetlić rekomendowanych pracowników. Lista obejmuje wyłącznie osoby:
- z aktywnym wpisem zatrudnienia w tej samej organizacji;
- z istniejącą tożsamością Society;
- ze statusem runtime `verified`;
- w organizacji z `agents_enabled=true`.

Profil kompetencji pracownika jest rejestrowany oddzielnie od HR. Każda kompetencja ma nazwę, poziom 1–5, flagę weryfikacji i notatkę dowodową. Kompetencja oznaczona jako zweryfikowana wymaga notatki z dowodem. Wymagania zadania zawierają nazwę kompetencji i minimalny poziom 1–5.

Ranking jest deterministyczny: najpierw pełne spełnienie wymagań kompetencyjnych, następnie wyższy udział spełnionych wymagań, zgodność działu, mniejsza liczba aktywnych i zaległych zadań, mniejsza liczba wcześniejszych błędów i identyfikator pracownika. Kompetencje brakujące, niezweryfikowane i o zbyt niskim poziomie są rozróżniane. Pracownicy bez profilu mogą nadal pojawić się na liście, ale nie zostaną oznaczeni jako spełniający wymagania zadania, które wymaga kompetencji.

CLI:
```bash
python -m simulator --sandbox-set-employee-skill-profile ORG_ID EMPLOYEE_ID '[{"name":"Python","level":4,"verified":true,"evidence":"Reviewed project and tests."}]'
python -m simulator --sandbox-list-employee-skill-profiles
python -m simulator --sandbox-set-work-item-required-skills WORK_ITEM_ID '[{"name":"Python","min_level":3}]'
python -m simulator --sandbox-suggest-work-item-assignees WORK_ITEM_ID
```

W GUI zakładka **Zadania firmowe** zawiera przyciski **Profil kompetencji**, **Wymagane kompetencje** i **Podpowiedz pracownika**. Profile są aktualizowane ręcznie; rekomendacja nie zapisuje żadnego zdarzenia i nie zmienia przydziału. Po obejrzeniu rankingu operator może jawnie zatwierdzić przydział. Nie jest uruchamiany runtime agenta, a profil kompetencji nie modyfikuje HR ani danych tożsamości Society.

## Ekonomia SRT — działający zakres sandboxa

Księga gospodarcza działa w izolowanym sandboxie. Obsługuje rachunki aktywów, transfery, propozycje i wykonanie emisji wymagające lokalnego uwierzytelnienia właściciela, a także kontrakty nagród i wypłaty za zaakceptowane zadania. Każdy rachunek startuje z saldem zero. Wypłata nagrody wymaga finansowanego budżetu i kontraktu zatwierdzonego przed rozpoczęciem pracy.

Podstawowe komendy:

```bash
python -m simulator --sandbox-configure-owner-auth
python -m simulator --sandbox-economy-report
python -m simulator --sandbox-economy-open-account AGENT-001-SRT AGENT AGENT-001 OWNER
python -m simulator --sandbox-economy-transfer SOURCE-001 DEST-001 2500 OWNER OP-TRANSFER-001 --economy-reference APPROVAL-001
```

Kwoty podaje się w jednostkach minor (100 jednostek minor = 1 SRT). Wszystkie operacje są wyłącznie sandboxowe i nie modyfikują WORLD_CONFIG.json ani world.sqlite3.

### Kapitał własny banku

Kapitał banku może pochodzić z wkładu istniejących środków inwestora. Najpierw otwórz bankowy rachunek `EQUITY`, rachunek gotówkowy inwestora i jego aktywo inwestycyjne, a następnie utwórz relację i wpłać kapitał:

```bash
python -m simulator --sandbox-economy-open-account-typed BANK-EQUITY BANK BANK-001 EQUITY OWNER
python -m simulator --sandbox-economy-open-account INVESTOR-CASH ORGANIZATION INVESTOR-001 OWNER
python -m simulator --sandbox-economy-open-account INVESTOR-BANK-ASSET ORGANIZATION INVESTOR-001 OWNER
python -m simulator --sandbox-economy-open-bank-capital-account CAPITAL-001 BANK-001 BANK-CASH BANK-EQUITY ORGANIZATION INVESTOR-001 INVESTOR-CASH INVESTOR-BANK-ASSET CAPITAL-APPROVAL-001
python -m simulator --sandbox-economy-contribute-bank-capital CAPITAL-001 50000 CAPITAL-CONTRIBUTION-001
python -m simulator --sandbox-banking-report
```

Wkład wymaga realnego salda inwestora i podpisu właściciela. Księguje bankową gotówkę oraz equity, a po stronie inwestora zmniejsza gotówkę i zwiększa inwestycję w bank. Nie jest emisją SRT.
### Bankowość SRT — depozyty i kredyty

Bankowość działa wyłącznie w sandboxie. Najpierw otwórz typowane rachunki banku i klienta; bank potrzebuje gotówki `ASSET` i zobowiązania depozytowego `LIABILITY`, klient gotówki i roszczenia depozytowego `ASSET`:

```bash
python -m simulator --sandbox-economy-open-account-typed BANK-CASH BANK BANK-001 ASSET OWNER
python -m simulator --sandbox-economy-open-account-typed BANK-DEPOSITS BANK BANK-001 LIABILITY OWNER
python -m simulator --sandbox-economy-open-account CUSTOMER-CASH AGENT AGENT-001 OWNER
python -m simulator --sandbox-economy-open-account CUSTOMER-DEPOSIT AGENT AGENT-001 OWNER
python -m simulator --sandbox-economy-open-bank-deposit-account DEP-001 BANK-001 BANK-CASH BANK-DEPOSITS AGENT AGENT-001 CUSTOMER-CASH CUSTOMER-DEPOSIT DEP-APPROVAL-001
python -m simulator --sandbox-economy-deposit DEP-001 5000 DEPOSIT-REF-001
python -m simulator --sandbox-economy-withdraw DEP-001 1500 WITHDRAW-REF-001
python -m simulator --sandbox-banking-report
```

Wpłata i wypłata wymagają sekretu właściciela. Cztery wpisy dziennika zachowują zgodność między gotówką banku, gotówką klienta, roszczeniem depozytowym klienta i zobowiązaniem banku. Zwykły przelew nie może modyfikować dwóch rachunków depozytowych. Wypłata jest blokowana przez brak gotówki banku lub za małe saldo klienta.

Kredyt wymaga sześciu typowanych rachunków i wcześniej sfinansowanej gotówki banku:

```bash
python -m simulator --sandbox-economy-create-loan-contract LOAN-001 BANK-001 BANK-CASH BANK-LOAN-PORTFOLIO BANK-INTEREST-REVENUE AGENT AGENT-001 BORROWER-CASH BORROWER-LOAN-PAYABLE BORROWER-INTEREST-EXPENSE 20000 1000 365 LOAN-APPROVAL-001
python -m simulator --sandbox-economy-disburse-loan LOAN-001
python -m simulator --sandbox-economy-repay-loan LOAN-001 21000 PAYMENT-001
python -m simulator --sandbox-banking-report
```

Oprocentowanie kredytu jest proste, liczone od pozostałego kapitału; wpłata pokrywa najpierw odsetki, a potem kapitał. Depozyty nie są oprocentowane i nie ma jeszcze lokat, opłat ani rezerw obowiązkowych. Oficjalny świat i bank centralny pozostają nieaktywne.

Raport bankowy pokazuje gotówkę, zobowiązania depozytowe, pokrycie depozytów gotówką (`cash_to_deposits_coverage_bps`) i niedobór płynności. `SHORTFALL` oznacza, że rozpoznana gotówka banku jest niższa od jego powiązanych depozytów. Wskaźniki są diagnostyczne, nie są ustawowymi normami.
### Rejestr aktów prawnych w sandboxie

Uchwała `PASSED` nie staje się automatycznie ustawą. Właściciel musi ją osobno promulgować, podając identyfikator aktu, kategorię, referencję publikacji i datę wejścia w życie:

```bash
python -m simulator --sandbox-promulgate-bill BILL_ID LAW_ID CATEGORY PUBLICATION_REFERENCE EFFECTIVE_AT
python -m simulator --sandbox-laws-report
python -m simulator --sandbox-law LAW_ID
python -m simulator --sandbox-repeal-law LAW_ID 'Reason for repeal' REPEAL_REFERENCE
```

Rejestr przyjmuje wyłącznie projekty z certyfikowanym wynikiem `PASSED`. Treść aktu jest kopią niezmienionego projektu, a zdarzenie promulgacji wskazuje konkretny event certyfikacji parlamentu. Statusy to `SCHEDULED`, `ACTIVE` i `REPEALED`. Uchylenie jest osobnym podpisanym zdarzeniem właściciela.

Rejestr nie stosuje jeszcze skutków ustaw do gospodarki, podatków, budżetu ani firm. Nie aktywuje konstytucji, ministerstw lub rządu i nie wpływa na oficjalny świat.
 
### Parlament sandboxowy

Po certyfikowanych wyborach można utworzyć skład parlamentu i wydać jednorazowe poświadczenia wybranym przedstawicielom:

```bash
python -m simulator --sandbox-parliament-create PARLIAMENT_ID ELECTION_ID TERM_START TERM_END
python -m simulator --sandbox-parliament-register-member-token PARLIAMENT_ID MEMBER_ID
python -m simulator --sandbox-parliament-introduce-bill PARLIAMENT_ID BILL_ID TITLE CATEGORY BILL_TEXT
python -m simulator --sandbox-parliament-open-bill-vote BILL_ID OPENS_AT CLOSES_AT QUORUM_BPS PASSAGE_BPS
python -m simulator --sandbox-parliament-cast-bill-vote BILL_ID FOR
python -m simulator --sandbox-step-days 1
python -m simulator --sandbox-parliament-close-bill-vote BILL_ID
python -m simulator --sandbox-parliament-certify-bill-vote BILL_ID
python -m simulator --sandbox-parliament-bill BILL_ID
python -m simulator --sandbox-parliament-report
```

Token członka jest wyświetlany tylko przy wydaniu, a podczas głosowania podawany przez ukryty prompt. Właściciel zatwierdza utworzenie parlamentu, tokeny, harmonogram głosowania, zamknięcie i certyfikację. Wymagane kworum i większość zapisuje się przy otwarciu głosowania.

Wynik `PASSED` nie publikuje ustawy i nie zmienia przepisów, podatków ani gospodarki. To uchwała sandboxowa. Promulgacja, kontrola konstytucyjności i rejestr obowiązujących ustaw nie są jeszcze wdrożone.

### Rząd sandboxowy, wotum zaufania i dymisja

Gabinet może zostać zaproponowany wyłącznie z wybranych posłów istniejącego parlamentu. Premier i ministrowie muszą mieć mandaty; portfolio jest unikalne, a skład koalicji wylicza się z partii członków gabinetu. Gabinet nie obejmuje urzędu, dopóki parlament nie udzieli mu wotum zaufania.

```bash
python -m simulator --sandbox-government-propose GOV-001 PARLIAMENT-001 MEMBER-PM '[{"portfolio":"FINANCE","member_id":"MEMBER-2"},{"portfolio":"JUSTICE","member_id":"MEMBER-3"}]' CABINET-APPROVAL-001
python -m simulator --sandbox-government-open-confidence-vote GOV-001 OPENS_AT CLOSES_AT QUORUM_BPS PASSAGE_BPS
python -m simulator --sandbox-government-cast-confidence-vote GOV-001 FOR
python -m simulator --sandbox-step-days 1
python -m simulator --sandbox-government-close-confidence-vote GOV-001
python -m simulator --sandbox-government-certify-confidence-vote GOV-001
python -m simulator --sandbox-government-report
```

Aktywny gabinet można poddać wotum nieufności. Otwarcie motion wymaga autoryzacji właściciela; głosują posłowie na podstawie wydanych wcześniej tokenów:

```bash
python -m simulator --sandbox-government-open-no-confidence-vote GOV-001 MOTION-001 OPENS_AT CLOSES_AT QUORUM_BPS PASSAGE_BPS
python -m simulator --sandbox-government-cast-no-confidence-vote GOV-001 MOTION-001 FOR
python -m simulator --sandbox-step-days 1
python -m simulator --sandbox-government-close-no-confidence-vote GOV-001 MOTION-001
python -m simulator --sandbox-government-certify-no-confidence-vote GOV-001 MOTION-001
python -m simulator --sandbox-government GOV-001
```

Przyjęte wotum zmienia status gabinetu na `DISMISSED`; odrzucone zachowuje `ACTIVE`. Po dymisji można zaproponować następcę w tej samej kadencji, który ponownie musi uzyskać wotum zaufania. Wszystkie decyzje właściciela wymagają sekretu z ukrytego promptu, a głosy używają tokenów parlamentarnych pobieranych również ukrytym promptem.

To wyłącznie sandboxowy rejestr gabinetu. Nie obsadza on agentów na stanowiskach, nie tworzy urzędów ani nie nadaje ministrom uprawnień finansowych lub wykonawczych. Oficjalny rząd i świat pozostają nieuruchomione.
### Ministerstwa i dyrektywy administracyjne

Po powołaniu rządu i certyfikacji wotum zaufania dostępny jest rejestr portfeli ministerialnych:

```bash
python -m simulator --sandbox-government-ministries GOV-001
python -m simulator --sandbox-government-propose-ministry-directive GOV-001 FINANCE DIRECTIVE-001 'Quarterly budget review' 'Prepare the report and compare approved spending with the active public administration act.' 'Government treasury' LAW-001 FINANCE-REQUEST-001
python -m simulator --sandbox-government-approve-ministry-directive DIRECTIVE-001 OWNER-APPROVAL-001
python -m simulator --sandbox-government-ministry-directive DIRECTIVE-001
python -m simulator --sandbox-government-reject-ministry-directive DIRECTIVE-002 'Reason for rejection'
```

Dyrektywa jest składana przez token poselski ministra przypisanego do portfolio i wymaga aktywnej promulgowanej ustawy. Zatwierdzenie wymaga lokalnego sekretu właściciela. Status `APPROVED_AWAITING_AGENT_ASSIGNMENT` oznacza oczekiwanie na przyszły przydział wykonawcy. Nie tworzy zadania, nie uruchamia agenta i nie zmienia salda SRT.
### Emisja SRT w sandboxie

```bash
python -m simulator --sandbox-economy-open-account PUBLIC-TREASURY GOVERNMENT TREASURY OWNER
python -m simulator --sandbox-economy-init-circulation-account
python -m simulator --sandbox-economy-request-issuance REQ-001 FINANCE-AGENT-001 PUBLIC-TREASURY 250000 Infrastructure 'Purpose and justification' POLICY-001
python -m simulator --sandbox-economy-approve-issuance REQ-001 'APPROVE SRT ISSUANCE REQ-001 250000 PUBLIC-TREASURY' OWNER-APPROVAL-001
python -m simulator --sandbox-economy-execute-issuance REQ-001 'EXECUTE APPROVED SRT ISSUANCE REQ-001'
```

Wniosek i zatwierdzenie nie zmieniają salda. Emisja następuje dopiero po osobnym wykonaniu. Polecenia zatwierdzenia, inicjalizacji rachunku obiegu i wykonania pytają interaktywnie o sekret właściciela.

### Podatek od sprzedaży

Ustawienie stawki i pobór podatku wymaga aktywnego aktu w kategorii `TAXATION`, który przeszedł głosowanie parlamentu i został osobno promulgowany przez właściciela:

```bash
python -m simulator --sandbox-economy-set-sales-tax-policy SALES-TAX-001 500 PUBLIC-TAX LAW-TAX-001 ACCOUNTING-APPROVAL-001
python -m simulator --sandbox-economy-report
python -m simulator --sandbox-economy-collect-sales-tax SALE_EVENT_ID
```

Stawka jest w punktach bazowych: 500 = 5%. Rachunek `PUBLIC-TAX` musi być aktywnym rachunkiem `GOVERNMENT` w SRT. Polityka zapisuje identyfikator i numer publikacji podstawy prawnej. Podatek jest liczony od wartości brutto sprzedaży, zaokrąglany w dół do najmniejszego nominału SRT i widoczny jako `DUE`. Pobór wymaga hasła właściciela i zapisuje osobny wpis `TAX`.

Uchylenie podstawy prawnej zatrzymuje naliczanie podatku dla późniejszych sprzedaży. Należności z transakcji zarejestrowanych przed uchyleniem pozostają należne i mogą zostać pobrane. Chronologia jest rozstrzygana po numerze zdarzenia w dzienniku, nawet przy identycznym czasie symulacji.

To mechanizm sandboxowy, nie obowiązujący system podatkowy państwa symulacji. Oficjalny świat pozostaje wyłączony.

### Wydatki publiczne i budżet ministerstw

W sandboxie można otworzyć rachunek ministerstwa, zasilić go z istniejących środków publicznych, zatwierdzić kontrakt wydatku i wypłacić go po przyjęciu rezultatu:

```bash
python -m simulator --sandbox-economy-open-account MINISTRY-EDUCATION GOVERNMENT MINISTRY-EDUCATION OWNER
python -m simulator --sandbox-economy-transfer PUBLIC-TREASURY MINISTRY-EDUCATION 100000 OWNER OP-FUND-EDUCATION-001
python -m simulator --sandbox-economy-open-account SCHOOL-SUPPLIER ORGANIZATION SCHOOL-SUPPLIER-ORG OWNER
python -m simulator --sandbox-economy-create-public-expenditure PUB-EXP-001 MINISTRY-EDUCATION SCHOOL-SUPPLIER 25000 EDUCATION 'Classroom equipment' 'Deliver and install the approved equipment at the school.' LAW-PUBLIC-FINANCE-001 APPROVAL-EDU-001
python -m simulator --sandbox-economy-report
python -m simulator --sandbox-economy-pay-public-expenditure PUB-EXP-001 ACCEPTANCE-EDU-RECEIPT-001
```

Nowy kontrakt wymaga aktywnego aktu `PUBLIC_FINANCE`; po uchyleniu podstawy prawnej kolejne kontrakty są blokowane, ale zatwierdzone wcześniej zobowiązania pozostają należne. Kontrakt rezerwuje środki, ale ich nie wypłaca. Wypłata wymaga lokalnego sekretu właściciela i referencji odbioru. Anulowanie przed wypłatą zwalnia rezerwację przez `--sandbox-economy-cancel-public-expenditure CONTRACT_ID REASON`. Wydatki używają transakcji `PUBLIC_EXPENDITURE`; beneficjentem może być aktywna organizacja lub agent, a źródłem wyłącznie aktywny rachunek SRT `GOVERNMENT`.

Raport budżetu państwa można odczytać poleceniem `python -m simulator --sandbox-public-budget-report`. Oprócz podatków od sprzedaży pokazuje on potrącenia payroll przypisane do konkretnych rachunków rządowych. Wpływy są rekoncyliowane z podpisanymi transakcjami SRT i wpisami księgi, więc uwzględniają również potrącenia z częściowo wykonanego batcha, zanim zostanie on dokończony. Raport rozróżnia wpływy brutto, pełne odwrócenia transakcji i wpływy netto; odwrócone potrącenie nie pozostaje wykazywane jako pobrany podatek. Odwrócenie wymaga osobnego zatwierdzenia właściciela, dotyczy pojedynczego przelewu potrącenia, jest idempotentne i wymaga aktywnych rachunków oraz wystarczającego salda rachunku rządowego.

Wszystkie operacje pozostają wyłącznie w `sandbox.sqlite3`; nie tworzą urzędników, nie uruchamiają administracji i nie zmieniają oficjalnego budżetu ani świata.

### Handel międzyfirmowy za SRT

```bash
python -m simulator --sandbox-create-intercompany-order BUYER_ORG SUPPLIER_ORG PRODUCT_ID QUANTITY --buyer-account-id BUYER_SRT_ACCOUNT
python -m simulator --sandbox-accept-intercompany-order ORDER_ID
python -m simulator --sandbox-create-intercompany-shipment ORDER_ID
python -m simulator --sandbox-dispatch-intercompany-shipment SHIPMENT_ID
python -m simulator --sandbox-deliver-intercompany-shipment SHIPMENT_ID
```

Kupująca organizacja musi mieć aktywny rachunek SRT. Zamówienie przejmuje cenę z cennika dostawcy. Akceptacja i wysyłka nie pobierają środków. Dopiero dostawa, potwierdzona z sekretem właściciela, zapisuje płatność i odbiór towaru w jednym podpisanym zdarzeniu.
#### Dostawa przez zewnętrznego przewoźnika

```bash
python -m simulator --sandbox-create-intercompany-freight TRADE_SHIPMENT_ID CARRIER_ID VEHICLE_ID ROUTE_ID
python -m simulator --sandbox-dispatch-freight-shipment FREIGHT_SHIPMENT_ID
python -m simulator --sandbox-step-hours 2
python -m simulator --sandbox-arrive-freight-shipment FREIGHT_SHIPMENT_ID
```

Po ETA pełna, nieuszkodzona dostawa rozlicza się jednym podpisanym zdarzeniem. CLI żąda sekretu właściciela. Wykryte uszkodzenie lub zaginięcie wstrzymuje pełną płatność i zapisuje `HELD_FREIGHT_ISSUE`; system nie pobiera pełnej ceny za dostawę z brakami.
### Handel produktami za SRT

Dla produktu fizycznego ze statusem `AVAILABLE` właściciel może zatwierdzić cenę:

```bash
python -m simulator --sandbox-economy-set-product-price PRODUCT_ID SELLER_ACCOUNT_ID UNIT_PRICE_MINOR PRICE-APPROVAL-001
```

Kupujący składa zamówienie z własnym rachunkiem SRT:

```bash
python -m simulator --sandbox-create-priced-customer-order PRODUCT_ID QUANTITY BUYER BUYER_ACCOUNT_ID
python -m simulator --sandbox-accept-customer-order ORDER_ID
python -m simulator --sandbox-deliver-customer-order ORDER_ID
```

Przy dostawie CLI prosi o sekret właściciela. Jedno podpisane zdarzenie SQLite księguje płatność kupującego i dostawę produktu. Cena i rachunki są zamrożone w zamówieniu. Brak środków lub błędna autoryzacja nie zmienia salda ani stanu zapasu. Raport ekonomiczny pokazuje cennik i historię sprzedaży.
### Wynagrodzenia za rozwój

Kontrakt nagrody musi zostać zatwierdzony po przypisaniu agenta, ale przed rozpoczęciem pracy. Kwota jest rezerwowana z konkretnego rachunku budżetu. Agent nie może zmienić przypisania po zatwierdzeniu kontraktu. Akceptacja zadania przez właściciela z lokalnym sekretem automatycznie wywołuje jednorazową wypłatę DEVELOPMENT_REWARD.

```bash
python -m simulator --sandbox-economy-create-reward-contract WORK_ITEM_ID AGENT_ID AGENT_ACCOUNT_ID BUDGET_ACCOUNT_ID AMOUNT_MINOR 'Acceptance criteria' APPROVAL_REFERENCE
python -m simulator --sandbox-start-work-item WORK_ITEM_ID
python -m simulator --sandbox-complete-work-item WORK_ITEM_ID AGENT_ID
python -m simulator --sandbox-review-work-item WORK_ITEM_ID ACCEPTED
python -m simulator --sandbox-economy-pay-development-reward WORK_ITEM_ID
python -m simulator --sandbox-economy-cancel-reward-contract WORK_ITEM_ID 'Reason for cancellation'
```

Jeżeli budżet jest za mały, nagroda pozostaje ACCEPTED_AWAITING_FUNDS; po uzupełnieniu budżetu można ją ponowić. Kontrakt można anulować tylko przed akceptacją, co zwalnia rezerwację. Po akceptacji nagroda jest należna.

Dziennik zdarzeń sandboxa jest źródłem prawdy. CSV w economy/ledger/ pozostają schematami referencyjnymi. Oficjalny świat pozostaje wyłączony; system nie wykonuje oficjalnych płatności, emisji ani uruchamiania agentów.

### Sprawozdanie finansowe firmy

`--sandbox-company-finance-report` generuje raport księgowy dla wszystkich organizacji, a `--sandbox-company-finance-report ORG_ID` ogranicza wynik do jednej firmy. Raport odczytuje salda kont SRT i wpisy księgi: aktywa, zobowiązania, kapitał, zaksięgowane przychody i koszty, ruchy kont aktywów według typu transakcji oraz rozbieżność równania księgowego.

To jest raport z rzeczywiście zapisanych kont, a nie pełny rachunek zysków i strat ani wycena majątku. Zatwierdzone, wycenione sprzedaże klientom i transakcje międzyfirmowe księgują w jednym podpisanym wpisie zarówno przepływ SRT, jak i przychód sprzedawcy oraz koszt zakupu nabywcy. Dla każdej strony transakcji wykorzystywane są stabilne konta `REVENUE` i `EXPENSE` przypisane do właściciela. Wypłaty payroll nie są jeszcze rozpoznawane w rachunku wyników. Raport nie wycenia zapasów ani kosztu własnego sprzedaży, więc nie jest kompletnym rachunkiem zysków i strat. Jest tylko do odczytu i działa wyłącznie w sandboxie.

### Zintegrowany raport świata sandbox

`--sandbox-world-report` zwraca jeden, tylko do odczytu raport obejmujący firmy i zatrudnienie, salda oraz ruchy finansowe firm, payroll i wypłacone wynagrodzenia, budżet publiczny i wpływy podatkowe, księgę SRT, rynek, partie i wybory, parlament, rząd, ministerstwa oraz akty prawne. Raport nie wykonuje cykli, nie przesuwa zegara i nie zmienia oficjalnego świata. Jest przeznaczony do sprawdzania zależności między modułami przed dalszym rozwijaniem automatycznych procesów gospodarczych i administracyjnych.
