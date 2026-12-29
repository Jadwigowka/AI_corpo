from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from simulator.__main__ import main


class GovernmentExecutionCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "core").mkdir()
        (self.root / "core/WORLD_CONFIG.json").write_text(json.dumps({
            "world_id": "AI-SOCIETY-GOVERNMENT-EXECUTION-CLI",
            "name": "Government Execution CLI Test",
            "runtime_status": "STOPPED",
            "simulation_time": "2026-01-01T00:00:00Z",
        }), encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def test_execution_report_is_available_in_sandbox(self):
        output = io.StringIO()
        with patch(
            "sys.argv",
            [
                "simulator",
                "--root",
                str(self.root),
                "--sandbox-government-execution-report",
            ],
        ), redirect_stdout(output):
            code = main()

        report = json.loads(output.getvalue())
        self.assertEqual(code, 0)
        self.assertEqual(report["mode"], "SANDBOX")
        self.assertEqual(report["ministry_directive_count"], 0)
        self.assertEqual(report["execution_work_item_count"], 0)
        self.assertFalse(report["official_world_modified"])
        self.assertFalse(report["agents_launched"])
        self.assertEqual(report["llm_calls"], 0)
        self.assertFalse(report["financial_operations_created"])
        self.assertTrue(
            (self.root / "agent_manager_data/simulator/sandbox.sqlite3").is_file()
        )
        self.assertFalse(
            (self.root / "agent_manager_data/simulator/world.sqlite3").exists()
        )


if __name__ == "__main__":
    unittest.main()
