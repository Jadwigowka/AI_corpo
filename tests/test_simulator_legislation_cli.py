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


class LegislationCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "core").mkdir()
        (self.root / "core/WORLD_CONFIG.json").write_text(json.dumps({
            "world_id": "AI-SOCIETY-LEGISLATION-CLI",
            "name": "Legislation CLI Test",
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

    def _create_passed_bill(self, owner_secret):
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
            1,
            0,
            "2026-01-01T00:00:00Z",
            "2026-01-02T00:00:00Z",
            "ELECTION-CLI-APPROVAL",
            owner_secret,
        )
        politics.register_candidate(
            "ELECTION-CLI",
            "CANDIDATE-CLI",
            "PARTY-CLI",
            "Elected Member",
            "A candidate programme for transparent public budgets and accountable services.",
            owner_secret,
        )
        voter_token = politics.register_voter(
            "ELECTION-CLI", "LEGISLATION-CLI-VOTER", owner_secret
        )["voter_token"]
        politics.open_election("ELECTION-CLI", owner_secret)
        politics.cast_ballot("ELECTION-CLI", voter_token, "CANDIDATE-CLI")
        engine.advance_time(days=1)
        politics.close_election("ELECTION-CLI", owner_secret)
        politics.certify_election("ELECTION-CLI", owner_secret)

        parliament = ParliamentSimulator(engine)
        parliament.create_parliament(
            "PARLIAMENT-CLI",
            "ELECTION-CLI",
            "2026-01-02T00:00:00Z",
            "2026-01-10T00:00:00Z",
            owner_secret,
        )
        member_token = parliament.register_member_token(
            "PARLIAMENT-CLI", "CANDIDATE-CLI", owner_secret
        )["member_token"]
        parliament.introduce_bill(
            "PARLIAMENT-CLI",
            "BILL-CLI",
            "Public service transparency act",
            "This act establishes reporting rules for public services, transparent procurement records, delivery verification and audit access within the simulated state.",
            "PUBLIC_ADMINISTRATION",
            member_token,
        )
        parliament.open_bill_vote(
            "BILL-CLI",
            "2026-01-02T00:00:00Z",
            "2026-01-03T00:00:00Z",
            10000,
            5000,
            owner_secret,
        )
        parliament.cast_bill_vote("BILL-CLI", member_token, "FOR")
        engine.advance_time(days=1)
        parliament.close_bill_vote("BILL-CLI", owner_secret)
        parliament.certify_bill_vote("BILL-CLI", owner_secret)

    def test_cli_promulgates_only_passed_bill_and_repeals_legal_act(self):
        owner_secret = "cli-legislation-owner-secret-with-enough-length"
        code, configure_output = self.run_cli(
            "--sandbox-configure-owner-auth",
            passwords=[owner_secret, owner_secret],
        )
        self.assertEqual(code, 0, configure_output)
        self._create_passed_bill(owner_secret)

        code, publish_output = self.run_cli(
            "--sandbox-promulgate-bill",
            "BILL-CLI",
            "LAW-CLI-001",
            "PUBLIC_ADMINISTRATION",
            "GAZETTE-CLI-001",
            "2026-01-04T00:00:00Z",
            passwords=[owner_secret],
        )
        self.assertEqual(code, 0, publish_output)
        published = json.loads(publish_output)
        self.assertEqual(published["status"], "SCHEDULED")
        self.assertFalse(published["law_changes_automatic_policy"])

        code, report_output = self.run_cli("--sandbox-laws-report")
        self.assertEqual(code, 0, report_output)
        report = json.loads(report_output)
        self.assertEqual(report["law_count"], 1)
        self.assertEqual(report["scheduled_law_count"], 1)
        self.assertEqual(report["active_law_count"], 0)

        code, step_output = self.run_cli("--sandbox-step-days", "1")
        self.assertEqual(code, 0, step_output)
        code, law_output = self.run_cli("--sandbox-law", "LAW-CLI-001")
        self.assertEqual(code, 0, law_output)
        self.assertEqual(json.loads(law_output)["status"], "ACTIVE")

        code, repeal_output = self.run_cli(
            "--sandbox-repeal-law",
            "LAW-CLI-001",
            "The simulated policy was withdrawn after review.",
            "REPEAL-CLI-001",
            passwords=[owner_secret],
        )
        self.assertEqual(code, 0, repeal_output)
        self.assertEqual(json.loads(repeal_output)["status"], "REPEALED")

        code, law_output = self.run_cli("--sandbox-law", "LAW-CLI-001")
        self.assertEqual(code, 0, law_output)
        self.assertEqual(json.loads(law_output)["status"], "REPEALED")

        code, audit_output = self.run_cli("--audit")
        self.assertEqual(code, 0, audit_output)
        self.assertTrue(json.loads(audit_output)["replay_ok"])


if __name__ == "__main__":
    unittest.main()
