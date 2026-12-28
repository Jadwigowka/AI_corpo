# Audit — audyt i zgodność

**Status: DESIGN_ONLY. Audyt nie jest jeszcze automatycznie egzekwowany.**

## Zakres
- dziennik decyzji;
- dziennik zmian konfiguracji;
- audyt operacji finansowych;
- kontrola uprawnień i dostępu;
- zgodność działań z prawem i procedurami;
- raporty incydentów;
- przeglądy okresowe i ścieżka odwoławcza.

## Minimalny wpis
`audit_id`, `timestamp`, `actor_id`, `actor_type`, `action`, `target_id`, `organization_id`, `authority`, `reason`, `result`, `related_record_ids`.

## Niezmienność
Nie usuwać ani nie poprawiać po cichu wpisów audytowych. Korekty powinny być nowymi wpisami powiązanymi z oryginałem. Dziennik audytowy nie może zawierać sekretów ani prywatnych treści, jeśli nie istnieje bezpieczny magazyn.