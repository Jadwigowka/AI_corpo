from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from simulator.economy import EconomySimulator
from simulator.engine import SimulationEngine
from simulator.parliament import ParliamentError, ParliamentSimulator
from simulator.politics import PoliticsSimulator


class ParliamentSimulatorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "core").mkdir()
        (self.root / "core/WORLD_CONFIG.json").write_text(json.dumps({
            "world_id": "AI-SOCIETY-PARLIAMENT-TEST",
            "name": "Parliament Test World",
            "runtime_status": "STOPPED",
            "simulation_time": "2026-01-01T00:00:00Z",
        }), encoding="utf-8")
        self.database = self.root / "sandbox/parliament.sqlite3"
        self.engine = SimulationEngine(self.root, self.database, sandbox=True)
        self.owner_secret = "parliament-test-owner-secret-with-adequate-length"
        EconomySimulator(self.engine).configure_owner_auth(
            self.owner_secret, self.owner_secret
        )
        self.politics = PoliticsSimulator(self.engine)
        self.parliament = ParliamentSimulator(self.engine)

    def tearDown(self):
        self.temp.cleanup()

    def _create_elected_parliament(self):
        self.politics.create_party(
            "PARTY-A",
            "Civic Group",
            "A political platform for reliable public services and transparent budgets.",
            "PARTY-A-APPROVAL",
            self.owner_secret,
        )
        self.politics.create_party(
            "PARTY-B",
            "Progress Group",
            "A political platform for responsible investment and accountable administration.",
            "PARTY-B-APPROVAL",
            self.owner_secret,
        )
        self.politics.create_election(
            "ELECTION-PARLIAMENT",
            "Sandbox parliamentary election",
            4,
            0,
            "2026-01-01T00:00:00Z",
            "2026-01-02T00:00:00Z",
            "ELECTION-APPROVAL",
            self.owner_secret,
        )
        candidates = [
            ("C-A1", "PARTY-A", "Candidate A1"),
            ("C-A2", "PARTY-A", "Candidate A2"),
            ("C-A3", "PARTY-A", "Candidate A3"),
            ("C-B1", "PARTY-B", "Candidate B1"),
        ]
        for candidate_id, party_id, display_name in candidates:
            self.politics.register_candidate(
                "ELECTION-PARLIAMENT",
                candidate_id,
                party_id,
                display_name,
                f"{display_name} programme with clear public service and budget priorities.",
                self.owner_secret,
            )
        tokens = [
            self.politics.register_voter(
                "ELECTION-PARLIAMENT",
                f"PARLIAMENT-VOTER-{index + 1}",
                self.owner_secret,
            )["voter_token"]
            for index in range(6)
        ]
        self.politics.open_election("ELECTION-PARLIAMENT", self.owner_secret)
        ballot_plan = [
            (0, "C-A1"), (1, "C-A1"),
            (2, "C-A2"), (3, "C-A3"),
            (4, "C-B1"), (5, "C-B1"),
        ]
        for token_index, candidate_id in ballot_plan:
            self.politics.cast_ballot(
                "ELECTION-PARLIAMENT",
                tokens[token_index],
                candidate_id,
            )
        self.engine.advance_time(days=1)
        self.politics.close_election("ELECTION-PARLIAMENT", self.owner_secret)
        result = self.politics.certify_election(
            "ELECTION-PARLIAMENT", self.owner_secret
        )["result"]
        return result

    def _form_parliament_and_issue_tokens(self):
        election_result = self._create_elected_parliament()
        formed = self.parliament.create_parliament(
            "PARLIAMENT-001",
            "ELECTION-PARLIAMENT",
            "2026-01-02T00:00:00Z",
            "2026-01-05T00:00:00Z",
            self.owner_secret,
        )
        tokens = {}
        for member_id in election_result["elected_candidate_ids"]:
            issued = self.parliament.register_member_token(
                "PARLIAMENT-001",
                member_id,
                self.owner_secret,
            )
            tokens[member_id] = issued["member_token"]
        return formed, tokens

    def test_parliament_uses_only_certified_elected_candidates_and_roll_call_vote(self):
        formed, tokens = self._form_parliament_and_issue_tokens()
        self.assertEqual(formed["total_seats"], 4)
        self.assertEqual(len(formed["members"]), 4)
        self.assertEqual(formed["vacant_seats"], 0)

        bill = self.parliament.introduce_bill(
            "PARLIAMENT-001",
            "BILL-EDUCATION-001",
            "Public education facilities programme",
            "The bill establishes a sandbox funding framework for school facilities, "
            "transparent procurement records, delivery verification and annual reporting.",
            "EDUCATION",
            tokens["C-A1"],
        )
        self.assertEqual(bill["status"], "INTRODUCED")
        with self.assertRaisesRegex(ParliamentError, "already exists"):
            self.parliament.introduce_bill(
                "PARLIAMENT-001",
                "BILL-EDUCATION-001",
                "Duplicate bill title",
                "A duplicate bill body that should not be accepted by the legislature.",
                "EDUCATION",
                tokens["C-A1"],
            )

        opened = self.parliament.open_bill_vote(
            "BILL-EDUCATION-001",
            "2026-01-02T00:00:00Z",
            "2026-01-03T00:00:00Z",
            5000,
            5001,
            self.owner_secret,
        )
        self.assertEqual(opened["status"], "VOTING")
        vote_plan = [
            ("C-A1", "FOR"),
            ("C-A2", "AGAINST"),
            ("C-A3", "FOR"),
            ("C-B1", "FOR"),
        ]
        for member_id, choice in vote_plan:
            self.parliament.cast_bill_vote(
                "BILL-EDUCATION-001", tokens[member_id], choice
            )
        with self.assertRaisesRegex(ParliamentError, "already voted"):
            self.parliament.cast_bill_vote(
                "BILL-EDUCATION-001", tokens["C-A1"], "AGAINST"
            )
        with self.assertRaisesRegex(ParliamentError, "already has a parliament token"):
            self.parliament.register_member_token(
                "PARLIAMENT-001", "C-A1", self.owner_secret
            )

        self.engine.advance_time(days=1)
        self.parliament.close_bill_vote("BILL-EDUCATION-001", self.owner_secret)
        certified = self.parliament.certify_bill_vote(
            "BILL-EDUCATION-001", self.owner_secret
        )
        result = certified["result"]
        self.assertEqual(certified["status"], "PASSED")
        self.assertTrue(result["quorum_met"])
        self.assertEqual(result["quorum_required"], 2)
        self.assertEqual(result["votes_for"], 3)
        self.assertEqual(result["votes_against"], 1)
        self.assertEqual(result["abstentions"], 0)
        self.assertEqual(result["support_bps"], 7500)
        self.assertEqual(result["bill_status"], "PASSED")

        bill_after = self.parliament.get_bill("BILL-EDUCATION-001")
        self.assertEqual(bill_after["status"], "PASSED")
        self.assertEqual(bill_after["vote"]["status"], "CERTIFIED")
        self.assertNotIn("law_status", bill_after)

        replayed = SimulationEngine(self.root, self.database, sandbox=True)
        replay_parliament = ParliamentSimulator(replayed)
        replay_bill = replay_parliament.get_bill("BILL-EDUCATION-001")
        self.assertEqual(replay_bill, bill_after)
        self.assertEqual(replay_parliament.report()["parliament_count"], 1)
        self.assertTrue(replayed.audit()["ok"])

    def test_bill_fails_when_quorum_is_not_reached(self):
        _formed, tokens = self._form_parliament_and_issue_tokens()
        self.parliament.introduce_bill(
            "PARLIAMENT-001",
            "BILL-TRANSPORT-001",
            "Regional transport maintenance framework",
            "The bill proposes a sandbox maintenance reporting rule for roads, "
            "bridges, inspection records and public delivery evidence.",
            "TRANSPORT",
            tokens["C-B1"],
        )
        self.parliament.open_bill_vote(
            "BILL-TRANSPORT-001",
            "2026-01-02T00:00:00Z",
            "2026-01-03T00:00:00Z",
            7500,
            5001,
            self.owner_secret,
        )
        self.parliament.cast_bill_vote(
            "BILL-TRANSPORT-001", tokens["C-B1"], "FOR"
        )
        self.engine.advance_time(days=1)
        self.parliament.close_bill_vote("BILL-TRANSPORT-001", self.owner_secret)
        result = self.parliament.certify_bill_vote(
            "BILL-TRANSPORT-001", self.owner_secret
        )["result"]
        self.assertEqual(result["quorum_required"], 3)
        self.assertFalse(result["quorum_met"])
        self.assertEqual(result["bill_status"], "REJECTED_NO_QUORUM")

    def test_non_member_cannot_sponsor_or_vote_on_a_bill(self):
        _formed, tokens = self._form_parliament_and_issue_tokens()
        with self.assertRaisesRegex(ParliamentError, "invalid or not registered"):
            self.parliament.introduce_bill(
                "PARLIAMENT-001",
                "BILL-INVALID-001",
                "Invalid sponsor bill",
                "A bill submitted using a token not assigned to a parliament member.",
                "OTHER",
                "not-a-valid-member-token-with-sufficient-length",
            )
        self.parliament.introduce_bill(
            "PARLIAMENT-001",
            "BILL-VALID-001",
            "Valid member bill",
            "A valid bill text with enough detail to pass the content validation rules.",
            "OTHER",
            tokens["C-A1"],
        )
        self.parliament.open_bill_vote(
            "BILL-VALID-001",
            "2026-01-02T00:00:00Z",
            "2026-01-03T00:00:00Z",
            5000,
            5001,
            self.owner_secret,
        )
        with self.assertRaisesRegex(ParliamentError, "invalid or not registered"):
            self.parliament.cast_bill_vote(
                "BILL-VALID-001",
                "not-a-valid-member-token-with-sufficient-length",
                "FOR",
            )

    def test_owner_authentication_is_required_for_parliament_creation(self):
        self._create_elected_parliament()
        with self.assertRaisesRegex(ParliamentError, "Owner authorization failed"):
            self.parliament.create_parliament(
                "PARLIAMENT-UNAUTHORIZED",
                "ELECTION-PARLIAMENT",
                "2026-01-02T00:00:00Z",
                "2026-01-05T00:00:00Z",
                "not-the-owner-secret-at-all",
            )
        self.assertEqual(self.parliament.report()["parliament_count"], 0)


if __name__ == "__main__":
    unittest.main()
