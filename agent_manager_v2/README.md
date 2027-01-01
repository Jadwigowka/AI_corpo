# Agent Manager v2

**Status: administrator Control Center implemented; standalone agent work cycles do not require the world simulation to be running. Organization, HR and verified-identity checks still apply.**

The legacy root-level `agent_manager.py` remains disabled. Use the v2 package and the root launcher.

## Implemented

- Read-only registry loader and audit for Society, organization and HR records, personal-memory folders, world configuration and the declared module registry. A validated read-only domain directory exposes typed AgentIdentity, Organization, EmploymentRecord and Position records, plus lookups for agents, HR, organizations, positions and manager chains. It checks organization profiles, HR-to-Society identity links, status and organization consistency, manager references/cycles, and position occupancy. Provisional position occupants are warnings rather than confirmed employment. The audit fails closed on malformed world settings, missing module directories, unsafe module paths, duplicate module IDs, disabled owner-approval requirements or enabled currency issuance without an implemented approval workflow.
- Local sandbox messaging: DIRECT, INTERNAL, OFFICIAL, PUBLIC and DEV; inbox/sent, search, type filtering, multi-recipient messages, participant-scoped thread lists and conversation reads, contextual replies, per-recipient DELIVERED/READ receipts, REPLIED status events, restricted local file permissions and runtime-bound agent mailbox access. Agent work cycles can request one structured message or reply; the manager validates it and sends through the agent's identity-bound mailbox. New agent-to-agent messages are limited to verified colleagues in the same organization and DIRECT/INTERNAL types. The administrator GUI and CLI thread views require a verified local administrator identity, a `communications_admin` grant and an organization match; administrative mailbox reads are audited. This is not end-to-end encrypted. The trusted local OS owner and manager process remain outside this application-level boundary.
- Identity-bound AgentMailbox and read-only AgentRuntimeGateway.
- Provider router for OpenRouter, Alibaba Qwen, Groq, Google Gemini, DeepSeek and a local Ajax endpoint using the OpenAI-compatible chat-completions format. Ajax can be configured with `AJAX_BASE_URL` (default `http://127.0.0.1:8000/v1/chat/completions`) and an optional `AJAX_API_KEY`; the model ID is configurable per default, department or agent assignment. The local model server must be started separately.
- Prompt/context cost optimization: stable system-prefix ordering for DeepSeek automatic caching, SHA-256-indexed shared-document passages, local BM25 retrieval for each task/chat, exact duplicate-passage suppression, compressed old history, bounded inbox/board/repository context, and GitHub context reuse during a process. Only selected shared-document text reaches the model; personal memories never enter the shared index.
- Local API usage telemetry and optional DeepSeek daily/monthly USD preflight budget guards.
- Local model assignment hierarchy: individual agent overrides department; department overrides default.
- API keys loaded only from local environment or `.env`; keys are not written to model assignment JSON or GitHub.
- Persistent manual chats per agent, with separate chat IDs and conversation histories.
- Separate autonomous cycle history per agent; manual chats do not share or overwrite cycle history.
- Cycle runner with explicit START, selected agents, department and all currently eligible agents, configurable interval, and STOP.
- Before every cycle API call, the runner re-checks registry eligibility and runtime identity. Agent work cycles are independent of the world simulation state.
- Runtime identity may be owner-attested after canonical Society/HR/profile reconciliation. The record distinguishes that identity confirmation from provider connectivity, formal appointment and active employment.
- Cycle reports and a rolling local cycle board stored under ignored `agent_manager_data/`.
- Company task integration: an eligible agent cycle picks the agent's highest-priority assigned company task, sends the project/milestone/product/reserved-resource context to the selected model, and submits the result for owner review in the local company simulator. Failed attempts are recorded as FAILED and can be reassigned.
- Production is managed separately in the company simulator: versioned product recipes, atomic material reservations, production orders and stock updates. Production actions are sandbox operations and do not create sales, revenue or SRT transactions.
- Read-only GitHub repository context for work cycles. Simulator source changes are converted into local proposals; they are never committed by the agent cycle itself.
- Tkinter Control Center with agent registry, provider/model assignments, persistent manual chats, cycle controls, technical log, a separate agent-mail window and a Symulator firm window for company tasks, projects, resources and products.
- Hierarchical Control Center registry with three distinct Society units: `Korporacje` (corporation → team/department → position → agent), `Bezrobotni` (unemployed residents as individual entries, without invented roles or employer), and `Rząd` (a separate government hierarchy, not a corporation). The government outline shows the executive branch with an unfilled Prime Minister position at its top, then the Council of Ministers and a placeholder for ministries; Parliament and Courts are represented as separate branches. These are structural placeholders only: no government employees, HR records, appointments or active government operations are created. Reporting relationships inside corporations are reflected only when supported by existing HR `manager_id` records. All tree changes are presentation-only and do not alter employment or HR data.

## Legacy features carried forward

| Old Control Center feature | v2 implementation |
|---|---|
| Five API providers | `providers.py` |
| Default, department and per-agent model assignments | `ModelAssignments` |
| Individual manual chats | `sessions.py` and Control Center chat window |
| Persistent manual chat history | `agent_manager_data/<ID>/chats/` |
| Autonomous work cycles | `cycles.py` |
| Start selected agents | Control Center |
| Start department | Control Center |
| Start all eligible agents | Control Center |
| Global STOP | Control Center |
| Cycle interval | Control Center |
| Cycle history and reports | `cycle_history.json`, `cycle_reports/` |
| Shared cycle board | `cycle_board.md` |
| GitHub repository context and simulator proposals | `github_adapter.py`, `development.py` and the owner-approval tab |
| Agent communication | Communication tab/window, including DEV |

Candidate creation/removal remains disabled. HR and Society registry writes are not part of this manager. Company simulation data is kept in a local sandbox database; task completion never writes HR or financial registers.

## Simulator development with owner approval

Agents can work on the separate AI Society Simulator under `simulator/`. Each code proposal is queued locally for review. The Control Center has a **Rozwój symulatora** tab where the owner can inspect the complete proposal, reject it or explicitly approve a single commit to a dedicated non-main branch. The approval audit is appended in the same commit. A model cycle never commits simulator code by itself.

See `simulator_development/DEVELOPMENT_POLICY.md` and `simulator_development/REWARD_POLICY.md`. A feature earns an SRT reward only after the owner accepts the completed functionality; the amount and funded budget must be agreed before work begins. Reward payments are design-only while finance writes remain disabled.

The current model default for DeepSeek is `deepseek-flash`; `deepseek-v4-pro` is available by entering its model ID. Cost assumptions and hourly estimates are in `simulator_development/DEEPSEEK_COST_ESTIMATE.md`.

## Platform architecture

The complete cross-domain contracts, sources of truth, transaction rules, safety invariants and implementation stages are documented in [`PLATFORM_ARCHITECTURE.md`](PLATFORM_ARCHITECTURE.md). The document is an architecture specification, not evidence that every domain is implemented or active.

## Domain write API

The domain write platform is implemented as a gated foundation. It supports planning, trusted-identity authorization, full recruitment CSV validation, an append-only operation ledger, audit events, a GitHub Git Data API adapter, consistent snapshot reads and verified backup/restore. The Control Center exposes a read-only domain tab for loading and validating the GitHub snapshot. Recruitment commands target their canonical CSV registry. The separate `HIRE_AGENT` command has a strict four-file allowlist: application, Society identity, the target corporation HR employee register and its positions register. All four register changes, the operation ledger and the audit event are committed together in one Git Data API commit.

Recruitment opening status history is append-only and validated against `RECRUITMENT_OPENINGS.csv`. The Control Center provides a separately permission-gated, audited, read-only **Historia statusów naborów** viewer from the same verified GitHub snapshot. The viewer rejects missing or inconsistent history/register data. It does not create, change or close recruitment openings; domain writes remain disabled.

### Domain write platform

- `write_api.py`: immutable command/snapshot/plan models and strict command-to-path allowlists, including an exact four-register `HIRE_AGENT` transaction.
- `authorization.py`: fail-closed permission checks with HMAC-backed local actor proofs; grants must be supplied by trusted local manager configuration. A bare `authenticated=True` flag is not accepted. The GUI currently supplies no grants or authenticator, so it cannot authorize writes.
- `domain_validation.py`: validates both canonical recruitment registries, including DRAFT openings, status values, unique IDs, opening approval metadata, duplicate open positions and application-to-opening consistency.
- `domain_commands.py`: pure proposal builders for application creation, recruitment creation, and allowed status transitions. They return proposed CSV text only; every proposal must still pass authorization, planning and full-snapshot validation before a future write.
- `application_history.py`: builds an application-status update together with its append-only history event, and validates event ordering, legal transitions, chain consistency and agreement with the current application register. The GUI can prepare and display a validated two-file decision plan; the integration test covers authorization and dry-run preparation. The GUI does not execute the plan, and `writes_enabled=False` remains in force.
- `operation_ledger.py`: append-only operation records with deterministic hashes and duplicate-operation protection.
- `github_snapshot.py`: reads one immutable commit tree, including Society and every corporation's HR employee/position registers, and derives per-record versions. It also loads `RECRUITMENT_STATUS_HISTORY.csv` (or initializes its canonical header when absent) for recruitment-history validation.
- `github_data_adapter.py`: writes domain data, operation ledger and audit event in one Git Data API commit; branch updates are non-force, conflicts fail closed, and file/commit payloads have size limits.
- `employment.py` and `employment_validation.py`: prepare and cross-validate formal hiring and a later manager-confirmed start. Hiring updates the accepted application, Society, HR and position in one operation; confirming a pending start updates Society, HR and position in one operation. The service validates the before/after transition independently of the proposal builder.
- `domain_write_service.py`: coordinates authorization, planning, validation, idempotency and the single-commit adapter.
- `backup_restore.py`: builds checksummed text snapshots and restores only into an empty destination.
  - `create_external_backup(files, commit_sha, destination, repository_root)` writes a checksummed bundle atomically outside the repository. It refuses in-repository destinations and never overwrites an existing backup. `restore_backup_bundle(bundle_bytes, destination)` verifies the complete manifest before writing and requires an empty destination.

### External backup and restore

Backups are local files, not Git commits. Choose an external directory on a separate disk or backup volume; do not place backup files inside the repository or commit them. The caller must supply the text files to include and the full commit SHA they represent:

```python
from pathlib import Path
from agent_manager_v2.backup_restore import create_external_backup, restore_backup_bundle

repository = Path.cwd()
backup = create_external_backup(
    files=selected_text_files,
    commit_sha=repository_commit_sha,
    destination=Path("/mnt/backup-drive/AI_corpo/ai-corpo.backup"),
    repository_root=repository,
)

restore_backup_bundle(backup.read_bytes(), Path("/tmp/ai-corpo-restore"))
```

The restore destination must be empty. The backup API supports UTF-8 text files only; never include `.env`, provider/API credentials, private keys or other secrets. The external destination should be on a different physical device from the working repository if protection against disk failure is required.
- `tests/test_domain_write_platform.py` and `tests/test_atomic_employment.py`: test planner, authorization, GitHub adapter, atomic hiring, manager-confirmed employment start, cross-register consistency and disabled-by-default writes with fake transports.
- `economy_ledger.py`: read-only double-entry SRT ledger validator; it enforces balanced transactions, chronological non-negative balances, linked exact reversals, closed-account rules, `DEVELOPMENT_REWARD` transfers from funded budgets and no ordinary SRT issuance.
- `simulator_development/REWARD_POLICY.md`: reward contracts for owner-accepted simulator features. Rewards must be agreed before work starts and paid from an existing funded SRT budget; no live payout workflow is enabled.
- `platform_audit.py`: read-only cross-domain audit of module states, registry counts, required policy files, economy ledger structure and global safety invariants.
- `tests/test_platform_audit.py`, `tests/test_domain_commands.py` and `tests/test_economy_ledger.py`: test platform safety checks, recruitment proposal transitions, double-entry ledger invariants and funded simulator reward transfers.

The Tkinter Control Center now includes a **Rejestry i operacje** tab with a cross-domain module dashboard, registry counters, safety-invariant audit, optional GitHub snapshot validation and a read-only employment overview comparing Society and HR status, organization, role and planned start date. The CLI also supports `python -m agent_manager_v2 --platform-audit`. `platform_audit.py` is read-only and reports Core, Organizations, Society/HR, Recruitment, Government, Economy, Banking, Politics, Communication, Shared Memory and Audit. It fails the audit if required global safety invariants are changed. The GUI does not expose a write action; the employment overview is informational and does not confirm a start date. The service is always created with `writes_enabled=False` and an empty trusted-grant set; a successful read does not authorize or perform a write.

**Writes remain disabled by default** (`writes_enabled=False`). The implementation includes an atomic hire plan and fake-transport-tested single-commit adapter path, but actual HR/Society writes, including pending-start confirmation, remain disabled. It does not enable agent execution, organization activation, government operations, banking, finance or SRT issuance. No live GitHub write has been performed by this service. A caller must explicitly supply authenticated identity, trusted grants, a runtime token and an enabled service; the repository configuration remains STOPPED.

## Run

From the repository root:

```bash
python3 uruchom_manager.py
```

Or:

```bash
python -m agent_manager_v2 --gui --enable-communication
python -m agent_manager_v2 --audit
python -m agent_manager_v2 --platform-audit
python -m agent_manager_v2 --dry-run
python -m agent_manager_v2 --usage-report
python -m unittest discover -s tests -v
```

The GUI opens the Control Center. The mail window is opened separately from the Control Center. No agent or model starts merely because the GUI opens.

## Local configuration

Create a local `.env` file (never commit it) with only the provider keys you intend to use:

```dotenv
OPENROUTER_API_KEY=
ALIBABA_API_KEY=
GROQ_API_KEY=
GEMINI_API_KEY=
DEEPSEEK_API_KEY=
GITHUB_TOKEN=
GITHUB_REPOSITORY=Jadwigowka/AI_corpo
GITHUB_BRANCH=main
AI_MAX_OUTPUT_TOKENS=1800
AI_DAILY_BUDGET_USD=0
AI_MONTHLY_BUDGET_USD=0
# Local domain administrator authentication secret (never commit this value)
# DOMAIN_AUTH_SECRET=

```

The provider/model assignments are saved locally in:

```text
agent_manager_data/model_assignments.json
```

The provider key is selected from the environment at request time. Optional DeepSeek daily/monthly spending guards can be set with AI_DAILY_BUDGET_USD and AI_MONTHLY_BUDGET_USD; 0 disables the guard. AI_MAX_OUTPUT_TOKENS defaults to 1800. Use --usage-report to inspect locally recorded token counts, cache hits/misses and estimated DeepSeek cost. See CONTEXT_OPTIMIZATION.md for the full behaviour and limitations. The manager does not display or write API keys into configuration files. GitHub integration requires a token with the repository contents permissions needed for the configured operations. Do not place the token in any tracked file.

## Runtime safety gates

A standalone agent work cycle can start when all of the following are true:
1. Registry audit succeeds.
2. `agent_autostart_enabled` remains explicitly false (manual START is required).
3. The selected employee appears in the validated `launchable_agents` set.
4. The employee has an active HR assignment, a verified runtime identity and an organization whose `agents_enabled` flag is true.
5. Personal-memory context is readable and passes the runtime gateway.

The world simulation may remain STOPPED. This manager runs selected agents' work cycles as a separate local process and does not start, activate or advance the simulation. Unemployed candidates use the separate one-round recruitment path and do not require the world simulation either. Organization, identity, registry and communication checks remain in force.

STOP prevents the next agent/API call and interrupts the waiting interval. An already-running HTTP request may finish before the worker exits.

## GitHub write restrictions

Agent commits are restricted to ordinary project/documentation files. The adapter blocks personal memories, HR registers, Society registry, world/core configuration, laws, economy, communication governance, manager implementation, runtime data, secrets and GitHub workflows. Each agent cycle may submit at most 5 files and 250 KB. The branch update is non-force; concurrent branch changes can cause the commit to fail.

Agents are instructed to include complete file contents only for files actually present in their repository context. The manager reports the actual commit SHA only after GitHub confirms the update.

## Data separation

- Manual chats: `agent_manager_data/<AGENT_ID>/chats/<CHAT_ID>.json`.
- Autonomous history: `agent_manager_data/<AGENT_ID>/cycle_history.json`.
- Cycle reports: `agent_manager_data/cycle_reports/`.
- Cycle board: `agent_manager_data/cycle_board.md`.
- Messages: `agent_manager_data/communication/messages.jsonl`.
- Model assignments: `agent_manager_data/model_assignments.json`.

All of the above are local runtime data and must remain ignored by Git. Personal memory files in `personal_memory/` are read-only to the manager.

## Not included / not activated

- Candidate add/remove and HR changes.
- Organization activation or world-state changes.
- Finance, banking, SRT issuance, government or political operations.
- Encrypted mail storage or OS-level per-agent mailbox ACLs. Delivery and read receipts are local application events, not proof of human attention or guaranteed external delivery.
- Multi-agent parallel execution. Cycles are sequential.
- Forceful cancellation of an in-flight HTTP request.
- Automatic installation or validation of local Python dependencies.

## Testing

GitHub Actions runs `compileall` and the unit test suite on pull requests. The Tkinter interface and real provider/GitHub API calls still require local smoke tests with valid credentials. No provider API call, GitHub commit by an agent, or agent launch has been performed as part of this implementation.


## Shared Memory — moderacja propozycji

Agenci mogą zgłaszać propozycje, ale nie mogą ich publikować ani zatwierdzać. Administrator może obsłużyć lokalną kolejkę przez:

```bash
python3 -m agent_manager_v2 --shared-memory-list
python3 -m agent_manager_v2 --shared-memory-approve SMP-ID --reason "Source verified"
python3 -m agent_manager_v2 --shared-memory-reject SMP-ID --reason "Insufficient evidence"
```

Zatwierdzenie lub odrzucenie wymaga sekretu `AI_CORPO_SHARED_MEMORY_OWNER_SECRET` o długości co najmniej 32 bajtów UTF-8. CLI pobiera go przez ukryty prompt. Sekret należy ustawić w środowisku lokalnego procesu; nie wolno umieszczać go w repozytorium. Decyzje są zapisywane w lokalnym rejestrze audytowym. Zatwierdzone wpisy są publikowane do publicznej pamięci, a następny odczyt kontekstu widzi je bez restartu managera. Zakładka **Shared Memory** w Tkinter Control Center pokazuje kolejkę, pełną treść i metadane propozycji oraz umożliwia zatwierdzenie lub odrzucenie po potwierdzeniu właściciela i podaniu sekretu w ukrytym polu. GUI korzysta z tego samego `SharedMemoryService` co CLI. Lokalna blokada plików nie zapewnia synchronizacji wielu hostów.


### Local domain administrator permissions

The domain tab can authenticate a local administrator against the HMAC proof
mechanism and the local allowlist in
`agent_manager_data/domain_permissions.json`. Set `DOMAIN_AUTH_SECRET` in
the untracked local `.env` file; it must contain at least 32 UTF-8 bytes.
The permissions file is local runtime configuration and must never be committed:

```json
{
  "version": 1,
  "grants": [
    {
      "organization_id": "AI-CORPO-000",
      "role": "recruitment_write",
      "actor_ids": ["HR-001"]
    }
  ]
}
```

Supported roles are `recruitment_write`, `recruitment_decide`,
`recruitment_admin`, `employment_admin` and
`employment_start_confirm`. A missing file grants no permissions; malformed
configuration and unknown roles are rejected. The GUI login only establishes
a local authenticated identity and displays its grants. It does not enable
domain writes: `writes_enabled=False` remains mandatory and unchanged.


### Data access control and local privacy

- `data_access.py` defines fail-closed PUBLIC, ORGANIZATION, CONFIDENTIAL, PRIVATE and SECRET access rules. Organization and confidential access requires trusted local actor grants; private data is owner-only; SECRET data is not served by this store.
- ACL grants are loaded from ignored `agent_manager_data/data_access_permissions.json`; a missing file grants nothing and malformed configuration is rejected.
- Manual-chat directories are restricted to owner-only filesystem permissions (0700) and chat files to (0600) on POSIX systems. Symlink traversal is rejected and writes use a unique temporary file followed by atomic replacement.
- This is a security foundation, not complete end-to-end authorization across every GUI, CLI and administrator process. The local machine owner can still inspect local files; the communication subsystem is not end-to-end encrypted.


### Runtime ACL enforcement
- Personal-memory reads pass through the fail-closed ACL as PRIVATE resources owned by the requesting agent.
- Allowed and denied attempts are recorded in ignored `agent_manager_data/data_access_audit.jsonl`; the log contains metadata, not memory contents.
- If the audit log cannot be written, the runtime blocks the read.
- Personal-memory symlinks, path escapes and mismatched profile identities are rejected.
- This does not yet make administrator GUI/CLI access or all mailbox/report reads subject to one shared ACL controller.

### Shared-memory review authorization

- Reading the proposal queue and reviewing a proposal require a verified local administrator actor with an explicit `shared_memory_admin` grant in `agent_manager_data/domain_permissions.json`.
- Proposal queue reads and review attempts are recorded in `agent_manager_data/shared_memory_access_audit.jsonl`; the audit contains metadata only.
- Audit writes are fail-closed and reject symlink targets. The separate owner secret remains required to approve or reject a proposal, so an administrator grant alone cannot publish a change.
- The GUI clears the proposal cache on administrator logout. The local OS owner and trusted manager process remain outside this application-level boundary.

### Administrator report access

- Platform audits require `platform_audit_reader`; the GitHub HR/domain snapshot requires `domain_report_reader` in `agent_manager_data/domain_permissions.json`.
- Both GUI and CLI report reads verify the HMAC-backed administrator identity and write allowed/denied metadata to `agent_manager_data/data_access_audit.jsonl` before reading report data.
- Audit logging is fail-closed and rejects symlink targets. The GUI clears report and HR snapshot contents on administrator logout.
- These are local application controls; the OS owner and trusted manager process remain outside the boundary.

### Agent registry and runtime GUI access

- The main agent/HR hierarchy and registry summary are hidden until a verified administrator has `agent_registry_reader`; manual and automatic registry refreshes are also gated and audited.
- CLI `--list` and `--dry-run` use the same role and audit trail.
- Starting agents, opening manual agent chat and opening the company simulator require the separate `agent_runtime_operator` grant. The STOP control remains available as a safety action.
- The GUI clears the agent tree, department choices and selected checkboxes on logout or before changing administrator identity.

### CLI administrator operations

- CLI `--inbox`, `--sent`, `--threads AGENT_ID` and `--thread THREAD_ID --mailbox-agent AGENT_ID` use the same verified `communications_admin` grant and organization boundary as the GUI; they no longer call participant mailbox methods with a caller-supplied agent ID.
- CLI `--send` requires `communications_admin`; an organization administrator may send only as an agent in that organization, while a `GLOBAL` administrator may send as any registered agent. The operation is audited without recording message content.
- CLI `--usage-report` requires `usage_report_reader` and is audited before reading local usage telemetry.

### Global versus organization-scoped grants

`GLOBAL` is the explicit scope for capabilities that expose world-wide data: `shared_memory_admin`, `platform_audit_reader`, `domain_report_reader`, `usage_report_reader`, and `company_simulator_operator`. The grant is keyed by `organization_id: "GLOBAL"`; it is not inherited from an ordinary organization grant. `agent_registry_reader` and `agent_runtime_operator` remain organization-scoped: the GUI and CLI show/operate only on agents and HR records assigned to the administrator's organization. A `GLOBAL` actor with the corresponding organization-scoped grant can manage all organizations. `communications_admin` remains organization-scoped unless the administrator is explicitly authenticated with organization ID `GLOBAL` and has a `GLOBAL` grant.

### Simulator development proposals

The development proposal queue and proposal contents require the global `simulator_proposal_reviewer` grant. Reads, approvals and rejections are audited; logout clears the queue/details. A proposal commit still requires the separate explicit owner confirmation for the exact file set and remains limited to the configured non-main branch.

### Local administrator grant configuration

Create the ignored local file `agent_manager_data/domain_permissions.json`. Missing files grant no permissions; malformed or symlinked configuration is rejected.

```json
{
  "version": 1,
  "grants": [
    {"organization_id": "ORG-A", "role": "agent_registry_reader", "actor_ids": ["ADMIN-A"]},
    {"organization_id": "ORG-A", "role": "agent_runtime_operator", "actor_ids": ["ADMIN-A"]},
    {"organization_id": "ORG-A", "role": "communications_admin", "actor_ids": ["ADMIN-A"]},
    {"organization_id": "GLOBAL", "role": "domain_report_reader", "actor_ids": ["ADMIN-A"]},
    {"organization_id": "GLOBAL", "role": "platform_audit_reader", "actor_ids": ["ADMIN-A"]},
    {"organization_id": "GLOBAL", "role": "shared_memory_admin", "actor_ids": ["ADMIN-A"]},
    {"organization_id": "GLOBAL", "role": "usage_report_reader", "actor_ids": ["ADMIN-A"]},
    {"organization_id": "GLOBAL", "role": "company_simulator_operator", "actor_ids": ["ADMIN-A"]},
    {"organization_id": "GLOBAL", "role": "simulator_proposal_reviewer", "actor_ids": ["ADMIN-A"]}
  ]
}
```

Replace `ORG-A` and `ADMIN-A` with the administrator's real organization and actor IDs. Global grants are explicit; they are not inherited from organization-level grants. Set `DOMAIN_AUTH_SECRET` to a secret of at least 32 UTF-8 bytes.


### Local Ajax model

Select provider `ajax` in the Control Center and enter the model identifier exposed by the local server. The default endpoint is `http://127.0.0.1:8000/v1/chat/completions`. Override it in the local, ignored `.env` file:

```dotenv
AJAX_BASE_URL=http://127.0.0.1:8000/v1/chat/completions
# Optional; leave unset when the local server does not require authentication.
AJAX_API_KEY=
```

Ajax is called through the same OpenAI-compatible chat-completions interface as the hosted providers. AI Corpo does not install or start Ajax, download model weights, or assume a particular quantization. Configure the endpoint and model ID to match the server started by the Ajax/Odysseus runtime. The default address is a local placeholder and must be checked against the actual server configuration.
