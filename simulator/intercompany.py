from __future__ import annotations

import uuid
from copy import deepcopy
from typing import Any

from .companies import CompanySimulator
from .engine import SimulationError, SimulationEngine
from .store import utc_iso


class IntercompanySimulator:
    """Non-financial inter-company orders and stock transfers in the sandbox."""

    def __init__(self, engine: SimulationEngine):
        if not engine.sandbox:
            raise SimulationError("Inter-company operations are restricted to the isolated sandbox.")
        self.engine = engine
        self.companies = CompanySimulator(engine)

    def _state(self) -> dict[str, dict[str, Any]]:
        orders: dict[str, dict[str, Any]] = {}
        shipments: dict[str, dict[str, Any]] = {}
        incoming: dict[str, dict[str, Any]] = {}
        for event in self.engine.state["domain_events"]:
            kind = event["event_type"]
            payload = event["payload"]
            if kind == "company.intercompany.order_created":
                orders[payload["order"]["order_id"]] = deepcopy(payload["order"])
            elif kind in {
                "company.intercompany.order_accepted", "company.intercompany.order_rejected",
                "company.intercompany.order_cancelled", "company.intercompany.order_delivered",
            }:
                order = orders.get(payload["order_id"])
                if order:
                    order["status"] = payload["status"]
                    order["updated_at"] = event["occurred_at"]
                    order.setdefault("history", []).append({
                        "status": payload["status"], "at": event["occurred_at"],
                        "actor_id": payload.get("actor_id", "OWNER"),
                        "reason": payload.get("reason", ""),
                    })
            elif kind == "company.intercompany.shipment_created":
                shipments[payload["shipment"]["shipment_id"]] = deepcopy(payload["shipment"])
                order = orders.get(payload["shipment"]["order_id"])
                if order:
                    order["shipment_id"] = payload["shipment"]["shipment_id"]
            elif kind in {
                "company.intercompany.shipment_dispatched", "company.intercompany.shipment_delivered",
                "company.intercompany.shipment_cancelled",
            }:
                shipment = shipments.get(payload["shipment_id"])
                if shipment:
                    shipment["status"] = payload["status"]
                    shipment["updated_at"] = event["occurred_at"]
                    shipment.setdefault("history", []).append({
                        "status": payload["status"], "at": event["occurred_at"],
                        "actor_id": payload.get("actor_id", "OWNER"),
                        "note": payload.get("note", ""),
                    })
                if kind == "company.intercompany.shipment_delivered":
                    order = orders.get(payload["trade_order_id"])
                    if order:
                        order["status"] = "DELIVERED"
                        order["updated_at"] = event["occurred_at"]
                        order.setdefault("history", []).append({
                            "status": "DELIVERED", "at": event["occurred_at"],
                            "actor_id": payload.get("actor_id", "OWNER"),
                            "reason": "",
                        })
                    key = f'{payload["organization_id"]}:{payload["product_id"]}'
                    record = incoming.setdefault(key, {
                        "organization_id": payload["organization_id"],
                        "product_id": payload["product_id"],
                        "product_name": payload["product_name"],
                        "quantity_received": 0,
                    })
                    record["quantity_received"] += payload["quantity"]
            elif kind == "company.intercompany.inventory_received":
                key = f'{payload["organization_id"]}:{payload["product_id"]}'
                record = incoming.setdefault(key, {
                    "organization_id": payload["organization_id"],
                    "product_id": payload["product_id"],
                    "product_name": payload["product_name"],
                    "quantity_received": 0,
                })
                record["quantity_received"] += payload["quantity"]
        return {"orders": orders, "shipments": shipments, "incoming_inventory": incoming}

    def create_order(
        self, buyer_organization_id: str, supplier_organization_id: str,
        product_id: str, quantity: int, *, requested_by: str = "OWNER",
        due_at: str | None = None,
    ) -> dict[str, Any]:
        self.companies._organization(buyer_organization_id)
        self.companies._organization(supplier_organization_id)
        if buyer_organization_id == supplier_organization_id:
            raise SimulationError("Buyer and supplier must be different organizations.")
        product = self.companies._get_product(product_id)
        if product["organization_id"] != supplier_organization_id:
            raise SimulationError("The selected product does not belong to the supplier.")
        customer_order = self.companies.create_customer_order(
            supplier_organization_id, product_id, quantity, buyer_organization_id,
            requested_by=requested_by, due_at=due_at,
        )
        now = utc_iso(self.engine.simulation_time)
        order = {
            "order_id": f"trade-{uuid.uuid4().hex[:16]}",
            "supplier_order_id": customer_order["order_id"],
            "buyer_organization_id": buyer_organization_id,
            "supplier_organization_id": supplier_organization_id,
            "product_id": product_id,
            "product_name": product["name"],
            "quantity": quantity,
            "status": "REQUESTED",
            "created_at": now,
            "updated_at": now,
            "history": [{"status": "REQUESTED", "at": now, "actor_id": requested_by}],
        }
        self.engine.record_domain_event("company.intercompany.order_created", {"order": order})
        return deepcopy(self._state()["orders"][order["order_id"]])

    def accept_order(self, order_id: str, *, actor_id: str = "OWNER") -> dict[str, Any]:
        order = self._get_order(order_id)
        if order["status"] != "REQUESTED":
            raise SimulationError("Only requested inter-company orders can be accepted.")
        self.companies.accept_customer_order(order["supplier_order_id"], actor_id=actor_id)
        self.engine.record_domain_event("company.intercompany.order_accepted", {
            "order_id": order_id, "status": "ACCEPTED", "actor_id": actor_id,
        })
        return self._get_order(order_id)

    def reject_order(self, order_id: str, reason: str, *, actor_id: str = "OWNER") -> dict[str, Any]:
        order = self._get_order(order_id)
        if order["status"] != "REQUESTED":
            raise SimulationError("Only requested inter-company orders can be rejected.")
        self._validate_reason(reason)
        self.companies.cancel_customer_order(order["supplier_order_id"], reason, actor_id=actor_id)
        self.engine.record_domain_event("company.intercompany.order_rejected", {
            "order_id": order_id, "status": "REJECTED", "actor_id": actor_id,
            "reason": reason.strip(),
        })
        return self._get_order(order_id)

    def create_shipment(self, order_id: str, *, actor_id: str = "OWNER") -> dict[str, Any]:
        order = self._get_order(order_id)
        if order["status"] != "ACCEPTED":
            raise SimulationError("A shipment can only be prepared for an accepted order.")
        if order.get("shipment_id"):
            raise SimulationError("A shipment already exists for this order.")
        now = utc_iso(self.engine.simulation_time)
        shipment = {
            "shipment_id": f"shipment-{uuid.uuid4().hex[:16]}",
            "order_id": order_id,
            "status": "PREPARING",
            "created_at": now,
            "updated_at": now,
            "history": [{"status": "PREPARING", "at": now, "actor_id": actor_id}],
        }
        self.engine.record_domain_event("company.intercompany.shipment_created", {"shipment": shipment})
        return deepcopy(self._state()["shipments"][shipment["shipment_id"]])

    def dispatch_shipment(
        self, shipment_id: str, *, actor_id: str = "OWNER", note: str = "",
    ) -> dict[str, Any]:
        shipment = self._get_shipment(shipment_id)
        if shipment["status"] != "PREPARING":
            raise SimulationError("Only shipments being prepared can be dispatched.")
        self.engine.record_domain_event("company.intercompany.shipment_dispatched", {
            "shipment_id": shipment_id, "status": "IN_TRANSIT",
            "actor_id": actor_id, "note": note.strip(),
        })
        return self._get_shipment(shipment_id)

    def deliver_shipment(
        self, shipment_id: str, *, actor_id: str = "OWNER", note: str = "",
    ) -> dict[str, Any]:
        shipment = self._get_shipment(shipment_id)
        if shipment["status"] != "IN_TRANSIT":
            raise SimulationError("Only in-transit shipments can be delivered.")
        order = self._get_order(shipment["order_id"])
        supplier_order = self.companies._get_customer_order(order["supplier_order_id"])
        product = self.companies._get_product(order["product_id"])
        if supplier_order["status"] != "ACCEPTED":
            raise SimulationError("The supplier order is no longer accepted.")
        if product.get("stock_reserved", 0) < order["quantity"] or product.get("stock_quantity", 0) < order["quantity"]:
            raise SimulationError("Reserved finished stock is inconsistent; delivery was blocked.")
        self.engine.record_domain_event("company.intercompany.shipment_delivered", {
            "shipment_id": shipment_id,
            "status": "DELIVERED",
            "actor_id": actor_id,
            "note": note.strip(),
            "order_id": order["supplier_order_id"],
            "trade_order_id": order["order_id"],
            "organization_id": order["buyer_organization_id"],
            "product_id": order["product_id"],
            "product_name": order["product_name"],
            "quantity": order["quantity"],
        })
        return self._get_shipment(shipment_id)

    def cancel_order(self, order_id: str, reason: str, *, actor_id: str = "OWNER") -> dict[str, Any]:
        order = self._get_order(order_id)
        if order["status"] not in {"REQUESTED", "ACCEPTED"}:
            raise SimulationError("Only requested or accepted orders can be cancelled.")
        self._validate_reason(reason)
        if order.get("shipment_id"):
            shipment = self._get_shipment(order["shipment_id"])
            if shipment["status"] != "PREPARING":
                raise SimulationError("A dispatched shipment cannot be cancelled through this operation.")
            self.engine.record_domain_event("company.intercompany.shipment_cancelled", {
                "shipment_id": shipment["shipment_id"], "status": "CANCELLED",
                "actor_id": actor_id, "note": reason.strip(),
            })
        self.companies.cancel_customer_order(order["supplier_order_id"], reason, actor_id=actor_id)
        self.engine.record_domain_event("company.intercompany.order_cancelled", {
            "order_id": order_id, "status": "CANCELLED",
            "actor_id": actor_id, "reason": reason.strip(),
        })
        return self._get_order(order_id)

    def list_orders(self, organization_id: str | None = None) -> list[dict[str, Any]]:
        orders = self._state()["orders"].values()
        return sorted([
            deepcopy(order) for order in orders
            if organization_id is None or organization_id in {
                order["buyer_organization_id"], order["supplier_organization_id"]
            }
        ], key=lambda item: (item["created_at"], item["order_id"]))

    def list_shipments(self) -> list[dict[str, Any]]:
        return sorted(
            [deepcopy(item) for item in self._state()["shipments"].values()],
            key=lambda item: (item["created_at"], item["shipment_id"]),
        )

    def incoming_inventory(self, organization_id: str | None = None) -> list[dict[str, Any]]:
        records = self._state()["incoming_inventory"].values()
        return sorted([
            deepcopy(item) for item in records
            if organization_id is None or item["organization_id"] == organization_id
        ], key=lambda item: (item["organization_id"], item["product_id"]))

    def _get_order(self, order_id: str) -> dict[str, Any]:
        order = self._state()["orders"].get(order_id)
        if order is None:
            raise SimulationError(f"Unknown inter-company order: {order_id}")
        return order

    def _get_shipment(self, shipment_id: str) -> dict[str, Any]:
        shipment = self._state()["shipments"].get(shipment_id)
        if shipment is None:
            raise SimulationError(f"Unknown shipment: {shipment_id}")
        return shipment

    @staticmethod
    def _validate_reason(reason: str) -> None:
        if not isinstance(reason, str) or not 4 <= len(reason.strip()) <= 1000:
            raise SimulationError("Reason must contain 4–1000 characters.")
