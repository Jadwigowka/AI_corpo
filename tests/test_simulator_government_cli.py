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
from simulator.parliament import ParliamentSimulator
from simulator.politics import PoliticsSimulator


class GovernmentCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "core").mkdir()
        (self.root / "core/WORLD_CONFIG.json").write_text(json.dumps({
            "world_id": "AI-SOCIETY-GOVERNMENT-CLI",
            "name": "Government CLI Test",
            "runtime_status": "STOPPED",
            "simulation_time": "2026-01-01T00:00:00Z",
        }), encoding="utf-8")
        self.database = self.root / "agent_manager_data/simulator/sandbox.sqlite3"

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

    def _prepare_parliament(self, owner_secret):
        engine = SimulationEngine(self.root, self.database, sandbox=True)
        politics = PoliticsSimulator(engine)
        for party_id, name, platform in (
            (
                "PARTY-A",
                "Civic Group",
                "A programme for transparent public services and accountable administration.",
            ),
            (
                "PARTY-B",
                "Progress Group",
                "A programme for responsible investment and reliable social services.",
            ),
        ):
            politics.create_party(
                party_id, name, platform, f"{party_id}-APPROVAL", owner_secret
            )
        politics.create_election(
            "ELECTION-CLI-GOV",
            "Government CLI election",
            4,
            0,
            "2026-01-01T00:00:00Z",
            "2026-01-02T00:00:00Z",
            "ELECTION-CLI-GOV-APPROVAL",
            owner_secret,
        )
        candidates = [
            ("C-A1", "PARTY-A", "Candidate A1"),
            ("C-A2", "PARTY-A", "Candidate A2"),
            ("C-B1", "PARTY-B", "Candidate B1"),
            ("C-B2", "PARTY-B", "Candidate B2"),
        ]
        for candidate_id, party_id, display_name in candidates:
            politics.register_candidate(
                "ELECTION-CLI-GOV",
                candidate_id,
                party_id,
                display_name,
                f"{display_name} programme prioritising public accountability and stable services.",
                owner_secret,
            )
        voter_tokens = [
            politics.register_voter(
                "ELECTION-CLI-GOV",
                f"GOV-CLI-VOTER-{index + 1}",
                owner_secret,
            )["voter_token"]
            for index in range(8)
        ]
        politics.open_election("ELECTION-CLI-GOV", owner_secret)
        ballot_plan = [
            (0, "C-A1"), (1, "C-A1"),
            (2, "C-A2"), (3, "C-A2"),
            (4, "C-B1"), (5, "C-B1"),
            (6, "C-B2"), (7, "C-B2"),
        ]
        for token_index, candidate_id in ballot_plan:
            politics.cast_ballot("ELECTION-CLI-GOV", voter_tokens[token_index], candidate_id)
        engine.advance_time(days=1)
        politics.close_election("ELECTION-CLI-GOV", owner_secret)
        politics.certify_election("ELECTION-CLI-GOV", owner_secret)
        parliament = ParliamentSimulator(engine)
        formed = parliament.create_parliament(
            "PARLIAMENT-CLI-GOV",
            "ELECTION-CLI-GOV",
            "2026-01-02T00:00:00Z",
            "2026-01-05T00:00:00Z",
            owner_secret,
        )
        tokens = {}
        for member in formed["members"]:
            tokens[member["member_id"]] = parliament.register_member_token(
                "PARLIAMENT-CLI-GOV",
                member["member_id"],
                owner_secret,
            )["member_token"]
        return tokens

    def test_cli_proposes_cabinet_and_certifies_confidence_vote(self):
        owner_secret = "cli-government-owner-secret-with-adequate-length"
        code, configure = self.run_cli(
            "--sandbox-configure-owner-auth",
            passwords=[owner_secret, owner_secret],
        )
        self.assertEqual(code, 0, configure)

        tokens = self._prepare_parliament(owner_secret)
        ministers = [
            {"portfolio": "FINANCE", "member_id": "C-A2"},
            {"portfolio": "JUSTICE", "member_id": "C-B1"},
        ]
        code, proposal_output = self.run_cli(
            "--sandbox-government-propose",
            "GOV-CLI-001",
            "PARLIAMENT-CLI-GOV",
            "C-A1",
            json.dumps(ministers),
            "GOV-CLI-APPROVAL-001",
            passwords=[owner_secret],
        )
        self.assertEqual(code, 0, proposal_output)
        proposal = json.loads(proposal_output)
        self.assertEqual(proposal["status"], "PROPOSED")
        self.assertEqual(proposal["coalition_party_ids"], ["PARTY-A", "PARTY-B"])

        code, opened_output = self.run_cli(
            "--sandbox-government-open-confidence-vote",
            "GOV-CLI-001",
            "2026-01-02T00:00:00Z",
            "2026-01-03T00:00:00Z",
            "5000",
            "5001",
            passwords=[owner_secret],
        )
        self.assertEqual(code, 0, opened_output)

        choices = [
            ("C-A1", "FOR"),
            ("C-A2", "FOR"),
            ("C-B1", "AGAINST"),
            ("C-B2", "ABSTAIN"),
        ]
        for member_id, choice in choices:
            code, ballot_output = self.run_cli(
                "--sandbox-government-cast-confidence-vote",
                "GOV-CLI-001",
                choice,
                passwords=[tokens[member_id]],
            )
            self.assertEqual(code, 0, ballot_output)
            self.assertNotIn(tokens[member_id], ballot_output)

        code, step_output = self.run_cli("--sandbox-step-days", "1")
        self.assertEqual(code, 0, step_output)
        code, close_output = self.run_cli(
            "--sandbox-government-close-confidence-vote",
            "GOV-CLI-001",
            passwords=[owner_secret],
        )
        self.assertEqual(code, 0, close_output)
        code, certify_output = self.run_cli(
            "--sandbox-government-certify-confidence-vote",
            "GOV-CLI-001",
            passwords=[owner_secret],
        )
        self.assertEqual(code, 0, certify_output)
        certified = json.loads(certify_output)
        self.assertEqual(certified["status"], "ACTIVE")
        self.assertEqual(certified["result"]["votes_for"], 2)
        self.assertEqual(certified["result"]["votes_against"], 1)

        code, report_output = self.run_cli("--sandbox-government-report")
        self.assertEqual(code, 0, report_output)
        report = json.loads(report_output)
        self.assertEqual(report["government_count"], 1)
        self.assertEqual(report["active_government_count"], 1)
        self.assertFalse(report["official_world_modified"])

        code, motion_output = self.run_cli(
            "--sandbox-government-open-no-confidence-vote",
            "GOV-CLI-001",
            "MOTION-CLI-001",
            "2026-01-03T00:00:00Z",
            "2026-01-04T00:00:00Z",
            "5000",
            "5001",
            passwords=[owner_secret],
        )
        self.assertEqual(code, 0, motion_output)
        self.assertEqual(json.loads(motion_output)["status"], "OPEN")

        for member_id, choice in (
            ("C-A1", "FOR"),
            ("C-A2", "FOR"),
            ("C-B1", "FOR"),
            ("C-B2", "AGAINST"),
        ):
            code, ballot_output = self.run_cli(
                "--sandbox-government-cast-no-confidence-vote",
                "GOV-CLI-001",
                "MOTION-CLI-001",
                choice,
                passwords=[tokens[member_id]],
            )
            self.assertEqual(code, 0, ballot_output)
            self.assertNotIn(tokens[member_id], ballot_output)

        code, step_output = self.run_cli("--sandbox-step-days", "1")
        self.assertEqual(code, 0, step_output)
        code, close_output = self.run_cli(
            "--sandbox-government-close-no-confidence-vote",
            "GOV-CLI-001",
            "MOTION-CLI-001",
            passwords=[owner_secret],
        )
        self.assertEqual(code, 0, close_output)
        code, dismiss_output = self.run_cli(
            "--sandbox-government-certify-no-confidence-vote",
            "GOV-CLI-001",
            "MOTION-CLI-001",
            passwords=[owner_secret],
        )
        self.assertEqual(code, 0, dismiss_output)
        dismissed = json.loads(dismiss_output)
        self.assertEqual(dismissed["status"], "DISMISSED")
        self.assertEqual(dismissed["result"]["votes_for"], 3)

        code, dismissed_output = self.run_cli(
            "--sandbox-government",
            "GOV-CLI-001",
        )
        self.assertEqual(code, 0, dismissed_output)
        self.assertEqual(json.loads(dismissed_output)["status"], "DISMISSED")

        replacement_ministers = [
            {"portfolio": "FINANCE", "member_id": "C-B1"},
            {"portfolio": "JUSTICE", "member_id": "C-A2"},
        ]
        code, replacement_output = self.run_cli(
            "--sandbox-government-propose",
            "GOV-CLI-002",
            "PARLIAMENT-CLI-GOV",
            "C-B2",
            json.dumps(replacement_ministers),
            "GOV-CLI-REPLACEMENT-APPROVAL",
            passwords=[owner_secret],
        )
        self.assertEqual(code, 0, replacement_output)
        self.assertEqual(json.loads(replacement_output)["status"], "PROPOSED")

        code, final_report_output = self.run_cli("--sandbox-government-report")
        self.assertEqual(code, 0, final_report_output)
        final_report = json.loads(final_report_output)
        self.assertEqual(final_report["government_count"], 2)
        self.assertEqual(final_report["active_government_count"], 0)
        self.assertEqual(final_report["pending_government_count"], 1)
        self.assertFalse(final_report["official_world_modified"])
        for token in tokens.values():
            self.assertNotIn(token, final_report_output)
        self.assertNotIn(owner_secret, final_report_output)


if __name__ == "__main__":
    unittest.main()
