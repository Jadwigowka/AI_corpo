from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from simulator.economy import EconomySimulator
from simulator.engine import SimulationEngine
from simulator.legislation import LegislationError, LegislationSimulator
from simulator.parliament import ParliamentSimulator
from simulator.politics import PoliticsSimulator


class LegislationSimulatorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "core").mkdir()
        (self.root / "core/WORLD_CONFIG.json").write_text(json.dumps({
            "world_id": "AI-SOCIETY-LEGISLATION-TEST",
            "name": "Legislation Test World",
            "runtime_status": "STOPPED",
            "simulation_time": "2026-01-01T00:00:00Z",
        }), encoding="utf-8")
        self.database = self.root / "sandbox/legislation.sqlite3"
        self.engine = SimulationEngine(self.root, self.database, sandbox=True)
        self.owner_secret = "legislation-test-owner-secret-with-adequate-length"
        EconomySimulator(self.engine).configure_owner_auth(
            self.owner_secret, self.owner_secret
        )
        self.politics = PoliticsSimulator(self.engine)
        self.parliament = ParliamentSimulator(self.engine)
        self.legislation = LegislationSimulator(self.engine)

    def tearDown(self):
        self.temp.cleanup()

    def _create_bill(self, bill_id="BILL-001", choice="FOR"):
        self.politics.create_party(
            "PARTY-001",
            "Civic Group",
            "A political platform for reliable public services and transparent budgets.",
            "PARTY-APPROVAL-001",
            self.owner_secret,
        )
        self.politics.create_election(
            "ELECTION-001",
            "Sandbox parliamentary election",
            1,
            0,
            "2026-01-01T00:00:00Z",
            "2026-01-02T00:00:00Z",
            "ELECTION-APPROVAL-001",
            self.owner_secret,
        )
        self.politics.register_candidate(
            "ELECTION-001",
            "CANDIDATE-001",
            "PARTY-001",
            "Elected Member",
            "A candidate programme for transparent public budgets and accountable services.",
            self.owner_secret,
        )
        voter_token = self.politics.register_voter(
            "ELECTION-001",
            "LEGISLATION-TEST-VOTER",
            self.owner_secret,
        )["voter_token"]
        self.politics.open_election("ELECTION-001", self.owner_secret)
        self.politics.cast_ballot("ELECTION-001", voter_token, "CANDIDATE-001")
        self.engine.advance_time(days=1)
        self.politics.close_election("ELECTION-001", self.owner_secret)
        election_result = self.politics.certify_election(
            "ELECTION-001", self.owner_secret
        )["result"]

        self.parliament.create_parliament(
            "PARLIAMENT-001",
            "ELECTION-001",
            "2026-01-02T00:00:00Z",
            "2026-01-10T00:00:00Z",
            self.owner_secret,
        )
        member_token = self.parliament.register_member_token(
            "PARLIAMENT-001",
            "CANDIDATE-001",
            self.owner_secret,
        )["member_token"]
        self.parliament.introduce_bill(
            "PARLIAMENT-001",
            bill_id,
            "Public service transparency act",
            "This act establishes reporting rules for public services, transparent procurement records, delivery verification and audit access within the simulated state.",
            "PUBLIC_ADMINISTRATION",
            member_token,
        )
        self.parliament.open_bill_vote(
            bill_id,
            "2026-01-02T00:00:00Z",
            "2026-01-03T00:00:00Z",
            10000,
            5000,
            self.owner_secret,
        )
        self.parliament.cast_bill_vote(bill_id, member_token, choice)
        self.engine.advance_time(days=1)
        self.parliament.close_bill_vote(bill_id, self.owner_secret)
        vote_result = self.parliament.certify_bill_vote(
            bill_id, self.owner_secret
        )["result"]
        return vote_result

    def test_only_certified_passed_bill_can_be_promulgated_and_become_active_on_effective_date(self):
        vote_result = self._create_bill()
        self.assertEqual(vote_result["bill_status"], "PASSED")
        bill = self.parliament.get_bill("BILL-001")
        certification_event_id = bill["vote"]["certification_event_id"]

        promulgated = self.legislation.promulgate_bill(
            "BILL-001",
            "LAW-001",
            "PUBLIC_ADMINISTRATION",
            "GAZETTE-2026-001",
            "2026-01-04T00:00:00Z",
            self.owner_secret,
        )
        self.assertEqual(promulgated["status"], "SCHEDULED")
        self.assertEqual(promulgated["bill_vote_event_id"], certification_event_id)
        self.assertEqual(promulgated["title"], bill["title"])
        self.assertEqual(promulgated["text"], bill["text"])
        self.assertFalse(promulgated["law_changes_automatic_policy"])

        scheduled = self.legislation.get_law("LAW-001")
        self.assertEqual(scheduled["status"], "SCHEDULED")
        report = self.legislation.report()
        self.assertEqual(report["law_count"], 1)
        self.assertEqual(report["scheduled_law_count"], 1)
        self.assertEqual(report["active_law_count"], 0)
        self.assertFalse(report["legal_effects_automatically_applied"])

        self.engine.advance_time(days=1)
        active = self.legislation.get_law("LAW-001")
        self.assertEqual(active["status"], "ACTIVE")

        replayed = SimulationEngine(self.root, self.database, sandbox=True)
        replay_laws = LegislationSimulator(replayed)
        self.assertEqual(replay_laws.get_law("LAW-001")["status"], "ACTIVE")
        self.assertTrue(replayed.audit()["ok"])

    def test_rejected_bill_cannot_be_promulgated(self):
        vote_result = self._create_bill(choice="AGAINST")
        self.assertEqual(vote_result["bill_status"], "REJECTED")
        with self.assertRaisesRegex(LegislationError, "certified PASSED"):
            self.legislation.promulgate_bill(
                "BILL-001",
                "LAW-REJECTED-001",
                "PUBLIC_ADMINISTRATION",
                "GAZETTE-REJECTED-001",
                "2026-01-04T00:00:00Z",
                self.owner_secret,
            )
        self.assertEqual(self.legislation.report()["law_count"], 0)

    def test_promulgation_requires_owner_authorization_and_rejects_past_effective_date(self):
        self._create_bill()
        with self.assertRaisesRegex(LegislationError, "Owner authorization failed"):
            self.legislation.promulgate_bill(
                "BILL-001",
                "LAW-UNAUTHORIZED",
                "PUBLIC_ADMINISTRATION",
                "GAZETTE-UNAUTHORIZED",
                "2026-01-04T00:00:00Z",
                "not-the-owner-secret-at-all",
            )
        with self.assertRaisesRegex(LegislationError, "cannot be in the past"):
            self.legislation.promulgate_bill(
                "BILL-001",
                "LAW-PAST",
                "PUBLIC_ADMINISTRATION",
                "GAZETTE-PAST",
                "2026-01-02T00:00:00Z",
                self.owner_secret,
            )
        self.assertEqual(self.legislation.report()["law_count"], 0)

    def test_bill_and_law_ids_cannot_be_promulgated_twice(self):
        self._create_bill()
        self.legislation.promulgate_bill(
            "BILL-001",
            "LAW-001",
            "PUBLIC_ADMINISTRATION",
            "GAZETTE-2026-001",
            "2026-01-03T00:00:00Z",
            self.owner_secret,
        )
        with self.assertRaisesRegex(LegislationError, "already exists"):
            self.legislation.promulgate_bill(
                "BILL-001",
                "LAW-001",
                "PUBLIC_ADMINISTRATION",
                "GAZETTE-2026-002",
                "2026-01-04T00:00:00Z",
                self.owner_secret,
            )
        with self.assertRaisesRegex(LegislationError, "already promulgated"):
            self.legislation.promulgate_bill(
                "BILL-001",
                "LAW-002",
                "PUBLIC_ADMINISTRATION",
                "GAZETTE-2026-003",
                "2026-01-04T00:00:00Z",
                self.owner_secret,
            )

    def test_owner_can_repeal_a_scheduled_or_active_law_once(self):
        self._create_bill()
        self.legislation.promulgate_bill(
            "BILL-001",
            "LAW-001",
            "PUBLIC_ADMINISTRATION",
            "GAZETTE-2026-001",
            "2026-01-04T00:00:00Z",
            self.owner_secret,
        )
        repeal = self.legislation.repeal_law(
            "LAW-001",
            "The sandbox policy was withdrawn after review.",
            "REPEAL-APPROVAL-001",
            self.owner_secret,
        )
        self.assertTrue(repeal["repealed"])
        self.assertEqual(self.legislation.get_law("LAW-001")["status"], "REPEALED")
        with self.assertRaisesRegex(LegislationError, "already repealed"):
            self.legislation.repeal_law(
                "LAW-001",
                "Attempt to repeal the same act twice.",
                "REPEAL-APPROVAL-002",
                self.owner_secret,
            )

    def test_legal_act_cannot_be_promulgated_from_an_unknown_or_unpassed_bill(self):
        with self.assertRaisesRegex(LegislationError, "Unknown bill"):
            self.legislation.promulgate_bill(
                "UNKNOWN-BILL",
                "LAW-UNKNOWN",
                "OTHER",
                "GAZETTE-UNKNOWN",
                "2026-01-02T00:00:00Z",
                self.owner_secret,
            )


if __name__ == "__main__":
    unittest.main()
