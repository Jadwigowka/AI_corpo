from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from simulator.__main__ import main


class PoliticsCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "core").mkdir()
        (self.root / "core/WORLD_CONFIG.json").write_text(json.dumps({
            "world_id": "AI-SOCIETY-POLITICS-CLI",
            "name": "Politics CLI Test",
            "runtime_status": "STOPPED",
            "simulation_time": "2026-01-01T00:00:00Z",
        }), encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def run_cli(self, *arguments, passwords=None):
        output = io.StringIO()
        password_iter = iter(passwords or [])
        with (
            patch("sys.argv", ["simulator", "--root", str(self.root), *arguments]),
            patch("simulator.__main__.getpass", side_effect=lambda _prompt: next(password_iter)),
            redirect_stdout(output),
        ):
            code = main()
        return code, output.getvalue()

    def test_cli_runs_complete_sandbox_election_with_hidden_voter_token(self):
        owner_secret = "cli-politics-owner-secret-with-enough-length"
        code, configure_output = self.run_cli(
            "--sandbox-configure-owner-auth",
            passwords=[owner_secret, owner_secret],
        )
        self.assertEqual(code, 0, configure_output)

        code, party_output = self.run_cli(
            "--sandbox-politics-create-party",
            "PARTY-CLI",
            "Civic Group",
            "A political platform for reliable public services and transparent budgets.",
            "PARTY-CLI-APPROVAL-001",
            passwords=[owner_secret],
        )
        self.assertEqual(code, 0, party_output)

        code, election_output = self.run_cli(
            "--sandbox-politics-create-election",
            "ELECTION-CLI",
            "Sandbox parliamentary election",
            "1",
            "0",
            "2026-01-01T00:00:00Z",
            "2026-01-02T00:00:00Z",
            "ELECTION-CLI-APPROVAL-001",
            passwords=[owner_secret],
        )
        self.assertEqual(code, 0, election_output)

        code, candidate_output = self.run_cli(
            "--sandbox-politics-register-candidate",
            "ELECTION-CLI",
            "CANDIDATE-CLI",
            "PARTY-CLI",
            "CLI Candidate",
            "A candidate programme for transparent public budgets and services.",
            passwords=[owner_secret],
        )
        self.assertEqual(code, 0, candidate_output)

        code, voter_output = self.run_cli(
            "--sandbox-politics-register-voter",
            "ELECTION-CLI",
            "CLI-VOTER-001",
            passwords=[owner_secret],
        )
        self.assertEqual(code, 0, voter_output)
        voter_token = json.loads(voter_output)["voter_token"]

        code, open_output = self.run_cli(
            "--sandbox-politics-open-election",
            "ELECTION-CLI",
            passwords=[owner_secret],
        )
        self.assertEqual(code, 0, open_output)

        code, ballot_output = self.run_cli(
            "--sandbox-politics-cast-ballot",
            "ELECTION-CLI",
            "CANDIDATE-CLI",
            passwords=[voter_token],
        )
        self.assertEqual(code, 0, ballot_output)
        self.assertNotIn(voter_token, ballot_output)

        code, step_output = self.run_cli("--sandbox-step-days", "1")
        self.assertEqual(code, 0, step_output)

        code, close_output = self.run_cli(
            "--sandbox-politics-close-election",
            "ELECTION-CLI",
            passwords=[owner_secret],
        )
        self.assertEqual(code, 0, close_output)

        code, certify_output = self.run_cli(
            "--sandbox-politics-certify-election",
            "ELECTION-CLI",
            passwords=[owner_secret],
        )
        self.assertEqual(code, 0, certify_output)
        certified = json.loads(certify_output)
        self.assertEqual(certified["status"], "CERTIFIED")
        self.assertEqual(certified["result"]["ballots_cast"], 1)
        self.assertEqual(certified["result"]["turnout_bps"], 10000)

        code, result_output = self.run_cli(
            "--sandbox-politics-results",
            "ELECTION-CLI",
        )
        self.assertEqual(code, 0, result_output)
        self.assertEqual(json.loads(result_output)["elected_candidate_ids"], ["CANDIDATE-CLI"])

        code, report_output = self.run_cli("--sandbox-politics-report")
        self.assertEqual(code, 0, report_output)
        report = json.loads(report_output)
        self.assertEqual(report["party_count"], 1)
        self.assertEqual(report["elections"][0]["status"], "CERTIFIED")
        self.assertFalse(report["official_world_modified"])
        self.assertNotIn(voter_token, report_output)


if __name__ == "__main__":
    unittest.main()
