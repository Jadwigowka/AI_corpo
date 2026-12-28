from __future__ import annotations

import argparse
import json
from pathlib import Path

from .engine import SimulationEngine, SimulationError
from .store import IntegrityError
from .bootstrap import seed_registry_snapshot


def main() -> int:
    parser = argparse.ArgumentParser(description="AI Society deterministic simulation engine")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--status", action="store_true", help="Show world or sandbox status")
    modes.add_argument("--audit", action="store_true", help="Verify event log integrity and replay")
    modes.add_argument("--sandbox-step-hours", type=float, metavar="HOURS", help="Advance isolated sandbox time")
    modes.add_argument("--sandbox-step-days", type=float, metavar="DAYS", help="Advance isolated sandbox time")
    modes.add_argument("--sandbox-seed-registries", action="store_true", help="Import read-only registry snapshots into the isolated sandbox")
    parser.add_argument("--sandbox", action="store_true", help="Use isolated sandbox database")
    args = parser.parse_args()

    try:
        use_sandbox = args.sandbox or args.sandbox_step_hours is not None or args.sandbox_step_days is not None or args.sandbox_seed_registries
        engine = SimulationEngine(args.root, sandbox=use_sandbox)
        if args.status:
            result = engine.status()
        elif args.audit:
            result = engine.audit()
        elif args.sandbox_seed_registries:
            result = seed_registry_snapshot(engine)
        elif args.sandbox_step_hours is not None:
            result = engine.advance_time(hours=args.sandbox_step_hours)
        else:
            result = engine.advance_time(days=args.sandbox_step_days)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (SimulationError, IntegrityError, OSError, ValueError) as exc:
        print(f"SIMULATION ERROR: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
