# Agent Manager v2 — test plan

**Status: tests added; execution not yet verified in the target Linux environment.**

## Automated unit tests

Run:

\`\`\`bash
python -m unittest discover -s tests -v
\`\`\`

Covered by the current test suite:
- Valid read-only registry load.
- Missing personal-memory file detection.
- Messaging disabled by default.
- DIRECT message persistence and inbox separation.
- INTERNAL organization-boundary rejection.
- PUBLIC broadcast to registered agents.
- Rejection of SECRET classification.
- OFFICIAL correspondence between agents with current organizations.
- Identity-bound AgentMailbox sender identity.
- Reply threading and reply authorization.

## Full repository audit

\`\`\`bash
python -m agent_manager_v2 --audit
python -m agent_manager_v2 --dry-run
\`\`\`

Acceptance checks:
- [ ] 239 unique agent IDs (update expected count only after an audited registry change).
- [ ] Every agent has index.md, pamiec.md, osobowosc.md and profil.json.
- [ ] Society memory_path points to personal_memory/<AGENT_ID>/.
- [ ] Every live HR reference resolves and Society/HR employment statuses agree.
- [ ] Historical HR IDs on unemployed agents are not treated as active employment.
- [ ] Every HR organization exists in organizations/REGISTRY.csv.
- [ ] No current or pending organization reference points to an unknown organization.
- [ ] Inactive organizations cannot launch agents.
- [ ] World STOPPED and autostart false result in zero launchable agents.
- [ ] DRY-RUN performs no model API call and no file write.

## Messaging tests still required

- [ ] INTERNAL broadcast and explicit recipient list.
- [x] DEV messages require explicit recipients, remain PRIVATE and can cross organization boundaries.
- [ ] PUBLIC broadcast authorization and content limits.
- [ ] Invalid sender/recipient IDs.
- [ ] GUI smoke test: inbox/sent tabs, search, type filter, multi-recipient send and reply workflow.
- [ ] Concurrent writes and truncated/corrupt JSONL recovery.
- [ ] Sender identity is injected by trusted runtime context, never by model output.
- [ ] No messages are written to GitHub or personal-memory files.
- [ ] Access attempts by non-recipients are rejected in the integrated runtime.
- [ ] Audit events, delivery/read receipts and retention policy.

## Runtime tests — not yet implemented

- [ ] Provider selection and API error handling.
- [ ] One-agent manual chat.
- [ ] Scheduler limits, pause, cancellation and global STOP.
- [ ] 1–3 agent pilot after a separate owner decision.
- [ ] No finance, SRT issuance, legal or HR side effects.
