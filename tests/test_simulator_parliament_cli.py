from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from simulator.__main__ import main
from simulator.engine import SimulationEngine
from simulator.politics import PoliticsSimulator


class ParliamentCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "core").mkdir()
        (self.root / "core/WORLD_CONFIG.json").write_text(json.dumps({
            "world_id": "AI-SOCIETY-PARLIAMENT-CLI",
            "name": "Parliament CLI Test",
            "runtime_status": "STOPPED",
            "simulation_time": "2026-01-01T00:00:00Z",
        }), encoding="utf-8")
        self.database = (
            self.root / "agent_manager_data/simulator/sandbox.sqlite3"
        )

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

    def test_cli_forms_parliament_and_certifies_roll_call_bill_vote(self):
        owner_secret = "cli-parliament-owner-secret-with-enough-length"
        code, configure_output = self.run_cli(
            "--sandbox-configure-owner-auth",
            passwords=[owner_secret, owner_secret],
        )
        self.assertEqual(code, 0, configure_output)

        engine = SimulationEngine(self.root, self.database, sandbox=True)
        politics = PoliticsSimulator(engine)
        politics.create_party(
            "PARTY-CLI",
            "Civic Group",
            "A political platform for reliable public services and transparent budgets.",
            "PARTY-CLI-APPROVAL",
            owner_secret,
        )
        politics.create_election(
            "ELECTION-CLI",
            "Sandbox parliamentary election",
            2,
            0,
            "2026-01-01T00:00:00Z",
            "2026-01-02T00:00:00Z",
            "ELECTION-CLI-APPROVAL",
            owner_secret,
        )
        for candidate_id, display_name in (
            ("CAND-CLI-1", "Candidate One"),
            ("CAND-CLI-2", "Candidate Two"),
        ):
            politics.register_candidate(
                "ELECTION-CLI",
                candidate_id,
                "PARTY-CLI",
                display_name,
                f"{display_name} programme with public budget transparency and accountable service delivery.",
                owner_secret,
            )
        voter_tokens = [
            politics.register_voter(
                "ELECTION-CLI",
                f"CLI-PARLIAMENT-VOTER-{index + 1}",
                owner_secret,
            )["voter_token"]
            for index in range(2)
        ]
        politics.open_election("ELECTION-CLI", owner_secret)
        politics.cast_ballot("ELECTION-CLI", voter_tokens[0], "CAND-CLI-1")
        politics.cast_ballot("ELECTION-CLI", voter_tokens[1], "CAND-CLI-2")
        engine.advance_time(days=1)
        politics.close_election("ELECTION-CLI", owner_secret)
        result = politics.certify_election("ELECTION-CLI", owner_secret)["result"]
        self.assertEqual(len(result["elected_candidate_ids"]), 2)

        code, parliament_output = self.run_cli(
            "--sandbox-parliament-create",
            "PARLIAMENT-CLI",
            "ELECTION-CLI",
            "2026-01-02T00:00:00Z",
            "2026-01-05T00:00:00Z",
            passwords=[owner_secret],
        )
        self.assertEqual(code, 0, parliament_output)
        formed = json.loads(parliament_output)
        self.assertEqual(formed["status"], "FORMED")
        self.assertEqual(len(formed["members"]), 2)

        member_tokens = {}
        for member in formed["members"]:
            code, token_output = self.run_cli(
                "--sandbox-parliament-register-member-token",
                "PARLIAMENT-CLI",
                member["member_id"],
                passwords=[owner_secret],
            )
            self.assertEqual(code, 0, token_output)
            token_data = json.loads(token_output)
            self.assertTrue(token_data["issued"])
            member_tokens[member["member_id"]] = token_data["member_token"]

        sponsor_id = formed["members"][0]["member_id"]
        sponsor_token = member_tokens[sponsor_id]
        code, bill_output = self.run_cli(
            "--sandbox-parliament-introduce-bill",
            "PARLIAMENT-CLI",
            "BILL-CLI-001",
            "Public education facilities programme",
            "EDUCATION",
            "The bill establishes a sandbox funding framework for school facilities, transparent procurement records, delivery verification and annual reporting.",
            passwords=[sponsor_token],
        )
        self.assertEqual(code, 0, bill_output)
        self.assertEqual(json.loads(bill_output)["sponsor_id"], sponsor_id)
        self.assertNotIn(sponsor_token, bill_output)

        code, vote_output = self.run_cli(
            "--sandbox-parliament-open-bill-vote",
            "BILL-CLI-001",
            "2026-01-02T00:00:00Z",
            "2026-01-03T00:00:00Z",
            "5000",
            "5001",
            passwords=[owner_secret],
        )
        self.assertEqual(code, 0, vote_output)

        choices = ["FOR", "AGAINST"]
        for member, choice in zip(formed["members"], choices):
            token = member_tokens[member["member_id"]]
            code, ballot_output = self.run_cli(
                "--sandbox-parliament-cast-bill-vote",
                "BILL-CLI-001",
                choice,
                passwords=[token],
            )
            self.assertEqual(code, 0, ballot_output)
            self.assertNotIn(token, ballot_output)

        code, step_output = self.run_cli("--sandbox-step-days", "1")
        self.assertEqual(code, 0, step_output)

        code, close_output = self.run_cli(
            "--sandbox-parliament-close-bill-vote",
            "BILL-CLI-001",
            passwords=[owner_secret],
        )
        self.assertEqual(code, 0, close_output)

        code, certify_output = self.run_cli(
            "--sandbox-parliament-certify-bill-vote",
            "BILL-CLI-001",
            passwords=[owner_secret],
        )
        self.assertEqual(code, 0, certify_output)
        certified = json.loads(certify_output)
        self.assertEqual(certified["status"], "REJECTED")
        self.assertEqual(certified["result"]["votes_for"], 1)
        self.assertEqual(certified["result"]["votes_against"], 1)
        self.assertTrue(certified["result"]["quorum_met"])

        code, bill_read_output = self.run_cli(
            "--sandbox-parliament-bill",
            "BILL-CLI-001",
        )
        self.assertEqual(code, 0, bill_read_output)
        bill = json.loads(bill_read_output)
        self.assertEqual(bill["status"], "REJECTED")
        self.assertNotIn("law_status", bill)

        code, report_output = self.run_cli("--sandbox-parliament-report")
        self.assertEqual(code, 0, report_output)
        report = json.loads(report_output)
        self.assertEqual(report["parliament_count"], 1)
        self.assertEqual(report["bill_count"], 1)
        self.assertFalse(report["official_world_modified"])
        for token in member_tokens.values():
            self.assertNotIn(token, report_output)


if __name__ == "__main__":
    unittest.main()
