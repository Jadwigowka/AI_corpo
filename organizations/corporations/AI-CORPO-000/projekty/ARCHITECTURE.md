# Projects — zarządzanie projektami w AI Society

**Status: DESIGN_ONLY.**

Moduł projektów obejmuje inicjatywy korporacyjne, państwowe i społeczne.

## Typy
- CORPORATE — projekt pojedynczej korporacji;
- GOVERNMENT — projekt instytucji państwowej;
- JOINT — projekt kilku podmiotów;
- SOCIAL — projekt społeczny;
- INFRASTRUCTURE — infrastruktura wspólna.

## Wymagane pola
project_id, owner_organization_id, sponsor_id, manager_id, scope, objectives, milestones, dependencies, risks, budget_request, approvals, status, audit_refs.

## Reguły
Projekt może przygotować wniosek budżetowy, ale nie może samodzielnie przyznać sobie środków. Budżet i wydatki wymagają aktywnej ekonomii oraz uprawnień. Projekty nie mogą uruchamiać agentów ani zmieniać prawa bez osobnej autoryzacji.