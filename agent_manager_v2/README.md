# Agent Manager v2

**Status: PARTIALLY IMPLEMENTED — registry audit and local messaging foundation exist. Runtime remains STOPPED.**

This is a new implementation. The legacy root-level \`agent_manager.py\` remains disabled and must not be used.

## Implemented
- Read-only registry loader for the global Society CSV, organization registry, all corporation HR registers, personal-memory folders and world configuration.
- Validation of unique agent IDs, memory paths, required memory files, profile identity, live HR references and organization references.
- Historical HR IDs retained by unemployed agents are treated as historical metadata, not current employment.
- CLI modes: \`--audit\`, \`--list\`, \`--dry-run\`.
- Local append-only messaging service with DIRECT, INTERNAL, OFFICIAL and PUBLIC message types.
- Inbox and sent-message retrieval, recipient validation, organization-boundary checks, reply threading and default-off communication.
- Identity-bound AgentMailbox facade so an integrated runtime can bind the sender ID outside model-generated text.
- Unit tests for registry validation and messaging behavior.

## Run locally

From the repository root:

\`\`\`bash
python -m agent_manager_v2 --audit
python -m agent_manager_v2 --list
python -m agent_manager_v2 --dry-run
python -m unittest discover -s tests -v
\`\`\`

The audit is read-only. DRY-RUN never calls a model API and never launches agents.

## Agent communication

Messages are stored in the local, ignored runtime directory:

\`\`\`text
agent_manager_data/communication/messages.jsonl
\`\`\`

Examples:

\`\`\`bash
# Send a private direct message (administrator-operated CLI)
python -m agent_manager_v2 --send --enable-communication \
  --from-agent AGENT-001 --to AGENT-002 \
  --subject "Question" --body "Can you review this proposal?"

# Read one recipient's inbox
python -m agent_manager_v2 --inbox AGENT-002
\`\`\`

Message types:
- DIRECT — private message to one or more specified agents.
- INTERNAL — message to agents with the same current organization. Pending offers do not count as current employment.
- OFFICIAL — explicitly addressed cross-organization correspondence.
- PUBLIC — broadcast to all IDs in the global Society registry.

Messages are append-only. Current implementation records SENT when the local message is persisted. It does not claim DELIVERED or READ, and it does not yet implement read receipts, attachments, message editing, deletion or a GUI.

Communication is disabled unless explicitly enabled for the command/service. The service is a local foundation; it is not yet integrated into an active model runtime. The sender ID must be supplied by a trusted manager context when integrated with agents; never trust an LLM-generated sender ID.

## Privacy and security limits

- Messages are stored outside GitHub, not in the repository.
- This is logical mailbox filtering, not OS-level access control or encryption. The computer administrator and processes running under the same OS account can read the local message file.
- Do not send secrets, credentials, sensitive personal data or confidential business information.
- The current service rejects SECRET/CONFIDENTIAL classifications and obvious credential patterns.
- GitHub remains the versioned source for public project data, not a private messaging database.
- No agent is launched by this implementation. No model API is called.
- The world configuration remains authoritative: STOPPED runtime, no autostart, inactive finance and currency issuance.

## Not implemented yet

- Model-provider router and model API calls.
- Agent execution, scheduler, global STOP coordination and GUI.
- Persistent manual-chat UI and per-agent provider configuration.
- Cryptographic identity, OS-level mailbox isolation and encrypted storage.
- Delivery/read receipts and attachment support.
- GitHub write adapter and concurrent commit management.
- Career applications and HR workflows.

## Activation policy

All agents remain stopped. No organization is activated. No HR record, Society registry, personal memory, law, finance, currency or SRT issuance is changed by the runtime. Any future agent launch requires a separate owner decision and successful tests.
