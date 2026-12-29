from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from simulator.economy import EconomySimulator
from simulator.engine import SimulationEngine
from simulator.government import GovernmentError, GovernmentSimulator
from simulator.parliament import ParliamentSimulator
from simulator.politics import PoliticsSimulator


class GovernmentSimulatorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "core").mkdir()
        (self.root / "core/WORLD_CONFIG.json").write_text(json.dumps({
            "world_id": "AI-SOCIETY-GOVERNMENT-TEST",
            "name": "Government Test World",
            "runtime_status": "STOPPED",
            "simulation_time": "2026-01-01T00:00:00Z",
        }), encoding="utf-8")
        self.database = self.root / "agent_manager_data/simulator/sandbox.sqlite3"
        self.engine = SimulationEngine(self.root, self.database, sandbox=True)
        self.owner_secret = "government-test-owner-secret-with-adequate-length"
        EconomySimulator(self.engine).configure_owner_auth(
            self.owner_secret, self.owner_secret
        )
        self.politics = PoliticsSimulator(self.engine)
        self.parliament = ParliamentSimulator(self.engine)
        self.government = GovernmentSimulator(self.engine)

    def tearDown(self):
        self.temp.cleanup()

    def _create_elected_parliament(self, *, issue_tokens=True):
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
            self.politics.create_party(
                party_id, name, platform, f"{party_id}-APPROVAL", self.owner_secret
            )
        self.politics.create_election(
            "ELECTION-GOV",
            "Government formation election",
            4,
            0,
            "2026-01-01T00:00:00Z",
            "2026-01-02T00:00:00Z",
            "ELECTION-GOV-APPROVAL",
            self.owner_secret,
        )
        candidates = [
            ("C-A1", "PARTY-A", "Candidate A1"),
            ("C-A2", "PARTY-A", "Candidate A2"),
            ("C-B1", "PARTY-B", "Candidate B1"),
            ("C-B2", "PARTY-B", "Candidate B2"),
        ]
        for candidate_id, party_id, display_name in candidates:
            self.politics.register_candidate(
                "ELECTION-GOV",
                candidate_id,
                party_id,
                display_name,
                f"{display_name} programme prioritising public accountability and stable services.",
                self.owner_secret,
            )
        voter_tokens = [
            self.politics.register_voter(
                "ELECTION-GOV",
                f"GOV-VOTER-{index + 1}",
                self.owner_secret,
            )["voter_token"]
            for index in range(8)
        ]
        self.politics.open_election("ELECTION-GOV", self.owner_secret)
        ballot_plan = [
            (0, "C-A1"), (1, "C-A1"),
            (2, "C-A2"), (3, "C-A2"),
            (4, "C-B1"), (5, "C-B1"),
            (6, "C-B2"), (7, "C-B2"),
        ]
        for token_index, candidate_id in ballot_plan:
            self.politics.cast_ballot(
                "ELECTION-GOV",
                voter_tokens[token_index],
                candidate_id,
            )
        self.engine.advance_time(days=1)
        self.politics.close_election("ELECTION-GOV", self.owner_secret)
        result = self.politics.certify_election(
            "ELECTION-GOV", self.owner_secret
        )["result"]
        self.assertEqual(len(result["elected_candidate_ids"]), 4)
        formed = self.parliament.create_parliament(
            "PARLIAMENT-GOV",
            "ELECTION-GOV",
            "2026-01-02T00:00:00Z",
            "2026-01-05T00:00:00Z",
            self.owner_secret,
        )
        tokens = {}
        if issue_tokens:
            for member in formed["members"]:
                issued = self.parliament.register_member_token(
                    "PARLIAMENT-GOV",
                    member["member_id"],
                    self.owner_secret,
                )
                tokens[member["member_id"]] = issued["member_token"]
        return formed, tokens

    def _propose_government(self, government_id="GOV-001"):
        return self.government.propose_government(
            government_id,
            "PARLIAMENT-GOV",
            "C-A1",
            [
                {"portfolio": "FINANCE", "member_id": "C-A2"},
                {"portfolio": "JUSTICE", "member_id": "C-B1"},
            ],
            f"{government_id}-OWNER-APPROVAL",
            self.owner_secret,
        )

    def _pass_confidence_vote(self, government_id, tokens):
        self.government.open_confidence_vote(
            government_id,
            "2026-01-02T00:00:00Z",
            "2026-01-03T00:00:00Z",
            5000,
            5001,
            self.owner_secret,
        )
        for member_id, choice in (
            ("C-A1", "FOR"),
            ("C-A2", "FOR"),
            ("C-B1", "AGAINST"),
            ("C-B2", "ABSTAIN"),
        ):
            self.government.cast_confidence_vote(
                government_id, tokens[member_id], choice
            )
        self.engine.advance_time(days=1)
        self.government.close_confidence_vote(government_id, self.owner_secret)
        return self.government.certify_confidence_vote(
            government_id, self.owner_secret
        )

    def test_elected_cross_party_cabinet_takes_office_after_certified_confidence_vote(self):
        formed, tokens = self._create_elected_parliament()
        proposal = self._propose_government()
        self.assertEqual(proposal["status"], "PROPOSED")
        self.assertEqual(proposal["coalition_party_ids"], ["PARTY-A", "PARTY-B"])
        self.assertEqual(proposal["prime_minister_id"], "C-A1")
        self.assertEqual(
            [item["portfolio"] for item in proposal["ministers"]],
            ["FINANCE", "JUSTICE"],
        )
        self.assertEqual(self.government.report()["active_government_count"], 0)

        certified = self._pass_confidence_vote("GOV-001", tokens)
        self.assertTrue(certified["certified"])
        self.assertEqual(certified["status"], "ACTIVE")
        result = certified["result"]
        self.assertTrue(result["quorum_met"])
        self.assertEqual(result["quorum_required"], 2)
        self.assertEqual(result["votes_for"], 2)
        self.assertEqual(result["votes_against"], 1)
        self.assertEqual(result["abstentions"], 1)
        self.assertEqual(result["support_bps"], 6666)

        government = self.government.get_government("GOV-001")
        self.assertEqual(government["status"], "ACTIVE")
        self.assertEqual(government["confidence_vote"]["status"], "CERTIFIED")
        self.assertEqual(government["prime_minister"]["party_id"], "PARTY-A")
        report = self.government.report()
        self.assertEqual(report["government_count"], 1)
        self.assertEqual(report["active_government_count"], 1)
        self.assertFalse(report["official_world_modified"])
        for token in tokens.values():
            self.assertNotIn(token, json.dumps(report))
        self.assertNotIn(self.owner_secret, json.dumps(report))

        replayed = SimulationEngine(self.root, self.database, sandbox=True)
        replay_government = GovernmentSimulator(replayed)
        self.assertEqual(
            replay_government.get_government("GOV-001"),
            government,
        )
        self.assertTrue(replayed.audit()["ok"])

    def test_non_elected_prime_minister_and_non_member_minister_are_rejected(self):
        self._create_elected_parliament()
        with self.assertRaisesRegex(GovernmentError, "prime minister must be an elected member"):
            self.government.propose_government(
                "GOV-BAD-PM",
                "PARLIAMENT-GOV",
                "NOT-ELECTED",
                [{"portfolio": "FINANCE", "member_id": "C-A2"}],
                "BAD-PM-APPROVAL",
                self.owner_secret,
            )
        with self.assertRaisesRegex(GovernmentError, "Every minister must be an elected member"):
            self.government.propose_government(
                "GOV-BAD-MINISTER",
                "PARLIAMENT-GOV",
                "C-A1",
                [{"portfolio": "FINANCE", "member_id": "NOT-ELECTED"}],
                "BAD-MINISTER-APPROVAL",
                self.owner_secret,
            )
        self.assertEqual(self.government.report()["government_count"], 0)

    def test_duplicate_minister_and_duplicate_portfolio_are_rejected(self):
        self._create_elected_parliament()
        with self.assertRaisesRegex(GovernmentError, "two cabinet positions"):
            self.government.propose_government(
                "GOV-DUPLICATE-MEMBER",
                "PARLIAMENT-GOV",
                "C-A1",
                [
                    {"portfolio": "FINANCE", "member_id": "C-A2"},
                    {"portfolio": "JUSTICE", "member_id": "C-A2"},
                ],
                "DUPLICATE-MEMBER-APPROVAL",
                self.owner_secret,
            )
        with self.assertRaisesRegex(GovernmentError, "assigned more than once"):
            self.government.propose_government(
                "GOV-DUPLICATE-PORTFOLIO",
                "PARLIAMENT-GOV",
                "C-A1",
                [
                    {"portfolio": "FINANCE", "member_id": "C-A2"},
                    {"portfolio": "FINANCE", "member_id": "C-B1"},
                ],
                "DUPLICATE-PORTFOLIO-APPROVAL",
                self.owner_secret,
            )

    def test_confidence_vote_rejects_duplicate_ballot_and_lacks_quorum(self):
        _formed, tokens = self._create_elected_parliament()
        self._propose_government("GOV-NO-QUORUM")
        self.government.open_confidence_vote(
            "GOV-NO-QUORUM",
            "2026-01-02T00:00:00Z",
            "2026-01-03T00:00:00Z",
            7500,
            5001,
            self.owner_secret,
        )
        self.government.cast_confidence_vote(
            "GOV-NO-QUORUM", tokens["C-A1"], "FOR"
        )
        with self.assertRaisesRegex(GovernmentError, "already voted"):
            self.government.cast_confidence_vote(
                "GOV-NO-QUORUM", tokens["C-A1"], "AGAINST"
            )
        with self.assertRaisesRegex(GovernmentError, "invalid or not registered"):
            self.government.cast_confidence_vote(
                "GOV-NO-QUORUM",
                "not-a-valid-member-token-with-enough-length",
                "FOR",
            )
        self.engine.advance_time(days=1)
        self.government.close_confidence_vote(
            "GOV-NO-QUORUM", self.owner_secret
        )
        certified = self.government.certify_confidence_vote(
            "GOV-NO-QUORUM", self.owner_secret
        )
        self.assertEqual(certified["status"], "REJECTED")
        self.assertEqual(certified["result"]["vote_status"], "REJECTED_NO_QUORUM")
        self.assertFalse(certified["result"]["quorum_met"])
        self.assertEqual(self.government.get_government("GOV-NO-QUORUM")["status"], "REJECTED")

    def test_owner_authentication_is_required_to_propose_a_government(self):
        self._create_elected_parliament()
        with self.assertRaisesRegex(GovernmentError, "Owner authorization failed"):
            self.government.propose_government(
                "GOV-UNAUTHORIZED",
                "PARLIAMENT-GOV",
                "C-A1",
                [{"portfolio": "FINANCE", "member_id": "C-A2"}],
                "UNAUTHORIZED-APPROVAL",
                "not-the-owner-secret-at-all",
            )
        self.assertEqual(self.government.report()["government_count"], 0)



    def test_confidence_ballot_cannot_precede_its_member_token_issuance(self):
        self._create_elected_parliament(issue_tokens=False)
        self._propose_government("GOV-TOKEN-ORDER")
        self.government.open_confidence_vote(
            "GOV-TOKEN-ORDER",
            "2026-01-02T00:00:00Z",
            "2026-01-03T00:00:00Z",
            5000,
            5001,
            self.owner_secret,
        )
        fake_token = "a-late-issued-parliament-token-with-at-least-32-characters"
        token_hash = self.parliament._member_token_hash(
            "PARLIAMENT-GOV",
            fake_token,
        )
        self.engine.record_domain_event(
            "government.confidence_ballot_cast",
            {
                "government_id": "GOV-TOKEN-ORDER",
                "member_id": "C-A1",
                "member_token_hash": token_hash,
                "choice": "FOR",
            },
        )
        token_payload = self.parliament._sign(
            "politics.parliament_member_token_issued",
            {
                "parliament_id": "PARLIAMENT-GOV",
                "member_id": "C-A1",
                "member_token_hash": token_hash,
            },
            self.owner_secret,
        )
        self.engine.record_domain_event(
            "politics.parliament_member_token_issued",
            token_payload,
        )
        with self.assertRaisesRegex(GovernmentError, "valid elected-member credential"):
            self.government.report()


    def test_passed_no_confidence_vote_dismisses_cabinet_and_allows_replacement(self):
        _formed, tokens = self._create_elected_parliament()
        self._propose_government("GOV-INCUMBENT")
        self._pass_confidence_vote("GOV-INCUMBENT", tokens)

        opened = self.government.open_no_confidence_vote(
            "GOV-INCUMBENT",
            "NO-CONFIDENCE-001",
            "2026-01-03T00:00:00Z",
            "2026-01-04T00:00:00Z",
            5000,
            5001,
            self.owner_secret,
        )
        self.assertTrue(opened["opened"])
        for member_id, choice in (
            ("C-A1", "FOR"),
            ("C-A2", "FOR"),
            ("C-B1", "FOR"),
            ("C-B2", "AGAINST"),
        ):
            self.government.cast_no_confidence_vote(
                "GOV-INCUMBENT",
                "NO-CONFIDENCE-001",
                tokens[member_id],
                choice,
            )
        self.engine.advance_time(days=1)
        self.government.close_no_confidence_vote(
            "GOV-INCUMBENT",
            "NO-CONFIDENCE-001",
            self.owner_secret,
        )
        certified = self.government.certify_no_confidence_vote(
            "GOV-INCUMBENT",
            "NO-CONFIDENCE-001",
            self.owner_secret,
        )
        self.assertEqual(certified["status"], "DISMISSED")
        self.assertEqual(certified["result"]["vote_status"], "PASSED")
        self.assertEqual(certified["result"]["votes_for"], 3)
        dismissed = self.government.get_government("GOV-INCUMBENT")
        self.assertEqual(dismissed["status"], "DISMISSED")
        self.assertEqual(len(dismissed["no_confidence_votes"]), 1)
        self.assertEqual(self.government.report()["active_government_count"], 0)

        replacement = self.government.propose_government(
            "GOV-REPLACEMENT",
            "PARLIAMENT-GOV",
            "C-B2",
            [
                {"portfolio": "FINANCE", "member_id": "C-B1"},
                {"portfolio": "JUSTICE", "member_id": "C-A2"},
            ],
            "GOV-REPLACEMENT-APPROVAL",
            self.owner_secret,
        )
        self.assertEqual(replacement["status"], "PROPOSED")
        self.assertEqual(
            self.government.report()["pending_government_count"],
            1,
        )
        replayed = SimulationEngine(self.root, self.database, sandbox=True)
        replay_government = GovernmentSimulator(replayed)
        self.assertEqual(
            replay_government.get_government("GOV-INCUMBENT")["status"],
            "DISMISSED",
        )
        self.assertEqual(
            replay_government.get_government("GOV-REPLACEMENT")["status"],
            "PROPOSED",
        )
        self.assertTrue(replayed.audit()["ok"])

    def test_failed_no_confidence_vote_keeps_cabinet_in_office(self):
        _formed, tokens = self._create_elected_parliament()
        self._propose_government("GOV-RETAINED")
        self._pass_confidence_vote("GOV-RETAINED", tokens)
        self.government.open_no_confidence_vote(
            "GOV-RETAINED",
            "NO-CONFIDENCE-FAILED",
            "2026-01-03T00:00:00Z",
            "2026-01-04T00:00:00Z",
            5000,
            5001,
            self.owner_secret,
        )
        for member_id, choice in (
            ("C-A1", "FOR"),
            ("C-A2", "AGAINST"),
            ("C-B1", "AGAINST"),
            ("C-B2", "ABSTAIN"),
        ):
            self.government.cast_no_confidence_vote(
                "GOV-RETAINED",
                "NO-CONFIDENCE-FAILED",
                tokens[member_id],
                choice,
            )
        self.engine.advance_time(days=1)
        self.government.close_no_confidence_vote(
            "GOV-RETAINED",
            "NO-CONFIDENCE-FAILED",
            self.owner_secret,
        )
        result = self.government.certify_no_confidence_vote(
            "GOV-RETAINED",
            "NO-CONFIDENCE-FAILED",
            self.owner_secret,
        )
        self.assertEqual(result["status"], "ACTIVE")
        self.assertEqual(result["result"]["vote_status"], "REJECTED")
        self.assertEqual(self.government.get_government("GOV-RETAINED")["status"], "ACTIVE")
        self.assertEqual(self.government.report()["active_government_count"], 1)

    def test_no_confidence_vote_requires_an_active_government_and_one_ballot_per_member(self):
        _formed, tokens = self._create_elected_parliament()
        self._propose_government("GOV-NOT-ACTIVE")
        with self.assertRaisesRegex(GovernmentError, "only an ACTIVE government"):
            self.government.open_no_confidence_vote(
                "GOV-NOT-ACTIVE",
                "NO-CONFIDENCE-TOO-EARLY",
                "2026-01-02T00:00:00Z",
                "2026-01-03T00:00:00Z",
                5000,
                5001,
                self.owner_secret,
            )
        self._pass_confidence_vote("GOV-NOT-ACTIVE", tokens)
        self.government.open_no_confidence_vote(
            "GOV-NOT-ACTIVE",
            "NO-CONFIDENCE-DUPLICATE",
            "2026-01-03T00:00:00Z",
            "2026-01-04T00:00:00Z",
            5000,
            5001,
            self.owner_secret,
        )
        self.government.cast_no_confidence_vote(
            "GOV-NOT-ACTIVE",
            "NO-CONFIDENCE-DUPLICATE",
            tokens["C-A1"],
            "AGAINST",
        )
        with self.assertRaisesRegex(GovernmentError, "already voted"):
            self.government.cast_no_confidence_vote(
                "GOV-NOT-ACTIVE",
                "NO-CONFIDENCE-DUPLICATE",
                tokens["C-A1"],
                "FOR",
            )

if __name__ == "__main__":
    unittest.main()
