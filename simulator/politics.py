from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
from fractions import Fraction
from typing import Any

from .economy import EconomyError, EconomySimulator
from .engine import SimulationEngine, parse_datetime
from .store import utc_iso


_IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_OWNER_EVENTS = {
    "politics.party_created",
    "politics.election_created",
    "politics.candidate_registered",
    "politics.voter_token_registered",
    "politics.election_opened",
    "politics.election_closed",
    "politics.election_certified",
}


class PoliticsError(RuntimeError):
    pass


def _identifier(value: Any, label: str) -> str:
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise PoliticsError(f"{label} must contain 1–128 safe characters.")
    return value


def _text(value: Any, label: str, minimum: int = 1, maximum: int = 2000) -> str:
    if not isinstance(value, str):
        raise PoliticsError(f"{label} must be text.")
    value = value.strip()
    if not minimum <= len(value) <= maximum:
        raise PoliticsError(f"{label} must contain {minimum}–{maximum} characters.")
    return value


def _canonical(value: Any) -> str:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False,
    )


class PoliticsSimulator:
    """Sandbox-only political parties, voter tokens and D'Hondt elections."""

    def __init__(self, engine: SimulationEngine):
        if not engine.sandbox:
            raise PoliticsError("Politics currently operates only in the isolated sandbox.")
        self.engine = engine
        self.economy = EconomySimulator(engine, eager_load=False)

    def _verify_owner(self, secret: str) -> None:
        try:
            self.economy._verify_owner_secret(secret)
        except EconomyError as exc:
            raise PoliticsError(str(exc)) from exc

    def _sign(self, event_type: str, payload: dict[str, Any], secret: str) -> dict[str, Any]:
        try:
            signed = dict(payload)
            signed["owner_signature"] = self.economy._sign_owner_payload(
                event_type, signed, secret
            )
            return signed
        except EconomyError as exc:
            raise PoliticsError(str(exc)) from exc

    def _verify_event(self, event_type: str, payload: dict[str, Any]) -> None:
        try:
            self.economy._verify_owner_payload_signature(event_type, payload)
        except EconomyError as exc:
            raise PoliticsError(str(exc)) from exc

    def _credential_key(self) -> bytes:
        try:
            credential = self.economy._read_owner_credential()
        except EconomyError as exc:
            raise PoliticsError(str(exc)) from exc
        return bytes.fromhex(credential["digest"])

    def _voter_hash(self, election_id: str, domain: str, value: str) -> str:
        key = self._credential_key()
        message = (
            f"politics-{domain}-v1\0{self.engine.world_id}\0{election_id}\0{value}"
        ).encode("utf-8")
        return hmac.new(key, message, hashlib.sha256).hexdigest()

    def _load_state(self) -> dict[str, Any]:
        state = {"parties": {}, "elections": {}}
        for event in self.engine.state["domain_events"]:
            event_type = event["event_type"]
            payload = event["payload"]
            if event_type in _OWNER_EVENTS:
                self._verify_event(event_type, payload)

            if event_type == "politics.party_created":
                party = payload.get("party")
                if not isinstance(party, dict):
                    raise PoliticsError("Stored party record is invalid.")
                party_id = _identifier(party.get("party_id"), "party_id")
                if party_id in state["parties"]:
                    raise PoliticsError(f"Party already exists: {party_id}")
                state["parties"][party_id] = {
                    "party_id": party_id,
                    "name": _text(party.get("name"), "party name", 2, 100),
                    "platform": _text(party.get("platform"), "party platform", 12, 4000),
                    "approval_reference": _text(party.get("approval_reference"), "approval_reference"),
                    "created_at": event["occurred_at"],
                }

            elif event_type == "politics.election_created":
                source = payload.get("election")
                if not isinstance(source, dict):
                    raise PoliticsError("Stored election record is invalid.")
                election_id = _identifier(source.get("election_id"), "election_id")
                if election_id in state["elections"]:
                    raise PoliticsError(f"Election already exists: {election_id}")
                seats = source.get("seats")
                threshold = source.get("threshold_bps")
                if type(seats) is not int or not 1 <= seats <= 1000:
                    raise PoliticsError("Election seat count is outside 1–1000.")
                if type(threshold) is not int or not 0 <= threshold <= 10000:
                    raise PoliticsError("Election threshold must be between 0 and 10000 basis points.")
                opening = parse_datetime(source.get("opens_at"))
                closing = parse_datetime(source.get("closes_at"))
                if closing <= opening:
                    raise PoliticsError("Election closing time must be after its opening time.")
                state["elections"][election_id] = {
                    "election_id": election_id,
                    "title": _text(source.get("title"), "election title", 3, 160),
                    "seats": seats,
                    "threshold_bps": threshold,
                    "opens_at": utc_iso(opening),
                    "closes_at": utc_iso(closing),
                    "approval_reference": _text(source.get("approval_reference"), "approval_reference"),
                    "status": "DRAFT",
                    "candidates": {},
                    "voter_reference_hashes": set(),
                    "voter_token_hashes": set(),
                    "eligible_voter_hashes": set(),
                    "candidate_snapshot": [],
                    "ballots": [],
                    "voted_token_hashes": set(),
                    "result": None,
                }

            elif event_type == "politics.candidate_registered":
                election_id = _identifier(payload.get("election_id"), "election_id")
                election = state["elections"].get(election_id)
                if election is None or election["status"] != "DRAFT":
                    raise PoliticsError("Candidates can be registered only before an election opens.")
                source = payload.get("candidate")
                if not isinstance(source, dict):
                    raise PoliticsError("Stored candidate record is invalid.")
                candidate_id = _identifier(source.get("candidate_id"), "candidate_id")
                party_id = _identifier(source.get("party_id"), "party_id")
                party = state["parties"].get(party_id)
                if party is None:
                    raise PoliticsError(f"Unknown political party: {party_id}")
                if candidate_id in election["candidates"]:
                    raise PoliticsError(f"Candidate already registered: {candidate_id}")
                election["candidates"][candidate_id] = {
                    "candidate_id": candidate_id,
                    "party_id": party_id,
                    "party_name": party["name"],
                    "display_name": _text(source.get("display_name"), "candidate display name", 2, 100),
                    "program": _text(source.get("program"), "candidate programme", 12, 4000),
                    "registration_order": len(election["candidates"]),
                }

            elif event_type == "politics.voter_token_registered":
                election_id = _identifier(payload.get("election_id"), "election_id")
                election = state["elections"].get(election_id)
                if election is None or election["status"] != "DRAFT":
                    raise PoliticsError("Voters can be registered only before an election opens.")
                reference_hash = payload.get("voter_reference_hash")
                token_hash = payload.get("voter_token_hash")
                if not isinstance(reference_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", reference_hash):
                    raise PoliticsError("Stored voter identity reference is invalid.")
                if not isinstance(token_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", token_hash):
                    raise PoliticsError("Stored voter token is invalid.")
                if reference_hash in election["voter_reference_hashes"]:
                    raise PoliticsError("A voter reference can receive only one token per election.")
                if token_hash in election["voter_token_hashes"]:
                    raise PoliticsError("Duplicate voter token registration.")
                election["voter_reference_hashes"].add(reference_hash)
                election["voter_token_hashes"].add(token_hash)

            elif event_type == "politics.election_opened":
                election_id = _identifier(payload.get("election_id"), "election_id")
                election = state["elections"].get(election_id)
                if election is None or election["status"] != "DRAFT":
                    raise PoliticsError("Only a DRAFT election can be opened.")
                candidate_ids = payload.get("candidate_ids")
                voter_hashes = payload.get("eligible_voter_hashes")
                if not isinstance(candidate_ids, list) or not candidate_ids:
                    raise PoliticsError("An election requires at least one candidate.")
                if not isinstance(voter_hashes, list) or not voter_hashes:
                    raise PoliticsError("An election requires at least one eligible voter.")
                if candidate_ids != list(election["candidates"]):
                    raise PoliticsError("Election candidate snapshot does not match registrations.")
                if sorted(voter_hashes) != sorted(election["voter_token_hashes"]):
                    raise PoliticsError("Election voter snapshot does not match registrations.")
                if event["occurred_at"] < election["opens_at"] or event["occurred_at"] >= election["closes_at"]:
                    raise PoliticsError("Election opening event is outside the configured voting period.")
                election["candidate_snapshot"] = list(candidate_ids)
                election["eligible_voter_hashes"] = set(voter_hashes)
                election["opened_at"] = event["occurred_at"]
                election["status"] = "OPEN"

            elif event_type == "politics.ballot_cast":
                election_id = _identifier(payload.get("election_id"), "election_id")
                election = state["elections"].get(election_id)
                if election is None or election["status"] != "OPEN":
                    raise PoliticsError("Ballots can be cast only while the election is OPEN.")
                voter_hash = payload.get("voter_token_hash")
                candidate_id = _identifier(payload.get("candidate_id"), "candidate_id")
                if voter_hash not in election["eligible_voter_hashes"]:
                    raise PoliticsError("Voter token is not eligible for this election.")
                if voter_hash in election["voted_token_hashes"]:
                    raise PoliticsError("This voter token has already been used.")
                if candidate_id not in election["candidate_snapshot"]:
                    raise PoliticsError("Candidate is not on this election ballot.")
                if event["occurred_at"] >= election["closes_at"]:
                    raise PoliticsError("The election voting period has ended.")
                election["ballots"].append({
                    "candidate_id": candidate_id,
                    "cast_at": event["occurred_at"],
                    "sequence": len(election["ballots"]),
                })
                election["voted_token_hashes"].add(voter_hash)

            elif event_type == "politics.election_closed":
                election_id = _identifier(payload.get("election_id"), "election_id")
                election = state["elections"].get(election_id)
                if election is None or election["status"] != "OPEN":
                    raise PoliticsError("Only an OPEN election can be closed.")
                if event["occurred_at"] < election["closes_at"]:
                    raise PoliticsError("Election cannot close before its configured closing time.")
                election["closed_at"] = event["occurred_at"]
                election["status"] = "CLOSED"

            elif event_type == "politics.election_certified":
                election_id = _identifier(payload.get("election_id"), "election_id")
                election = state["elections"].get(election_id)
                if election is None or election["status"] != "CLOSED":
                    raise PoliticsError("Only a CLOSED election can be certified.")
                result = payload.get("result")
                if not isinstance(result, dict):
                    raise PoliticsError("Certified election result is invalid.")
                expected = self._calculate_result(election, event["occurred_at"])
                if _canonical(result) != _canonical(expected):
                    raise PoliticsError("Certified election result does not match the recorded ballots.")
                election["result"] = expected
                election["certified_at"] = event["occurred_at"]
                election["status"] = "CERTIFIED"

        return state

    def create_party(
        self, party_id: str, name: str, platform: str,
        approval_reference: str, owner_secret: str,
    ) -> dict[str, Any]:
        self._verify_owner(owner_secret)
        party_id = _identifier(party_id, "party_id")
        name = _text(name, "party name", 2, 100)
        platform = _text(platform, "party platform", 12, 4000)
        approval_reference = _text(approval_reference, "approval_reference")
        if party_id in self._load_state()["parties"]:
            raise PoliticsError(f"Party already exists: {party_id}")
        party = {
            "party_id": party_id, "name": name, "platform": platform,
            "approval_reference": approval_reference,
        }
        payload = self._sign("politics.party_created", {"party": party}, owner_secret)
        event = self.engine.record_domain_event("politics.party_created", payload)
        return {**party, "status": "ACTIVE", "created_at": event.occurred_at, "event_id": event.event_id}

    def create_election(
        self, election_id: str, title: str, seats: int, threshold_bps: int,
        opens_at: str, closes_at: str, approval_reference: str, owner_secret: str,
    ) -> dict[str, Any]:
        self._verify_owner(owner_secret)
        election_id = _identifier(election_id, "election_id")
        title = _text(title, "election title", 3, 160)
        if type(seats) is not int or not 1 <= seats <= 1000:
            raise PoliticsError("Election seat count must be between 1 and 1000.")
        if type(threshold_bps) is not int or not 0 <= threshold_bps <= 10000:
            raise PoliticsError("Election threshold must be between 0 and 10000 basis points.")
        opening = parse_datetime(opens_at)
        closing = parse_datetime(closes_at)
        if opening < self.engine.simulation_time:
            raise PoliticsError("Election opening time cannot be in the past.")
        if closing <= opening:
            raise PoliticsError("Election closing time must be after its opening time.")
        approval_reference = _text(approval_reference, "approval_reference")
        if election_id in self._load_state()["elections"]:
            raise PoliticsError(f"Election already exists: {election_id}")
        election = {
            "election_id": election_id, "title": title, "seats": seats,
            "threshold_bps": threshold_bps,
            "opens_at": utc_iso(opening), "closes_at": utc_iso(closing),
            "approval_reference": approval_reference,
        }
        payload = self._sign("politics.election_created", {"election": election}, owner_secret)
        event = self.engine.record_domain_event("politics.election_created", payload)
        return {**election, "status": "DRAFT", "event_id": event.event_id}

    def register_candidate(
        self, election_id: str, candidate_id: str, party_id: str,
        display_name: str, program: str, owner_secret: str,
    ) -> dict[str, Any]:
        self._verify_owner(owner_secret)
        election_id = _identifier(election_id, "election_id")
        candidate_id = _identifier(candidate_id, "candidate_id")
        party_id = _identifier(party_id, "party_id")
        display_name = _text(display_name, "candidate display name", 2, 100)
        program = _text(program, "candidate programme", 12, 4000)
        state = self._load_state()
        election = state["elections"].get(election_id)
        if election is None or election["status"] != "DRAFT":
            raise PoliticsError("Candidates can be registered only in a DRAFT election.")
        if party_id not in state["parties"]:
            raise PoliticsError(f"Unknown political party: {party_id}")
        if candidate_id in election["candidates"]:
            raise PoliticsError(f"Candidate already registered: {candidate_id}")
        candidate = {
            "candidate_id": candidate_id, "party_id": party_id,
            "display_name": display_name, "program": program,
        }
        payload = self._sign(
            "politics.candidate_registered",
            {"election_id": election_id, "candidate": candidate},
            owner_secret,
        )
        event = self.engine.record_domain_event("politics.candidate_registered", payload)
        return {
            **candidate,
            "registration_order": len(election["candidates"]),
            "event_id": event.event_id,
        }

    def register_voter(
        self, election_id: str, voter_reference: str, owner_secret: str,
    ) -> dict[str, Any]:
        self._verify_owner(owner_secret)
        election_id = _identifier(election_id, "election_id")
        voter_reference = _text(voter_reference, "voter reference", 3, 160)
        election = self._load_state()["elections"].get(election_id)
        if election is None or election["status"] != "DRAFT":
            raise PoliticsError("Voters can be registered only in a DRAFT election.")
        reference_hash = self._voter_hash(election_id, "reference", voter_reference)
        if reference_hash in election["voter_reference_hashes"]:
            raise PoliticsError("This voter reference has already been registered.")
        token = secrets.token_urlsafe(32)
        token_hash = self._voter_hash(election_id, "token", token)
        payload = self._sign(
            "politics.voter_token_registered",
            {
                "election_id": election_id,
                "voter_reference_hash": reference_hash,
                "voter_token_hash": token_hash,
            },
            owner_secret,
        )
        event = self.engine.record_domain_event("politics.voter_token_registered", payload)
        return {
            "registered": True,
            "election_id": election_id,
            "voter_token": token,
            "token_storage": "HMAC hash only",
            "identity_storage": "HMAC hash only",
            "event_id": event.event_id,
            "security_note": "Copy this token now; it cannot be recovered from the event log.",
        }

    def open_election(self, election_id: str, owner_secret: str) -> dict[str, Any]:
        self._verify_owner(owner_secret)
        election_id = _identifier(election_id, "election_id")
        election = self._load_state()["elections"].get(election_id)
        if election is None or election["status"] != "DRAFT":
            raise PoliticsError("Only a DRAFT election can be opened.")
        if self.engine.simulation_time < parse_datetime(election["opens_at"]):
            raise PoliticsError("The scheduled election opening time has not been reached.")
        if self.engine.simulation_time >= parse_datetime(election["closes_at"]):
            raise PoliticsError("Election opening time must be before its closing time.")
        if not election["candidates"]:
            raise PoliticsError("An election requires at least one registered candidate.")
        if not election["voter_token_hashes"]:
            raise PoliticsError("An election requires at least one registered eligible voter.")
        candidate_ids = list(election["candidates"])
        voter_hashes = sorted(election["voter_token_hashes"])
        payload = self._sign(
            "politics.election_opened",
            {
                "election_id": election_id,
                "candidate_ids": candidate_ids,
                "eligible_voter_hashes": voter_hashes,
            },
            owner_secret,
        )
        event = self.engine.record_domain_event("politics.election_opened", payload)
        return {
            "opened": True, "election_id": election_id, "status": "OPEN",
            "candidate_count": len(candidate_ids),
            "eligible_voter_count": len(voter_hashes),
            "opened_at": event.occurred_at,
        }

    def cast_ballot(
        self, election_id: str, voter_token: str, candidate_id: str,
    ) -> dict[str, Any]:
        election_id = _identifier(election_id, "election_id")
        candidate_id = _identifier(candidate_id, "candidate_id")
        election = self._load_state()["elections"].get(election_id)
        if election is None or election["status"] != "OPEN":
            raise PoliticsError("Ballots can be cast only while the election is OPEN.")
        if self.engine.simulation_time >= parse_datetime(election["closes_at"]):
            raise PoliticsError("The election voting period has ended.")
        voter_hash = self._voter_hash(election_id, "token", voter_token)
        if voter_hash not in election["eligible_voter_hashes"]:
            raise PoliticsError("Voter token is invalid or not eligible for this election.")
        if voter_hash in election["voted_token_hashes"]:
            raise PoliticsError("This voter token has already been used.")
        if candidate_id not in election["candidate_snapshot"]:
            raise PoliticsError("Candidate is not on this election ballot.")
        event = self.engine.record_domain_event(
            "politics.ballot_cast",
            {
                "election_id": election_id,
                "voter_token_hash": voter_hash,
                "candidate_id": candidate_id,
            },
        )
        return {
            "accepted": True, "election_id": election_id,
            "ballot_receipt": event.event_id,
            "vote_storage": "pseudonymous token hash; no voter reference is stored in the tally",
        }

    def close_election(self, election_id: str, owner_secret: str) -> dict[str, Any]:
        self._verify_owner(owner_secret)
        election_id = _identifier(election_id, "election_id")
        election = self._load_state()["elections"].get(election_id)
        if election is None or election["status"] != "OPEN":
            raise PoliticsError("Only an OPEN election can be closed.")
        if self.engine.simulation_time < parse_datetime(election["closes_at"]):
            raise PoliticsError("Election cannot close before its configured closing time.")
        payload = self._sign(
            "politics.election_closed", {"election_id": election_id}, owner_secret,
        )
        event = self.engine.record_domain_event("politics.election_closed", payload)
        return {
            "closed": True, "election_id": election_id,
            "status": "CLOSED", "closed_at": event.occurred_at,
        }

    @staticmethod
    def _calculate_result(election: dict[str, Any], certified_at: str) -> dict[str, Any]:
        ballots = election["ballots"]
        total_votes = len(ballots)
        candidate_votes = {candidate_id: 0 for candidate_id in election["candidate_snapshot"]}
        votes_by_party = {
            candidate["party_id"]: 0
            for candidate in election["candidates"].values()
        }
        for ballot in ballots:
            candidate_id = ballot["candidate_id"]
            candidate_votes[candidate_id] += 1
            votes_by_party[election["candidates"][candidate_id]["party_id"]] += 1

        threshold = election["threshold_bps"]
        qualifying = [
            party_id for party_id, votes in votes_by_party.items()
            if votes > 0 and votes * 10000 >= total_votes * threshold
        ]
        seats_by_party = {party_id: 0 for party_id in votes_by_party}
        for _ in range(election["seats"]):
            active = [party_id for party_id in qualifying if votes_by_party[party_id] > 0]
            if not active:
                break
            winner = min(
                active,
                key=lambda party_id: (
                    -Fraction(votes_by_party[party_id], seats_by_party[party_id] + 1),
                    party_id,
                ),
            )
            seats_by_party[winner] += 1

        candidate_results = []
        elected = []
        vacant_seats = 0
        party_names = {
            candidate["party_id"]: candidate["party_name"]
            for candidate in election["candidates"].values()
        }
        for party_id in sorted(votes_by_party):
            candidates = [
                candidate for candidate in election["candidates"].values()
                if candidate["party_id"] == party_id
            ]
            candidates.sort(key=lambda item: (
                -candidate_votes[item["candidate_id"]],
                item["registration_order"],
                item["candidate_id"],
            ))
            party_seats = seats_by_party[party_id]
            winners = candidates[:party_seats]
            elected_for_party = {item["candidate_id"] for item in winners}
            elected.extend(item["candidate_id"] for item in winners)
            vacant_seats += max(0, party_seats - len(candidates))
            for candidate in candidates:
                candidate_results.append({
                    "candidate_id": candidate["candidate_id"],
                    "display_name": candidate["display_name"],
                    "party_id": party_id,
                    "votes": candidate_votes[candidate["candidate_id"]],
                    "elected": candidate["candidate_id"] in elected_for_party,
                })

        electorate = len(election["eligible_voter_hashes"])
        party_results = []
        for party_id in sorted(votes_by_party):
            votes = votes_by_party[party_id]
            party_results.append({
                "party_id": party_id,
                "party_name": party_names[party_id],
                "votes": votes,
                "vote_share_bps": votes * 10000 // total_votes if total_votes else 0,
                "seats": seats_by_party[party_id],
                "qualified": party_id in qualifying,
            })

        return {
            "election_id": election["election_id"],
            "title": election["title"],
            "certified_at": certified_at,
            "seats_available": election["seats"],
            "threshold_bps": threshold,
            "eligible_voters": electorate,
            "ballots_cast": total_votes,
            "valid_votes": total_votes,
            "turnout_bps": total_votes * 10000 // electorate if electorate else 0,
            "votes_by_party": party_results,
            "candidate_results": candidate_results,
            "elected_candidate_ids": elected,
            "vacant_seats": vacant_seats,
            "counting_method": "D'HONDT",
            "tie_break": "lexicographic party_id; candidate registration order",
        }

    def certify_election(self, election_id: str, owner_secret: str) -> dict[str, Any]:
        self._verify_owner(owner_secret)
        election_id = _identifier(election_id, "election_id")
        election = self._load_state()["elections"].get(election_id)
        if election is None or election["status"] != "CLOSED":
            raise PoliticsError("Only a CLOSED election can be certified.")
        result = self._calculate_result(election, utc_iso(self.engine.simulation_time))
        payload = self._sign(
            "politics.election_certified",
            {"election_id": election_id, "result": result},
            owner_secret,
        )
        event = self.engine.record_domain_event("politics.election_certified", payload)
        return {
            "certified": True, "election_id": election_id,
            "status": "CERTIFIED", "result": result, "event_id": event.event_id,
        }

    def get_election_result(self, election_id: str) -> dict[str, Any]:
        election_id = _identifier(election_id, "election_id")
        election = self._load_state()["elections"].get(election_id)
        if election is None:
            raise PoliticsError(f"Unknown election: {election_id}")
        if election["status"] != "CERTIFIED" or election["result"] is None:
            raise PoliticsError("Election results are unavailable until certification.")
        return dict(election["result"])

    def report(self) -> dict[str, Any]:
        state = self._load_state()
        elections = []
        for election in state["elections"].values():
            elections.append({
                "election_id": election["election_id"],
                "title": election["title"],
                "status": election["status"],
                "seats": election["seats"],
                "threshold_bps": election["threshold_bps"],
                "opens_at": election["opens_at"],
                "closes_at": election["closes_at"],
                "candidate_count": len(election["candidates"]),
                "eligible_voter_count": len(election["voter_token_hashes"]),
                "ballots_cast": len(election["ballots"]),
                "result": election["result"],
            })
        return {
            "sandbox": True,
            "official_world_modified": False,
            "party_count": len(state["parties"]),
            "parties": [
                {**party, "status": "ACTIVE"}
                for party in state["parties"].values()
            ],
            "election_count": len(elections),
            "elections": elections,
            "voter_tokens_stored_in_plaintext": False,
            "voter_identity_references_stored_in_plaintext": False,
        }
