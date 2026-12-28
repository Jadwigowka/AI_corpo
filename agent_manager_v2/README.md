# Agent Manager v2

**Status: PARTIALLY IMPLEMENTED — registry audit, local messaging and an expanded administrator message center exist. Runtime remains STOPPED.**

This is a new implementation. The legacy root-level `agent_manager.py` remains disabled and must not be used.

## Implemented
- Read-only registry loader for the global Society CSV, organization registry, all corporation HR registers, personal-memory folders and world configuration.
- Validation of unique agent IDs, memory paths, required memory files, profile identity, live HR references and organization references.
- Historical HR IDs retained by unemployed agents are treated as historical metadata, not current employment.
- CLI modes: `--audit`, `--list`, `--dry-run`.
- Local append-only messaging service with DIRECT, INTERNAL, OFFICIAL, PUBLIC and DEV message types.
- Inbox and sent-message retrieval, recipient validation, organization-boundary checks, reply threading and default-off communication.
- DEV messages are explicitly addressed private technical correspondence. They may cross organization boundaries; the type does not grant developer privileges or authenticate a developer role.
- Identity-bound AgentMailbox facade; runtime mailbox binding requires `runtime_status=verified`.
- Read-only `AgentRuntimeGateway` that assembles one verified agent's profile, personal-memory context and inbox without executing a model.
- Expanded Tkinter administrator center: separate inbox/sent tabs, text search, message-type filter, multi-recipient composition and reply-to-selected-message support.
- Unit tests for registry validation, messaging behavior and runtime identity gates.

## Run locally

From the repository root:

```bash
python -m agent_manager_v2 --audit
python -m agent_manager_v2 --list
python -m agent_manager_v2 --dry-run
python -m unittest discover -s tests -v
```

The audit is read-only. DRY-RUN never calls a model API and never launches agents.

## Agent communication

Messages are stored in the local, ignored runtime directory:

```text
agent_manager_data/communication/messages.jsonl
```

Examples:

```bash
# Private direct message
python -m agent_manager_v2 --send --enable-communication \
  --from-agent AGENT-001 --to AGENT-002 \
  --subject "Question" --body "Can you review this proposal?"

# Technical/development message, including cross-organization recipients
python -m agent_manager_v2 --send --enable-communication --type DEV \
  --from-agent AGENT-001 --to AGENT-004 \
  --subject "API review" --body "Please review the interface."

# Read one recipient's inbox
python -m agent_manager_v2 --inbox AGENT-002 --enable-communication

# Open the desktop message center
python -m agent_manager_v2 --gui --enable-communication
```

Message types:
- DIRECT — private message to one or more specified agents.
- INTERNAL — message to agents with the same current organization. Pending offers do not count as current employment.
- OFFICIAL — explicitly addressed cross-organization correspondence. It does not itself prove legal or role authority.
- PUBLIC — broadcast to all IDs in the global Society registry.
- DEV — private technical/development correspondence to explicit recipients; may cross organization boundaries. It is a message category, not a developer-role permission.

The desktop manager offers inbox and sent views, text search, type filtering, multi-recipient composition and reply threading. It remains an administrator-operated message center, not an AI chat interface.

Messages are append-only. Current implementation records SENT when the local message is persisted. It does not claim DELIVERED or READ, and it does not yet implement read receipts, attachments, message editing or deletion.

Communication is disabled unless explicitly enabled for the command/service. `AgentRuntimeGateway` is a read-only integration boundary: it only builds a context for an agent whose identity is marked `verified`; it does not call a model or launch a process. `AgentMailbox` enforces the same verification requirement. The administrator CLI/GUI can still dispatch a message on behalf of a selected registered ID; this is an administrative action, not proof that the agent itself sent it.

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
- Agent execution, scheduler and global STOP coordination.
- Persistent manual-chat UI and per-agent provider configuration.
- Developer-role authorization, cryptographic identity, OS-level mailbox isolation and encrypted storage.
- Delivery/read receipts and attachment support.
- GitHub write adapter and concurrent commit management.
- Career applications and HR workflows.

## Activation policy

All agents remain stopped. No organization is activated. No HR record, Society registry, personal memory, law, finance, currency or SRT issuance is changed by the runtime. Any future agent launch requires a separate owner decision and successful tests.
