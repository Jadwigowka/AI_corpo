from __future__ import annotations

import json
import re
from typing import Any

from .economy import EconomyError, EconomySimulator
from .engine import SimulationEngine, parse_datetime
from .legislation import LegislationError, LegislationSimulator
from .parliament import ParliamentError, ParliamentSimulator
from .store import utc_iso

_IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_PORTFOLIOS = {
    "AGRICULTURE", "CULTURE", "DEFENCE", "DIGITAL_AFFAIRS", "ECONOMY",
    "EDUCATION", "ENERGY", "ENVIRONMENT", "FINANCE", "FOREIGN_AFFAIRS",
    "HEALTH", "INFRASTRUCTURE", "INTERIOR", "JUSTICE", "LABOUR",
    "SOCIAL_AFFAIRS", "TRANSPORT",
}
_PORTFOLIO_MANDATES = {
    "AGRICULTURE": "Agricultural policy, food supply resilience and rural development.",
    "CULTURE": "Cultural institutions, heritage and public cultural programmes.",
    "DEFENCE": "Defence policy, civil preparedness and national resilience planning.",
    "DIGITAL_AFFAIRS": "Digital public services, interoperability and public data standards.",
    "ECONOMY": "Enterprise policy, market oversight and economic development.",
    "EDUCATION": "Education policy, school systems and lifelong learning.",
    "ENERGY": "Energy policy, security of supply and energy transition.",
    "ENVIRONMENT": "Environmental protection, conservation and climate adaptation.",
    "FINANCE": "Fiscal planning, public budget monitoring and treasury policy; no independent payment authority.",
    "FOREIGN_AFFAIRS": "External relations, diplomacy and international cooperation.",
    "HEALTH": "Public health policy, healthcare system planning and preparedness.",
    "INFRASTRUCTURE": "Public infrastructure planning, asset standards and investment priorities.",
    "INTERIOR": "Internal administration, civil protection and public safety coordination.",
    "JUSTICE": "Justice policy, legal system administration and access to justice.",
    "LABOUR": "Employment policy, labour standards and workforce development.",
    "SOCIAL_AFFAIRS": "Social protection, inclusion and public welfare programmes.",
    "TRANSPORT": "Transport policy, mobility systems and logistics infrastructure.",
}
_OWNER_EVENTS = {
    "government.cabinet_proposed",
    "government.confidence_vote_opened",
    "government.confidence_vote_closed",
    "government.confidence_vote_certified",
    "government.no_confidence_vote_opened",
    "government.no_confidence_vote_closed",
    "government.no_confidence_vote_certified",
    "government.ministry_directive_approved",
    "government.ministry_directive_rejected",
}


class GovernmentError(RuntimeError):
    pass


def _identifier(value: Any, label: str) -> str:
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise GovernmentError(f"{label} must contain 1–128 safe characters.")
    return value


def _text(value: Any, label: str) -> str:
    if not isinstance(value, str) or not 3 <= len(value.strip()) <= 240:
        raise GovernmentError(f"{label} must contain 3–240 characters.")
    return value.strip()


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


class GovernmentSimulator:
    """Sandbox-only cabinet formation and parliamentary confidence votes."""

    def __init__(self, engine: SimulationEngine):
        if not engine.sandbox:
            raise GovernmentError("Government currently operates only in the isolated sandbox.")
        self.engine = engine
        self.economy = EconomySimulator(engine, eager_load=False)
        self.parliament = ParliamentSimulator(engine)

    def _verify_owner(self, secret: str) -> None:
        try:
            self.economy._verify_owner_secret(secret)
        except EconomyError as exc:
            raise GovernmentError(str(exc)) from exc

    def _sign(self, event_type: str, payload: dict[str, Any], secret: str) -> dict[str, Any]:
        try:
            signed = dict(payload)
            signed["owner_signature"] = self.economy._sign_owner_payload(event_type, signed, secret)
            return signed
        except EconomyError as exc:
            raise GovernmentError(str(exc)) from exc

    def _verify_event(self, event_type: str, payload: dict[str, Any]) -> None:
        try:
            self.economy._verify_owner_payload_signature(event_type, payload)
        except EconomyError as exc:
            raise GovernmentError(str(exc)) from exc

    @staticmethod
    def _active_term(parliament: dict[str, Any], at: str) -> None:
        moment = parse_datetime(at)
        if moment < parse_datetime(parliament["term_start"]) or moment >= parse_datetime(parliament["term_end"]):
            raise GovernmentError("Parliament is outside its configured term.")

    @staticmethod
    def _long_text(value: Any, label: str, minimum: int = 12, maximum: int = 5000) -> str:
        if not isinstance(value, str) or not minimum <= len(value.strip()) <= maximum:
            raise GovernmentError(f"{label} must contain {minimum}–{maximum} characters.")
        return value.strip()

    @staticmethod
    def _build_ministries(
        government_id: str,
        prime_minister_id: str,
        prime_minister: dict[str, Any],
        ministers: list[dict[str, Any]],
    ) -> dict[str, dict[str, Any]]:
        ministries = {
            "PRIME_MINISTER": {
                "ministry_id": f"MIN-{government_id}-PRIME-MINISTER",
                "government_id": government_id,
                "portfolio": "PRIME_MINISTER",
                "minister_id": prime_minister_id,
                "minister_name": prime_minister["display_name"],
                "party_id": prime_minister["party_id"],
                "party_name": prime_minister["party_name"],
                "mandate": "Coordinate cabinet policy, parliamentary accountability and inter-ministerial priorities.",
            }
        }
        for minister in ministers:
            portfolio = minister["portfolio"]
            ministries[portfolio] = {
                "ministry_id": f"MIN-{government_id}-{portfolio}",
                "government_id": government_id,
                "portfolio": portfolio,
                "minister_id": minister["member_id"],
                "minister_name": minister["display_name"],
                "party_id": minister["party_id"],
                "party_name": minister["party_name"],
                "mandate": _PORTFOLIO_MANDATES[portfolio],
            }
        return ministries

    def _require_active_law(self, law_id: str, at: str, event_sequence: int):
        try:
            law = LegislationSimulator(self.engine).get_law(
                law_id,
                at=at,
                event_sequence=event_sequence,
            )
        except LegislationError as exc:
            raise GovernmentError(
                f"A ministry directive requires an ACTIVE promulgated legal basis: {exc}"
            ) from exc
        if law["status"] != "ACTIVE":
            raise GovernmentError("A ministry directive requires an ACTIVE promulgated legal basis.")
        return law

    @staticmethod
    def _cabinet(parliament: dict[str, Any], prime_minister_id: str, ministers: Any):
        prime_minister_id = _identifier(prime_minister_id, "prime_minister_id")
        members = parliament["members"]
        if prime_minister_id not in members:
            raise GovernmentError("The prime minister must be an elected member of this parliament.")
        if not isinstance(ministers, list) or not 1 <= len(ministers) <= 16:
            raise GovernmentError("A cabinet must contain 1–16 ministerial portfolios.")
        used_members = {prime_minister_id}
        used_portfolios: set[str] = set()
        cabinet = []
        parties = {members[prime_minister_id]["party_id"]}
        for number, item in enumerate(ministers, start=1):
            if not isinstance(item, dict):
                raise GovernmentError(f"Minister {number} must be an object.")
            member_id = _identifier(item.get("member_id"), f"minister {number} member_id")
            portfolio = str(item.get("portfolio", "")).strip().upper()
            if portfolio not in _PORTFOLIOS:
                raise GovernmentError(f"Unknown ministerial portfolio: {portfolio}.")
            if member_id not in members:
                raise GovernmentError("Every minister must be an elected member of this parliament.")
            if member_id in used_members:
                raise GovernmentError("A parliament member cannot hold two cabinet positions.")
            if portfolio in used_portfolios:
                raise GovernmentError(f"Ministerial portfolio is assigned more than once: {portfolio}.")
            used_members.add(member_id)
            used_portfolios.add(portfolio)
            member = members[member_id]
            parties.add(member["party_id"])
            cabinet.append({
                "portfolio": portfolio,
                "member_id": member_id,
                "display_name": member["display_name"],
                "party_id": member["party_id"],
                "party_name": member["party_name"],
            })
        cabinet.sort(key=lambda item: item["portfolio"])
        return cabinet, sorted(parties)

    @staticmethod
    def _confidence_result(parliament: dict[str, Any], vote: dict[str, Any], certified_at: str):
        counts = {choice: 0 for choice in ("FOR", "AGAINST", "ABSTAIN")}
        for choice in vote["votes"].values():
            counts[choice] += 1
        total = len(parliament["members"])
        cast = sum(counts.values())
        required = (total * vote["quorum_bps"] + 9999) // 10000
        quorum_met = cast >= required
        decisive = counts["FOR"] + counts["AGAINST"]
        support = counts["FOR"] * 10000 // decisive if decisive else 0
        if not quorum_met:
            status = "REJECTED_NO_QUORUM"
        elif not decisive or counts["FOR"] * 10000 < decisive * vote["passage_bps"]:
            status = "REJECTED"
        else:
            status = "PASSED"
        return {
            "government_id": vote["government_id"],
            "parliament_id": parliament["parliament_id"],
            "certified_at": certified_at,
            "total_members": total,
            "quorum_bps": vote["quorum_bps"],
            "quorum_required": required,
            "quorum_met": quorum_met,
            "votes_for": counts["FOR"],
            "votes_against": counts["AGAINST"],
            "abstentions": counts["ABSTAIN"],
            "votes_cast": cast,
            "support_bps": support,
            "passage_bps": vote["passage_bps"],
            "vote_status": status,
            "government_status": "ACTIVE" if status == "PASSED" else "REJECTED",
            "member_votes": [
                {"member_id": member_id, "choice": choice}
                for member_id, choice in sorted(vote["votes"].items())
            ],
        }

    def _load_state(self) -> dict[str, Any]:
        parliaments = self.parliament._load_state()["parliaments"]
        state: dict[str, Any] = {"governments": {}, "directives": {}}
        formed_parliaments: set[str] = set()
        issued_tokens: dict[str, dict[str, str]] = {}
        for event_sequence, event in enumerate(self.engine.state["domain_events"], start=1):
            kind, payload = event["event_type"], event["payload"]
            if kind == "politics.parliament_created":
                source = payload.get("parliament")
                if isinstance(source, dict) and isinstance(source.get("parliament_id"), str):
                    formed_parliaments.add(source["parliament_id"])
                    issued_tokens.setdefault(source["parliament_id"], {})
            elif kind == "politics.parliament_member_token_issued":
                parliament_id = payload.get("parliament_id")
                token_hash = payload.get("member_token_hash")
                member_id = payload.get("member_id")
                if (
                    parliament_id in issued_tokens
                    and isinstance(token_hash, str)
                    and isinstance(member_id, str)
                ):
                    issued_tokens[parliament_id][token_hash] = member_id
            if kind in _OWNER_EVENTS:
                self._verify_event(kind, payload)

            if kind == "government.cabinet_proposed":
                source = payload.get("government")
                if not isinstance(source, dict):
                    raise GovernmentError("Stored government proposal is invalid.")
                government_id = _identifier(source.get("government_id"), "government_id")
                if government_id in state["governments"]:
                    raise GovernmentError(f"Government already exists: {government_id}.")
                parliament_id = _identifier(source.get("parliament_id"), "parliament_id")
                parliament = parliaments.get(parliament_id)
                if parliament is None or parliament_id not in formed_parliaments:
                    raise GovernmentError("Government references a parliament that had not yet been formed.")
                if parse_datetime(parliament["created_at"]) > parse_datetime(event["occurred_at"]):
                    raise GovernmentError("Government cannot be proposed before parliament formation.")
                self._active_term(parliament, event["occurred_at"])
                for current in state["governments"].values():
                    if current["parliament_id"] != parliament_id:
                        continue
                    if current["status"] in {"PROPOSED", "CONFIDENCE_VOTING"}:
                        raise GovernmentError("This parliament already has a pending government proposal.")
                    if current["status"] == "ACTIVE" and parse_datetime(event["occurred_at"]) < parse_datetime(current["term_end"]):
                        raise GovernmentError("An active government must leave office before another cabinet is proposed.")
                pm_id = _identifier(source.get("prime_minister_id"), "prime_minister_id")
                ministers, parties = self._cabinet(parliament, pm_id, source.get("ministers"))
                if source.get("ministers") != ministers or source.get("coalition_party_ids") != parties:
                    raise GovernmentError("Stored cabinet composition is not canonical.")
                if source.get("proposed_by") != "OWNER":
                    raise GovernmentError("A government proposal requires owner authorization.")
                prime_minister = dict(parliament["members"][pm_id])
                ministries = self._build_ministries(
                    government_id,
                    pm_id,
                    prime_minister,
                    ministers,
                )
                state["governments"][government_id] = {
                    "government_id": government_id,
                    "parliament_id": parliament_id,
                    "election_id": parliament["election_id"],
                    "prime_minister_id": pm_id,
                    "prime_minister": prime_minister,
                    "ministers": ministers,
                    "ministries": ministries,
                    "coalition_party_ids": parties,
                    "approval_reference": _text(source.get("approval_reference"), "approval_reference"),
                    "proposed_by": "OWNER",
                    "proposed_at": event["occurred_at"],
                    "term_start": parliament["term_start"],
                    "term_end": parliament["term_end"],
                    "status": "PROPOSED",
                    "confidence_vote": None,
                    "no_confidence_votes": [],
                    "current_no_confidence_vote": None,
                }

            elif kind == "government.confidence_vote_opened":
                government = state["governments"].get(payload.get("government_id"))
                if government is None or government["status"] != "PROPOSED":
                    raise GovernmentError("Only a PROPOSED government can enter a confidence vote.")
                parliament = parliaments[government["parliament_id"]]
                opens = utc_iso(parse_datetime(payload.get("opens_at")))
                closes = utc_iso(parse_datetime(payload.get("closes_at")))
                if parse_datetime(closes) <= parse_datetime(opens):
                    raise GovernmentError("Confidence vote closing time must be after opening time.")
                if parse_datetime(opens) < parse_datetime(parliament["term_start"]) or parse_datetime(closes) > parse_datetime(parliament["term_end"]):
                    raise GovernmentError("Confidence vote must fit entirely inside the parliamentary term.")
                if parse_datetime(event["occurred_at"]) > parse_datetime(opens):
                    raise GovernmentError("Confidence vote was opened after its configured opening time.")
                quorum, passage = payload.get("quorum_bps"), payload.get("passage_bps")
                if type(quorum) is not int or not 1 <= quorum <= 10000:
                    raise GovernmentError("Confidence vote quorum must be between 1 and 10000 basis points.")
                if type(passage) is not int or not 5000 <= passage <= 10000:
                    raise GovernmentError("Confidence vote threshold must be between 5000 and 10000 basis points.")
                member_ids = payload.get("member_ids")
                if member_ids != list(parliament["members"]):
                    raise GovernmentError("Confidence vote electorate does not match the formed parliament.")
                government["confidence_vote"] = {
                    "government_id": government["government_id"],
                    "opens_at": opens,
                    "closes_at": closes,
                    "quorum_bps": quorum,
                    "passage_bps": passage,
                    "member_snapshot": list(member_ids),
                    "votes": {},
                    "status": "OPEN",
                    "result": None,
                }
                government["status"] = "CONFIDENCE_VOTING"

            elif kind == "government.confidence_ballot_cast":
                government = state["governments"].get(payload.get("government_id"))
                if government is None or government["status"] != "CONFIDENCE_VOTING":
                    raise GovernmentError("Confidence ballots can be cast only during an OPEN confidence vote.")
                parliament = parliaments[government["parliament_id"]]
                vote = government["confidence_vote"]
                token_hash = payload.get("member_token_hash")
                member_id = issued_tokens.get(government["parliament_id"], {}).get(token_hash)
                if member_id is None or member_id != payload.get("member_id") or member_id not in vote["member_snapshot"]:
                    raise GovernmentError("Confidence ballot does not contain a valid elected-member credential.")
                if member_id in vote["votes"]:
                    raise GovernmentError("This member has already voted on the confidence motion.")
                if payload.get("choice") not in {"FOR", "AGAINST", "ABSTAIN"}:
                    raise GovernmentError("Confidence vote choice must be FOR, AGAINST or ABSTAIN.")
                if parse_datetime(event["occurred_at"]) < parse_datetime(vote["opens_at"]) or parse_datetime(event["occurred_at"]) >= parse_datetime(vote["closes_at"]):
                    raise GovernmentError("Confidence ballot was cast outside the configured voting period.")
                self._active_term(parliament, event["occurred_at"])
                vote["votes"][member_id] = payload["choice"]

            elif kind == "government.confidence_vote_closed":
                government = state["governments"].get(payload.get("government_id"))
                if government is None or government["status"] != "CONFIDENCE_VOTING":
                    raise GovernmentError("Only an OPEN confidence vote can be closed.")
                vote = government["confidence_vote"]
                if parse_datetime(event["occurred_at"]) < parse_datetime(vote["closes_at"]):
                    raise GovernmentError("Confidence vote cannot close before its configured closing time.")
                self._active_term(parliaments[government["parliament_id"]], event["occurred_at"])
                vote["status"] = "CLOSED"

            elif kind == "government.no_confidence_vote_opened":
                government = state["governments"].get(payload.get("government_id"))
                if government is None or government["status"] != "ACTIVE":
                    raise GovernmentError("A no-confidence motion can target only an ACTIVE government.")
                if government["current_no_confidence_vote"] is not None:
                    raise GovernmentError("A no-confidence motion is already pending for this government.")
                parliament = parliaments[government["parliament_id"]]
                motion_id = _identifier(payload.get("motion_id"), "motion_id")
                if any(item["motion_id"] == motion_id for item in government["no_confidence_votes"]):
                    raise GovernmentError(f"No-confidence motion already exists: {motion_id}.")
                opens = utc_iso(parse_datetime(payload.get("opens_at")))
                closes = utc_iso(parse_datetime(payload.get("closes_at")))
                if parse_datetime(closes) <= parse_datetime(opens):
                    raise GovernmentError("No-confidence vote closing time must be after opening time.")
                if parse_datetime(opens) < parse_datetime(parliament["term_start"]) or parse_datetime(closes) > parse_datetime(parliament["term_end"]):
                    raise GovernmentError("No-confidence vote must fit entirely inside the parliamentary term.")
                if parse_datetime(event["occurred_at"]) > parse_datetime(opens):
                    raise GovernmentError("No-confidence vote was opened after its configured opening time.")
                quorum, passage = payload.get("quorum_bps"), payload.get("passage_bps")
                if type(quorum) is not int or not 1 <= quorum <= 10000:
                    raise GovernmentError("No-confidence quorum must be between 1 and 10000 basis points.")
                if type(passage) is not int or not 5000 <= passage <= 10000:
                    raise GovernmentError("No-confidence threshold must be between 5000 and 10000 basis points.")
                member_ids = payload.get("member_ids")
                if member_ids != list(parliament["members"]):
                    raise GovernmentError("No-confidence electorate does not match the formed parliament.")
                government["current_no_confidence_vote"] = {
                    "motion_id": motion_id,
                    "government_id": government["government_id"],
                    "opens_at": opens,
                    "closes_at": closes,
                    "quorum_bps": quorum,
                    "passage_bps": passage,
                    "member_snapshot": list(member_ids),
                    "votes": {},
                    "status": "OPEN",
                    "result": None,
                }

            elif kind == "government.no_confidence_ballot_cast":
                government = state["governments"].get(payload.get("government_id"))
                vote = government.get("current_no_confidence_vote") if government else None
                if government is None or government["status"] != "ACTIVE" or vote is None or vote["status"] != "OPEN":
                    raise GovernmentError("No-confidence ballots can be cast only during an OPEN motion against an ACTIVE government.")
                if payload.get("motion_id") != vote["motion_id"]:
                    raise GovernmentError("No-confidence ballot references the wrong motion.")
                parliament = parliaments[government["parliament_id"]]
                token_hash = payload.get("member_token_hash")
                member_id = issued_tokens.get(government["parliament_id"], {}).get(token_hash)
                if member_id is None or member_id != payload.get("member_id") or member_id not in vote["member_snapshot"]:
                    raise GovernmentError("No-confidence ballot does not contain a valid elected-member credential.")
                if member_id in vote["votes"]:
                    raise GovernmentError("This member has already voted on this no-confidence motion.")
                if payload.get("choice") not in {"FOR", "AGAINST", "ABSTAIN"}:
                    raise GovernmentError("No-confidence choice must be FOR, AGAINST or ABSTAIN.")
                if parse_datetime(event["occurred_at"]) < parse_datetime(vote["opens_at"]) or parse_datetime(event["occurred_at"]) >= parse_datetime(vote["closes_at"]):
                    raise GovernmentError("No-confidence ballot was cast outside the configured voting period.")
                self._active_term(parliament, event["occurred_at"])
                vote["votes"][member_id] = payload["choice"]

            elif kind == "government.no_confidence_vote_closed":
                government = state["governments"].get(payload.get("government_id"))
                vote = government.get("current_no_confidence_vote") if government else None
                if government is None or government["status"] != "ACTIVE" or vote is None or vote["status"] != "OPEN":
                    raise GovernmentError("Only an OPEN no-confidence motion can be closed.")
                if payload.get("motion_id") != vote["motion_id"]:
                    raise GovernmentError("No-confidence close references the wrong motion.")
                if parse_datetime(event["occurred_at"]) < parse_datetime(vote["closes_at"]):
                    raise GovernmentError("No-confidence vote cannot close before its configured closing time.")
                self._active_term(parliaments[government["parliament_id"]], event["occurred_at"])
                vote["status"] = "CLOSED"

            elif kind == "government.no_confidence_vote_certified":
                government = state["governments"].get(payload.get("government_id"))
                vote = government.get("current_no_confidence_vote") if government else None
                if government is None or government["status"] != "ACTIVE" or vote is None or vote["status"] != "CLOSED":
                    raise GovernmentError("Only a closed no-confidence motion can be certified.")
                if payload.get("motion_id") != vote["motion_id"]:
                    raise GovernmentError("No-confidence certification references the wrong motion.")
                base = self._confidence_result(
                    parliaments[government["parliament_id"]],
                    vote,
                    event["occurred_at"],
                )
                expected = {
                    **base,
                    "motion_id": vote["motion_id"],
                    "motion_type": "NO_CONFIDENCE",
                    "government_status": "DISMISSED" if base["vote_status"] == "PASSED" else "ACTIVE",
                }
                result = payload.get("result")
                if not isinstance(result, dict) or _canonical(result) != _canonical(expected):
                    raise GovernmentError("Certified no-confidence result does not match recorded ballots.")
                certified_vote = {**vote, "status": "CERTIFIED", "result": expected}
                government["no_confidence_votes"].append(certified_vote)
                government["current_no_confidence_vote"] = None
                government["last_no_confidence_result"] = expected
                if expected["government_status"] == "DISMISSED":
                    government["status"] = "DISMISSED"
                    government["dismissed_at"] = event["occurred_at"]
                    for directive in state["directives"].values():
                        if (
                            directive["government_id"] == government["government_id"]
                            and directive["status"] in {"PROPOSED", "APPROVED_AWAITING_AGENT_ASSIGNMENT"}
                        ):
                            directive["status"] = "SUSPENDED_GOVERNMENT_DISMISSED"
                            directive["suspended_at"] = event["occurred_at"]

            elif kind == "government.ministry_directive_proposed":
                source = payload.get("directive")
                if not isinstance(source, dict):
                    raise GovernmentError("Stored ministry directive is invalid.")
                directive_id = _identifier(source.get("directive_id"), "directive_id")
                if directive_id in state["directives"]:
                    raise GovernmentError(f"Ministry directive already exists: {directive_id}.")
                government_id = _identifier(source.get("government_id"), "government_id")
                government = state["governments"].get(government_id)
                if government is None or government["status"] != "ACTIVE":
                    raise GovernmentError("A ministry directive requires an ACTIVE government.")
                portfolio = str(source.get("portfolio", "")).strip().upper()
                parliament = parliaments[government["parliament_id"]]
                self._active_term(parliament, event["occurred_at"])
                ministry = government["ministries"].get(portfolio)
                if ministry is None or portfolio == "PRIME_MINISTER":
                    raise GovernmentError("Directive portfolio does not identify an assigned ministry.")
                minister_id = _identifier(source.get("minister_id"), "minister_id")
                if minister_id != ministry["minister_id"]:
                    raise GovernmentError("Only the elected minister assigned to this portfolio can propose its directive.")
                token_hash = payload.get("member_token_hash")
                authorised_member = issued_tokens.get(government["parliament_id"], {}).get(token_hash)
                if authorised_member != minister_id:
                    raise GovernmentError("Ministry directive was not proposed with a previously issued token for its minister.")
                self._active_term(parliaments[government["parliament_id"]], event["occurred_at"])
                legal_basis_law_id = _identifier(source.get("legal_basis_law_id"), "legal_basis_law_id")
                law = self._require_active_law(
                    legal_basis_law_id,
                    event["occurred_at"],
                    event_sequence,
                )
                if source.get("legal_basis_event_id") != law["event_id"]:
                    raise GovernmentError("Ministry directive references a mismatched legal-basis event.")
                if source.get("proposed_by") != minister_id:
                    raise GovernmentError("Ministry directive proposer does not match the responsible minister.")
                state["directives"][directive_id] = {
                    "directive_id": directive_id,
                    "government_id": government_id,
                    "ministry_id": ministry["ministry_id"],
                    "portfolio": portfolio,
                    "minister_id": minister_id,
                    "minister_name": ministry["minister_name"],
                    "title": _text(source.get("title"), "directive title"),
                    "instruction": self._long_text(source.get("instruction"), "directive instruction"),
                    "target": _text(source.get("target"), "directive target"),
                    "legal_basis_law_id": legal_basis_law_id,
                    "legal_basis_event_id": law["event_id"],
                    "legal_basis_category": law["category"],
                    "request_reference": _text(source.get("request_reference"), "request_reference"),
                    "proposed_by": minister_id,
                    "proposed_at": event["occurred_at"],
                    "proposal_event_id": event["event_id"],
                    "status": "PROPOSED",
                    "approval_reference": "",
                    "approved_at": "",
                    "approval_event_id": "",
                    "rejection_reason": "",
                    "agent_assignment_created": False,
                    "financial_operation_created": False,
                    "execution_status": "NOT_STARTED",
                }

            elif kind == "government.ministry_directive_approved":
                directive_id = _identifier(payload.get("directive_id"), "directive_id")
                directive = state["directives"].get(directive_id)
                if directive is None or directive["status"] != "PROPOSED":
                    raise GovernmentError("Only a PROPOSED ministry directive can be approved.")
                government = state["governments"][directive["government_id"]]
                if government["status"] != "ACTIVE":
                    raise GovernmentError("A ministry directive cannot be approved after its government leaves office.")
                self._active_term(
                    parliaments[government["parliament_id"]],
                    event["occurred_at"],
                )
                if payload.get("proposal_event_id") != directive["proposal_event_id"]:
                    raise GovernmentError("Directive approval does not reference its original proposal event.")
                if payload.get("approved_by") != "OWNER":
                    raise GovernmentError("Ministry directive approval requires the owner.")
                law = self._require_active_law(
                    directive["legal_basis_law_id"],
                    event["occurred_at"],
                    event_sequence,
                )
                if law["event_id"] != directive["legal_basis_event_id"]:
                    raise GovernmentError("Ministry directive legal basis changed before approval.")
                directive["status"] = "APPROVED_AWAITING_AGENT_ASSIGNMENT"
                directive["approval_reference"] = _text(payload.get("approval_reference"), "approval_reference")
                directive["approved_at"] = event["occurred_at"]
                directive["approval_event_id"] = event["event_id"]

            elif kind == "government.ministry_directive_rejected":
                directive_id = _identifier(payload.get("directive_id"), "directive_id")
                directive = state["directives"].get(directive_id)
                if directive is None or directive["status"] != "PROPOSED":
                    raise GovernmentError("Only a PROPOSED ministry directive can be rejected.")
                if payload.get("proposal_event_id") != directive["proposal_event_id"]:
                    raise GovernmentError("Directive rejection does not reference its original proposal event.")
                if payload.get("rejected_by") != "OWNER":
                    raise GovernmentError("Ministry directive rejection requires the owner.")
                directive["status"] = "REJECTED"
                directive["rejection_reason"] = _text(payload.get("reason"), "rejection reason")
                directive["rejected_at"] = event["occurred_at"]

            elif kind == "government.confidence_vote_certified":
                government = state["governments"].get(payload.get("government_id"))
                if government is None or government["status"] != "CONFIDENCE_VOTING":
                    raise GovernmentError("Only a closed confidence vote can be certified.")
                vote = government["confidence_vote"]
                if vote["status"] != "CLOSED":
                    raise GovernmentError("Confidence vote must be closed before certification.")
                expected = self._confidence_result(
                    parliaments[government["parliament_id"]],
                    vote,
                    event["occurred_at"],
                )
                result = payload.get("result")
                if not isinstance(result, dict) or _canonical(result) != _canonical(expected):
                    raise GovernmentError("Certified confidence result does not match recorded ballots.")
                vote["status"] = "CERTIFIED"
                vote["result"] = expected
                government["confidence_result"] = expected
                government["certified_at"] = event["occurred_at"]
                government["status"] = expected["government_status"]

        return state

    def propose_government(
        self,
        government_id: str,
        parliament_id: str,
        prime_minister_id: str,
        ministers: list[dict[str, str]],
        approval_reference: str,
        owner_secret: str,
    ) -> dict[str, Any]:
        self._verify_owner(owner_secret)
        government_id = _identifier(government_id, "government_id")
        parliament_id = _identifier(parliament_id, "parliament_id")
        approval_reference = _text(approval_reference, "approval_reference")
        parliament = self.parliament._load_state()["parliaments"].get(parliament_id)
        if parliament is None:
            raise GovernmentError(f"Unknown parliament: {parliament_id}.")
        self._active_term(parliament, utc_iso(self.engine.simulation_time))
        normalised, parties = self._cabinet(parliament, prime_minister_id, ministers)
        existing = self._load_state()["governments"]
        if government_id in existing:
            raise GovernmentError(f"Government already exists: {government_id}.")
        for current in existing.values():
            if current["parliament_id"] != parliament_id:
                continue
            if current["status"] in {"PROPOSED", "CONFIDENCE_VOTING"}:
                raise GovernmentError("This parliament already has a pending government proposal.")
            if current["status"] == "ACTIVE" and self.get_government(current["government_id"])["status"] == "ACTIVE":
                raise GovernmentError("An active government must leave office before another cabinet is proposed.")
        source = {
            "government_id": government_id,
            "parliament_id": parliament_id,
            "prime_minister_id": prime_minister_id,
            "ministers": normalised,
            "coalition_party_ids": parties,
            "approval_reference": approval_reference,
            "proposed_by": "OWNER",
        }
        payload = self._sign("government.cabinet_proposed", {"government": source}, owner_secret)
        event = self.engine.record_domain_event("government.cabinet_proposed", payload)
        return {
            **source,
            "status": "PROPOSED",
            "term_start": parliament["term_start"],
            "term_end": parliament["term_end"],
            "proposed_at": event.occurred_at,
            "official_world_modified": False,
        }

    def open_confidence_vote(
        self,
        government_id: str,
        opens_at: str,
        closes_at: str,
        quorum_bps: int,
        passage_bps: int,
        owner_secret: str,
    ) -> dict[str, Any]:
        self._verify_owner(owner_secret)
        government_id = _identifier(government_id, "government_id")
        government = self._load_state()["governments"].get(government_id)
        if government is None or government["status"] != "PROPOSED":
            raise GovernmentError("Only a PROPOSED government can enter a confidence vote.")
        parliament = self.parliament._load_state()["parliaments"][government["parliament_id"]]
        opening, closing = parse_datetime(opens_at), parse_datetime(closes_at)
        if opening < self.engine.simulation_time or closing <= opening:
            raise GovernmentError("Confidence vote must open now or later and close after opening.")
        if opening < parse_datetime(parliament["term_start"]) or closing > parse_datetime(parliament["term_end"]):
            raise GovernmentError("Confidence vote must fit inside the parliamentary term.")
        if type(quorum_bps) is not int or not 1 <= quorum_bps <= 10000:
            raise GovernmentError("Confidence vote quorum must be between 1 and 10000 basis points.")
        if type(passage_bps) is not int or not 5000 <= passage_bps <= 10000:
            raise GovernmentError("Confidence vote threshold must be between 5000 and 10000 basis points.")
        payload = self._sign(
            "government.confidence_vote_opened",
            {
                "government_id": government_id,
                "opens_at": utc_iso(opening),
                "closes_at": utc_iso(closing),
                "quorum_bps": quorum_bps,
                "passage_bps": passage_bps,
                "member_ids": list(parliament["members"]),
            },
            owner_secret,
        )
        event = self.engine.record_domain_event("government.confidence_vote_opened", payload)
        return {
            "opened": True,
            "government_id": government_id,
            "status": "CONFIDENCE_VOTING",
            "opens_at": utc_iso(opening),
            "closes_at": utc_iso(closing),
            "event_id": event.event_id,
        }

    def cast_confidence_vote(self, government_id: str, member_token: str, choice: str) -> dict[str, Any]:
        government_id = _identifier(government_id, "government_id")
        choice = str(choice).strip().upper()
        if choice not in {"FOR", "AGAINST", "ABSTAIN"}:
            raise GovernmentError("Confidence choice must be FOR, AGAINST or ABSTAIN.")
        government = self._load_state()["governments"].get(government_id)
        if government is None or government["status"] != "CONFIDENCE_VOTING":
            raise GovernmentError("Confidence ballots can be cast only during an OPEN confidence vote.")
        vote = government["confidence_vote"]
        now = utc_iso(self.engine.simulation_time)
        if now < vote["opens_at"] or now >= vote["closes_at"]:
            raise GovernmentError("Confidence voting is outside its configured period.")
        parliament = self.parliament._load_state()["parliaments"][government["parliament_id"]]
        try:
            token_hash = self.parliament._member_token_hash(government["parliament_id"], member_token)
        except ParliamentError as exc:
            raise GovernmentError(str(exc)) from exc
        member_id = parliament["member_token_hashes"].get(token_hash)
        if member_id is None or member_id not in vote["member_snapshot"]:
            raise GovernmentError("Member token is invalid or not registered in this confidence vote.")
        if member_id in vote["votes"]:
            raise GovernmentError("This member has already voted on the confidence motion.")
        event = self.engine.record_domain_event(
            "government.confidence_ballot_cast",
            {
                "government_id": government_id,
                "member_id": member_id,
                "member_token_hash": token_hash,
                "choice": choice,
            },
        )
        return {
            "accepted": True,
            "government_id": government_id,
            "member_id": member_id,
            "choice": choice,
            "event_id": event.event_id,
            "member_token_stored_in_plaintext": False,
        }

    def close_confidence_vote(self, government_id: str, owner_secret: str) -> dict[str, Any]:
        self._verify_owner(owner_secret)
        government_id = _identifier(government_id, "government_id")
        government = self._load_state()["governments"].get(government_id)
        if government is None or government["status"] != "CONFIDENCE_VOTING":
            raise GovernmentError("Only an OPEN confidence vote can be closed.")
        if self.engine.simulation_time < parse_datetime(government["confidence_vote"]["closes_at"]):
            raise GovernmentError("Confidence vote cannot close before its configured closing time.")
        payload = self._sign("government.confidence_vote_closed", {"government_id": government_id}, owner_secret)
        event = self.engine.record_domain_event("government.confidence_vote_closed", payload)
        return {"closed": True, "government_id": government_id, "closed_at": event.occurred_at}

    def certify_confidence_vote(self, government_id: str, owner_secret: str) -> dict[str, Any]:
        self._verify_owner(owner_secret)
        government_id = _identifier(government_id, "government_id")
        government = self._load_state()["governments"].get(government_id)
        if government is None or government["status"] != "CONFIDENCE_VOTING":
            raise GovernmentError("Only a closed confidence vote can be certified.")
        if government["confidence_vote"]["status"] != "CLOSED":
            raise GovernmentError("Confidence vote must be closed before certification.")
        parliament = self.parliament._load_state()["parliaments"][government["parliament_id"]]
        result = self._confidence_result(
            parliament,
            government["confidence_vote"],
            utc_iso(self.engine.simulation_time),
        )
        payload = self._sign(
            "government.confidence_vote_certified",
            {"government_id": government_id, "result": result},
            owner_secret,
        )
        event = self.engine.record_domain_event("government.confidence_vote_certified", payload)
        return {
            "certified": True,
            "government_id": government_id,
            "status": result["government_status"],
            "result": result,
            "event_id": event.event_id,
            "official_world_modified": False,
        }

    def get_government(self, government_id: str) -> dict[str, Any]:
        government_id = _identifier(government_id, "government_id")
        government = self._load_state()["governments"].get(government_id)
        if government is None:
            raise GovernmentError(f"Unknown government: {government_id}.")
        result = dict(government)
        if result["status"] == "ACTIVE" and self.engine.simulation_time >= parse_datetime(result["term_end"]):
            result["status"] = "EXPIRED"
        return result

    def _directive_execution_index(self) -> dict[str, dict[str, Any]]:
        from .companies import CompanySimulator

        linked: dict[str, dict[str, Any]] = {}
        for item in CompanySimulator(self.engine).list_work_items():
            source = item.get("source_reference")
            if not isinstance(source, dict) or source.get("source_type") != "GOVERNMENT_DIRECTIVE":
                continue
            directive_id = source.get("source_id")
            if not isinstance(directive_id, str) or not directive_id:
                continue
            if directive_id in linked:
                raise GovernmentError(
                    f"Ministry directive {directive_id} has duplicate execution work items."
                )
            linked[directive_id] = item
        return linked

    @staticmethod
    def _with_execution_state(
        directive: dict[str, Any],
        item: dict[str, Any] | None,
    ) -> dict[str, Any]:
        if directive["status"] == "SUSPENDED_GOVERNMENT_DISMISSED":
            execution_status = "SUSPENDED"
        elif directive["status"] == "PROPOSED":
            execution_status = "AWAITING_APPROVAL"
        elif directive["status"] == "REJECTED":
            execution_status = "NOT_EXECUTABLE"
        elif item is None:
            execution_status = "AWAITING_WORK_ITEM"
        else:
            execution_status = {
                "OPEN": "AWAITING_ASSIGNMENT",
                "ASSIGNED": "ASSIGNED",
                "IN_PROGRESS": "IN_PROGRESS",
                "SUBMITTED_FOR_REVIEW": "SUBMITTED_FOR_REVIEW",
                "ACCEPTED": "COMPLETED",
                "CHANGES_REQUESTED": "CHANGES_REQUESTED",
                "FAILED": "FAILED",
                "CANCELLED": "CANCELLED",
            }.get(item.get("status"), "UNKNOWN")

        if item is not None:
            source = item.get("source_reference")
            if not isinstance(source, dict) or (
                source.get("source_event_id") != directive.get("approval_event_id")
                or source.get("legal_basis_id") != directive.get("legal_basis_law_id")
            ):
                raise GovernmentError(
                    "Execution work item does not match the ministry directive approval and legal basis."
                )

        return {
            **directive,
            "execution_status": execution_status,
            "execution_work_item_id": item.get("work_item_id") if item else None,
            "execution_work_item_status": item.get("status") if item else None,
            "execution_organization_id": item.get("organization_id") if item else None,
            "execution_department": item.get("department") if item else None,
            "assigned_agent_id": item.get("assignee_id") if item else None,
            "agent_assignment_created": bool(item and item.get("assignee_id")),
            "financial_operation_created": False,
        }

    def report(self) -> dict[str, Any]:
        state = self._load_state()
        now = self.engine.simulation_time
        governments = []
        for source in state["governments"].values():
            government = dict(source)
            if (
                government["status"] == "ACTIVE"
                and now >= parse_datetime(government["term_end"])
            ):
                government["status"] = "EXPIRED"
            governments.append(government)
        execution_items = self._directive_execution_index()
        directives = [
            self._with_execution_state(item, execution_items.get(item["directive_id"]))
            for item in state["directives"].values()
        ]
        ministries = [
            {
                **ministry,
                "government_status": government["status"],
                "directive_count": sum(
                    item["government_id"] == government["government_id"]
                    and item["portfolio"] == ministry["portfolio"]
                    for item in directives
                ),
            }
            for government in governments
            for ministry in government["ministries"].values()
        ]
        return {
            "sandbox": True,
            "official_world_modified": False,
            "government_count": len(governments),
            "active_government_count": sum(item["status"] == "ACTIVE" for item in governments),
            "pending_government_count": sum(item["status"] in {"PROPOSED", "CONFIDENCE_VOTING"} for item in governments),
            "governments": governments,
            "ministry_count": len(ministries),
            "ministries": ministries,
            "ministry_directive_count": len(directives),
            "pending_ministry_directive_count": sum(
                item["status"] == "PROPOSED"
                or (
                    item["status"] == "APPROVED_AWAITING_AGENT_ASSIGNMENT"
                    and item["execution_status"] in {
                        "AWAITING_WORK_ITEM", "AWAITING_ASSIGNMENT",
                        "CHANGES_REQUESTED", "FAILED",
                    }
                )
                for item in directives
            ),
            "approved_ministry_directive_count": sum(
                item["status"] in {
                    "APPROVED_AWAITING_AGENT_ASSIGNMENT",
                    "SUSPENDED_GOVERNMENT_DISMISSED",
                }
                for item in directives
            ),
            "ministry_directives": directives,
            "member_tokens_stored_in_plaintext": False,
            "owner_secrets_stored_in_events": False,
        }


    def open_no_confidence_vote(
        self,
        government_id: str,
        motion_id: str,
        opens_at: str,
        closes_at: str,
        quorum_bps: int,
        passage_bps: int,
        owner_secret: str,
    ) -> dict[str, Any]:
        self._verify_owner(owner_secret)
        government_id = _identifier(government_id, "government_id")
        motion_id = _identifier(motion_id, "motion_id")
        government = self._load_state()["governments"].get(government_id)
        if government is None or government["status"] != "ACTIVE":
            raise GovernmentError("A no-confidence motion can target only an ACTIVE government.")
        if government["current_no_confidence_vote"] is not None:
            raise GovernmentError("A no-confidence motion is already pending for this government.")
        if any(item["motion_id"] == motion_id for item in government["no_confidence_votes"]):
            raise GovernmentError(f"No-confidence motion already exists: {motion_id}.")
        parliament = self.parliament._load_state()["parliaments"][government["parliament_id"]]
        opening, closing = parse_datetime(opens_at), parse_datetime(closes_at)
        if opening < self.engine.simulation_time or closing <= opening:
            raise GovernmentError("No-confidence vote must open now or later and close after opening.")
        if opening < parse_datetime(parliament["term_start"]) or closing > parse_datetime(parliament["term_end"]):
            raise GovernmentError("No-confidence vote must fit inside the parliamentary term.")
        if type(quorum_bps) is not int or not 1 <= quorum_bps <= 10000:
            raise GovernmentError("No-confidence quorum must be between 1 and 10000 basis points.")
        if type(passage_bps) is not int or not 5000 <= passage_bps <= 10000:
            raise GovernmentError("No-confidence threshold must be between 5000 and 10000 basis points.")
        payload = self._sign(
            "government.no_confidence_vote_opened",
            {
                "government_id": government_id,
                "motion_id": motion_id,
                "opens_at": utc_iso(opening),
                "closes_at": utc_iso(closing),
                "quorum_bps": quorum_bps,
                "passage_bps": passage_bps,
                "member_ids": list(parliament["members"]),
            },
            owner_secret,
        )
        event = self.engine.record_domain_event(
            "government.no_confidence_vote_opened",
            payload,
        )
        return {
            "opened": True,
            "government_id": government_id,
            "motion_id": motion_id,
            "status": "OPEN",
            "opens_at": utc_iso(opening),
            "closes_at": utc_iso(closing),
            "event_id": event.event_id,
        }

    def cast_no_confidence_vote(
        self,
        government_id: str,
        motion_id: str,
        member_token: str,
        choice: str,
    ) -> dict[str, Any]:
        government_id = _identifier(government_id, "government_id")
        motion_id = _identifier(motion_id, "motion_id")
        choice = str(choice).strip().upper()
        if choice not in {"FOR", "AGAINST", "ABSTAIN"}:
            raise GovernmentError("No-confidence choice must be FOR, AGAINST or ABSTAIN.")
        government = self._load_state()["governments"].get(government_id)
        vote = government.get("current_no_confidence_vote") if government else None
        if government is None or government["status"] != "ACTIVE" or vote is None or vote["status"] != "OPEN":
            raise GovernmentError("No-confidence ballots can be cast only during an OPEN motion against an ACTIVE government.")
        if vote["motion_id"] != motion_id:
            raise GovernmentError("No-confidence ballot references the wrong motion.")
        now = utc_iso(self.engine.simulation_time)
        if now < vote["opens_at"] or now >= vote["closes_at"]:
            raise GovernmentError("No-confidence voting is outside its configured period.")
        parliament = self.parliament._load_state()["parliaments"][government["parliament_id"]]
        try:
            token_hash = self.parliament._member_token_hash(government["parliament_id"], member_token)
        except ParliamentError as exc:
            raise GovernmentError(str(exc)) from exc
        member_id = parliament["member_token_hashes"].get(token_hash)
        if member_id is None or member_id not in vote["member_snapshot"]:
            raise GovernmentError("Member token is invalid or not registered in this no-confidence vote.")
        if member_id in vote["votes"]:
            raise GovernmentError("This member has already voted on this no-confidence motion.")
        event = self.engine.record_domain_event(
            "government.no_confidence_ballot_cast",
            {
                "government_id": government_id,
                "motion_id": motion_id,
                "member_id": member_id,
                "member_token_hash": token_hash,
                "choice": choice,
            },
        )
        return {
            "accepted": True,
            "government_id": government_id,
            "motion_id": motion_id,
            "member_id": member_id,
            "choice": choice,
            "event_id": event.event_id,
            "member_token_stored_in_plaintext": False,
        }

    def close_no_confidence_vote(
        self,
        government_id: str,
        motion_id: str,
        owner_secret: str,
    ) -> dict[str, Any]:
        self._verify_owner(owner_secret)
        government_id = _identifier(government_id, "government_id")
        motion_id = _identifier(motion_id, "motion_id")
        government = self._load_state()["governments"].get(government_id)
        vote = government.get("current_no_confidence_vote") if government else None
        if government is None or government["status"] != "ACTIVE" or vote is None or vote["status"] != "OPEN":
            raise GovernmentError("Only an OPEN no-confidence motion can be closed.")
        if vote["motion_id"] != motion_id:
            raise GovernmentError("No-confidence close references the wrong motion.")
        if self.engine.simulation_time < parse_datetime(vote["closes_at"]):
            raise GovernmentError("No-confidence vote cannot close before its configured closing time.")
        payload = self._sign(
            "government.no_confidence_vote_closed",
            {"government_id": government_id, "motion_id": motion_id},
            owner_secret,
        )
        event = self.engine.record_domain_event(
            "government.no_confidence_vote_closed",
            payload,
        )
        return {
            "closed": True,
            "government_id": government_id,
            "motion_id": motion_id,
            "closed_at": event.occurred_at,
        }

    def certify_no_confidence_vote(
        self,
        government_id: str,
        motion_id: str,
        owner_secret: str,
    ) -> dict[str, Any]:
        self._verify_owner(owner_secret)
        government_id = _identifier(government_id, "government_id")
        motion_id = _identifier(motion_id, "motion_id")
        government = self._load_state()["governments"].get(government_id)
        vote = government.get("current_no_confidence_vote") if government else None
        if government is None or government["status"] != "ACTIVE" or vote is None or vote["status"] != "CLOSED":
            raise GovernmentError("Only a closed no-confidence motion can be certified.")
        if vote["motion_id"] != motion_id:
            raise GovernmentError("No-confidence certification references the wrong motion.")
        parliament = self.parliament._load_state()["parliaments"][government["parliament_id"]]
        base = self._confidence_result(
            parliament,
            vote,
            utc_iso(self.engine.simulation_time),
        )
        result = {
            **base,
            "motion_id": motion_id,
            "motion_type": "NO_CONFIDENCE",
            "government_status": "DISMISSED" if base["vote_status"] == "PASSED" else "ACTIVE",
        }
        payload = self._sign(
            "government.no_confidence_vote_certified",
            {"government_id": government_id, "motion_id": motion_id, "result": result},
            owner_secret,
        )
        event = self.engine.record_domain_event(
            "government.no_confidence_vote_certified",
            payload,
        )
        return {
            "certified": True,
            "government_id": government_id,
            "motion_id": motion_id,
            "status": result["government_status"],
            "result": result,
            "event_id": event.event_id,
            "official_world_modified": False,
        }


    def get_ministries(self, government_id: str) -> dict[str, Any]:
        government = self.get_government(government_id)
        ministries = [
            {
                **ministry,
                "government_status": government["status"],
                "directive_count": sum(
                    directive["government_id"] == government_id
                    and directive["portfolio"] == ministry["portfolio"]
                    for directive in self._load_state()["directives"].values()
                ),
            }
            for ministry in government["ministries"].values()
        ]
        ministries.sort(key=lambda item: (item["portfolio"] != "PRIME_MINISTER", item["portfolio"]))
        return {
            "government_id": government_id,
            "government_status": government["status"],
            "ministry_count": len(ministries),
            "ministries": ministries,
            "sandbox": True,
            "official_world_modified": False,
        }

    def get_ministry_directive(self, directive_id: str) -> dict[str, Any]:
        directive_id = _identifier(directive_id, "directive_id")
        directive = self._load_state()["directives"].get(directive_id)
        if directive is None:
            raise GovernmentError(f"Unknown ministry directive: {directive_id}.")
        item = self._directive_execution_index().get(directive_id)
        return self._with_execution_state(directive, item)

    def propose_ministry_directive(
        self,
        government_id: str,
        portfolio: str,
        directive_id: str,
        title: str,
        instruction: str,
        target: str,
        legal_basis_law_id: str,
        request_reference: str,
        minister_token: str,
    ) -> dict[str, Any]:
        government_id = _identifier(government_id, "government_id")
        directive_id = _identifier(directive_id, "directive_id")
        portfolio = str(portfolio).strip().upper()
        if portfolio not in _PORTFOLIOS:
            raise GovernmentError(f"Unknown ministerial portfolio: {portfolio}.")
        title = _text(title, "directive title")
        instruction = self._long_text(instruction, "directive instruction")
        target = _text(target, "directive target")
        legal_basis_law_id = _identifier(legal_basis_law_id, "legal_basis_law_id")
        request_reference = _text(request_reference, "request_reference")

        state = self._load_state()
        government = state["governments"].get(government_id)
        if government is None or self.get_government(government_id)["status"] != "ACTIVE":
            raise GovernmentError("Ministry directives require an ACTIVE government within its parliamentary term.")
        parliament = self.parliament._load_state()["parliaments"][government["parliament_id"]]
        self._active_term(parliament, utc_iso(self.engine.simulation_time))
        ministry = government["ministries"].get(portfolio)
        if ministry is None or portfolio == "PRIME_MINISTER":
            raise GovernmentError("No minister has been assigned to this ministry portfolio.")
        if directive_id in state["directives"]:
            raise GovernmentError(f"Ministry directive already exists: {directive_id}.")

        parliament = self.parliament._load_state()["parliaments"][government["parliament_id"]]
        try:
            token_hash = self.parliament._member_token_hash(
                government["parliament_id"],
                minister_token,
            )
        except ParliamentError as exc:
            raise GovernmentError(str(exc)) from exc
        authorised_member = parliament["member_token_hashes"].get(token_hash)
        if authorised_member != ministry["minister_id"]:
            raise GovernmentError("Only the elected minister assigned to this portfolio can propose its directive.")

        event_sequence = len(self.engine.state["domain_events"]) + 1
        legal_basis = self._require_active_law(
            legal_basis_law_id,
            utc_iso(self.engine.simulation_time),
            event_sequence,
        )
        source = {
            "directive_id": directive_id,
            "government_id": government_id,
            "ministry_id": ministry["ministry_id"],
            "portfolio": portfolio,
            "minister_id": ministry["minister_id"],
            "title": title,
            "instruction": instruction,
            "target": target,
            "legal_basis_law_id": legal_basis_law_id,
            "legal_basis_event_id": legal_basis["event_id"],
            "request_reference": request_reference,
            "proposed_by": ministry["minister_id"],
        }
        event = self.engine.record_domain_event(
            "government.ministry_directive_proposed",
            {
                "directive": source,
                "member_token_hash": token_hash,
            },
        )
        return {
            **source,
            "status": "PROPOSED",
            "proposed_at": event.occurred_at,
            "event_id": event.event_id,
            "owner_approval_required": True,
            "agent_assignment_created": False,
            "financial_operation_created": False,
        }

    def approve_ministry_directive(
        self,
        directive_id: str,
        approval_reference: str,
        owner_secret: str,
    ) -> dict[str, Any]:
        self._verify_owner(owner_secret)
        directive_id = _identifier(directive_id, "directive_id")
        approval_reference = _text(approval_reference, "approval_reference")
        directive = self._load_state()["directives"].get(directive_id)
        if directive is None or directive["status"] != "PROPOSED":
            raise GovernmentError("Only a PROPOSED ministry directive can be approved.")
        government = self._load_state()["governments"][directive["government_id"]]
        if self.get_government(directive["government_id"])["status"] != "ACTIVE":
            raise GovernmentError("A ministry directive cannot be approved after its government leaves office or its parliamentary term expires.")
        parliament = self.parliament._load_state()["parliaments"][government["parliament_id"]]
        self._active_term(parliament, utc_iso(self.engine.simulation_time))
        event_sequence = len(self.engine.state["domain_events"]) + 1
        law = self._require_active_law(
            directive["legal_basis_law_id"],
            utc_iso(self.engine.simulation_time),
            event_sequence,
        )
        if law["event_id"] != directive["legal_basis_event_id"]:
            raise GovernmentError("Ministry directive legal basis changed before approval.")
        payload = self._sign(
            "government.ministry_directive_approved",
            {
                "directive_id": directive_id,
                "proposal_event_id": directive["proposal_event_id"],
                "approved_by": "OWNER",
                "approval_reference": approval_reference,
            },
            owner_secret,
        )
        event = self.engine.record_domain_event(
            "government.ministry_directive_approved",
            payload,
        )
        return {
            "approved": True,
            "directive_id": directive_id,
            "status": "APPROVED_AWAITING_AGENT_ASSIGNMENT",
            "approval_reference": approval_reference,
            "event_id": event.event_id,
            "agent_assignment_created": False,
            "financial_operation_created": False,
        }

    def reject_ministry_directive(
        self,
        directive_id: str,
        reason: str,
        owner_secret: str,
    ) -> dict[str, Any]:
        self._verify_owner(owner_secret)
        directive_id = _identifier(directive_id, "directive_id")
        reason = self._long_text(reason, "rejection reason", 8, 1000)
        directive = self._load_state()["directives"].get(directive_id)
        if directive is None or directive["status"] != "PROPOSED":
            raise GovernmentError("Only a PROPOSED ministry directive can be rejected.")
        payload = self._sign(
            "government.ministry_directive_rejected",
            {
                "directive_id": directive_id,
                "proposal_event_id": directive["proposal_event_id"],
                "rejected_by": "OWNER",
                "reason": reason,
            },
            owner_secret,
        )
        event = self.engine.record_domain_event(
            "government.ministry_directive_rejected",
            payload,
        )
        return {
            "rejected": True,
            "directive_id": directive_id,
            "status": "REJECTED",
            "reason": reason,
            "event_id": event.event_id,
        }
