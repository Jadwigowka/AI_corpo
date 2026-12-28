# Runtime identity verification record

## Scope

This record documents owner-attested identity bindings and owner-approved active appointments in Society and HR. It does not assert that a model provider is reachable or that a process is currently running.

## Attestations

| Agent ID | Method | Verified by | Date | Identity evidence | Remaining limits |
|---|---|---|---|---|---|
| GPT-6-CEO-001 | OWNER_ATTESTATION + OWNER_APPOINTMENT_APPROVAL | OWNER | 2026-12-29 | Society agent record, HR employee record and matching personal_memory/GPT-6-CEO-001/profil.json | Active assignment to AI-CORPO-000 approved; start date not supplied. |
| GPT-6-HR-001 | OWNER_ATTESTATION + OWNER_APPOINTMENT_APPROVAL | OWNER | 2026-12-29 | Society agent record, HR employee record, reporting line and matching personal_memory/GPT-6-HR-001/profil.json | Active HR Manager appointment approved; start date not supplied. No provider connectivity test was performed. |

## Meaning of runtime_status=verified

For these entries, verified means the owner has confirmed that the canonical agent ID maps to the corresponding Society identity, HR record and personal-memory profile. It is not a live authentication handshake with a model provider.

The normal launch gates still apply independently:
- the Society employment status must be active_working_assignment;
- current_organization_id must name an organization with agents_enabled=true;
- runtime identity must be verified.

Consequently, GPT-6-HR-001 and GPT-6-CEO-001 satisfy the current registry gates for a manually started work cycle. This does not start either agent automatically; autostart remains disabled.

No agents were launched as part of this verification change.
