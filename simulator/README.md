# AI Society Simulator

**Status: deterministic simulation engine and sandbox company workflows implemented; official world remains STOPPED.**

This module is the simulation engine for AI Society. It is separate from Agent Manager v2 and from the user's Orzeł game project. The engine is deterministic and can be tested without an LLM.

## Current engine

- UTC simulation clock with monotonic time advancement;
- SQLite event store using WAL and transactional appends;
- append-only event log protected by database triggers;
- SHA-256 hash chain with a full integrity verifier;
- state reconstruction by replaying the complete event history;
- scheduled event execution, cancellation and failure recording;
- entity creation, updates, status changes and archiving;
- periodic snapshots linked to the exact event hash.

## Company simulation layer

- read-only import of organizations, Society identities, HR employment rows and position rows into the local sandbox;
- company workforce summaries by employment status and department;
- open vacancy counts and per-company staffing summaries;
- work-item creation, assignment, start, completion and cancellation;
- assignment restricted to existing active HR employment;
- starting work restricted to enabled organizations and runtime-verified agents;
- daily company cycles with an auditable operational summary;
- overdue work-item reporting.

The company simulator does not start LLM agents, write HR or Society registers, activate organizations, post financial transactions, create SRT, charge maintenance fees or pay wages. Rates for maintenance and minimum wage remain undefined, and the financial ledger stays untouched.

## Run the sandbox

From the repository root. Agent Manager also has a Symulator firm button that opens the same local sandbox window:

    python -m simulator --gui
    python -m simulator --sandbox-seed-registries
    python -m simulator --sandbox-company-report
    python -m simulator --sandbox-run-days 1
    python -m simulator --sandbox-list-work-items
    python -m simulator --audit --sandbox

Create and assign a work item:

    python -m simulator --sandbox-create-work-item AI-CORPO-000 "Prepare onboarding checklist" --department HR --description "Prepare and review the onboarding checklist for future employees." --priority HIGH --due-hours 48
    python -m simulator --sandbox-assign-work-item WORK_ITEM_ID GPT-6-HR-001

Starting a work item requires a verified runtime identity. An unverified employee can be assigned a work item for planning, but cannot start execution. Completion requires the same assigned and still-verified agent.

The sandbox database is stored under the ignored local directory agent_manager_data/simulator/sandbox.sqlite3. Registry import only reads tracked metadata and does not change any tracked files. Sandbox time and company events never update core/WORLD_CONFIG.json.

## Official world

The normal world database is agent_manager_data/simulator/world.sqlite3. Advancing it requires runtime_status to be explicitly RUNNING. The engine never changes this setting and never starts automatically. A sandbox database is physically separate from the official world database.

## Python API

    from pathlib import Path
    from simulator import CompanySimulator, SimulationEngine

    engine = SimulationEngine(Path.cwd(), sandbox=True)
    companies = CompanySimulator(engine)
    item = companies.create_work_item(
        "AI-CORPO-000",
        "Review internal documentation",
        "Review the current onboarding documentation and report missing steps.",
        "HR",
    )
    print(companies.report())

All timestamps are UTC ISO-8601. Monetary values are not represented in this layer; future economy operations must use the existing integer-cent double-entry ledger and explicit authorization rules.

## Tests

    python -m unittest tests.test_simulator_engine tests.test_simulator_companies -v

Tests use temporary databases and do not call model APIs, start agents, touch HR files or modify the official world state.
