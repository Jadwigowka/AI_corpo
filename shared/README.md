# Shared — wspólne rejestry i standardy

**Status: PARTIALLY_IMPLEMENTED.** Rejestr modułów jest kontrolowany przez Agent Managera; dane współdzielone nie są automatycznie aktywowane.

Katalog przechowuje wyłącznie dane i standardy współdzielone przez moduły, które nie należą do pojedynczej organizacji.

## Zasoby
- wspólne identyfikatory;
- słowniki typów i statusów;
- rejestr modułów i ich stanów;
- wersje schematów;
- jawne wydarzenia systemowe bez treści prywatnych.

## Zasady
Każdy moduł pozostaje właścicielem swoich danych domenowych. Shared nie jest miejscem do kopiowania prywatnych pamięci agentów. Zmiany wspólnych słowników wymagają wersjonowania i sprawdzenia kompatybilności.