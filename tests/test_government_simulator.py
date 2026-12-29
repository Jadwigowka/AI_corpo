from __future__ import annotations

import json
import tempfile
from datetime import timedelta
import unittest
from pathlib import Path

from simulator.economy import EconomySimulator
from simulator.engine import SimulationEngine, SimulationError
from simulator.government import GovernmentError, GovernmentSimulator
from simulator.government_execution import GovernmentExecutionError, GovernmentExecutionSimulator
from simulator.legislation import LegislationSimulator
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


    def _create_active_public_administration_law(self, tokens, law_id="LAW-MINISTRY-ADMIN"):
        self.parliament.introduce_bill(
            "PARLIAMENT-GOV",
            f"BILL-{law_id}",
            "Public administration mandate act",
            "This act establishes lawful responsibilities for ministerial administration, "
            "transparent directives, documented service targets, public reporting and review.",
            "PUBLIC_ADMINISTRATION",
            tokens["C-A1"],
        )
        opening = self.engine.simulation_time
        closing = opening + timedelta(hours=1)
        self.parliament.open_bill_vote(
            f"BILL-{law_id}",
            opening.isoformat(),
            closing.isoformat(),
            10000,
            5000,
            self.owner_secret,
        )
        for member_id in tokens:
            self.parliament.cast_bill_vote(
                f"BILL-{law_id}",
                tokens[member_id],
                "FOR",
            )
        self.engine.advance_time(hours=2)
        self.parliament.close_bill_vote(
            f"BILL-{law_id}",
            self.owner_secret,
        )
        result = self.parliament.certify_bill_vote(
            f"BILL-{law_id}",
            self.owner_secret,
        )
        self.assertEqual(result["status"], "PASSED")
        law = LegislationSimulator(self.engine).promulgate_bill(
            f"BILL-{law_id}",
            law_id,
            "PUBLIC_ADMINISTRATION",
            f"GAZETTE-{law_id}",
            self.engine.simulation_time.isoformat(),
            self.owner_secret,
        )
        self.assertEqual(law["status"], "ACTIVE")
        return law

    def _activate_government_at_current_time(self, tokens, government_id="GOV-MINISTRY-001"):
        proposal = self.government.propose_government(
            government_id,
            "PARLIAMENT-GOV",
            "C-A1",
            [
                {"portfolio": "FINANCE", "member_id": "C-A2"},
                {"portfolio": "JUSTICE", "member_id": "C-B1"},
            ],
            f"{government_id}-APPROVAL",
            self.owner_secret,
        )
        opening = self.engine.simulation_time
        closing = opening + timedelta(days=1)
        self.government.open_confidence_vote(
            government_id,
            opening.isoformat(),
            closing.isoformat(),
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
                government_id,
                tokens[member_id],
                choice,
            )
        self.engine.advance_time(days=1)
        self.government.close_confidence_vote(government_id, self.owner_secret)
        certified = self.government.certify_confidence_vote(
            government_id, self.owner_secret
        )
        self.assertEqual(certified["status"], "ACTIVE")
        return proposal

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


    def test_ministry_registry_is_derived_from_active_elected_cabinet(self):
        formed, tokens = self._create_elected_parliament()
        self._activate_government_at_current_time(tokens)
        result = self.government.get_ministries("GOV-MINISTRY-001")
        self.assertEqual(result["ministry_count"], 3)
        by_portfolio = {
            item["portfolio"]: item for item in result["ministries"]
        }
        self.assertEqual(by_portfolio["PRIME_MINISTER"]["minister_id"], "C-A1")
        self.assertEqual(by_portfolio["FINANCE"]["minister_id"], "C-A2")
        self.assertEqual(by_portfolio["JUSTICE"]["minister_id"], "C-B1")
        self.assertIn("no independent payment authority", by_portfolio["FINANCE"]["mandate"])
        self.assertFalse(result["official_world_modified"])

    def test_ministerial_directive_requires_assigned_minister_and_active_law(self):
        _formed, tokens = self._create_elected_parliament()
        self._create_active_public_administration_law(tokens)
        self._activate_government_at_current_time(tokens)

        with self.assertRaisesRegex(GovernmentError, "assigned to this portfolio"):
            self.government.propose_ministry_directive(
                "GOV-MINISTRY-001",
                "FINANCE",
                "DIRECTIVE-WRONG-MINISTER",
                "Quarterly public budget review",
                "Prepare a quarterly report of approved budgets and explain variances against the enacted legal and budget framework.",
                "Government treasury",
                "LAW-MINISTRY-ADMIN",
                "FINANCE-REQUEST-001",
                tokens["C-B1"],
            )

        with self.assertRaisesRegex(GovernmentError, "ACTIVE promulgated legal basis"):
            self.government.propose_ministry_directive(
                "GOV-MINISTRY-001",
                "FINANCE",
                "DIRECTIVE-NO-LAW",
                "Quarterly public budget review",
                "Prepare a quarterly report of approved budgets and explain variances against the enacted legal and budget framework.",
                "Government treasury",
                "LAW-NOT-ACTIVE",
                "FINANCE-REQUEST-002",
                tokens["C-A2"],
            )

        directive = self.government.propose_ministry_directive(
            "GOV-MINISTRY-001",
            "FINANCE",
            "DIRECTIVE-FINANCE-001",
            "Quarterly public budget review",
            "Prepare a quarterly report of approved budgets and explain variances against the enacted legal and budget framework.",
            "Government treasury",
            "LAW-MINISTRY-ADMIN",
            "FINANCE-REQUEST-003",
            tokens["C-A2"],
        )
        self.assertEqual(directive["status"], "PROPOSED")
        self.assertTrue(directive["owner_approval_required"])
        self.assertFalse(directive["agent_assignment_created"])
        self.assertFalse(directive["financial_operation_created"])

    def test_owner_approval_is_required_and_only_approved_directive_enters_assignment_queue(self):
        _formed, tokens = self._create_elected_parliament()
        self._create_active_public_administration_law(tokens)
        self._activate_government_at_current_time(tokens)
        directive = self.government.propose_ministry_directive(
            "GOV-MINISTRY-001",
            "FINANCE",
            "DIRECTIVE-FINANCE-APPROVAL",
            "Quarterly public budget review",
            "Prepare a quarterly report of approved budgets and explain variances against the enacted legal and budget framework.",
            "Government treasury",
            "LAW-MINISTRY-ADMIN",
            "FINANCE-REQUEST-004",
            tokens["C-A2"],
        )
        with self.assertRaisesRegex(GovernmentError, "Owner authorization failed"):
            self.government.approve_ministry_directive(
                directive["directive_id"],
                "OWNER-MINISTRY-APPROVAL",
                "wrong-owner-secret-with-enough-characters",
            )
        approved = self.government.approve_ministry_directive(
            directive["directive_id"],
            "OWNER-MINISTRY-APPROVAL",
            self.owner_secret,
        )
        self.assertEqual(approved["status"], "APPROVED_AWAITING_AGENT_ASSIGNMENT")
        self.assertFalse(approved["agent_assignment_created"])
        read_back = self.government.get_ministry_directive(directive["directive_id"])
        self.assertEqual(read_back["status"], "APPROVED_AWAITING_AGENT_ASSIGNMENT")
        report = self.government.report()
        self.assertEqual(report["ministry_directive_count"], 1)
        self.assertEqual(report["pending_ministry_directive_count"], 1)
        self.assertNotIn(self.owner_secret, json.dumps(report))
        replayed = SimulationEngine(self.root, self.database, sandbox=True)
        replay_government = GovernmentSimulator(replayed)
        self.assertEqual(
            replay_government.get_ministry_directive(directive["directive_id"]),
            read_back,
        )
        self.assertTrue(replayed.audit()["ok"])

    def test_rejected_ministry_directive_is_not_assignable(self):
        _formed, tokens = self._create_elected_parliament()
        self._create_active_public_administration_law(tokens)
        self._activate_government_at_current_time(tokens)
        directive = self.government.propose_ministry_directive(
            "GOV-MINISTRY-001",
            "JUSTICE",
            "DIRECTIVE-JUSTICE-REJECTED",
            "Court service performance review",
            "Prepare a documented review of service access, court backlog statistics and compliance with the active public administration act.",
            "Justice administration",
            "LAW-MINISTRY-ADMIN",
            "JUSTICE-REQUEST-001",
            tokens["C-B1"],
        )
        rejected = self.government.reject_ministry_directive(
            directive["directive_id"],
            "The proposal duplicates an existing approved reporting activity.",
            self.owner_secret,
        )
        self.assertEqual(rejected["status"], "REJECTED")
        self.assertEqual(
            self.government.get_ministry_directive(directive["directive_id"])["status"],
            "REJECTED",
        )


    def test_repealed_law_cannot_be_used_to_approve_a_pending_ministry_directive(self):
        _formed, tokens = self._create_elected_parliament()
        self._create_active_public_administration_law(tokens)
        self._activate_government_at_current_time(tokens)
        directive = self.government.propose_ministry_directive(
            "GOV-MINISTRY-001",
            "FINANCE",
            "DIRECTIVE-REPEALED-LAW",
            "Quarterly public budget review",
            "Prepare a quarterly report of approved budgets and explain variances against the enacted legal and budget framework.",
            "Government treasury",
            "LAW-MINISTRY-ADMIN",
            "FINANCE-REQUEST-REPEALED",
            tokens["C-A2"],
        )
        LegislationSimulator(self.engine).repeal_law(
            "LAW-MINISTRY-ADMIN",
            "The act is withdrawn before the ministry directive receives approval.",
            "REPEAL-MINISTRY-DIRECTIVE-001",
            self.owner_secret,
        )
        with self.assertRaisesRegex(GovernmentError, "ACTIVE promulgated legal basis"):
            self.government.approve_ministry_directive(
                directive["directive_id"],
                "OWNER-MINISTRY-APPROVAL-REPEALED",
                self.owner_secret,
            )
        self.assertEqual(
            self.government.get_ministry_directive(directive["directive_id"])["status"],
            "PROPOSED",
        )

    def test_cabinet_dismissal_suspends_unexecuted_ministry_directives(self):
        _formed, tokens = self._create_elected_parliament()
        self._create_active_public_administration_law(tokens)
        self._activate_government_at_current_time(tokens)
        directive = self.government.propose_ministry_directive(
            "GOV-MINISTRY-001",
            "JUSTICE",
            "DIRECTIVE-SUSPENDED-ON-DISMISSAL",
            "Court service performance review",
            "Prepare a documented review of service access, court backlog statistics and compliance with the active public administration act.",
            "Justice administration",
            "LAW-MINISTRY-ADMIN",
            "JUSTICE-REQUEST-SUSPENSION",
            tokens["C-B1"],
        )
        opening = self.engine.simulation_time
        closing = opening + timedelta(days=1)
        self.government.open_no_confidence_vote(
            "GOV-MINISTRY-001",
            "NO-CONFIDENCE-MINISTRY-001",
            opening.isoformat(),
            closing.isoformat(),
            5000,
            5001,
            self.owner_secret,
        )
        for member_id, choice in (
            ("C-A1", "FOR"),
            ("C-A2", "FOR"),
            ("C-B1", "FOR"),
            ("C-B2", "AGAINST"),
        ):
            self.government.cast_no_confidence_vote(
                "GOV-MINISTRY-001",
                "NO-CONFIDENCE-MINISTRY-001",
                tokens[member_id],
                choice,
            )
        self.engine.advance_time(days=1)
        self.government.close_no_confidence_vote(
            "GOV-MINISTRY-001",
            "NO-CONFIDENCE-MINISTRY-001",
            self.owner_secret,
        )
        self.government.certify_no_confidence_vote(
            "GOV-MINISTRY-001",
            "NO-CONFIDENCE-MINISTRY-001",
            self.owner_secret,
        )
        self.assertEqual(
            self.government.get_ministry_directive(directive["directive_id"])["status"],
            "SUSPENDED_GOVERNMENT_DISMISSED",
        )
        replayed = SimulationEngine(self.root, self.database, sandbox=True)
        replay_government = GovernmentSimulator(replayed)
        self.assertEqual(
            replay_government.get_ministry_directive(directive["directive_id"])["status"],
            "SUSPENDED_GOVERNMENT_DISMISSED",
        )
        self.assertTrue(replayed.audit()["ok"])

    def test_approved_directive_creates_idempotent_company_work_item_and_assigns_active_employee(self):
        _formed, tokens = self._create_elected_parliament()
        self._create_active_public_administration_law(tokens)
        self._activate_government_at_current_time(tokens)
        directive = self.government.propose_ministry_directive(
            "GOV-MINISTRY-001",
            "FINANCE",
            "DIRECTIVE-EXECUTION-001",
            "Quarterly public budget review",
            "Prepare a quarterly report of approved budgets and explain variances against the enacted legal and budget framework.",
            "Government treasury",
            "LAW-MINISTRY-ADMIN",
            "FINANCE-REQUEST-EXECUTION-001",
            tokens["C-A2"],
        )
        execution = GovernmentExecutionSimulator(self.engine)
        with self.assertRaisesRegex(GovernmentExecutionError, "owner-approved"):
            execution.execute_directive(
                directive["directive_id"],
                "EXECUTION-ORG",
                "Finance",
                self.owner_secret,
            )

        approved = self.government.approve_ministry_directive(
            directive["directive_id"],
            "OWNER-APPROVAL-EXECUTION-001",
            self.owner_secret,
        )
        self.assertEqual(approved["status"], "APPROVED_AWAITING_AGENT_ASSIGNMENT")

        self.engine.create_entity("org-EXECUTION-ORG", "organization", {
            "organization_id": "EXECUTION-ORG",
            "name": "Execution Company",
            "type": "CORPORATION",
            "status": "EXISTING",
            "agents_enabled": "true",
        }, status="EXISTING")
        self.engine.create_entity("agent-EXEC-AGENT-001", "person", {
            "agent_id": "EXEC-AGENT-001",
            "runtime_status": "verified",
        }, status="REGISTERED")
        self.engine.create_entity("employment-EXECUTION-ORG-EXEC-AGENT-001", "employment", {
            "employee_id": "EXEC-AGENT-001",
            "employment_status": "active_working_assignment",
            "department": "Finance",
            "role": "Financial Analyst",
        }, status="active_working_assignment")

        with self.assertRaisesRegex(SimulationError, "does not match"):
            execution.companies.create_work_item(
                "EXECUTION-ORG",
                "Forged source reference",
                "This should not create a government work item.",
                "Finance",
                created_by="OWNER",
                work_item_id="gov-work-forged",
                source_reference={
                    "source_type": "GOVERNMENT_DIRECTIVE",
                    "source_id": directive["directive_id"],
                    "source_event_id": "FORGED-APPROVAL-EVENT",
                    "legal_basis_id": "LAW-MINISTRY-ADMIN",
                },
                owner_secret=self.owner_secret,
            )

        created = execution.execute_directive(
            directive["directive_id"],
            "EXECUTION-ORG",
            "Finance",
            self.owner_secret,
            priority="HIGH",
        )
        self.assertTrue(created["work_item_created"])
        self.assertEqual(created["execution_status"], "AWAITING_ASSIGNMENT")
        work_item_id = created["work_item_id"]
        work_item = execution.companies._get_work_item(work_item_id)
        self.assertEqual(
            work_item["source_reference"]["source_id"],
            directive["directive_id"],
        )
        self.assertEqual(
            work_item["source_reference"]["source_event_id"],
            approved["event_id"],
        )
        self.assertIn("LAW-MINISTRY-ADMIN", work_item["description"])

        retried = execution.execute_directive(
            directive["directive_id"],
            "EXECUTION-ORG",
            "Finance",
            self.owner_secret,
            priority="HIGH",
        )
        self.assertFalse(retried["work_item_created"])
        self.assertEqual(retried["work_item_id"], work_item_id)
        self.assertEqual(len(execution._linked_items(directive["directive_id"])), 1)

        with self.assertRaisesRegex(SimulationError, "Owner authorization secret is required"):
            execution.companies.assign_work_item(
                work_item_id,
                "EXEC-AGENT-001",
                actor_id="OWNER",
            )
        assigned = execution.assign_directive(
            directive["directive_id"],
            "EXEC-AGENT-001",
            self.owner_secret,
        )
        self.assertEqual(assigned["execution_status"], "ASSIGNED")
        self.assertEqual(assigned["assignee_id"], "EXEC-AGENT-001")
        self.assertTrue(assigned["agent_assignment_created"])
        government_view = self.government.get_ministry_directive(
            directive["directive_id"]
        )
        self.assertEqual(government_view["execution_status"], "ASSIGNED")
        self.assertEqual(government_view["execution_work_item_id"], work_item_id)
        self.assertTrue(government_view["agent_assignment_created"])
        government_report = self.government.report()
        self.assertEqual(government_report["pending_ministry_directive_count"], 0)
        with self.assertRaisesRegex(GovernmentExecutionError, "not registered as an employee"):
            execution.assign_directive(
                directive["directive_id"],
                "NOT-AN-EMPLOYEE",
                self.owner_secret,
            )

        report = execution.report()
        self.assertEqual(report["execution_work_item_count"], 1)
        self.assertEqual(report["execution_status_counts"]["ASSIGNED"], 1)
        self.assertFalse(report["agents_launched"])
        self.assertEqual(report["llm_calls"], 0)
        self.assertFalse(report["financial_operations_created"])

        replayed = SimulationEngine(self.root, self.database, sandbox=True)
        replay_execution = GovernmentExecutionSimulator(replayed)
        self.assertEqual(
            replay_execution.get_directive_execution(directive["directive_id"])["execution_status"],
            "ASSIGNED",
        )
        self.assertTrue(replayed.audit()["ok"])

    def test_repealed_legal_basis_blocks_directive_execution(self):
        _formed, tokens = self._create_elected_parliament()
        self._create_active_public_administration_law(tokens)
        self._activate_government_at_current_time(tokens)
        directive = self.government.propose_ministry_directive(
            "GOV-MINISTRY-001",
            "FINANCE",
            "DIRECTIVE-EXECUTION-REPEALED",
            "Quarterly public budget review",
            "Prepare a quarterly report of approved budgets and explain variances against the enacted legal and budget framework.",
            "Government treasury",
            "LAW-MINISTRY-ADMIN",
            "FINANCE-REQUEST-EXECUTION-REPEALED",
            tokens["C-A2"],
        )
        self.government.approve_ministry_directive(
            directive["directive_id"],
            "OWNER-APPROVAL-EXECUTION-REPEALED",
            self.owner_secret,
        )
        LegislationSimulator(self.engine).repeal_law(
            "LAW-MINISTRY-ADMIN",
            "The legal basis was withdrawn before operational dispatch.",
            "REPEAL-BEFORE-DIRECTIVE-EXECUTION",
            self.owner_secret,
        )
        with self.assertRaisesRegex(GovernmentExecutionError, "no longer active"):
            GovernmentExecutionSimulator(self.engine).execute_directive(
                directive["directive_id"],
                "EXECUTION-ORG",
                "Finance",
                self.owner_secret,
            )

if __name__ == "__main__":
    unittest.main()
