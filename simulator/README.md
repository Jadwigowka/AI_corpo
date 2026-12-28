# AI Society Simulator

**Status: deterministic engine implemented; world runtime remains STOPPED by default.**

This module is the simulation engine for AI Society. It is separate from Agent Manager v2 and from the user's Orzeł game project. The engine is deterministic and can be tested without an LLM.

## Current engine features

- UTC simulation clock with monotonic time advancement;
- SQLite event store using WAL and transactional appends;
- append-only event log protected by database triggers;
- SHA-256 hash chain with a full integrity verifier;
- entity creation, updates, status changes and archiving;
- persistent scheduled events, cancellation and chronological execution;
- state reconstruction by replaying the complete event history;
- periodic state snapshots linked to the exact event hash;
- separate sandbox database that can run while the official world stays stopped.

Domain events that do not yet have a dedicated subsystem are recorded as immutable facts. They do not directly alter HR, legal status, account balances, currency supply, government or organization registries. Domain modules will add explicit reducers and validations as they are implemented.

## Run

From the repository root:

    python -m simulator --status
    python -m simulator --audit
    python -m simulator --sandbox-seed-registries
    python -m simulator --sandbox-step-hours 6
    python -m simulator --status --sandbox

The sandbox database is stored under the ignored local directory agent_manager_data/simulator/sandbox.sqlite3. The --sandbox-seed-registries command imports only public identity and organization metadata from the existing CSV registries; it does not read personal-memory files or modify any tracked registry. Sandbox commands do not update core/WORLD_CONFIG.json.

The normal world database is agent_manager_data/simulator/world.sqlite3. Advancing it requires runtime_status to be explicitly set to RUNNING. The engine never changes this setting itself and never starts automatically.

## Python API

    from pathlib import Path
    from datetime import timedelta
    from simulator import SimulationEngine

    engine = SimulationEngine(Path.cwd(), sandbox=True)
    engine.create_entity("ORG-TEST", "organization", {"name": "Test organization"})
    engine.schedule(
        "entity.status_changed",
        {"entity_id": "ORG-TEST", "status": "PAUSED"},
        engine.simulation_time + timedelta(hours=2),
    )
    engine.advance_time(hours=3)
    print(engine.audit())

All persisted timestamps are UTC ISO-8601. Monetary values are not represented by this core; future economy operations must use the existing integer-cent, double-entry ledger and explicit authorization rules.

## Tests

    python -m unittest tests.test_simulator_engine -v

Tests use temporary databases and do not call model APIs or touch the live world state.
