# AI Society Simulator

**Project ID:** `AI-SOCIETY-SIMULATOR`  
**Status:** `ARCHITECTURE_ONLY`  
**Execution:** disabled until a human owner explicitly approves each implementation proposal.

This is the simulator for the fictional AI Society world: its clock, locations, organizations, work, institutions, economy, communication, events and persistent world state.

This project is **not** the user's separate game project, Orzeł – The Submarine Simulator. Agents must not edit that repository or infer permission to work on it.

## Design principles

1. Simulation rules and world state are separate from the Agent Manager that calls language models.
2. World time, events and domain transitions should be deterministic and replayable.
3. Every world-changing operation must be validated and auditable.
4. Economy, employment and institutional changes must use explicit domain transactions.
5. The simulator must be testable without calling an LLM; AI agents are optional decision-makers, not the simulation engine.
6. No real-world money, API secrets or private personal memories belong in simulator source or GitHub.
7. A simulation must remain stopped unless the owner explicitly starts it.

## Initial implementation boundary

Source code for the simulator belongs under this directory. The first implementation milestone is a deterministic core: simulated clock, event queue, entity identifiers, state snapshots and replayable events. Domain systems should be added only after the core contract is tested.

Agent Manager code, HR registers, personal memories, world activation, finance, currency issuance and deployment are outside this source tree and cannot be changed through the simulator-development approval workflow.
