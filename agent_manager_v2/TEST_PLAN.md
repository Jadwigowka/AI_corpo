# Agent Manager v2 — test plan

**Status: automated tests added; CI result pending for the full Control Center feature branch. Local Linux GUI and real API smoke tests remain outstanding.**

## Automated unit tests

Run:

```bash
python -m unittest discover -s tests -v
```

Covered:
- Registry load, duplicate/missing memory validation and runtime identity gates.
- Communication disabled by default; DIRECT, INTERNAL, OFFICIAL, PUBLIC and DEV semantics.
- Inbox isolation, reply threading and sender identity binding.
- Provider catalog includes OpenRouter, Alibaba, Groq, Gemini and DeepSeek.
- Provider assignment precedence: agent > department > default.
- Local model assignment persistence without API-key storage.
- Manual chat persistence and per-agent separation.
- Invalid chat ID rejection.
- Runtime STOPPED and ineligible-agent launch rejection.

## Full repository audit

```bash
python -m agent_manager_v2 --audit
python -m agent_manager_v2 --dry-run
```

Acceptance checks:
- [ ] 239 unique agent IDs (update expected count only after an audited registry change).
- [ ] Every agent has index.md, pamiec.md, osobowosc.md and profil.json.
- [ ] Society memory_path points to personal_memory/<AGENT_ID>/.
- [ ] Every live HR reference resolves and Society/HR statuses agree.
- [ ] Historical HR IDs on unemployed agents are not treated as active employment.
- [ ] Every HR organization exists in organizations/REGISTRY.csv.
- [ ] Inactive organizations cannot launch agents.
- [ ] World STOPPED and autostart false result in zero launchable agents.
- [ ] DRY-RUN performs no model API call and no file write.

## Messaging
- [x] DEV messages require explicit recipients, remain PRIVATE and can cross organization boundaries.
- [ ] GUI smoke test: inbox/sent, search, type filter, multi-recipient send and reply workflow.
- [ ] Concurrent writes and truncated/corrupt JSONL recovery.
- [ ] Non-recipient access rejection in integrated runtime.
- [ ] Delivery/read receipts and retention policy.

## Provider and manual chat
- [x] Provider catalog and assignment precedence.
- [x] Local assignments are persisted without secrets.
- [x] Manual chat store is isolated per agent.
- [ ] Manual chat UI smoke test: create, reopen, switch and continue multiple chats.
- [ ] One real API request per provider, using user-supplied local credentials.
- [ ] API timeout, invalid key, rate-limit and malformed-response handling.

## Cycles and GitHub
- [x] World STOPPED prevents starting a cycle.
- [x] Ineligible/unverified agents are rejected.
- [ ] Start selected agents, department and all eligible agents after owner activation.
- [ ] STOP during wait and during an in-flight API call.
- [ ] Cycle history, reports and board persistence.
- [ ] GitHub path policy rejects HR, personal memory, manager code, world config and secrets.
- [ ] GitHub read-only context and actual commit with a dedicated test branch.
- [ ] Non-force update behavior under concurrent branch changes.
- [ ] Verify agent-proposed changes are complete, valid and actually committed before reporting success.

## Desktop / end-to-end
- [ ] Linux Tkinter smoke test at common desktop resolutions.
- [ ] Provider assignment controls and agent table layout.
- [ ] Message center integration.
- [ ] Manual chat window and history switching.
- [ ] Cycle controls, status log and STOP.
- [ ] Test all flows with world STOPPED; no model API call or agent launch should occur.
- [ ] 1–3 agent pilot only after a separate owner decision and explicit world/organization activation.

## Non-goals
No candidate CRUD, HR writes, personal-memory writes, finance, banking, SRT issuance, government or political operations.
