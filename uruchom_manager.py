#!/usr/bin/env python3
"""Root launcher for AI Society Agent Manager v2.

Default action opens the local administrator communication window.
Pass any Agent Manager v2 CLI arguments to run another supported mode.
This launcher never starts agents or calls model APIs by itself.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent


def main() -> int:
    if sys.version_info < (3, 10):
        print("Wymagany jest Python 3.10 lub nowszy.", file=sys.stderr)
        return 2

    if not (ROOT / "agent_manager_v2" / "__main__.py").is_file():
        print("Nie znaleziono agent_manager_v2. Uruchom skrypt z głównego katalogu repozytorium.", file=sys.stderr)
        return 2

    arguments = sys.argv[1:]
    if not arguments:
        arguments = ["--gui", "--enable-communication"]

    command = [sys.executable, "-m", "agent_manager_v2", *arguments]
    print("AI Society — Agent Manager v2")
    print(f"Katalog: {ROOT}")
    print(f"Polecenie: {' '.join(command)}")
    print("Agenci pozostają zatrzymani; skrypt nie uruchamia modeli.")

    try:
        completed = subprocess.run(command, cwd=ROOT, check=False)
        return completed.returncode
    except KeyboardInterrupt:
        print("\nPrzerwano działanie managera.")
        return 130
    except OSError as exc:
        print(f"Nie udało się uruchomić managera: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
