from __future__ import annotations

import uuid
from copy import deepcopy
from typing import Any

from .companies import CompanySimulator
from .engine import SimulationError, SimulationEngine
from .store import utc_iso


class LogisticsSimulator:
    """Sandbox-only warehouse directory and internal stock transfers."""

    def __init__(self, engine: SimulationEngine):
        if not engine.sandbox:
            raise SimulationError("Logistics operations are restricted to the isolated sandbox.")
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
        warehouses: dict[str, dict[str, Any]] = {}
        transfers: dict[str, dict[str, Any]] = {}
        stock: dict[str, dict[str, int]] = {}
        quarantined_stock: dict[str, dict[str, int]] = {}
        movements: list[dict[str, Any]] = []
        customer_reservations: dict[str, dict[str, Any]] = {}
        return_reservations: dict[str, dict[str, Any]] = {}
        for event in self.engine.state["domain_events"]:
            kind = event["event_type"]
            payload = event["payload"]
            if kind == "company.logistics.warehouse_created":
                item = deepcopy(payload["warehouse"])
                warehouses[item["warehouse_id"]] = item
                stock[item["warehouse_id"]] = {}
                quarantined_stock[item["warehouse_id"]] = {}
            elif kind == "company.logistics.stock_initialized":
                warehouse_id = payload["warehouse_id"]
                product_id = payload["product_id"]
                stock.setdefault(warehouse_id, {})[product_id] = (
                    stock.setdefault(warehouse_id, {}).get(product_id, 0) + payload["quantity"]
                )
                movements.append({
                    "movement_id": event["event_id"], "movement_type": "INITIAL_ALLOCATION",
                    "warehouse_id": warehouse_id, "product_id": product_id,
                    "quantity": payload["quantity"], "at": event["occurred_at"],
                    "reference_id": payload.get("reference_id", ""),
                })
            elif kind == "company.logistics.transfer_created":
                item = deepcopy(payload["transfer"])
                transfers[item["transfer_id"]] = item
            elif kind == "company.transport.shipment_created":
                shipment = payload.get("shipment", {})
                if shipment.get("reference_type") == "WAREHOUSE_TRANSFER":
                    transfer = transfers.get(shipment.get("reference_id"))
                    if transfer is not None and transfer.get("status") == "PREPARING":
                        transfer["transport_shipment_id"] = shipment.get("shipment_id", "")
            elif kind == "company.transport.shipment_cancelled":
                shipment_id = payload.get("shipment_id")
                for transfer in transfers.values():
                    if transfer.get("transport_shipment_id") == shipment_id and transfer.get("status") == "PREPARING":
                        transfer.pop("transport_shipment_id", None)
            elif kind in {"company.logistics.transfer_dispatched", "company.transport.warehouse_transfer_dispatched"}:
                item = transfers.get(payload["transfer_id"])
                if item:
                    item["status"] = "IN_TRANSIT"
                    if kind == "company.transport.warehouse_transfer_dispatched":
                        item["transport_shipment_id"] = payload.get("shipment_id", "")
                    item["updated_at"] = event["occurred_at"]
                    item.setdefault("history", []).append({
                        "status": "IN_TRANSIT", "at": event["occurred_at"],
                        "actor_id": payload.get("actor_id", "OWNER"),
                        "note": payload.get("note", ""),
                    })
                    source = item["source_warehouse_id"]
                    product_id = item["product_id"]
                    stock.setdefault(source, {})[product_id] = stock.setdefault(source, {}).get(product_id, 0) - item["quantity"]
                    movements.append({
                        "movement_id": event["event_id"], "movement_type": "TRANSFER_DISPATCHED",
                        "warehouse_id": source, "product_id": product_id,
                        "quantity": -item["quantity"], "at": event["occurred_at"],
                        "reference_id": item["transfer_id"],
                    })
            elif kind in {"company.logistics.transfer_received", "company.transport.warehouse_transfer_arrived"}:
                item = transfers.get(payload["transfer_id"])
                if item:
                    damaged = payload.get("damaged_quantity", 0) if kind == "company.transport.warehouse_transfer_arrived" else 0
                    lost = payload.get("lost_quantity", 0) if kind == "company.transport.warehouse_transfer_arrived" else 0
                    item["status"] = "RECEIVED_WITH_ISSUE" if damaged or lost else "RECEIVED"
                    item["updated_at"] = event["occurred_at"]
                    item.setdefault("history", []).append({
                        "status": item["status"], "at": event["occurred_at"],
                        "actor_id": payload.get("actor_id", "OWNER"),
                        "note": payload.get("note", ""),
                    })
                    destination = item["destination_warehouse_id"]
                    product_id = item["product_id"]
                    received = payload.get("received_quantity", item["quantity"])
                    damaged = payload.get("damaged_quantity", 0)
                    lost = payload.get("lost_quantity", 0)
                    if received:
                        stock.setdefault(destination, {})[product_id] = stock.setdefault(destination, {}).get(product_id, 0) + received
                        movements.append({
                            "movement_id": event["event_id"], "movement_type": "TRANSFER_RECEIVED",
                            "warehouse_id": destination, "product_id": product_id,
                            "quantity": received, "at": event["occurred_at"],
                            "reference_id": item["transfer_id"],
                        })
                    if damaged:
                        quarantined_stock.setdefault(destination, {})[product_id] = quarantined_stock.setdefault(destination, {}).get(product_id, 0) + damaged
                        movements.append({
                            "movement_id": event["event_id"], "movement_type": "TRANSFER_DAMAGED_RECEIVED",
                            "warehouse_id": destination, "product_id": product_id,
                            "quantity": damaged, "at": event["occurred_at"],
                            "reference_id": item["transfer_id"],
                        })
                    if lost:
                        movements.append({
                            "movement_id": event["event_id"], "movement_type": "TRANSFER_LOST_IN_TRANSIT",
                            "warehouse_id": destination, "product_id": product_id,
                            "quantity": -lost, "at": event["occurred_at"],
                            "reference_id": item["transfer_id"],
                        })
            elif kind == "company.logistics.transfer_cancelled":
                item = transfers.get(payload["transfer_id"])
                if item:
                    item["status"] = "CANCELLED"
                    item["updated_at"] = event["occurred_at"]
                    item.setdefault("history", []).append({
                        "status": "CANCELLED", "at": event["occurred_at"],
                        "actor_id": payload.get("actor_id", "OWNER"),
                        "note": payload.get("reason", ""),
                    })
            elif kind == "company.production_order_completed":
                warehouse_id = payload.get("warehouse_id")
                product_id = payload.get("product_id")
                quantity = payload.get("quantity", 0)
                if warehouse_id and product_id and quantity > 0:
                    stock.setdefault(warehouse_id, {})[product_id] = (
                        stock.setdefault(warehouse_id, {}).get(product_id, 0) + quantity
                    )
                    movements.append({
                        "movement_id": event["event_id"], "movement_type": "PRODUCTION_RECEIVED",
                        "warehouse_id": warehouse_id, "product_id": product_id,
                        "quantity": quantity, "at": event["occurred_at"],
                        "reference_id": payload["production_order_id"],
                    })
            elif kind == "company.customer_order_accepted":
                allocations = deepcopy(payload.get("warehouse_allocations", []))
                if allocations:
                    customer_reservations[payload["order_id"]] = {
                        "status": "RESERVED", "allocations": allocations,
                    }
            elif kind == "company.intercompany.return_created":
                allocations = deepcopy(payload["return"].get("warehouse_allocations", []))
                if allocations:
                    return_reservations[payload["return"]["return_id"]] = {
                        "status": "RESERVED", "allocations": allocations,
                    }
            elif kind in {"company.intercompany.return_shipment_dispatched", "company.transport.intercompany_return_dispatched"}:
                reservation = return_reservations.get(payload.get("return_id"))
                if reservation and reservation["status"] == "RESERVED":
                    for allocation in reservation["allocations"]:
                        warehouse_id = allocation["warehouse_id"]
                        product_id = allocation["product_id"]
                        quantity = allocation["quantity"]
                        stock.setdefault(warehouse_id, {})[product_id] = (
                            stock.setdefault(warehouse_id, {}).get(product_id, 0) - quantity
                        )
                        movements.append({
                            "movement_id": event["event_id"], "movement_type": "INTERCOMPANY_RETURN_DISPATCHED",
                            "warehouse_id": warehouse_id, "product_id": product_id,
                            "quantity": -quantity, "at": event["occurred_at"],
                            "reference_id": payload.get("trade_return_shipment_id", payload.get("shipment_id", "")),
                        })
                    reservation["status"] = "DISPATCHED"
            elif kind in {"company.intercompany.return_delivered", "company.transport.intercompany_return_arrived"}:
                warehouse_id = payload.get("destination_warehouse_id")
                product_id = payload.get("product_id")
                quantity = payload.get("quantity", 0)
                saleable = payload.get("saleable_quantity", quantity)
                damaged = payload.get("damaged_quantity", 0)
                lost = payload.get("lost_quantity", 0)
                if warehouse_id and product_id and quantity > 0:
                    if saleable:
                        stock.setdefault(warehouse_id, {})[product_id] = (
                            stock.setdefault(warehouse_id, {}).get(product_id, 0) + saleable
                        )
                        movements.append({
                            "movement_id": event["event_id"], "movement_type": "INTERCOMPANY_RETURN_RECEIVED",
                            "warehouse_id": warehouse_id, "product_id": product_id,
                            "quantity": saleable, "at": event["occurred_at"],
                            "reference_id": payload.get("return_id", ""),
                        })
                    if damaged:
                        quarantined_stock.setdefault(warehouse_id, {})[product_id] = (
                            quarantined_stock.setdefault(warehouse_id, {}).get(product_id, 0) + damaged
                        )
                        movements.append({
                            "movement_id": event["event_id"], "movement_type": "INTERCOMPANY_RETURN_DAMAGED",
                            "warehouse_id": warehouse_id, "product_id": product_id,
                            "quantity": damaged, "at": event["occurred_at"],
                            "reference_id": payload.get("return_id", ""),
                        })
                    if lost:
                        movements.append({
                            "movement_id": event["event_id"], "movement_type": "INTERCOMPANY_RETURN_LOST",
                            "warehouse_id": warehouse_id, "product_id": product_id,
                            "quantity": -lost, "at": event["occurred_at"],
                            "reference_id": payload.get("return_id", ""),
                        })
            elif kind in {"company.intercompany.shipment_dispatched", "company.transport.intercompany_shipment_dispatched"}:
                reservation = customer_reservations.get(payload.get("supplier_order_id"))
                if reservation and reservation["status"] == "RESERVED":
                    for allocation in reservation["allocations"]:
                        warehouse_id = allocation["warehouse_id"]
                        product_id = allocation["product_id"]
                        quantity = allocation["quantity"]
                        stock.setdefault(warehouse_id, {})[product_id] = (
                            stock.setdefault(warehouse_id, {}).get(product_id, 0) - quantity
                        )
                        movements.append({
                            "movement_id": event["event_id"], "movement_type": "INTERCOMPANY_DISPATCHED",
                            "warehouse_id": warehouse_id, "product_id": product_id,
                            "quantity": -quantity, "at": event["occurred_at"],
                            "reference_id": payload.get("trade_shipment_id", payload.get("shipment_id", "")),
                        })
                    reservation["status"] = "DISPATCHED"
            elif kind in {"company.intercompany.shipment_delivered", "company.transport.intercompany_shipment_arrived"}:
                warehouse_id = payload.get("destination_warehouse_id")
                product_id = payload.get("product_id")
                quantity = payload.get("quantity", 0)
                saleable = payload.get("saleable_quantity", quantity)
                damaged = payload.get("damaged_quantity", 0)
                lost = payload.get("lost_quantity", 0)
                if warehouse_id and product_id and quantity > 0:
                    if saleable:
                        stock.setdefault(warehouse_id, {})[product_id] = (
                            stock.setdefault(warehouse_id, {}).get(product_id, 0) + saleable
                        )
                        movements.append({
                            "movement_id": event["event_id"], "movement_type": "INTERCOMPANY_RECEIVED",
                            "warehouse_id": warehouse_id, "product_id": product_id,
                            "quantity": saleable, "at": event["occurred_at"],
                            "reference_id": payload.get("trade_order_id", ""),
                        })
                    if damaged:
                        quarantined_stock.setdefault(warehouse_id, {})[product_id] = (
                            quarantined_stock.setdefault(warehouse_id, {}).get(product_id, 0) + damaged
                        )
                        movements.append({
                            "movement_id": event["event_id"], "movement_type": "INTERCOMPANY_DAMAGED_RECEIVED",
                            "warehouse_id": warehouse_id, "product_id": product_id,
                            "quantity": damaged, "at": event["occurred_at"],
                            "reference_id": payload.get("trade_order_id", ""),
                        })
                    if lost:
                        movements.append({
                            "movement_id": event["event_id"], "movement_type": "INTERCOMPANY_LOST_IN_TRANSIT",
                            "warehouse_id": warehouse_id, "product_id": product_id,
                            "quantity": -lost, "at": event["occurred_at"],
                            "reference_id": payload.get("trade_order_id", ""),
                        })
            elif kind == "company.customer_order_delivered":
                reservation = customer_reservations.get(payload["order_id"])
                if reservation and reservation["status"] == "RESERVED":
                    for allocation in reservation["allocations"]:
                        warehouse_id = allocation["warehouse_id"]
                        product_id = allocation["product_id"]
                        quantity = allocation["quantity"]
                        stock.setdefault(warehouse_id, {})[product_id] = (
                            stock.setdefault(warehouse_id, {}).get(product_id, 0) - quantity
                        )
                        movements.append({
                            "movement_id": event["event_id"], "movement_type": "CUSTOMER_ORDER_DISPATCHED",
                            "warehouse_id": warehouse_id, "product_id": product_id,
                            "quantity": -quantity, "at": event["occurred_at"],
                            "reference_id": payload["order_id"],
                        })
                    reservation["status"] = "DELIVERED"
            elif kind == "company.customer_order_cancelled":
                reservation = customer_reservations.get(payload["order_id"])
                if reservation and reservation["status"] == "RESERVED":
                    reservation["status"] = "CANCELLED"
        return {
            "warehouses": warehouses, "transfers": transfers, "stock": stock,
            "quarantined_stock": quarantined_stock, "movements": movements, "customer_reservations": customer_reservations,
            "return_reservations": return_reservations,
        }

    def create_warehouse(
        self, organization_id: str, name: str, location: str, *,
        capacity_units: int | None = None, created_by: str = "OWNER",
    ) -> dict[str, Any]:
        self.companies._organization(organization_id)
        if not isinstance(name, str) or not 2 <= len(name.strip()) <= 100:
            raise SimulationError("Warehouse name must contain 2–100 characters.")
        if not isinstance(location, str) or not 3 <= len(location.strip()) <= 200:
            raise SimulationError("Warehouse location must contain 3–200 characters.")
        if capacity_units is not None and (type(capacity_units) is not int or capacity_units <= 0):
            raise SimulationError("Warehouse capacity must be a positive integer.")
        now = utc_iso(self.engine.simulation_time)
        item = {
            "warehouse_id": f"warehouse-{uuid.uuid4().hex[:16]}",
            "organization_id": organization_id, "name": name.strip(),
            "location": location.strip(), "capacity_units": capacity_units,
            "status": "ACTIVE", "created_at": now, "updated_at": now,
            "created_by": created_by,
        }
        self.engine.record_domain_event("company.logistics.warehouse_created", {"warehouse": item})
        return deepcopy(self._state()["warehouses"][item["warehouse_id"]])

    def list_warehouses(self, organization_id: str | None = None) -> list[dict[str, Any]]:
        items = self._state()["warehouses"].values()
        return sorted(
            [deepcopy(item) for item in items if organization_id is None or item["organization_id"] == organization_id],
            key=lambda item: (item["organization_id"], item["name"].casefold(), item["warehouse_id"]),
        )

    def _warehouse(self, warehouse_id: str) -> dict[str, Any]:
        item = self._state()["warehouses"].get(warehouse_id)
        if item is None:
            raise SimulationError(f"Unknown warehouse: {warehouse_id}")
        if item["status"] != "ACTIVE":
            raise SimulationError("Warehouse is not active.")
        return item

    @staticmethod
    def _in_transit_quantity(state: dict[str, Any], product_id: str) -> int:
        return sum(
            item["quantity"] for item in state["transfers"].values()
            if item["product_id"] == product_id and item["status"] == "IN_TRANSIT"
        )

    @staticmethod
    def _warehouse_occupancy(state: dict[str, Any], warehouse_id: str) -> int:
        current = sum(state["stock"].get(warehouse_id, {}).values()) + sum(state.get("quarantined_stock", {}).get(warehouse_id, {}).values())
        incoming = sum(
            item["quantity"] for item in state["transfers"].values()
            if item["destination_warehouse_id"] == warehouse_id
            and item["status"] in {"PREPARING", "IN_TRANSIT"}
        )
        return current + incoming

    def initialize_stock(
        self, warehouse_id: str, product_id: str, quantity: int, *,
        actor_id: str = "OWNER", note: str = "",
    ) -> dict[str, Any]:
        warehouse = self._warehouse(warehouse_id)
        product = self.companies._get_product(product_id)
        if product["organization_id"] != warehouse["organization_id"]:
            raise SimulationError("Warehouse and product must belong to the same organization.")
        if product["product_type"] != "PHYSICAL_PRODUCT":
            raise SimulationError("Only physical products can be stored in a warehouse.")
        if type(quantity) is not int or quantity <= 0:
            raise SimulationError("Initial warehouse quantity must be a positive integer.")
        state = self._state()
        allocated = sum(
            quantities.get(product_id, 0) for quantities in state["stock"].values()
        ) + self._in_transit_quantity(state, product_id)
        unallocated = product["stock_quantity"] - product["stock_reserved"] - allocated
        if quantity > unallocated:
            raise SimulationError(f"Only {max(0, unallocated)} unallocated units are available.")
        capacity = warehouse.get("capacity_units")
        if capacity is not None and self._warehouse_occupancy(state, warehouse_id) + quantity > capacity:
            raise SimulationError("Warehouse capacity would be exceeded.")
        self.engine.record_domain_event("company.logistics.stock_initialized", {
            "warehouse_id": warehouse_id, "product_id": product_id,
            "quantity": quantity, "actor_id": actor_id, "note": note.strip(),
        })
        return self.warehouse_inventory(warehouse_id)

    def warehouse_inventory(self, warehouse_id: str) -> dict[str, Any]:
        warehouse = self._warehouse(warehouse_id)
        state = self._state()
        entries = []
        product_ids = set(state["stock"].get(warehouse_id, {})) | set(state.get("quarantined_stock", {}).get(warehouse_id, {}))
        for product_id in sorted(product_ids):
            quantity = state["stock"].get(warehouse_id, {}).get(product_id, 0)
            damaged_quantity = state.get("quarantined_stock", {}).get(warehouse_id, {}).get(product_id, 0)
            product = self.companies._get_product(product_id)
            customer_reserved = self._reserved_customer_quantity(state, warehouse_id, product_id)
            transfer_reserved = self._reserved_transfer_quantity(state, warehouse_id, product_id)
            return_reserved = self._reserved_return_quantity(state, warehouse_id, product_id)
            reserved = customer_reserved + transfer_reserved + return_reserved
            entries.append({
                "product_id": product_id, "product_name": product["name"],
                "quantity": quantity, "damaged_quantity": damaged_quantity,
                "total_quantity": quantity + damaged_quantity, "reserved_quantity": reserved,
                "customer_reserved_quantity": customer_reserved,
                "transfer_reserved_quantity": transfer_reserved,
                "return_reserved_quantity": return_reserved,
                "available_quantity": quantity - reserved,
            })
        return {"warehouse": deepcopy(warehouse), "items": entries}

    def list_inventory(self, organization_id: str | None = None) -> list[dict[str, Any]]:
        state = self._state()
        rows = []
        for warehouse_id, quantities in state["stock"].items():
            warehouse = state["warehouses"].get(warehouse_id)
            if warehouse is None or (organization_id and warehouse["organization_id"] != organization_id):
                continue
            product_ids = set(quantities) | set(state.get("quarantined_stock", {}).get(warehouse_id, {}))
            for product_id in product_ids:
                quantity = quantities.get(product_id, 0)
                damaged_quantity = state.get("quarantined_stock", {}).get(warehouse_id, {}).get(product_id, 0)
                product = self.companies._get_product(product_id)
                customer_reserved = self._reserved_customer_quantity(state, warehouse_id, product_id)
                transfer_reserved = self._reserved_transfer_quantity(state, warehouse_id, product_id)
                return_reserved = self._reserved_return_quantity(state, warehouse_id, product_id)
                reserved = customer_reserved + transfer_reserved + return_reserved
                rows.append({
                    "warehouse_id": warehouse_id, "warehouse_name": warehouse["name"],
                    "organization_id": warehouse["organization_id"],
                    "product_id": product_id, "product_name": product["name"],
                    "quantity": quantity, "damaged_quantity": damaged_quantity,
                    "total_quantity": quantity + damaged_quantity, "reserved_quantity": reserved,
                    "customer_reserved_quantity": customer_reserved,
                    "transfer_reserved_quantity": transfer_reserved,
                    "return_reserved_quantity": return_reserved,
                    "available_quantity": quantity - reserved,
                })
        return sorted(rows, key=lambda row: (row["organization_id"], row["warehouse_name"], row["product_name"]))

    @staticmethod
    def _reserved_customer_quantity(state: dict[str, Any], warehouse_id: str, product_id: str) -> int:
        return sum(
            allocation["quantity"]
            for reservation in state.get("customer_reservations", {}).values()
            if reservation["status"] == "RESERVED"
            for allocation in reservation["allocations"]
            if allocation["warehouse_id"] == warehouse_id and allocation["product_id"] == product_id
        )

    @staticmethod
    def _reserved_return_quantity(state: dict[str, Any], warehouse_id: str, product_id: str) -> int:
        return sum(
            allocation["quantity"]
            for reservation in state.get("return_reservations", {}).values()
            if reservation["status"] == "RESERVED"
            for allocation in reservation["allocations"]
            if allocation["warehouse_id"] == warehouse_id and allocation["product_id"] == product_id
        )

    @staticmethod
    def _reserved_transfer_quantity(state: dict[str, Any], warehouse_id: str, product_id: str) -> int:
        return sum(
            item["quantity"] for item in state["transfers"].values()
            if item["source_warehouse_id"] == warehouse_id
            and item["product_id"] == product_id and item["status"] == "PREPARING"
        )

    def allocate_customer_order(self, order: dict[str, Any]) -> list[dict[str, Any]]:
        """Build a deterministic FIFO location reservation for an accepted customer order."""
        state = self._state()
        organization_id = order["organization_id"]
        product_id = order["product_id"]
        # Dict insertion order follows the warehouse-created event sequence.
        warehouses = [
            warehouse for warehouse in state["warehouses"].values()
            if warehouse["organization_id"] == organization_id and warehouse["status"] == "ACTIVE"
        ]
        if not warehouses:
            return []
        remaining = order["quantity"]
        allocations: list[dict[str, Any]] = []
        for warehouse in warehouses:
            on_hand = state["stock"].get(warehouse["warehouse_id"], {}).get(product_id, 0)
            customer_reserved = self._reserved_customer_quantity(state, warehouse["warehouse_id"], product_id)
            transfer_reserved = self._reserved_transfer_quantity(state, warehouse["warehouse_id"], product_id)
            return_reserved = self._reserved_return_quantity(state, warehouse["warehouse_id"], product_id)
            available = on_hand - customer_reserved - transfer_reserved - return_reserved
            if available <= 0:
                continue
            amount = min(available, remaining)
            allocations.append({
                "warehouse_id": warehouse["warehouse_id"],
                "product_id": product_id,
                "quantity": amount,
            })
            remaining -= amount
            if remaining == 0:
                break
        if remaining:
            available_total = order["quantity"] - remaining
            raise SimulationError(
                f"Insufficient warehouse stock: {available_total} of {order['quantity']} units available."
            )
        return allocations

    def create_transfer(
        self, source_warehouse_id: str, destination_warehouse_id: str,
        product_id: str, quantity: int, *, reason: str,
        created_by: str = "OWNER",
    ) -> dict[str, Any]:
        source = self._warehouse(source_warehouse_id)
        destination = self._warehouse(destination_warehouse_id)
        if source_warehouse_id == destination_warehouse_id:
            raise SimulationError("Source and destination warehouses must differ.")
        if source["organization_id"] != destination["organization_id"]:
            raise SimulationError("Internal warehouse transfers must stay within one organization.")
        product = self.companies._get_product(product_id)
        if product["organization_id"] != source["organization_id"]:
            raise SimulationError("Product must belong to the warehouse organization.")
        if type(quantity) is not int or quantity <= 0:
            raise SimulationError("Transfer quantity must be a positive integer.")
        if not isinstance(reason, str) or not 4 <= len(reason.strip()) <= 1000:
            raise SimulationError("A transfer reason of 4–1000 characters is required.")
        state = self._state()
        available = state["stock"].get(source_warehouse_id, {}).get(product_id, 0)
        destination_capacity = destination.get("capacity_units")
        if destination_capacity is not None and self._warehouse_occupancy(state, destination_warehouse_id) + quantity > destination_capacity:
            raise SimulationError("Destination warehouse capacity would be exceeded.")
        transfer_reserved = self._reserved_transfer_quantity(state, source_warehouse_id, product_id)
        customer_reserved = self._reserved_customer_quantity(state, source_warehouse_id, product_id)
        return_reserved = self._reserved_return_quantity(state, source_warehouse_id, product_id)
        reserved = transfer_reserved + customer_reserved + return_reserved
        if quantity > available - reserved:
            raise SimulationError(f"Only {max(0, available - reserved)} units are available at the source warehouse.")
        now = utc_iso(self.engine.simulation_time)
        item = {
            "transfer_id": f"warehouse-transfer-{uuid.uuid4().hex[:16]}",
            "source_warehouse_id": source_warehouse_id,
            "destination_warehouse_id": destination_warehouse_id,
            "organization_id": source["organization_id"],
            "product_id": product_id, "product_name": product["name"],
            "quantity": quantity, "reason": reason.strip(),
            "status": "PREPARING", "created_at": now, "updated_at": now,
            "created_by": created_by,
            "history": [{"status": "PREPARING", "at": now, "actor_id": created_by}],
        }
        self.engine.record_domain_event("company.logistics.transfer_created", {"transfer": item})
        return deepcopy(self._state()["transfers"][item["transfer_id"]])

    def dispatch_transfer(self, transfer_id: str, *, actor_id: str = "OWNER", note: str = "") -> dict[str, Any]:
        item = self._transfer(transfer_id)
        if item["status"] != "PREPARING":
            raise SimulationError("Only prepared transfers can be dispatched.")
        if item.get("transport_shipment_id"):
            raise SimulationError("This transfer is assigned to freight; dispatch it through the transport shipment.")
        self.engine.record_domain_event("company.logistics.transfer_dispatched", {
            "transfer_id": transfer_id, "actor_id": actor_id, "note": note.strip(),
        })
        return self._transfer(transfer_id)

    def receive_transfer(self, transfer_id: str, *, actor_id: str = "OWNER", note: str = "") -> dict[str, Any]:
        item = self._transfer(transfer_id)
        if item["status"] != "IN_TRANSIT":
            raise SimulationError("Only in-transit transfers can be received.")
        if item.get("transport_shipment_id"):
            raise SimulationError("This transfer is assigned to freight; receive it through the transport shipment.")
        self.engine.record_domain_event("company.logistics.transfer_received", {
            "transfer_id": transfer_id, "actor_id": actor_id, "note": note.strip(),
        })
        return self._transfer(transfer_id)

    def cancel_transfer(self, transfer_id: str, reason: str, *, actor_id: str = "OWNER") -> dict[str, Any]:
        item = self._transfer(transfer_id)
        if item["status"] != "PREPARING":
            raise SimulationError("Only transfers not yet dispatched can be cancelled.")
        if not isinstance(reason, str) or not 4 <= len(reason.strip()) <= 1000:
            raise SimulationError("A cancellation reason of 4–1000 characters is required.")
        self.engine.record_domain_event("company.logistics.transfer_cancelled", {
            "transfer_id": transfer_id, "actor_id": actor_id, "reason": reason.strip(),
        })
        return self._transfer(transfer_id)

    def _transfer(self, transfer_id: str) -> dict[str, Any]:
        item = self._state()["transfers"].get(transfer_id)
        if item is None:
            raise SimulationError(f"Unknown warehouse transfer: {transfer_id}")
        return item

    def list_transfers(self, organization_id: str | None = None) -> list[dict[str, Any]]:
        items = self._state()["transfers"].values()
        return sorted(
            [deepcopy(item) for item in items if organization_id is None or item["organization_id"] == organization_id],
            key=lambda item: (item["created_at"], item["transfer_id"]),
        )

    def list_movements(self, warehouse_id: str | None = None) -> list[dict[str, Any]]:
        rows = self._state()["movements"]
        return deepcopy([item for item in rows if warehouse_id is None or item["warehouse_id"] == warehouse_id])
