from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from simulator.engine import SimulationEngine
from simulator.politics import PoliticsError, PoliticsSimulator


class PoliticsSimulatorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "core").mkdir()
        (self.root / "core/WORLD_CONFIG.json").write_text(json.dumps({
            "world_id": "AI-SOCIETY-POLITICS-TEST",
            "name": "Politics Test World",
            "runtime_status": "STOPPED",
            "simulation_time": "2026-01-01T00:00:00Z",
        }), encoding="utf-8")
        self.database = self.root / "sandbox/politics.sqlite3"
        self.engine = SimulationEngine(self.root, self.database, sandbox=True)
        self.owner_secret = "politics-test-owner-secret-with-adequate-length"
        self.elections = PoliticsSimulator(self.engine)
        from simulator.economy import EconomySimulator

        EconomySimulator(self.engine).configure_owner_auth(
            self.owner_secret, self.owner_secret
        )
        self.elections = PoliticsSimulator(self.engine)

    def tearDown(self):
        self.temp.cleanup()

    def _create_party(self, party_id, name):
        return self.elections.create_party(
            party_id,
            name,
            f"{name} platform: public services, transparent finance and accountable administration.",
            f"PARTY-APPROVAL-{party_id}",
            self.owner_secret,
        )

    def _create_election(self, election_id="ELECTION-001", seats=5, threshold=2500, opens_at="2026-01-01T00:00:00Z"):
        return self.elections.create_election(
            election_id,
            "Sandbox parliamentary election",
            seats,
            threshold,
            opens_at,
            "2026-01-02T00:00:00Z",
            f"OWNER-ELECTION-APPROVAL-{election_id}",
            self.owner_secret,
        )

    def _prepare_full_election(self):
        self._create_party("PARTY-A", "Civic Group")
        self._create_party("PARTY-B", "Progress Group")
        self._create_election()
        candidates = [
            ("CAND-A1", "PARTY-A", "Candidate A1"),
            ("CAND-A2", "PARTY-A", "Candidate A2"),
            ("CAND-A3", "PARTY-A", "Candidate A3"),
            ("CAND-B1", "PARTY-B", "Candidate B1"),
            ("CAND-B2", "PARTY-B", "Candidate B2"),
        ]
        for candidate_id, party_id, name in candidates:
            self.elections.register_candidate(
                "ELECTION-001",
                candidate_id,
                party_id,
                name,
                f"{name} programme: publish budgets and improve local public services.",
                self.owner_secret,
            )
        tokens = []
        for index in range(10):
            registered = self.elections.register_voter(
                "ELECTION-001",
                f"SYNTHETIC-CITIZEN-{index + 1:03d}",
                self.owner_secret,
            )
            tokens.append(registered["voter_token"])
        self.elections.open_election("ELECTION-001", self.owner_secret)
        return tokens

    def test_election_counts_votes_and_allocates_seats_by_dhondt(self):
        tokens = self._prepare_full_election()
        ballot_plan = [
            (0, "CAND-A1"), (1, "CAND-A1"), (2, "CAND-A1"),
            (3, "CAND-A2"), (4, "CAND-A3"),
            (5, "CAND-B1"), (6, "CAND-B1"), (7, "CAND-B2"),
        ]
        for token_index, candidate_id in ballot_plan:
            self.elections.cast_ballot("ELECTION-001", tokens[token_index], candidate_id)

        report = self.elections.report()
        election_row = report["elections"][0]
        self.assertEqual(election_row["status"], "OPEN")
        self.assertEqual(election_row["eligible_voter_count"], 10)
        self.assertEqual(election_row["ballots_cast"], 8)

        self.engine.advance_time(days=1)
        self.elections.close_election("ELECTION-001", self.owner_secret)
        certified = self.elections.certify_election("ELECTION-001", self.owner_secret)
        result = certified["result"]
        self.assertEqual(result["valid_votes"], 8)
        self.assertEqual(result["eligible_voters"], 10)
        self.assertEqual(result["turnout_bps"], 8000)
        self.assertEqual(
            {row["party_id"]: row["votes"] for row in result["votes_by_party"]},
            {"PARTY-A": 5, "PARTY-B": 3},
        )
        self.assertEqual(
            {row["party_id"]: row["seats"] for row in result["votes_by_party"]},
            {"PARTY-A": 3, "PARTY-B": 2},
        )
        self.assertEqual(
            set(result["elected_candidate_ids"]),
            {"CAND-A1", "CAND-A2", "CAND-A3", "CAND-B1", "CAND-B2"},
        )
        self.assertEqual(result["vacant_seats"], 0)
        self.assertEqual(result["counting_method"], "D'HONDT")

        state_text = json.dumps(self.engine.state["domain_events"], ensure_ascii=False)
        for token in tokens:
            self.assertNotIn(token, state_text)
        for index in range(10):
            self.assertNotIn(f"SYNTHETIC-CITIZEN-{index + 1:03d}", state_text)

        replayed = SimulationEngine(self.root, self.database, sandbox=True)
        replay_simulator = PoliticsSimulator(replayed)
        self.assertEqual(
            replay_simulator.get_election_result("ELECTION-001"),
            result,
        )
        self.assertEqual(replay_simulator.report()["elections"][0]["status"], "CERTIFIED")
        self.assertTrue(replayed.audit()["ok"])

    def test_party_below_threshold_receives_no_seats(self):
        self._create_party("PARTY-A", "Major Group")
        self._create_party("PARTY-B", "Small Group")
        self._create_election("ELECTION-THRESHOLD", seats=3, threshold=2500)
        self.elections.register_candidate(
            "ELECTION-THRESHOLD", "CAND-MAJOR", "PARTY-A", "Major Candidate",
            "A candidate programme with clear public service and fiscal priorities.",
            self.owner_secret,
        )
        self.elections.register_candidate(
            "ELECTION-THRESHOLD", "CAND-SMALL", "PARTY-B", "Small Candidate",
            "A candidate programme with clear public service and fiscal priorities.",
            self.owner_secret,
        )
        tokens = [
            self.elections.register_voter(
                "ELECTION-THRESHOLD",
                f"THRESHOLD-VOTER-{index}",
                self.owner_secret,
            )["voter_token"]
            for index in range(5)
        ]
        self.elections.open_election("ELECTION-THRESHOLD", self.owner_secret)
        for token in tokens[:4]:
            self.elections.cast_ballot("ELECTION-THRESHOLD", token, "CAND-MAJOR")
        self.elections.cast_ballot("ELECTION-THRESHOLD", tokens[4], "CAND-SMALL")
        self.engine.advance_time(days=1)
        self.elections.close_election("ELECTION-THRESHOLD", self.owner_secret)
        result = self.elections.certify_election(
            "ELECTION-THRESHOLD", self.owner_secret
        )["result"]
        party_rows = {row["party_id"]: row for row in result["votes_by_party"]}
        self.assertTrue(party_rows["PARTY-A"]["qualified"])
        self.assertFalse(party_rows["PARTY-B"]["qualified"])
        self.assertEqual(party_rows["PARTY-A"]["seats"], 3)
        self.assertEqual(party_rows["PARTY-B"]["seats"], 0)

    def test_invalid_token_duplicate_vote_and_off_ballot_candidate_are_rejected(self):
        tokens = self._prepare_full_election()
        with self.assertRaisesRegex(PoliticsError, "invalid or not eligible"):
            self.elections.cast_ballot(
                "ELECTION-001", "invalid-voter-token-that-is-not-registered", "CAND-A1"
            )
        with self.assertRaisesRegex(PoliticsError, "not on this election ballot"):
            self.elections.cast_ballot("ELECTION-001", tokens[0], "UNKNOWN-CANDIDATE")
        self.elections.cast_ballot("ELECTION-001", tokens[0], "CAND-A1")
        with self.assertRaisesRegex(PoliticsError, "already been used"):
            self.elections.cast_ballot("ELECTION-001", tokens[0], "CAND-B1")

    def test_duplicate_voter_reference_and_late_candidate_registration_are_blocked(self):
        self._create_party("PARTY-A", "Civic Group")
        self._create_election()
        self.elections.register_voter(
            "ELECTION-001", "SAME-VOTER-REF", self.owner_secret
        )
        with self.assertRaisesRegex(PoliticsError, "already been registered"):
            self.elections.register_voter(
                "ELECTION-001", "SAME-VOTER-REF", self.owner_secret
            )
        self.elections.register_candidate(
            "ELECTION-001",
            "CAND-A1",
            "PARTY-A",
            "Candidate A1",
            "A candidate programme with clear public service and fiscal priorities.",
            self.owner_secret,
        )
        self.elections.register_voter(
            "ELECTION-001", "SECOND-VOTER-REF", self.owner_secret
        )
        self.elections.open_election("ELECTION-001", self.owner_secret)
        with self.assertRaisesRegex(PoliticsError, "only before an election opens"):
            self.elections.register_candidate(
                "ELECTION-001",
                "CAND-A2",
                "PARTY-A",
                "Candidate A2",
                "A candidate programme with clear public service and fiscal priorities.",
                self.owner_secret,
            )

    def test_election_cannot_open_early_close_early_or_certify_before_close(self):
        self._create_party("PARTY-A", "Civic Group")
        self._create_election(
            "ELECTION-TIME",
            opens_at="2026-01-01T01:00:00Z",
        )
        self.elections.register_candidate(
            "ELECTION-TIME",
            "CAND-A1",
            "PARTY-A",
            "Candidate A1",
            "A candidate programme with clear public service and fiscal priorities.",
            self.owner_secret,
        )
        self.elections.register_voter("ELECTION-TIME", "TIME-VOTER-001", self.owner_secret)
        with self.assertRaisesRegex(PoliticsError, "opening time has not been reached"):
            self.elections.open_election("ELECTION-TIME", self.owner_secret)
        self.engine.advance_time(hours=1)
        self.elections.open_election("ELECTION-TIME", self.owner_secret)
        with self.assertRaisesRegex(PoliticsError, "cannot close before"):
            self.elections.close_election("ELECTION-TIME", self.owner_secret)
        with self.assertRaisesRegex(PoliticsError, "Only a CLOSED election"):
            self.elections.certify_election("ELECTION-TIME", self.owner_secret)
        self.engine.advance_time(days=1)
        self.elections.close_election("ELECTION-TIME", self.owner_secret)
        self.elections.certify_election("ELECTION-TIME", self.owner_secret)
        with self.assertRaisesRegex(PoliticsError, "Only an OPEN election"):
            self.elections.close_election("ELECTION-TIME", self.owner_secret)

    def test_owner_authentication_is_required_for_administration(self):
        with self.assertRaisesRegex(PoliticsError, "Owner authorization failed"):
            self.elections.create_party(
                "PARTY-INVALID",
                "Invalid Group",
                "A platform long enough to pass basic validation.",
                "BAD-APPROVAL",
                "not-the-owner-secret-at-all",
            )
        self.assertEqual(self.elections.report()["party_count"], 0)

    def test_voter_token_is_scoped_to_one_election(self):
        self._create_party("PARTY-A", "Civic Group")
        for election_id in ("ELECTION-ONE", "ELECTION-TWO"):
            self._create_election(election_id)
            self.elections.register_candidate(
                election_id,
                f"CAND-{election_id}",
                "PARTY-A",
                "Candidate",
                "A candidate programme with clear public service and fiscal priorities.",
                self.owner_secret,
            )
            self.elections.register_voter(
                election_id, f"VOTER-{election_id}", self.owner_secret
            )
        first_token = next(
            event["payload"]["voter_token_hash"]
            for event in self.engine.state["domain_events"]
            if event["event_type"] == "politics.voter_token_registered"
        )
        self.elections.open_election("ELECTION-ONE", self.owner_secret)
        self.elections.open_election("ELECTION-TWO", self.owner_secret)
        with self.assertRaisesRegex(PoliticsError, "invalid or not eligible"):
            self.elections.cast_ballot(
                "ELECTION-TWO",
                first_token,
                f"CAND-ELECTION-TWO",
            )

    def test_politics_module_rejects_official_world_engine(self):
        official = SimulationEngine(self.root)
        with self.assertRaisesRegex(PoliticsError, "only in the isolated sandbox"):
            PoliticsSimulator(official)


if __name__ == "__main__":
    unittest.main()
