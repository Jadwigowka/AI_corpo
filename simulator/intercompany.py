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
        if any(
            event["event_type"] in {
                "company.intercompany.shipment_delivered",
                "company.transport.intercompany_shipment_arrived",
            }
            and isinstance(event["payload"].get("settlement"), dict)
            for event in self.engine.state["domain_events"]
        ):
            from .economy import EconomySimulator

            EconomySimulator(self.engine)
        orders: dict[str, dict[str, Any]] = {}
        shipments: dict[str, dict[str, Any]] = {}
        incoming: dict[str, dict[str, Any]] = {}
        returns: dict[str, dict[str, Any]] = {}
        return_shipments: dict[str, dict[str, Any]] = {}
        transport_links: dict[str, tuple[str, str]] = {}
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
            elif kind == "company.intercompany.return_created":
                returns[payload["return"]["return_id"]] = deepcopy(payload["return"])
            elif kind in {
                "company.intercompany.return_accepted",
                "company.intercompany.return_rejected",
                "company.intercompany.return_cancelled",
            }:
                item = returns.get(payload["return_id"])
                if item:
                    item["status"] = payload["status"]
                    item["updated_at"] = event["occurred_at"]
                    item.setdefault("history", []).append({
                        "status": payload["status"], "at": event["occurred_at"],
                        "actor_id": payload.get("actor_id", "OWNER"),
                        "reason": payload.get("reason", ""),
                    })
            elif kind == "company.intercompany.return_shipment_created":
                return_shipments[payload["shipment"]["shipment_id"]] = deepcopy(payload["shipment"])
                item = returns.get(payload["shipment"]["return_id"])
                if item:
                    item["shipment_id"] = payload["shipment"]["shipment_id"]
            elif kind in {
                "company.intercompany.return_shipment_dispatched",
                "company.intercompany.return_delivered",
                "company.transport.intercompany_return_dispatched",
                "company.transport.intercompany_return_arrived",
            }:
                return_shipment_id = payload.get("trade_return_shipment_id", payload.get("shipment_id"))
                shipment = return_shipments.get(return_shipment_id)
                if shipment:
                    shipment["status"] = payload["status"]
                    shipment["updated_at"] = event["occurred_at"]
                    shipment.setdefault("history", []).append({
                        "status": payload["status"], "at": event["occurred_at"],
                        "actor_id": payload.get("actor_id", "OWNER"),
                        "note": payload.get("note", ""),
                    })
                if kind in {"company.intercompany.return_delivered", "company.transport.intercompany_return_arrived"}:
                    item = returns.get(payload["return_id"])
                    if item:
                        item["status"] = "DELIVERED"
                        item["updated_at"] = event["occurred_at"]
                        item.setdefault("history", []).append({
                            "status": "DELIVERED", "at": event["occurred_at"],
                            "actor_id": payload.get("actor_id", "OWNER"),
                            "reason": "",
                        })
                    key = f'{payload["buyer_organization_id"]}:{payload["product_id"]}'
                    record = incoming.setdefault(key, {
                        "organization_id": payload["buyer_organization_id"],
                        "product_id": payload["product_id"],
                        "product_name": payload["product_name"],
                        "quantity_received": 0,
                    })
                    record["quantity_received"] -= payload["quantity"]
                    record["quantity_returned"] = record.get("quantity_returned", 0) + payload["quantity"]
            elif kind == "company.intercompany.shipment_created":
                shipments[payload["shipment"]["shipment_id"]] = deepcopy(payload["shipment"])
                order = orders.get(payload["shipment"]["order_id"])
                if order:
                    order["shipment_id"] = payload["shipment"]["shipment_id"]
            elif kind == "company.transport.shipment_created":
                freight = payload.get("shipment", {})
                freight_id = freight.get("shipment_id", "")
                reference_type = freight.get("reference_type")
                reference_id = freight.get("reference_id")
                if reference_type in {"INTERCOMPANY_SHIPMENT", "INTERCOMPANY_RETURN"}:
                    transport_links[freight_id] = (reference_type, reference_id)
                if reference_type == "INTERCOMPANY_SHIPMENT":
                    linked = shipments.get(reference_id)
                    if linked is not None and linked["status"] == "PREPARING":
                        linked["transport_shipment_id"] = freight_id
                elif reference_type == "INTERCOMPANY_RETURN":
                    linked = return_shipments.get(reference_id)
                    if linked is not None and linked["status"] == "PREPARING":
                        linked["transport_shipment_id"] = freight_id
            elif kind == "company.transport.shipment_cancelled":
                reference = transport_links.get(payload.get("shipment_id"))
                if reference:
                    reference_type, reference_id = reference
                    if reference_type == "INTERCOMPANY_SHIPMENT":
                        linked = shipments.get(reference_id)
                    else:
                        linked = return_shipments.get(reference_id)
                    if linked is not None and linked.get("transport_shipment_id") == payload.get("shipment_id"):
                        linked.pop("transport_shipment_id", None)
            elif kind in {
                "company.intercompany.shipment_dispatched",
                "company.intercompany.shipment_delivered",
                "company.intercompany.shipment_cancelled",
                "company.transport.intercompany_shipment_dispatched",
                "company.transport.intercompany_shipment_arrived",
            }:
                trade_shipment_id = payload.get("trade_shipment_id", payload.get("shipment_id"))
                shipment = shipments.get(trade_shipment_id)
                if shipment:
                    shipment["status"] = payload["status"]
                    shipment["updated_at"] = event["occurred_at"]
                    shipment.setdefault("history", []).append({
                        "status": payload["status"], "at": event["occurred_at"],
                        "actor_id": payload.get("actor_id", "OWNER"),
                        "note": payload.get("note", ""),
                    })
                if kind in {"company.intercompany.shipment_delivered", "company.transport.intercompany_shipment_arrived"} and "trade_order_id" in payload:
                    order = orders.get(payload["trade_order_id"])
                    if order:
                        if payload.get("payment_status") == "HELD_FREIGHT_ISSUE":
                            order["status"] = "DELIVERED_WITH_ISSUE"
                            order["payment_status"] = "HELD_FREIGHT_ISSUE"
                            order["payment_hold_reason"] = payload.get("payment_hold_reason", "")
                        else:
                            order["status"] = "DELIVERED"
                            if isinstance(payload.get("settlement"), dict):
                                order["payment_status"] = "SETTLED"
                        order["updated_at"] = event["occurred_at"]
                        order.setdefault("history", []).append({
                            "status": order["status"], "at": event["occurred_at"],
                            "actor_id": payload.get("actor_id", "OWNER"),
                            "reason": payload.get("payment_hold_reason", ""),
                        })
                    key = f'{payload["organization_id"]}:{payload["product_id"]}'
                    record = incoming.setdefault(key, {
                        "organization_id": payload["organization_id"],
                        "product_id": payload["product_id"],
                        "product_name": payload["product_name"],
                        "quantity_received": 0,
                    })
                    record["quantity_received"] += payload.get("received_quantity", payload["quantity"])
                    if payload.get("damaged_quantity"):
                        record["quantity_damaged"] = record.get("quantity_damaged", 0) + payload["damaged_quantity"]
            elif kind == "company.intercompany.inventory_received":
                key = f'{payload["organization_id"]}:{payload["product_id"]}'
                record = incoming.setdefault(key, {
                    "organization_id": payload["organization_id"],
                    "product_id": payload["product_id"],
                    "product_name": payload["product_name"],
                    "quantity_received": 0,
                })
                record["quantity_received"] += payload["quantity"]
        return {
            "orders": orders, "shipments": shipments, "incoming_inventory": incoming,
            "returns": returns, "return_shipments": return_shipments,
        }

    def create_order(
        self, buyer_organization_id: str, supplier_organization_id: str,
        product_id: str, quantity: int, *, requested_by: str = "OWNER",
        due_at: str | None = None, buyer_account_id: str | None = None,
    ) -> dict[str, Any]:
        self.companies._organization(buyer_organization_id)
        self.companies._organization(supplier_organization_id)
        if buyer_organization_id == supplier_organization_id:
            raise SimulationError("Buyer and supplier must be different organizations.")
        product = self.companies._get_product(product_id)
        if product["organization_id"] != supplier_organization_id:
            raise SimulationError("The selected product does not belong to the supplier.")
        if buyer_account_id is not None:
            from .economy import EconomySimulator

            buyer_account_id = str(buyer_account_id).strip()
            economy = EconomySimulator(self.engine)
            buyer_account = next(
                (
                    account for account in economy.report()["accounts"]
                    if account["account_id"] == buyer_account_id
                ),
                None,
            )
            if buyer_account is None or (
                buyer_account["owner_type"] != "ORGANIZATION"
                or buyer_account["owner_id"] != buyer_organization_id
                or buyer_account["account_type"] != "ASSET"
                or buyer_account["status"] != "ACTIVE"
            ):
                raise SimulationError(
                    "A priced inter-company order requires an active SRT asset account owned by the buyer organization."
                )
        customer_order = self.companies.create_customer_order(
            supplier_organization_id, product_id, quantity, buyer_organization_id,
            requested_by=requested_by, due_at=due_at,
            buyer_account_id=buyer_account_id,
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
        if buyer_account_id is not None:
            order.update({
                "buyer_account_id": buyer_account_id,
                "seller_account_id": customer_order["seller_account_id"],
                "unit_price_minor": customer_order["unit_price_minor"],
                "total_price_minor": customer_order["total_price_minor"],
                "currency": customer_order["currency"],
            })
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
        if shipment.get("transport_shipment_id"):
            raise SimulationError("This shipment is assigned to freight; dispatch it through transport.")
        order = self._get_order(shipment["order_id"])
        self.engine.record_domain_event("company.intercompany.shipment_dispatched", {
            "shipment_id": shipment_id, "status": "IN_TRANSIT",
            "supplier_order_id": order["supplier_order_id"],
            "actor_id": actor_id, "note": note.strip(),
        })
        return self._get_shipment(shipment_id)

    def deliver_shipment(
        self, shipment_id: str, *, actor_id: str = "OWNER", note: str = "",
        owner_secret: str | None = None,
    ) -> dict[str, Any]:
        shipment = self._get_shipment(shipment_id)
        if shipment["status"] != "IN_TRANSIT":
            raise SimulationError("Only in-transit shipments can be delivered.")
        if shipment.get("transport_shipment_id"):
            raise SimulationError("This shipment is assigned to freight; confirm arrival through transport.")
        order = self._get_order(shipment["order_id"])
        supplier_order = self.companies._get_customer_order(order["supplier_order_id"])
        product = self.companies._get_product(order["product_id"])
        if supplier_order["status"] != "ACCEPTED":
            raise SimulationError("The supplier order is no longer accepted.")
        if product.get("stock_reserved", 0) < order["quantity"] or product.get("stock_quantity", 0) < order["quantity"]:
            raise SimulationError("Reserved finished stock is inconsistent; delivery was blocked.")
        from .logistics import LogisticsSimulator
        logistics = LogisticsSimulator(self.engine)
        buyer_warehouses = [
            warehouse for warehouse in logistics._state()["warehouses"].values()
            if warehouse["organization_id"] == order["buyer_organization_id"]
            and warehouse["status"] == "ACTIVE"
        ]
        destination_warehouse_id = buyer_warehouses[0]["warehouse_id"] if buyer_warehouses else None
        if destination_warehouse_id:
            warehouse_state = logistics._state()
            warehouse = logistics._warehouse(destination_warehouse_id)
            capacity = warehouse.get("capacity_units")
            if capacity is not None and logistics._warehouse_occupancy(
                warehouse_state, destination_warehouse_id
            ) + order["quantity"] > capacity:
                raise SimulationError("Buyer warehouse capacity would be exceeded; delivery was blocked.")
        delivery_payload = {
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
            "destination_warehouse_id": destination_warehouse_id,
        }
        if order.get("buyer_account_id"):
            from .economy import EconomyError, EconomySimulator

            try:
                EconomySimulator(self.engine).settle_customer_order(
                    order["supplier_order_id"],
                    owner_secret or "",
                    actor_id=actor_id,
                    delivery_note=note,
                    intercompany_delivery=delivery_payload,
                )
            except EconomyError as exc:
                raise SimulationError(str(exc)) from exc
        else:
            self.engine.record_domain_event(
                "company.intercompany.shipment_delivered",
                delivery_payload,
            )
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

    def create_return(
        self, order_id: str, quantity: int, reason: str, *, requested_by: str = "OWNER",
    ) -> dict[str, Any]:
        order = self._get_order(order_id)
        if order["status"] != "DELIVERED":
            raise SimulationError("Returns can only be requested for delivered orders.")
        self._validate_reason(reason)
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 1:
            raise SimulationError("Return quantity must be a positive integer.")
        state = self._state()
        already_returned = sum(
            item["quantity"] for item in state["returns"].values()
            if item["order_id"] == order_id and item["status"] in {
                "REQUESTED", "ACCEPTED", "IN_TRANSIT", "DELIVERED"
            }
        )
        if quantity + already_returned > order["quantity"]:
            raise SimulationError("Return quantity exceeds the delivered quantity not already returned.")
        from .logistics import LogisticsSimulator
        logistics = LogisticsSimulator(self.engine)
        warehouse_allocations = logistics.allocate_customer_order({
            "organization_id": order["buyer_organization_id"],
            "product_id": order["product_id"], "quantity": quantity,
        })
        now = utc_iso(self.engine.simulation_time)
        item = {
            "return_id": f"return-{uuid.uuid4().hex[:16]}",
            "order_id": order_id, "supplier_order_id": order["supplier_order_id"],
            "buyer_organization_id": order["buyer_organization_id"],
            "supplier_organization_id": order["supplier_organization_id"],
            "product_id": order["product_id"], "product_name": order["product_name"],
            "quantity": quantity, "reason": reason.strip(), "status": "REQUESTED",
            "warehouse_allocations": warehouse_allocations,
            "created_at": now, "updated_at": now,
            "history": [{"status": "REQUESTED", "at": now, "actor_id": requested_by, "reason": reason.strip()}],
        }
        self.engine.record_domain_event("company.intercompany.return_created", {"return": item})
        return deepcopy(self._state()["returns"][item["return_id"]])

    def decide_return(
        self, return_id: str, accept: bool, reason: str = "", *, actor_id: str = "OWNER",
    ) -> dict[str, Any]:
        item = self._get_return(return_id)
        if item["status"] != "REQUESTED":
            raise SimulationError("Only requested returns can be decided.")
        if not isinstance(accept, bool):
            raise SimulationError("Return decision must be true or false.")
        if not accept:
            self._validate_reason(reason)
        status = "ACCEPTED" if accept else "REJECTED"
        self.engine.record_domain_event(
            f"company.intercompany.return_{'accepted' if accept else 'rejected'}",
            {"return_id": return_id, "status": status, "actor_id": actor_id,
             "reason": reason.strip() if reason else ""},
        )
        return self._get_return(return_id)

    def create_return_shipment(self, return_id: str, *, actor_id: str = "OWNER") -> dict[str, Any]:
        item = self._get_return(return_id)
        if item["status"] != "ACCEPTED":
            raise SimulationError("A return shipment requires an accepted return.")
        if item.get("shipment_id"):
            raise SimulationError("A shipment already exists for this return.")
        now = utc_iso(self.engine.simulation_time)
        shipment = {
            "shipment_id": f"return-shipment-{uuid.uuid4().hex[:16]}",
            "return_id": return_id, "status": "PREPARING",
            "created_at": now, "updated_at": now,
            "history": [{"status": "PREPARING", "at": now, "actor_id": actor_id}],
        }
        self.engine.record_domain_event("company.intercompany.return_shipment_created", {"shipment": shipment})
        return deepcopy(self._state()["return_shipments"][shipment["shipment_id"]])

    def dispatch_return_shipment(self, shipment_id: str, *, actor_id: str = "OWNER", note: str = "") -> dict[str, Any]:
        shipment = self._get_return_shipment(shipment_id)
        if shipment["status"] != "PREPARING":
            raise SimulationError("Only return shipments being prepared can be dispatched.")
        if shipment.get("transport_shipment_id"):
            raise SimulationError("This return is assigned to freight; dispatch it through transport.")
        item = self._get_return(shipment["return_id"])
        self.engine.record_domain_event("company.intercompany.return_shipment_dispatched", {
            "shipment_id": shipment_id, "return_id": item["return_id"], "status": "IN_TRANSIT",
            "actor_id": actor_id, "note": note.strip(),
        })
        return self._get_return_shipment(shipment_id)

    def deliver_return_shipment(self, shipment_id: str, *, actor_id: str = "OWNER", note: str = "") -> dict[str, Any]:
        shipment = self._get_return_shipment(shipment_id)
        if shipment["status"] != "IN_TRANSIT":
            raise SimulationError("Only in-transit return shipments can be delivered.")
        if shipment.get("transport_shipment_id"):
            raise SimulationError("This return is assigned to freight; confirm arrival through transport.")
        item = self._get_return(shipment["return_id"])
        available = self._state()["incoming_inventory"].get(
            f'{item["buyer_organization_id"]}:{item["product_id"]}', {}
        ).get("quantity_received", 0)
        if item["status"] != "ACCEPTED" or available < item["quantity"]:
            raise SimulationError("Return is not accepted or buyer inventory is insufficient.")
        from .logistics import LogisticsSimulator
        logistics = LogisticsSimulator(self.engine)
        supplier_warehouses = [
            warehouse for warehouse in logistics._state()["warehouses"].values()
            if warehouse["organization_id"] == item["supplier_organization_id"]
            and warehouse["status"] == "ACTIVE"
        ]
        destination_warehouse_id = (
            supplier_warehouses[0]["warehouse_id"] if supplier_warehouses else None
        )
        if destination_warehouse_id:
            warehouse_state = logistics._state()
            warehouse = logistics._warehouse(destination_warehouse_id)
            capacity = warehouse.get("capacity_units")
            if capacity is not None and logistics._warehouse_occupancy(
                warehouse_state, destination_warehouse_id
            ) + item["quantity"] > capacity:
                raise SimulationError("Supplier warehouse capacity would be exceeded; return receipt was blocked.")
        self.engine.record_domain_event("company.intercompany.return_delivered", {
            "shipment_id": shipment_id, "status": "DELIVERED",
            "destination_warehouse_id": destination_warehouse_id,
            "return_id": item["return_id"], "order_id": item["supplier_order_id"],
            "buyer_organization_id": item["buyer_organization_id"],
            "supplier_organization_id": item["supplier_organization_id"],
            "product_id": item["product_id"], "product_name": item["product_name"],
            "quantity": item["quantity"], "actor_id": actor_id, "note": note.strip(),
        })
        return self._get_return_shipment(shipment_id)

    def list_returns(self, organization_id: str | None = None) -> list[dict[str, Any]]:
        return sorted([
            deepcopy(item) for item in self._state()["returns"].values()
            if organization_id is None or organization_id in {
                item["buyer_organization_id"], item["supplier_organization_id"]
            }
        ], key=lambda item: (item["created_at"], item["return_id"]))

    def list_return_shipments(self) -> list[dict[str, Any]]:
        return sorted(
            [deepcopy(item) for item in self._state()["return_shipments"].values()],
            key=lambda item: (item["created_at"], item["shipment_id"]),
        )

    def _get_return(self, return_id: str) -> dict[str, Any]:
        item = self._state()["returns"].get(return_id)
        if item is None:
            raise SimulationError(f"Unknown return: {return_id}")
        return item

    def _get_return_shipment(self, shipment_id: str) -> dict[str, Any]:
        item = self._state()["return_shipments"].get(shipment_id)
        if item is None:
            raise SimulationError(f"Unknown return shipment: {shipment_id}")
        return item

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
