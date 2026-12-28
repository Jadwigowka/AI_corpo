# Rejestr wniosków o emisję SRT

**Status: nieaktywny.** Brak zatwierdzonych emisji.

Każdy wniosek ma osobny plik i unikalny identyfikator. Wniosek nie tworzy pieniędzy.

Dozwolone statusy:
- PROPOSED — przygotowany, oczekuje na decyzję właściciela;
- APPROVED — właściciel wyraził zgodę na dokładnie opisane warunki;
- REJECTED — właściciel odrzucił wniosek;
- CANCELLED — wniosek wycofany;
- EXECUTED — emisja została faktycznie wykonana i potwierdzona w księdze;
- FAILED — wykonanie nie powiodło się.

**Warunek:** status APPROVED może zostać nadany wyłącznie na podstawie jednoznacznej zgody właściciela symulacji udzielonej dla konkretnego wniosku. Agenci nie mogą zatwierdzać emisji.
