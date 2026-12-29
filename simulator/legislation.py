from __future__ import annotations

import json
import re
from typing import Any

from .economy import EconomyError, EconomySimulator
from .engine import SimulationEngine, parse_datetime
from .parliament import ParliamentError, ParliamentSimulator
from .store import utc_iso


_IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_OWNER_EVENTS = {
    "government.law_promulgated",
    "government.law_repealed",
}


class LegislationError(RuntimeError):
    pass


def _identifier(value: Any, label: str) -> str:
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise LegislationError(f"{label} must contain 1–128 safe characters.")
    return value


def _text(value: Any, label: str, minimum: int = 1, maximum: int = 30000) -> str:
    if not isinstance(value, str):
        raise LegislationError(f"{label} must be text.")
    value = value.strip()
    if not minimum <= len(value) <= maximum:
        raise LegislationError(f"{label} must contain {minimum}–{maximum} characters.")
    return value


def _canonical(value: Any) -> str:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False,
    )


class LegislationSimulator:
    """Sandbox-only immutable legal-act registry; no automatic domain effects."""

    def __init__(self, engine: SimulationEngine):
        if not engine.sandbox:
            raise LegislationError("Legislation registry operates only in the isolated sandbox.")
        self.engine = engine
        self.economy = EconomySimulator(engine, eager_load=False)
        self.parliament = ParliamentSimulator(engine)

    def _verify_owner(self, secret: str) -> None:
        try:
            self.economy._verify_owner_secret(secret)
        except EconomyError as exc:
            raise LegislationError(str(exc)) from exc

    def _sign(
        self,
        event_type: str,
        payload: dict[str, Any],
        owner_secret: str,
    ) -> dict[str, Any]:
        try:
            signed = dict(payload)
            signed["owner_signature"] = self.economy._sign_owner_payload(
                event_type, signed, owner_secret
            )
            return signed
        except EconomyError as exc:
            raise LegislationError(str(exc)) from exc

    def _verify_event(self, event_type: str, payload: dict[str, Any]) -> None:
        try:
            self.economy._verify_owner_payload_signature(event_type, payload)
        except EconomyError as exc:
            raise LegislationError(str(exc)) from exc

    @staticmethod
    def _status(
        law: dict[str, Any],
        now: str,
        event_sequence: int | None = None,
    ) -> str:
        repeal_sequence = law.get("repeal_event_sequence")
        if law["repealed_at"]:
            if event_sequence is not None and repeal_sequence is not None:
                if event_sequence >= repeal_sequence:
                    return "REPEALED"
            elif now >= law["repealed_at"]:
                return "REPEALED"
        if now >= law["effective_at"]:
            return "ACTIVE"
        return "SCHEDULED"

    def _load_state(self) -> dict[str, Any]:
        state = {"laws": {}, "bill_ids": set()}
        for event_sequence, event in enumerate(
            self.engine.state["domain_events"],
            start=1,
        ):
            event_type = event["event_type"]
            payload = event["payload"]
            if event_type in _OWNER_EVENTS:
                self._verify_event(event_type, payload)

            if event_type == "government.law_promulgated":
                source = payload.get("law")
                if not isinstance(source, dict):
                    raise LegislationError("Stored legal act is invalid.")
                law_id = _identifier(source.get("law_id"), "law_id")
                bill_id = _identifier(source.get("bill_id"), "bill_id")
                if law_id in state["laws"]:
                    raise LegislationError(f"Legal act already exists: {law_id}")
                if bill_id in state["bill_ids"]:
                    raise LegislationError(f"Parliamentary bill was already promulgated: {bill_id}")
                try:
                    bill = self.parliament.get_bill(bill_id)
                except ParliamentError as exc:
                    raise LegislationError(str(exc)) from exc
                if bill["status"] != "PASSED" or not bill["vote"] or bill["vote"]["status"] != "CERTIFIED":
                    raise LegislationError("Only a bill with a certified PASSED vote can be promulgated.")
                if source.get("parliament_id") != bill["parliament_id"]:
                    raise LegislationError("Promulgated act references a different parliament than its bill.")
                if source.get("title") != bill["title"] or source.get("text") != bill["text"]:
                    raise LegislationError("Promulgated act text must be an exact copy of the passed bill.")
                category = _text(source.get("category"), "law category", 2, 80)
                publication_reference = _text(
                    source.get("publication_reference"), "publication_reference", 3, 160
                )
                effective_at = utc_iso(parse_datetime(source.get("effective_at")))
                if effective_at < event["occurred_at"]:
                    raise LegislationError("A legal act cannot take effect before its promulgation event.")
                if source.get("promulgated_by") != "OWNER":
                    raise LegislationError("Legal promulgation requires explicit owner authorization.")
                if source.get("bill_vote_event_id") != bill["vote"].get("certification_event_id"):
                    raise LegislationError("Promulgation references a mismatched parliamentary certification time.")
                state["laws"][law_id] = {
                    "law_id": law_id,
                    "bill_id": bill_id,
                    "parliament_id": bill["parliament_id"],
                    "title": bill["title"],
                    "text": bill["text"],
                    "category": category,
                    "publication_reference": publication_reference,
                    "promulgated_by": "OWNER",
                    "promulgated_at": event["occurred_at"],
                    "effective_at": effective_at,
                    "source_bill_status": bill["status"],
                    "bill_result": dict(bill["vote"]["result"]),
                    "bill_vote_event_id": source["bill_vote_event_id"],
                    "repealed_at": "",
                    "repeal_reason": "",
                    "repeal_reference": "",
                    "event_id": event["event_id"],
                    "event_sequence": event_sequence,
                }
                state["bill_ids"].add(bill_id)

            elif event_type == "government.law_repealed":
                law_id = _identifier(payload.get("law_id"), "law_id")
                law = state["laws"].get(law_id)
                if law is None:
                    raise LegislationError("Cannot repeal an unknown legal act.")
                if law["repealed_at"]:
                    raise LegislationError(f"Legal act is already repealed: {law_id}")
                law["repealed_at"] = event["occurred_at"]
                law["repeal_event_sequence"] = event_sequence
                law["repeal_reason"] = _text(payload.get("reason"), "repeal reason", 12, 1000)
                law["repeal_reference"] = _text(
                    payload.get("repeal_reference"), "repeal_reference", 3, 160
                )
                law["repeal_event_id"] = event["event_id"]

        return state

    def promulgate_bill(
        self,
        bill_id: str,
        law_id: str,
        category: str,
        publication_reference: str,
        effective_at: str,
        owner_secret: str,
    ) -> dict[str, Any]:
        self._verify_owner(owner_secret)
        bill_id = _identifier(bill_id, "bill_id")
        law_id = _identifier(law_id, "law_id")
        category = _text(category, "law category", 2, 80)
        publication_reference = _text(
            publication_reference, "publication_reference", 3, 160
        )
        effective = parse_datetime(effective_at)
        if effective < self.engine.simulation_time:
            raise LegislationError("Effective date cannot be in the past.")
        state = self._load_state()
        if law_id in state["laws"]:
            raise LegislationError(f"Legal act already exists: {law_id}")
        if bill_id in state["bill_ids"]:
            raise LegislationError(f"Parliamentary bill was already promulgated: {bill_id}")
        try:
            bill = self.parliament.get_bill(bill_id)
        except ParliamentError as exc:
            raise LegislationError(str(exc)) from exc
        if bill["status"] != "PASSED" or not bill["vote"] or bill["vote"]["status"] != "CERTIFIED":
            raise LegislationError("Only a bill with a certified PASSED vote can be promulgated.")
        law = {
            "law_id": law_id,
            "bill_id": bill_id,
            "parliament_id": bill["parliament_id"],
            "title": bill["title"],
            "text": bill["text"],
            "category": category,
            "publication_reference": publication_reference,
            "promulgated_by": "OWNER",
            "effective_at": utc_iso(effective),
            "bill_vote_event_id": bill["vote"]["certification_event_id"],
        }
        payload = self._sign(
            "government.law_promulgated",
            {"law": law},
            owner_secret,
        )
        event = self.engine.record_domain_event(
            "government.law_promulgated",
            payload,
        )
        return {
            **law,
            "promulgated_at": event.occurred_at,
            "status": self._status(
                {"effective_at": law["effective_at"], "repealed_at": ""},
                utc_iso(self.engine.simulation_time),
            ),
            "event_id": event.event_id,
            "law_changes_automatic_policy": False,
        }

    def repeal_law(
        self,
        law_id: str,
        reason: str,
        repeal_reference: str,
        owner_secret: str,
    ) -> dict[str, Any]:
        self._verify_owner(owner_secret)
        law_id = _identifier(law_id, "law_id")
        reason = _text(reason, "repeal reason", 12, 1000)
        repeal_reference = _text(repeal_reference, "repeal_reference", 3, 160)
        state = self._load_state()
        law = state["laws"].get(law_id)
        if law is None:
            raise LegislationError(f"Unknown legal act: {law_id}")
        if law["repealed_at"]:
            raise LegislationError(f"Legal act is already repealed: {law_id}")
        payload = self._sign(
            "government.law_repealed",
            {
                "law_id": law_id,
                "reason": reason,
                "repeal_reference": repeal_reference,
            },
            owner_secret,
        )
        event = self.engine.record_domain_event("government.law_repealed", payload)
        return {
            "repealed": True,
            "law_id": law_id,
            "repealed_at": event.occurred_at,
            "reason": reason,
            "repeal_reference": repeal_reference,
            "status": "REPEALED",
            "event_id": event.event_id,
        }

    def get_law(
        self,
        law_id: str,
        *,
        at: str | None = None,
        event_sequence: int | None = None,
    ) -> dict[str, Any]:
        law_id = _identifier(law_id, "law_id")
        law = self._load_state()["laws"].get(law_id)
        if law is None:
            raise LegislationError(f"Unknown legal act: {law_id}")
        at_time = utc_iso(parse_datetime(at)) if at is not None else utc_iso(
            self.engine.simulation_time
        )
        if event_sequence is not None and (
            type(event_sequence) is not int or event_sequence < law["event_sequence"]
        ):
            raise LegislationError("Legal act had not yet been promulgated at the requested event sequence.")
        result = dict(law)
        result["status"] = self._status(law, at_time, event_sequence)
        result["status_at"] = at_time
        result["status_event_sequence"] = event_sequence
        return result

    def report(self) -> dict[str, Any]:
        state = self._load_state()
        now = utc_iso(self.engine.simulation_time)
        laws = []
        for law in state["laws"].values():
            row = dict(law)
            row["status"] = self._status(law, now)
            laws.append(row)
        laws.sort(key=lambda item: (item["effective_at"], item["law_id"]))
        return {
            "sandbox": True,
            "official_world_modified": False,
            "law_count": len(laws),
            "active_law_count": sum(item["status"] == "ACTIVE" for item in laws),
            "scheduled_law_count": sum(item["status"] == "SCHEDULED" for item in laws),
            "repealed_law_count": sum(item["status"] == "REPEALED" for item in laws),
            "laws": laws,
            "legal_effects_automatically_applied": False,
        }
