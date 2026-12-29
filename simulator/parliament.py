from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
from typing import Any

from .economy import EconomyError, EconomySimulator
from .engine import SimulationEngine, parse_datetime
from .politics import PoliticsError, PoliticsSimulator
from .store import utc_iso


_IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_OWNER_EVENTS = {
    "politics.parliament_created",
    "politics.parliament_member_token_issued",
    "politics.bill_vote_opened",
    "politics.bill_vote_closed",
    "politics.bill_vote_certified",
}


class ParliamentError(RuntimeError):
    pass


def _identifier(value: Any, label: str) -> str:
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise ParliamentError(f"{label} must contain 1–128 safe characters.")
    return value


def _text(value: Any, label: str, minimum: int = 1, maximum: int = 12000) -> str:
    if not isinstance(value, str):
        raise ParliamentError(f"{label} must be text.")
    value = value.strip()
    if not minimum <= len(value) <= maximum:
        raise ParliamentError(f"{label} must contain {minimum}–{maximum} characters.")
    return value


def _canonical(value: Any) -> str:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False,
    )


class ParliamentSimulator:
    """Sandbox-only parliament formation, member credentials and bill voting."""

    def __init__(self, engine: SimulationEngine):
        if not engine.sandbox:
            raise ParliamentError("Parliament operates only in the isolated sandbox.")
        self.engine = engine
        self.economy = EconomySimulator(engine, eager_load=False)
        self.politics = PoliticsSimulator(engine)

    def _verify_owner(self, secret: str) -> None:
        try:
            self.economy._verify_owner_secret(secret)
        except EconomyError as exc:
            raise ParliamentError(str(exc)) from exc

    def _sign(self, event_type: str, payload: dict[str, Any], secret: str) -> dict[str, Any]:
        try:
            signed = dict(payload)
            signed["owner_signature"] = self.economy._sign_owner_payload(
                event_type, signed, secret
            )
            return signed
        except EconomyError as exc:
            raise ParliamentError(str(exc)) from exc

    def _verify_event(self, event_type: str, payload: dict[str, Any]) -> None:
        try:
            self.economy._verify_owner_payload_signature(event_type, payload)
        except EconomyError as exc:
            raise ParliamentError(str(exc)) from exc

    def _credential_key(self) -> bytes:
        try:
            credential = self.economy._read_owner_credential()
        except EconomyError as exc:
            raise ParliamentError(str(exc)) from exc
        return bytes.fromhex(credential["digest"])

    def _member_token_hash(self, parliament_id: str, token: str) -> str:
        if not isinstance(token, str) or len(token) < 32:
            raise ParliamentError("Member token is invalid.")
        message = (
            f"parliament-member-token-v1\0{self.engine.world_id}\0"
            f"{parliament_id}\0{token}"
        ).encode("utf-8")
        return hmac.new(self._credential_key(), message, hashlib.sha256).hexdigest()

    def _load_state(self) -> dict[str, Any]:
        state = {"parliaments": {}, "bills": {}}
        for event in self.engine.state["domain_events"]:
            event_type = event["event_type"]
            payload = event["payload"]
            if event_type in _OWNER_EVENTS:
                self._verify_event(event_type, payload)

            if event_type == "politics.parliament_created":
                source = payload.get("parliament")
                if not isinstance(source, dict):
                    raise ParliamentError("Stored parliament record is invalid.")
                parliament_id = _identifier(source.get("parliament_id"), "parliament_id")
                if parliament_id in state["parliaments"]:
                    raise ParliamentError(f"Parliament already exists: {parliament_id}")
                election_id = _identifier(source.get("election_id"), "election_id")
                election_result = self.politics.get_election_result(election_id)
                election_state = self.politics._load_state()["elections"][election_id]
                expected_members = []
                for index, candidate_id in enumerate(election_result["elected_candidate_ids"], start=1):
                    candidate = election_state["candidates"][candidate_id]
                    expected_members.append({
                        "member_id": candidate_id,
                        "display_name": candidate["display_name"],
                        "party_id": candidate["party_id"],
                        "party_name": candidate["party_name"],
                        "seat_number": index,
                    })
                if source.get("members") != expected_members:
                    raise ParliamentError("Parliament member list does not match the certified election result.")
                total_seats = source.get("total_seats")
                if total_seats != election_result["seats_available"]:
                    raise ParliamentError("Parliament seat count does not match the certified election.")
                term_start = parse_datetime(source.get("term_start"))
                term_end = parse_datetime(source.get("term_end"))
                if term_start.isoformat() < parse_datetime(event["occurred_at"]).isoformat():
                    raise ParliamentError("Parliament term cannot start before its formation event.")
                if term_end <= term_start:
                    raise ParliamentError("Parliament term end must be after its start.")
                if not expected_members:
                    raise ParliamentError("A parliament cannot be formed without elected members.")
                if any(
                    existing["election_id"] == election_id
                    for existing in state["parliaments"].values()
                ):
                    raise ParliamentError("This certified election already formed a parliament.")
                state["parliaments"][parliament_id] = {
                    "parliament_id": parliament_id,
                    "election_id": election_id,
                    "term_start": utc_iso(term_start),
                    "term_end": utc_iso(term_end),
                    "total_seats": total_seats,
                    "vacant_seats": total_seats - len(expected_members),
                    "members": {member["member_id"]: member for member in expected_members},
                    "member_token_hashes": {},
                    "status": "FORMED",
                    "created_at": event["occurred_at"],
                }

            elif event_type == "politics.parliament_member_token_issued":
                parliament_id = _identifier(payload.get("parliament_id"), "parliament_id")
                parliament = state["parliaments"].get(parliament_id)
                if parliament is None:
                    raise ParliamentError("Member credential references an unknown parliament.")
                member_id = _identifier(payload.get("member_id"), "member_id")
                token_hash = payload.get("member_token_hash")
                if member_id not in parliament["members"]:
                    raise ParliamentError("Only an elected member can receive a parliament token.")
                self._require_active_term(parliament, event["occurred_at"])
                if member_id in parliament["member_token_hashes"].values():
                    raise ParliamentError("This member already has a parliament token.")
                if not isinstance(token_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", token_hash):
                    raise ParliamentError("Stored parliament member token hash is invalid.")
                if token_hash in parliament["member_token_hashes"]:
                    raise ParliamentError("Duplicate parliament member token.")
                parliament["member_token_hashes"][token_hash] = member_id

            elif event_type == "politics.bill_introduced":
                source = payload.get("bill")
                if not isinstance(source, dict):
                    raise ParliamentError("Stored bill record is invalid.")
                parliament_id = _identifier(source.get("parliament_id"), "parliament_id")
                parliament = state["parliaments"].get(parliament_id)
                if parliament is None:
                    raise ParliamentError("Bill references an unknown parliament.")
                bill_id = _identifier(source.get("bill_id"), "bill_id")
                if bill_id in state["bills"]:
                    raise ParliamentError(f"Bill already exists: {bill_id}")
                sponsor_id = _identifier(source.get("sponsor_id"), "sponsor_id")
                token_hash = payload.get("member_token_hash")
                if parliament["member_token_hashes"].get(token_hash) != sponsor_id:
                    raise ParliamentError("Bill sponsor does not hold a valid parliament member token.")
                self._require_active_term(parliament, event["occurred_at"])
                self._require_active_term(parliament, event["occurred_at"])
                state["bills"][bill_id] = {
                    "bill_id": bill_id,
                    "parliament_id": parliament_id,
                    "title": _text(source.get("title"), "bill title", 5, 180),
                    "text": _text(source.get("text"), "bill text", 30, 12000),
                    "category": _text(source.get("category"), "bill category", 2, 80),
                    "sponsor_id": sponsor_id,
                    "introduced_at": event["occurred_at"],
                    "status": "INTRODUCED",
                    "vote": None,
                }

            elif event_type == "politics.bill_vote_opened":
                bill_id = _identifier(payload.get("bill_id"), "bill_id")
                bill = state["bills"].get(bill_id)
                if bill is None or bill["status"] != "INTRODUCED":
                    raise ParliamentError("Only an INTRODUCED bill can enter a vote.")
                parliament = state["parliaments"][bill["parliament_id"]]
                opens_at = parse_datetime(payload.get("opens_at"))
                closes_at = parse_datetime(payload.get("closes_at"))
                quorum_bps = payload.get("quorum_bps")
                passage_bps = payload.get("passage_bps")
                if closes_at <= opens_at:
                    raise ParliamentError("Bill vote closing time must be after opening time.")
                if opens_at < parse_datetime(parliament["term_start"]) or closes_at > parse_datetime(parliament["term_end"]):
                    raise ParliamentError("Bill vote must fit entirely inside the parliamentary term.")
                if type(quorum_bps) is not int or not 1 <= quorum_bps <= 10000:
                    raise ParliamentError("Quorum must be between 1 and 10000 basis points.")
                if type(passage_bps) is not int or not 5000 <= passage_bps <= 10000:
                    raise ParliamentError("Passage threshold must be between 5000 and 10000 basis points.")
                member_snapshot = payload.get("member_ids")
                if member_snapshot != list(parliament["members"]):
                    raise ParliamentError("Bill vote electorate does not match the formed parliament.")
                if event["occurred_at"] < utc_iso(opens_at) or event["occurred_at"] >= utc_iso(closes_at):
                    raise ParliamentError("Bill vote opening event is outside its configured voting period.")
                bill["vote"] = {
                    "bill_id": bill_id,
                    "opens_at": utc_iso(opens_at),
                    "closes_at": utc_iso(closes_at),
                    "quorum_bps": quorum_bps,
                    "passage_bps": passage_bps,
                    "member_snapshot": list(member_snapshot),
                    "votes": {},
                    "status": "OPEN",
                    "result": None,
                }
                bill["status"] = "VOTING"

            elif event_type == "politics.bill_vote_cast":
                bill_id = _identifier(payload.get("bill_id"), "bill_id")
                bill = state["bills"].get(bill_id)
                if bill is None or bill["status"] != "VOTING":
                    raise ParliamentError("Member votes can be cast only during an OPEN bill vote.")
                vote = bill["vote"]
                parliament = state["parliaments"][bill["parliament_id"]]
                member_hash = payload.get("member_token_hash")
                member_id = parliament["member_token_hashes"].get(member_hash)
                if member_id is None or member_id != payload.get("member_id"):
                    raise ParliamentError("Bill vote does not contain a valid elected-member credential.")
                if member_id not in vote["member_snapshot"]:
                    raise ParliamentError("Member is not included in this vote's electorate.")
                if member_id in vote["votes"]:
                    raise ParliamentError("This member has already voted on this bill.")
                if payload.get("choice") not in {"FOR", "AGAINST", "ABSTAIN"}:
                    raise ParliamentError("Bill vote choice must be FOR, AGAINST or ABSTAIN.")
                if event["occurred_at"] < vote["opens_at"] or event["occurred_at"] >= vote["closes_at"]:
                    raise ParliamentError("Bill ballot was cast outside the configured voting period.")
                if event["occurred_at"] < parliament["term_start"] or event["occurred_at"] >= parliament["term_end"]:
                    raise ParliamentError("Bill ballot was cast outside the parliamentary term.")
                vote["votes"][member_id] = payload["choice"]

            elif event_type == "politics.bill_vote_closed":
                bill_id = _identifier(payload.get("bill_id"), "bill_id")
                bill = state["bills"].get(bill_id)
                if bill is None or bill["status"] != "VOTING":
                    raise ParliamentError("Only an OPEN bill vote can be closed.")
                if event["occurred_at"] < bill["vote"]["closes_at"]:
                    raise ParliamentError("Bill vote cannot close before its configured closing time.")
                self._require_active_term(
                    state["parliaments"][bill["parliament_id"]],
                    event["occurred_at"],
                )
                bill["vote"]["status"] = "CLOSED"
                bill["status"] = "VOTE_CLOSED"

            elif event_type == "politics.bill_vote_certified":
                bill_id = _identifier(payload.get("bill_id"), "bill_id")
                bill = state["bills"].get(bill_id)
                if bill is None or bill["status"] != "VOTE_CLOSED":
                    raise ParliamentError("Only a closed bill vote can be certified.")
                result = payload.get("result")
                if not isinstance(result, dict):
                    raise ParliamentError("Certified bill vote result is invalid.")
                expected = self._calculate_bill_result(
                    state["parliaments"][bill["parliament_id"]],
                    bill["vote"],
                    event["occurred_at"],
                )
                if _canonical(result) != _canonical(expected):
                    raise ParliamentError("Certified bill vote does not match the recorded member ballots.")
                self._require_active_term(
                    state["parliaments"][bill["parliament_id"]],
                    event["occurred_at"],
                )
                bill["vote"]["result"] = expected
                bill["vote"]["certification_event_id"] = event["event_id"]
                bill["vote"]["status"] = "CERTIFIED"
                bill["status"] = expected["bill_status"]

        return state

    @staticmethod
    def _require_active_term(parliament: dict[str, Any], at: str) -> None:
        if at < parliament["term_start"] or at >= parliament["term_end"]:
            raise ParliamentError("Parliament is outside its configured term.")

    def create_parliament(
        self,
        parliament_id: str,
        election_id: str,
        term_start: str,
        term_end: str,
        owner_secret: str,
    ) -> dict[str, Any]:
        self._verify_owner(owner_secret)
        parliament_id = _identifier(parliament_id, "parliament_id")
        election_id = _identifier(election_id, "election_id")
        start = parse_datetime(term_start)
        end = parse_datetime(term_end)
        if start < self.engine.simulation_time:
            raise ParliamentError("Parliament term cannot start in the past.")
        if end <= start:
            raise ParliamentError("Parliament term end must be after its start.")
        if parliament_id in self._load_state()["parliaments"]:
            raise ParliamentError(f"Parliament already exists: {parliament_id}")
        try:
            result = self.politics.get_election_result(election_id)
            election = self.politics._load_state()["elections"][election_id]
        except PoliticsError as exc:
            raise ParliamentError(str(exc)) from exc
        members = []
        for index, candidate_id in enumerate(result["elected_candidate_ids"], start=1):
            candidate = election["candidates"][candidate_id]
            members.append({
                "member_id": candidate_id,
                "display_name": candidate["display_name"],
                "party_id": candidate["party_id"],
                "party_name": candidate["party_name"],
                "seat_number": index,
            })
        if not members:
            raise ParliamentError("A parliament cannot be formed without elected members.")
        source = {
            "parliament_id": parliament_id,
            "election_id": election_id,
            "term_start": utc_iso(start),
            "term_end": utc_iso(end),
            "total_seats": result["seats_available"],
            "vacant_seats": result["seats_available"] - len(members),
            "members": members,
        }
        payload = self._sign(
            "politics.parliament_created",
            {"parliament": source},
            owner_secret,
        )
        event = self.engine.record_domain_event("politics.parliament_created", payload)
        return {
            **source,
            "status": "FORMED",
            "created_at": event.occurred_at,
        }

    def register_member_token(
        self,
        parliament_id: str,
        member_id: str,
        owner_secret: str,
    ) -> dict[str, Any]:
        self._verify_owner(owner_secret)
        parliament_id = _identifier(parliament_id, "parliament_id")
        member_id = _identifier(member_id, "member_id")
        parliament = self._load_state()["parliaments"].get(parliament_id)
        if parliament is None:
            raise ParliamentError(f"Unknown parliament: {parliament_id}")
        self._require_active_term(parliament, utc_iso(self.engine.simulation_time))
        if member_id not in parliament["members"]:
            raise ParliamentError("Only an elected member can receive a parliament token.")
        if member_id in parliament["member_token_hashes"].values():
            raise ParliamentError("This member already has a parliament token.")
        token = secrets.token_urlsafe(32)
        token_hash = self._member_token_hash(parliament_id, token)
        payload = self._sign(
            "politics.parliament_member_token_issued",
            {
                "parliament_id": parliament_id,
                "member_id": member_id,
                "member_token_hash": token_hash,
            },
            owner_secret,
        )
        event = self.engine.record_domain_event(
            "politics.parliament_member_token_issued",
            payload,
        )
        return {
            "issued": True,
            "parliament_id": parliament_id,
            "member_id": member_id,
            "member_token": token,
            "token_storage": "HMAC hash only",
            "event_id": event.event_id,
            "security_note": "Copy this token now; it cannot be recovered from the event log.",
        }

    def introduce_bill(
        self,
        parliament_id: str,
        bill_id: str,
        title: str,
        bill_text: str,
        category: str,
        member_token: str,
    ) -> dict[str, Any]:
        parliament_id = _identifier(parliament_id, "parliament_id")
        bill_id = _identifier(bill_id, "bill_id")
        title = _text(title, "bill title", 5, 180)
        bill_text = _text(bill_text, "bill text", 30, 12000)
        category = _text(category, "bill category", 2, 80)
        state = self._load_state()
        parliament = state["parliaments"].get(parliament_id)
        if parliament is None:
            raise ParliamentError(f"Unknown parliament: {parliament_id}")
        self._require_active_term(parliament, utc_iso(self.engine.simulation_time))
        if bill_id in state["bills"]:
            raise ParliamentError(f"Bill already exists: {bill_id}")
        token_hash = self._member_token_hash(parliament_id, member_token)
        sponsor_id = parliament["member_token_hashes"].get(token_hash)
        if sponsor_id is None:
            raise ParliamentError("Member token is invalid or not registered in this parliament.")
        source = {
            "bill_id": bill_id,
            "parliament_id": parliament_id,
            "title": title,
            "text": bill_text,
            "category": category,
            "sponsor_id": sponsor_id,
        }
        event = self.engine.record_domain_event(
            "politics.bill_introduced",
            {"bill": source, "member_token_hash": token_hash},
        )
        return {
            **source,
            "status": "INTRODUCED",
            "introduced_at": event.occurred_at,
        }

    def open_bill_vote(
        self,
        bill_id: str,
        opens_at: str,
        closes_at: str,
        quorum_bps: int,
        passage_bps: int,
        owner_secret: str,
    ) -> dict[str, Any]:
        self._verify_owner(owner_secret)
        bill_id = _identifier(bill_id, "bill_id")
        bill = self._load_state()["bills"].get(bill_id)
        if bill is None or bill["status"] != "INTRODUCED":
            raise ParliamentError("Only an INTRODUCED bill can enter a vote.")
        parliament = self._load_state()["parliaments"][bill["parliament_id"]]
        opening = parse_datetime(opens_at)
        closing = parse_datetime(closes_at)
        if opening < self.engine.simulation_time or closing <= opening:
            raise ParliamentError("Bill vote must open now or later and close after opening.")
        if opening < parse_datetime(parliament["term_start"]) or closing > parse_datetime(parliament["term_end"]):
            raise ParliamentError("Bill vote must fit inside the parliamentary term.")
        if type(quorum_bps) is not int or not 1 <= quorum_bps <= 10000:
            raise ParliamentError("Quorum must be between 1 and 10000 basis points.")
        if type(passage_bps) is not int or not 5000 <= passage_bps <= 10000:
            raise ParliamentError("Passage threshold must be between 5000 and 10000 basis points.")
        if self.engine.simulation_time >= closing:
            raise ParliamentError("Bill vote cannot open after its closing time.")
        member_ids = list(parliament["members"])
        if not member_ids:
            raise ParliamentError("Parliament has no elected members.")
        payload = self._sign(
            "politics.bill_vote_opened",
            {
                "bill_id": bill_id,
                "opens_at": utc_iso(opening),
                "closes_at": utc_iso(closing),
                "quorum_bps": quorum_bps,
                "passage_bps": passage_bps,
                "member_ids": member_ids,
            },
            owner_secret,
        )
        event = self.engine.record_domain_event("politics.bill_vote_opened", payload)
        return {
            "opened": True,
            "bill_id": bill_id,
            "status": "VOTING",
            "opens_at": utc_iso(opening),
            "closes_at": utc_iso(closing),
            "quorum_bps": quorum_bps,
            "passage_bps": passage_bps,
            "event_id": event.event_id,
        }

    def cast_bill_vote(
        self,
        bill_id: str,
        member_token: str,
        choice: str,
    ) -> dict[str, Any]:
        bill_id = _identifier(bill_id, "bill_id")
        choice = str(choice).strip().upper()
        if choice not in {"FOR", "AGAINST", "ABSTAIN"}:
            raise ParliamentError("Bill vote choice must be FOR, AGAINST or ABSTAIN.")
        bill = self._load_state()["bills"].get(bill_id)
        if bill is None or bill["status"] != "VOTING":
            raise ParliamentError("Member votes can be cast only during an OPEN bill vote.")
        vote = bill["vote"]
        parliament = self._load_state()["parliaments"][bill["parliament_id"]]
        now = utc_iso(self.engine.simulation_time)
        if now < vote["opens_at"] or now >= vote["closes_at"]:
            raise ParliamentError("Bill voting is outside its configured voting period.")
        self._require_active_term(parliament, now)
        token_hash = self._member_token_hash(bill["parliament_id"], member_token)
        member_id = parliament["member_token_hashes"].get(token_hash)
        if member_id is None:
            raise ParliamentError("Member token is invalid or not registered in this parliament.")
        if member_id in vote["votes"]:
            raise ParliamentError("This member has already voted on this bill.")
        event = self.engine.record_domain_event(
            "politics.bill_vote_cast",
            {
                "bill_id": bill_id,
                "member_id": member_id,
                "member_token_hash": token_hash,
                "choice": choice,
            },
        )
        return {
            "accepted": True,
            "bill_id": bill_id,
            "member_id": member_id,
            "choice": choice,
            "event_id": event.event_id,
        }

    def close_bill_vote(self, bill_id: str, owner_secret: str) -> dict[str, Any]:
        self._verify_owner(owner_secret)
        bill_id = _identifier(bill_id, "bill_id")
        bill = self._load_state()["bills"].get(bill_id)
        if bill is None or bill["status"] != "VOTING":
            raise ParliamentError("Only an OPEN bill vote can be closed.")
        if self.engine.simulation_time < parse_datetime(bill["vote"]["closes_at"]):
            raise ParliamentError("Bill vote cannot close before its configured closing time.")
        payload = self._sign(
            "politics.bill_vote_closed",
            {"bill_id": bill_id},
            owner_secret,
        )
        event = self.engine.record_domain_event("politics.bill_vote_closed", payload)
        return {
            "closed": True,
            "bill_id": bill_id,
            "status": "VOTE_CLOSED",
            "closed_at": event.occurred_at,
        }

    @staticmethod
    def _calculate_bill_result(
        parliament: dict[str, Any],
        vote: dict[str, Any],
        certified_at: str,
    ) -> dict[str, Any]:
        counts = {choice: 0 for choice in ("FOR", "AGAINST", "ABSTAIN")}
        for choice in vote["votes"].values():
            counts[choice] += 1
        total_members = len(parliament["members"])
        votes_cast = sum(counts.values())
        quorum_required = (
            total_members * vote["quorum_bps"] + 9999
        ) // 10000
        quorum_met = votes_cast >= quorum_required
        decisive_votes = counts["FOR"] + counts["AGAINST"]
        support_bps = counts["FOR"] * 10000 // decisive_votes if decisive_votes else 0
        if not quorum_met:
            bill_status = "REJECTED_NO_QUORUM"
        elif decisive_votes == 0 or counts["FOR"] * 10000 < decisive_votes * vote["passage_bps"]:
            bill_status = "REJECTED"
        else:
            bill_status = "PASSED"
        return {
            "bill_id": vote["bill_id"],
            "certified_at": certified_at,
            "parliament_id": parliament["parliament_id"],
            "total_members": total_members,
            "quorum_bps": vote["quorum_bps"],
            "quorum_required": quorum_required,
            "quorum_met": quorum_met,
            "votes_for": counts["FOR"],
            "votes_against": counts["AGAINST"],
            "abstentions": counts["ABSTAIN"],
            "votes_cast": votes_cast,
            "support_bps": support_bps,
            "passage_bps": vote["passage_bps"],
            "bill_status": bill_status,
            "member_votes": [
                {"member_id": member_id, "choice": choice}
                for member_id, choice in sorted(vote["votes"].items())
            ],
        }

    def certify_bill_vote(self, bill_id: str, owner_secret: str) -> dict[str, Any]:
        self._verify_owner(owner_secret)
        bill_id = _identifier(bill_id, "bill_id")
        state = self._load_state()
        bill = state["bills"].get(bill_id)
        if bill is None or bill["status"] != "VOTE_CLOSED":
            raise ParliamentError("Only a closed bill vote can be certified.")
        parliament = state["parliaments"][bill["parliament_id"]]
        result = self._calculate_bill_result(
            parliament,
            bill["vote"],
            utc_iso(self.engine.simulation_time),
        )
        payload = self._sign(
            "politics.bill_vote_certified",
            {"bill_id": bill_id, "result": result},
            owner_secret,
        )
        event = self.engine.record_domain_event("politics.bill_vote_certified", payload)
        return {
            "certified": True,
            "bill_id": bill_id,
            "status": result["bill_status"],
            "result": result,
            "event_id": event.event_id,
        }

    def get_bill(self, bill_id: str) -> dict[str, Any]:
        bill_id = _identifier(bill_id, "bill_id")
        bill = self._load_state()["bills"].get(bill_id)
        if bill is None:
            raise ParliamentError(f"Unknown bill: {bill_id}")
        return dict(bill)

    def report(self) -> dict[str, Any]:
        state = self._load_state()
        return {
            "sandbox": True,
            "official_world_modified": False,
            "parliament_count": len(state["parliaments"]),
            "parliaments": [
                {
                    "parliament_id": parliament["parliament_id"],
                    "election_id": parliament["election_id"],
                    "term_start": parliament["term_start"],
                    "term_end": parliament["term_end"],
                    "total_seats": parliament["total_seats"],
                    "occupied_seats": len(parliament["members"]),
                    "vacant_seats": parliament["vacant_seats"],
                    "member_token_count": len(parliament["member_token_hashes"]),
                }
                for parliament in state["parliaments"].values()
            ],
            "bill_count": len(state["bills"]),
            "bills": [
                {
                    **bill,
                    "vote": bill["vote"],
                }
                for bill in state["bills"].values()
            ],
            "member_tokens_stored_in_plaintext": False,
        }
