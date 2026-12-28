# Simulator Development Approval Policy

## Authority

The owner of AI Society is the only authority that can authorize simulator source changes. Agents can recommend, prepare and submit proposals. They cannot approve proposals, approve themselves, expand their scope or treat silence as consent.

## Workflow

1. **PROPOSED** — an agent returns a structured proposal during a manually started work cycle.
2. **PENDING_OWNER_REVIEW** — Agent Manager validates its project ID, branch snapshot, path allowlist and size limits, then stores it in the local proposal queue.
3. **REJECTED** — the owner may reject the proposal. Rejection is final for that proposal ID.
4. **APPROVED_FOR_SINGLE_COMMIT** — the owner clicks the explicit approval control and confirms the exact displayed file list. The approval binds to the proposal content hash, base commit and dedicated branch.
5. **COMMITTED** — the manager makes one non-force Git commit that contains the approved source files and the approval audit record.
6. **STALE / FAILED** — the branch moved, validation failed, approval metadata does not match, or the GitHub request failed. A stale proposal needs a fresh proposal and a new owner decision.

## Exact approval boundaries

- One approval covers one proposal and one commit only.
- Any edit to the files, paths, branch, base commit or project scope invalidates the approval.
- A moved branch is a hard conflict; no automatic rebase or last-write-wins.
- Only files under `simulator/` may be committed through this workflow.
- Maximum 5 files and 250 KB of proposed source content per proposal.
- The branch must be explicitly configured as `SIMULATOR_DEVELOPMENT_BRANCH` and must not be `main`.
- The manager writes an append-only approval event to `APPROVAL_LOG.jsonl` in the same commit.
- Agent proposals cannot alter the policy or approval log.

## API-cost boundary

A manually started cycle may already incur API costs before a proposal is shown. Approving a proposal does not create another model call; it only authorizes the exact GitHub commit. Any additional model work requires a separately started cycle and remains subject to the model's token prices.

## No autonomous privileges

No autonomous implementation, direct commit, merge, deployment, world activation, finance operation or SRT issuance is permitted. Technical path restrictions and validation are additional safeguards; the owner's explicit approval remains mandatory.
