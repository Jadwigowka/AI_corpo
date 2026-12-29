# AI Society Simulator Development

**Project:** `AI-SOCIETY-SIMULATOR`  
**Status:** `PROPOSAL_ONLY`  
**Owner approval:** required for every implementation proposal.

Agents may study the simulator, identify defects, discuss architecture, write design proposals and prepare code changes. A code proposal is stored locally in the Agent Manager queue and is **not** written to GitHub automatically.

An implementation proposal can be committed only after the owner reviews and approves that exact proposal in the Control Center. Approval is single-use and bound to:
- one proposal ID and content hash;
- exact file paths and complete file contents;
- one expected Git commit (stale proposals are rejected);
- one dedicated simulator-development branch;
- one immediate commit, with a matching approval audit record.

A later proposal requires a new approval. Prior approvals, an approval of the project in general, starting an agent cycle or silence do not authorize any future code change.

## Scope of agent code proposals

Allowed code paths: `simulator/**` only.

Not allowed: Agent Manager, HR/Society registries, personal memories, project policy, approval logs, world configuration, organizations, government, banking, economy, SRT issuance, secrets, workflows, deployment configuration or the user's Orzeł project.

## What approval does not mean

- It does not merge a branch into `main`.
- It does not deploy or start the simulator.
- It does not authorize another API call or additional work cycles.
- It does not authorize financial transactions, currency issuance or changes to the AI Society world state.
- It does not grant blanket permission to any agent.

## Compensation for accepted features

See [`REWARD_POLICY.md`](REWARD_POLICY.md). An agent's feature earns the reward amount agreed before work begins only after the owner formally accepts the completed functionality. The sandbox implements owner-approved reward contracts, budget reservations and `DEVELOPMENT_REWARD` double-entry payouts after explicit owner acceptance. Insufficient funds leave the reward in `ACCEPTED_AWAITING_FUNDS`; accepted rewards cannot be cancelled, and unpaid contracts can be cancelled to release reservations. The workflow is not connected to official-world finances, and no official payment has been made.

## API cost estimate

See [`DEEPSEEK_COST_ESTIMATE.md`](DEEPSEEK_COST_ESTIMATE.md) for per-cycle one-hour estimates using the current DeepSeek pricing and the Agent Manager's 1,800-token output limit.

## Current implementation state

The proposal queue and owner-confirmation workflow are implemented in Agent Manager v2. The GitHub adapter requires `SIMULATOR_DEVELOPMENT_BRANCH`; it intentionally refuses to commit to `main` or to an unspecified branch. The approval audit is appended in the same commit as the approved simulator source changes.

The runtime and world remain stopped. No simulator task is automatically assigned and no agent is automatically launched.
