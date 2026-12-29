from __future__ import annotations

import math
import uuid
from copy import deepcopy
from datetime import timedelta
from typing import Any

from .companies import CompanySimulator
from .engine import SimulationError, SimulationEngine, parse_datetime
from .logistics import LogisticsSimulator
from .intercompany import IntercompanySimulator
from .store import utc_iso


class TransportSimulator:
    """Sandbox-only carrier, fleet, route and freight incident management."""

    def __init__(self, engine: SimulationEngine):
        if not engine.sandbox:
            raise SimulationError("Transport operations are restricted to the isolated sandbox.")
        self.engine = engine
        self.companies = CompanySimulator(engine)

    def _state(self) -> dict[str, dict[str, Any]]:
        if any(
            event["event_type"] == "company.transport.intercompany_shipment_arrived"
            and isinstance(event["payload"].get("settlement"), dict)
            for event in self.engine.state["domain_events"]
        ):
            from .economy import EconomySimulator

            EconomySimulator(self.engine)
        carriers: dict[str, dict[str, Any]] = {}
        vehicles: dict[str, dict[str, Any]] = {}
        routes: dict[str, dict[str, Any]] = {}
        shipments: dict[str, dict[str, Any]] = {}
        claims: dict[str, dict[str, Any]] = {}
        for event in self.engine.state["domain_events"]:
            kind, payload = event["event_type"], event["payload"]
            if kind == "company.transport.carrier_created":
                item = deepcopy(payload["carrier"])
                carriers[item["carrier_id"]] = item
            elif kind == "company.transport.vehicle_created":
                item = deepcopy(payload["vehicle"])
                vehicles[item["vehicle_id"]] = item
            elif kind == "company.transport.route_created":
                item = deepcopy(payload["route"])
                routes[item["route_id"]] = item
            elif kind == "company.transport.shipment_created":
                item = deepcopy(payload["shipment"])
                shipments[item["shipment_id"]] = item
            elif kind in {
                "company.transport.shipment_dispatched",
                "company.transport.shipment_delayed",
                "company.transport.shipment_incident",
                "company.transport.shipment_arrived",
                "company.transport.shipment_cancelled",
                "company.transport.warehouse_transfer_dispatched",
                "company.transport.warehouse_transfer_arrived",
                "company.transport.intercompany_shipment_dispatched",
                "company.transport.intercompany_shipment_arrived",
                "company.transport.intercompany_return_dispatched",
                "company.transport.intercompany_return_arrived",
            }:
                item = shipments.get(payload["shipment_id"])
                if item:
                    item["status"] = payload["status"]
                    item["updated_at"] = event["occurred_at"]
                    for key in ("estimated_arrival", "delay_hours", "damaged_quantity", "lost_quantity", "incident_note"):
                        if key in payload:
                            item[key] = payload[key]
                    item.setdefault("history", []).append({
                        "status": payload["status"], "at": event["occurred_at"],
                        "actor_id": payload.get("actor_id", "OWNER"),
                        "note": payload.get("note", ""),
                    })
            elif kind == "company.transport.claim_created":
                item = deepcopy(payload["claim"])
                claims[item["claim_id"]] = item
            elif kind in {
                "company.transport.claim_accepted",
                "company.transport.claim_rejected",
            }:
                item = claims.get(payload["claim_id"])
                if item:
                    item["status"] = payload["status"]
                    item["updated_at"] = event["occurred_at"]
                    item["decision_note"] = payload.get("note", "")
                    item.setdefault("history", []).append({
                        "status": payload["status"], "at": event["occurred_at"],
                        "actor_id": payload.get("actor_id", "OWNER"),
                        "note": payload.get("note", ""),
                    })
        return {
            "carriers": carriers, "vehicles": vehicles, "routes": routes,
            "shipments": shipments, "claims": claims,
        }

    @staticmethod
    def _required_text(value: str, label: str, minimum: int = 2, maximum: int = 200) -> str:
        if not isinstance(value, str) or not minimum <= len(value.strip()) <= maximum:
            raise SimulationError(f"{label} must contain {minimum}–{maximum} characters.")
        return value.strip()

    def create_carrier(
        self, organization_id: str, name: str, *,
        contact: str = "", created_by: str = "OWNER",
    ) -> dict[str, Any]:
        self.companies._organization(organization_id)
        item = {
            "carrier_id": f"carrier-{uuid.uuid4().hex[:16]}",
            "organization_id": organization_id,
            "name": self._required_text(name, "Carrier name", 2, 100),
            "contact": str(contact).strip()[:200],
            "status": "ACTIVE",
            "created_at": utc_iso(self.engine.simulation_time),
            "created_by": created_by,
        }
        self.engine.record_domain_event("company.transport.carrier_created", {"carrier": item})
        return deepcopy(self._state()["carriers"][item["carrier_id"]])

    def create_vehicle(
        self, carrier_id: str, name: str, vehicle_type: str,
        capacity_units: int, *, registration: str = "",
        created_by: str = "OWNER",
    ) -> dict[str, Any]:
        carrier = self._state()["carriers"].get(carrier_id)
        if carrier is None or carrier["status"] != "ACTIVE":
            raise SimulationError("An active carrier is required.")
        if type(capacity_units) is not int or capacity_units <= 0:
            raise SimulationError("Vehicle capacity must be a positive integer.")
        item = {
            "vehicle_id": f"vehicle-{uuid.uuid4().hex[:16]}",
            "carrier_id": carrier_id,
            "name": self._required_text(name, "Vehicle name", 2, 100),
            "vehicle_type": self._required_text(vehicle_type, "Vehicle type", 2, 60),
            "capacity_units": capacity_units,
            "registration": str(registration).strip()[:40],
            "status": "ACTIVE",
            "created_at": utc_iso(self.engine.simulation_time),
            "created_by": created_by,
        }
        self.engine.record_domain_event("company.transport.vehicle_created", {"vehicle": item})
        return deepcopy(self._state()["vehicles"][item["vehicle_id"]])

    def create_route(
        self, carrier_id: str, origin: str, destination: str,
        distance_km: float, estimated_hours: float, *,
        route_name: str = "", created_by: str = "OWNER",
    ) -> dict[str, Any]:
        carrier = self._state()["carriers"].get(carrier_id)
        if carrier is None or carrier["status"] != "ACTIVE":
            raise SimulationError("An active carrier is required.")
        if not isinstance(distance_km, (int, float)) or isinstance(distance_km, bool) or not math.isfinite(distance_km) or distance_km <= 0:
            raise SimulationError("Route distance must be a positive number.")
        if not isinstance(estimated_hours, (int, float)) or isinstance(estimated_hours, bool) or not math.isfinite(estimated_hours) or estimated_hours <= 0:
            raise SimulationError("Estimated travel time must be a positive number of hours.")
        origin = self._required_text(origin, "Route origin", 2, 200)
        destination = self._required_text(destination, "Route destination", 2, 200)
        if origin.casefold() == destination.casefold():
            raise SimulationError("Route origin and destination must differ.")
        item = {
            "route_id": f"route-{uuid.uuid4().hex[:16]}",
            "carrier_id": carrier_id,
            "name": self._required_text(route_name, "Route name", 2, 100) if route_name else f"{origin} → {destination}",
            "origin": origin, "destination": destination,
            "distance_km": float(distance_km),
            "estimated_hours": float(estimated_hours),
            "status": "ACTIVE",
            "created_at": utc_iso(self.engine.simulation_time),
            "created_by": created_by,
        }
        self.engine.record_domain_event("company.transport.route_created", {"route": item})
        return deepcopy(self._state()["routes"][item["route_id"]])

    def create_shipment(
        self, carrier_id: str, vehicle_id: str, route_id: str,
        cargo_name: str, quantity: int, *,
        reference_type: str = "GENERAL", reference_id: str = "",
        created_by: str = "OWNER",
    ) -> dict[str, Any]:
        state = self._state()
        carrier = state["carriers"].get(carrier_id)
        vehicle = state["vehicles"].get(vehicle_id)
        route = state["routes"].get(route_id)
        if carrier is None or carrier["status"] != "ACTIVE":
            raise SimulationError("An active carrier is required.")
        if vehicle is None or vehicle["status"] != "ACTIVE" or vehicle["carrier_id"] != carrier_id:
            raise SimulationError("The selected active vehicle must belong to the carrier.")
        if route is None or route["status"] != "ACTIVE" or route["carrier_id"] != carrier_id:
            raise SimulationError("The selected active route must belong to the carrier.")
        if type(quantity) is not int or quantity <= 0:
            raise SimulationError("Cargo quantity must be a positive integer.")
        if quantity > vehicle["capacity_units"]:
            raise SimulationError("Cargo exceeds vehicle capacity.")
        if not isinstance(reference_type, str) or not reference_type.strip():
            raise SimulationError("Reference type must be a non-empty string.")
        if not isinstance(reference_id, str):
            raise SimulationError("Reference ID must be text.")
        item = {
            "shipment_id": f"freight-{uuid.uuid4().hex[:16]}",
            "carrier_id": carrier_id, "vehicle_id": vehicle_id, "route_id": route_id,
            "cargo_name": self._required_text(cargo_name, "Cargo name", 2, 160),
            "quantity": quantity, "reference_type": reference_type.strip().upper(),
            "reference_id": reference_id.strip(),
            "origin": route["origin"], "destination": route["destination"],
            "distance_km": route["distance_km"],
            "estimated_arrival": utc_iso(self.engine.simulation_time + timedelta(hours=route["estimated_hours"])),
            "delay_hours": 0.0, "damaged_quantity": 0, "lost_quantity": 0,
            "status": "PREPARING",
            "created_at": utc_iso(self.engine.simulation_time),
            "updated_at": utc_iso(self.engine.simulation_time),
            "created_by": created_by,
            "history": [{"status": "PREPARING", "at": utc_iso(self.engine.simulation_time), "actor_id": created_by}],
        }
        self.engine.record_domain_event("company.transport.shipment_created", {"shipment": item})
        return deepcopy(self._state()["shipments"][item["shipment_id"]])

    @staticmethod
    def _validate_route_endpoints(route: dict[str, Any], origin: str, destination: str) -> None:
        if route["origin"].strip().casefold() != origin.strip().casefold():
            raise SimulationError(
                f"Route origin must match the source location '{origin}'."
            )
        if route["destination"].strip().casefold() != destination.strip().casefold():
            raise SimulationError(
                f"Route destination must match the destination location '{destination}'."
            )

    def _route_for_carrier(self, route_id: str, carrier_id: str) -> dict[str, Any]:
        route = self._state()["routes"].get(route_id)
        if route is None or route["carrier_id"] != carrier_id or route["status"] != "ACTIVE":
            raise SimulationError("An active route belonging to the selected carrier is required.")
        return route

    def create_warehouse_transfer_shipment(
        self, transfer_id: str, carrier_id: str, vehicle_id: str, route_id: str,
        *, created_by: str = "OWNER",
    ) -> dict[str, Any]:
        logistics = LogisticsSimulator(self.engine)
        transfer = logistics._transfer(transfer_id)
        if transfer["status"] != "PREPARING":
            raise SimulationError("Only prepared warehouse transfers can be assigned to transport.")
        route = self._route_for_carrier(route_id, carrier_id)
        source = logistics._warehouse(transfer["source_warehouse_id"])
        destination = logistics._warehouse(transfer["destination_warehouse_id"])
        self._validate_route_endpoints(route, source["location"], destination["location"])
        state = self._state()
        if any(
            item["reference_type"] == "WAREHOUSE_TRANSFER"
            and item["reference_id"] == transfer_id
            and item["status"] != "CANCELLED"
            for item in state["shipments"].values()
        ):
            raise SimulationError("A freight shipment is already assigned to this warehouse transfer.")
        return self.create_shipment(
            carrier_id, vehicle_id, route_id,
            transfer["product_name"], transfer["quantity"],
            reference_type="WAREHOUSE_TRANSFER", reference_id=transfer_id,
            created_by=created_by,
        )

    def create_intercompany_freight_shipment(
        self, trade_shipment_id: str, carrier_id: str, vehicle_id: str, route_id: str,
        *, created_by: str = "OWNER",
    ) -> dict[str, Any]:
        trade = IntercompanySimulator(self.engine)
        linked = trade._get_shipment(trade_shipment_id)
        if linked["status"] != "PREPARING":
            raise SimulationError("Only prepared intercompany shipments can be assigned to transport.")
        state = self._state()
        if any(
            item["reference_type"] == "INTERCOMPANY_SHIPMENT"
            and item["reference_id"] == trade_shipment_id
            and item["status"] != "CANCELLED"
            for item in state["shipments"].values()
        ):
            raise SimulationError("A freight shipment is already assigned to this intercompany shipment.")
        order = trade._get_order(linked["order_id"])
        if order["status"] != "ACCEPTED":
            raise SimulationError("The intercompany order must be accepted before transport assignment.")
        logistics = LogisticsSimulator(self.engine)
        warehouse_state = logistics._state()
        allocations = warehouse_state["customer_reservations"].get(
            order["supplier_order_id"], {}
        ).get("allocations", [])
        buyer_warehouses = [
            warehouse for warehouse in warehouse_state["warehouses"].values()
            if warehouse["organization_id"] == order["buyer_organization_id"]
            and warehouse["status"] == "ACTIVE"
        ]
        route = self._route_for_carrier(route_id, carrier_id)
        if allocations and buyer_warehouses:
            source = logistics._warehouse(allocations[0]["warehouse_id"])
            self._validate_route_endpoints(route, source["location"], buyer_warehouses[0]["location"])
        return self.create_shipment(
            carrier_id, vehicle_id, route_id,
            order["product_name"], order["quantity"],
            reference_type="INTERCOMPANY_SHIPMENT", reference_id=trade_shipment_id,
            created_by=created_by,
        )

    def create_intercompany_return_freight_shipment(
        self, trade_return_shipment_id: str, carrier_id: str, vehicle_id: str, route_id: str,
        *, created_by: str = "OWNER",
    ) -> dict[str, Any]:
        trade = IntercompanySimulator(self.engine)
        linked = trade._get_return_shipment(trade_return_shipment_id)
        if linked["status"] != "PREPARING":
            raise SimulationError("Only prepared intercompany return shipments can be assigned to transport.")
        state = self._state()
        if any(
            item["reference_type"] == "INTERCOMPANY_RETURN"
            and item["reference_id"] == trade_return_shipment_id
            and item["status"] != "CANCELLED"
            for item in state["shipments"].values()
        ):
            raise SimulationError("A freight shipment is already assigned to this intercompany return.")
        returned = trade._get_return(linked["return_id"])
        if returned["status"] != "ACCEPTED":
            raise SimulationError("The intercompany return must be accepted before transport assignment.")
        logistics = LogisticsSimulator(self.engine)
        warehouse_state = logistics._state()
        allocations = warehouse_state["return_reservations"].get(
            returned["return_id"], {}
        ).get("allocations", [])
        supplier_warehouses = [
            warehouse for warehouse in warehouse_state["warehouses"].values()
            if warehouse["organization_id"] == returned["supplier_organization_id"]
            and warehouse["status"] == "ACTIVE"
        ]
        route = self._route_for_carrier(route_id, carrier_id)
        if allocations and supplier_warehouses:
            source = logistics._warehouse(allocations[0]["warehouse_id"])
            self._validate_route_endpoints(route, source["location"], supplier_warehouses[0]["location"])
        return self.create_shipment(
            carrier_id, vehicle_id, route_id,
            returned["product_name"], returned["quantity"],
            reference_type="INTERCOMPANY_RETURN", reference_id=trade_return_shipment_id,
            created_by=created_by,
        )

    def dispatch_shipment(self, shipment_id: str, *, actor_id: str = "OWNER", note: str = "") -> dict[str, Any]:
        item = self._shipment(shipment_id)
        if item["status"] != "PREPARING":
            raise SimulationError("Only prepared freight shipments can be dispatched.")
        state = self._state()
        busy = any(
            other["vehicle_id"] == item["vehicle_id"] and other["status"] == "IN_TRANSIT"
            for other in state["shipments"].values()
        )
        if busy:
            raise SimulationError("The selected vehicle is already assigned to an in-transit shipment.")

        if item["reference_type"] == "WAREHOUSE_TRANSFER":
            logistics = LogisticsSimulator(self.engine)
            transfer = logistics._transfer(item["reference_id"])
            if transfer["status"] != "PREPARING":
                raise SimulationError("The linked warehouse transfer is not awaiting dispatch.")
            if transfer.get("transport_shipment_id") != shipment_id:
                raise SimulationError("The warehouse transfer is linked to a different freight shipment.")
            if transfer["quantity"] != item["quantity"]:
                raise SimulationError("Freight quantity must match the linked warehouse transfer.")
            event_type = "company.transport.warehouse_transfer_dispatched"
            payload = {
                "shipment_id": shipment_id, "transfer_id": transfer["transfer_id"],
                "status": "IN_TRANSIT", "actor_id": actor_id, "note": note.strip(),
            }
        elif item["reference_type"] == "INTERCOMPANY_SHIPMENT":
            trade = IntercompanySimulator(self.engine)
            linked = trade._get_shipment(item["reference_id"])
            if linked["status"] != "PREPARING" or linked.get("transport_shipment_id") != shipment_id:
                raise SimulationError("The intercompany shipment is not linked to this prepared freight shipment.")
            order = trade._get_order(linked["order_id"])
            if order["status"] != "ACCEPTED":
                raise SimulationError("The intercompany order must remain accepted until dispatch.")
            event_type = "company.transport.intercompany_shipment_dispatched"
            payload = {
                "shipment_id": shipment_id, "trade_shipment_id": linked["shipment_id"],
                "supplier_order_id": order["supplier_order_id"],
                "status": "IN_TRANSIT", "actor_id": actor_id, "note": note.strip(),
            }
        elif item["reference_type"] == "INTERCOMPANY_RETURN":
            trade = IntercompanySimulator(self.engine)
            linked = trade._get_return_shipment(item["reference_id"])
            if linked["status"] != "PREPARING" or linked.get("transport_shipment_id") != shipment_id:
                raise SimulationError("The intercompany return is not linked to this prepared freight shipment.")
            returned = trade._get_return(linked["return_id"])
            if returned["status"] != "ACCEPTED":
                raise SimulationError("The intercompany return must remain accepted until dispatch.")
            event_type = "company.transport.intercompany_return_dispatched"
            payload = {
                "shipment_id": shipment_id, "trade_return_shipment_id": linked["shipment_id"],
                "return_id": returned["return_id"],
                "status": "IN_TRANSIT", "actor_id": actor_id, "note": note.strip(),
            }
        else:
            event_type = "company.transport.shipment_dispatched"
            payload = {
                "shipment_id": shipment_id, "status": "IN_TRANSIT",
                "actor_id": actor_id, "note": note.strip(),
            }
        self.engine.record_domain_event(event_type, payload)
        return self._shipment(shipment_id)

    def delay_shipment(
        self, shipment_id: str, additional_hours: float, *,
        actor_id: str = "OWNER", note: str,
    ) -> dict[str, Any]:
        item = self._shipment(shipment_id)
        if item["status"] != "IN_TRANSIT":
            raise SimulationError("Only in-transit shipments can be delayed.")
        if not isinstance(additional_hours, (int, float)) or isinstance(additional_hours, bool) or not math.isfinite(additional_hours) or additional_hours <= 0:
            raise SimulationError("Additional delay must be a positive number of hours.")
        note = self._required_text(note, "Delay reason", 4, 1000)
        eta = parse_datetime(item["estimated_arrival"]) + timedelta(hours=additional_hours)
        self.engine.record_domain_event("company.transport.shipment_delayed", {
            "shipment_id": shipment_id, "status": "IN_TRANSIT",
            "estimated_arrival": utc_iso(eta),
            "delay_hours": item["delay_hours"] + float(additional_hours),
            "actor_id": actor_id, "note": note,
        })
        return self._shipment(shipment_id)

    def report_incident(
        self, shipment_id: str, *, damaged_quantity: int = 0,
        lost_quantity: int = 0, note: str, actor_id: str = "OWNER",
    ) -> dict[str, Any]:
        item = self._shipment(shipment_id)
        if item["status"] != "IN_TRANSIT":
            raise SimulationError("Incidents can only be reported for in-transit shipments.")
        if type(damaged_quantity) is not int or type(lost_quantity) is not int:
            raise SimulationError("Damage and loss quantities must be integers.")
        if damaged_quantity < 0 or lost_quantity < 0 or damaged_quantity + lost_quantity <= 0:
            raise SimulationError("An incident must report at least one damaged or lost unit.")
        if damaged_quantity + lost_quantity + item["damaged_quantity"] + item["lost_quantity"] > item["quantity"]:
            raise SimulationError("Reported damage and loss exceed the shipment quantity.")
        note = self._required_text(note, "Incident note", 4, 1000)
        self.engine.record_domain_event("company.transport.shipment_incident", {
            "shipment_id": shipment_id, "status": "IN_TRANSIT",
            "damaged_quantity": item["damaged_quantity"] + damaged_quantity,
            "lost_quantity": item["lost_quantity"] + lost_quantity,
            "incident_note": note, "actor_id": actor_id, "note": note,
        })
        return self._shipment(shipment_id)

    def arrive_shipment(
        self,
        shipment_id: str,
        *,
        actor_id: str = "OWNER",
        note: str = "",
        owner_secret: str | None = None,
    ) -> dict[str, Any]:
        item = self._shipment(shipment_id)
        if item["status"] != "IN_TRANSIT":
            raise SimulationError("Only in-transit shipments can arrive.")
        if self.engine.simulation_time < parse_datetime(item["estimated_arrival"]):
            raise SimulationError("The estimated arrival time has not been reached.")
        status = "DELIVERED_WITH_ISSUE" if item["damaged_quantity"] or item["lost_quantity"] else "DELIVERED"
        if item["reference_type"] == "WAREHOUSE_TRANSFER":
            logistics = LogisticsSimulator(self.engine)
            transfer = logistics._transfer(item["reference_id"])
            if transfer["status"] != "IN_TRANSIT":
                raise SimulationError("The linked warehouse transfer is not in transit.")
            if transfer.get("transport_shipment_id") != shipment_id:
                raise SimulationError("The warehouse transfer is linked to a different freight shipment.")
            received_quantity = item["quantity"] - item["damaged_quantity"] - item["lost_quantity"]
            event_type = "company.transport.warehouse_transfer_arrived"
            payload = {
                "shipment_id": shipment_id, "transfer_id": transfer["transfer_id"],
                "status": status, "product_id": transfer["product_id"],
                "received_quantity": received_quantity,
                "damaged_quantity": item["damaged_quantity"],
                "lost_quantity": item["lost_quantity"],
                "actor_id": actor_id, "note": note.strip(),
            }
        elif item["reference_type"] == "INTERCOMPANY_SHIPMENT":
            trade = IntercompanySimulator(self.engine)
            linked = trade._get_shipment(item["reference_id"])
            order = trade._get_order(linked["order_id"])
            supplier_order = self.companies._get_customer_order(order["supplier_order_id"])
            product = self.companies._get_product(order["product_id"])
            if linked["status"] != "IN_TRANSIT" or linked.get("transport_shipment_id") != shipment_id:
                raise SimulationError("The linked intercompany shipment is not in transit.")
            if supplier_order["status"] != "ACCEPTED":
                raise SimulationError("The supplier order is no longer accepted.")
            if product.get("stock_reserved", 0) < order["quantity"] or product.get("stock_quantity", 0) < order["quantity"]:
                raise SimulationError("Reserved supplier stock is inconsistent; delivery was blocked.")
            logistics = LogisticsSimulator(self.engine)
            buyer_warehouses = [
                warehouse for warehouse in logistics._state()["warehouses"].values()
                if warehouse["organization_id"] == order["buyer_organization_id"]
                and warehouse["status"] == "ACTIVE"
            ]
            destination_warehouse_id = buyer_warehouses[0]["warehouse_id"] if buyer_warehouses else None
            received_quantity = item["quantity"] - item["lost_quantity"]
            saleable_quantity = received_quantity - item["damaged_quantity"]
            if destination_warehouse_id:
                warehouse_state = logistics._state()
                warehouse = logistics._warehouse(destination_warehouse_id)
                capacity = warehouse.get("capacity_units")
                if capacity is not None and logistics._warehouse_occupancy(
                    warehouse_state, destination_warehouse_id
                ) + received_quantity > capacity:
                    raise SimulationError("Buyer warehouse capacity would be exceeded; delivery was blocked.")
            event_type = "company.transport.intercompany_shipment_arrived"
            payload = {
                "shipment_id": shipment_id, "trade_shipment_id": linked["shipment_id"],
                "status": status, "actor_id": actor_id, "note": note.strip(),
                "order_id": order["supplier_order_id"],
                "trade_order_id": order["order_id"],
                "organization_id": order["buyer_organization_id"],
                "product_id": order["product_id"], "product_name": order["product_name"],
                "quantity": order["quantity"],
                "received_quantity": received_quantity,
                "saleable_quantity": saleable_quantity,
                "damaged_quantity": item["damaged_quantity"],
                "lost_quantity": item["lost_quantity"],
                "destination_warehouse_id": destination_warehouse_id,
            }
            if order.get("buyer_account_id"):
                if status == "DELIVERED":
                    from .economy import EconomyError, EconomySimulator

                    try:
                        EconomySimulator(self.engine).settle_customer_order(
                            order["supplier_order_id"],
                            owner_secret or "",
                            actor_id=actor_id,
                            delivery_note=note,
                            intercompany_delivery=payload,
                            intercompany_event_type=event_type,
                        )
                    except EconomyError as exc:
                        raise SimulationError(str(exc)) from exc
                    return self._shipment(shipment_id)
                payload["payment_status"] = "HELD_FREIGHT_ISSUE"
                payload["payment_hold_reason"] = (
                    "Freight damage or loss must be resolved before charging the buyer."
                )
        elif item["reference_type"] == "INTERCOMPANY_RETURN":
            trade = IntercompanySimulator(self.engine)
            linked = trade._get_return_shipment(item["reference_id"])
            returned = trade._get_return(linked["return_id"])
            incoming = trade._state()["incoming_inventory"].get(
                f'{returned["buyer_organization_id"]}:{returned["product_id"]}', {}
            ).get("quantity_received", 0)
            if linked["status"] != "IN_TRANSIT" or linked.get("transport_shipment_id") != shipment_id:
                raise SimulationError("The linked intercompany return is not in transit.")
            if returned["status"] != "ACCEPTED" or incoming < returned["quantity"]:
                raise SimulationError("Return is not accepted or buyer inventory is insufficient.")
            logistics = LogisticsSimulator(self.engine)
            supplier_warehouses = [
                warehouse for warehouse in logistics._state()["warehouses"].values()
                if warehouse["organization_id"] == returned["supplier_organization_id"]
                and warehouse["status"] == "ACTIVE"
            ]
            destination_warehouse_id = supplier_warehouses[0]["warehouse_id"] if supplier_warehouses else None
            received_quantity = item["quantity"] - item["lost_quantity"]
            saleable_quantity = received_quantity - item["damaged_quantity"]
            if destination_warehouse_id:
                warehouse_state = logistics._state()
                warehouse = logistics._warehouse(destination_warehouse_id)
                capacity = warehouse.get("capacity_units")
                if capacity is not None and logistics._warehouse_occupancy(
                    warehouse_state, destination_warehouse_id
                ) + received_quantity > capacity:
                    raise SimulationError("Supplier warehouse capacity would be exceeded; return receipt was blocked.")
            event_type = "company.transport.intercompany_return_arrived"
            payload = {
                "shipment_id": shipment_id, "trade_return_shipment_id": linked["shipment_id"],
                "return_id": returned["return_id"], "status": status,
                "order_id": returned["supplier_order_id"],
                "buyer_organization_id": returned["buyer_organization_id"],
                "supplier_organization_id": returned["supplier_organization_id"],
                "product_id": returned["product_id"], "product_name": returned["product_name"],
                "quantity": returned["quantity"],
                "received_quantity": received_quantity,
                "saleable_quantity": saleable_quantity,
                "damaged_quantity": item["damaged_quantity"],
                "lost_quantity": item["lost_quantity"],
                "destination_warehouse_id": destination_warehouse_id,
                "actor_id": actor_id, "note": note.strip(),
            }
        else:
            event_type = "company.transport.shipment_arrived"
            payload = {
                "shipment_id": shipment_id, "status": status,
                "actor_id": actor_id, "note": note.strip(),
            }
        self.engine.record_domain_event(event_type, payload)
        return self._shipment(shipment_id)

    def cancel_shipment(self, shipment_id: str, reason: str, *, actor_id: str = "OWNER") -> dict[str, Any]:
        item = self._shipment(shipment_id)
        if item["status"] != "PREPARING":
            raise SimulationError("Only shipments not yet dispatched can be cancelled.")
        reason = self._required_text(reason, "Cancellation reason", 4, 1000)
        self.engine.record_domain_event("company.transport.shipment_cancelled", {
            "shipment_id": shipment_id, "status": "CANCELLED",
            "actor_id": actor_id, "note": reason,
        })
        return self._shipment(shipment_id)

    def create_claim(self, shipment_id: str, description: str, *, created_by: str = "OWNER") -> dict[str, Any]:
        shipment = self._shipment(shipment_id)
        if shipment["status"] != "DELIVERED_WITH_ISSUE":
            raise SimulationError("A claim requires a delivered shipment with reported damage or loss.")
        state = self._state()
        if any(item["shipment_id"] == shipment_id for item in state["claims"].values()):
            raise SimulationError("A claim already exists for this shipment.")
        item = {
            "claim_id": f"claim-{uuid.uuid4().hex[:16]}",
            "shipment_id": shipment_id,
            "description": self._required_text(description, "Claim description", 4, 1000),
            "damaged_quantity": shipment["damaged_quantity"],
            "lost_quantity": shipment["lost_quantity"],
            "status": "OPEN",
            "created_at": utc_iso(self.engine.simulation_time),
            "updated_at": utc_iso(self.engine.simulation_time),
            "created_by": created_by,
            "history": [{"status": "OPEN", "at": utc_iso(self.engine.simulation_time), "actor_id": created_by}],
        }
        self.engine.record_domain_event("company.transport.claim_created", {"claim": item})
        return deepcopy(self._state()["claims"][item["claim_id"]])

    def decide_claim(self, claim_id: str, accepted: bool, note: str, *, actor_id: str = "OWNER") -> dict[str, Any]:
        item = self._state()["claims"].get(claim_id)
        if item is None:
            raise SimulationError(f"Unknown transport claim: {claim_id}")
        if item["status"] != "OPEN":
            raise SimulationError("Only open transport claims can be decided.")
        if not isinstance(accepted, bool):
            raise SimulationError("Claim decision must be a boolean.")
        note = self._required_text(note, "Claim decision note", 4, 1000)
        status = "ACCEPTED" if accepted else "REJECTED"
        event_type = "company.transport.claim_accepted" if accepted else "company.transport.claim_rejected"
        self.engine.record_domain_event(event_type, {
            "claim_id": claim_id, "status": status,
            "actor_id": actor_id, "note": note,
        })
        return deepcopy(self._state()["claims"][claim_id])

    def _shipment(self, shipment_id: str) -> dict[str, Any]:
        item = self._state()["shipments"].get(shipment_id)
        if item is None:
            raise SimulationError(f"Unknown freight shipment: {shipment_id}")
        return item

    def list_carriers(self) -> list[dict[str, Any]]:
        return deepcopy(list(self._state()["carriers"].values()))

    def list_vehicles(self, carrier_id: str | None = None) -> list[dict[str, Any]]:
        items = self._state()["vehicles"].values()
        return deepcopy([item for item in items if carrier_id is None or item["carrier_id"] == carrier_id])

    def list_routes(self, carrier_id: str | None = None) -> list[dict[str, Any]]:
        items = self._state()["routes"].values()
        return deepcopy([item for item in items if carrier_id is None or item["carrier_id"] == carrier_id])

    def list_shipments(self, status: str | None = None) -> list[dict[str, Any]]:
        items = self._state()["shipments"].values()
        return deepcopy([item for item in items if status is None or item["status"] == status])

    def list_claims(self, status: str | None = None) -> list[dict[str, Any]]:
        items = self._state()["claims"].values()
        return deepcopy([item for item in items if status is None or item["status"] == status])
