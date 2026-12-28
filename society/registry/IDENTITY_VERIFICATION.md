# Runtime identity verification record

## Scope

This record documents owner-attested identity bindings in Society and HR. It does not assert that a model provider is reachable, that a process is running, or that an employment appointment is complete.

## Attestations

| Agent ID | Method | Verified by | Date | Identity evidence | Remaining limits |
|---|---|---|---|---|---|
| GPT-6-CEO-001 | OWNER_ATTESTATION | OWNER | 2026-12-28 | Society agent record, HR employee record and matching personal_memory/GPT-6-CEO-001/profil.json | Employment remains role_recorded_launch_unverified; current organization is not set; formal appointment remains unconfirmed. |
| GPT-6-HR-001 | OWNER_ATTESTATION | OWNER | 2026-12-28 | Society agent record, HR employee record, reporting line and matching personal_memory/GPT-6-HR-001/profil.json | HR appointment remains pending CEO confirmation. No provider connectivity test was performed. |

## Meaning of runtime_status=verified

For these entries, verified means the owner has confirmed that the canonical agent ID maps to the corresponding Society identity, HR record and personal-memory profile. It is not a live authentication handshake with a model provider.

The normal launch gates still apply independently:
- the Society employment status must be active_working_assignment;
- current_organization_id must name an organization with agents_enabled=true;
- runtime identity must be verified.

Consequently, GPT-6-HR-001 is eligible for a manually started work cycle under the current registry gates. GPT-6-CEO-001 remains ineligible until the role is formally moved from role_recorded_launch_unverified to an active working assignment and its current organization is set.

No agents were launched as part of this verification change.
