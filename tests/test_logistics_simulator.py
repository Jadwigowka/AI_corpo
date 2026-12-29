from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from simulator.companies import CompanySimulator
from simulator.engine import SimulationEngine, SimulationError
from simulator.logistics import LogisticsSimulator
from simulator.store import StoreError


class LogisticsSimulatorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "core").mkdir()
        (self.root / "core/WORLD_CONFIG.json").write_text(json.dumps({
            "world_id": "AI-SOCIETY-LOGISTICS-TEST",
            "name": "Logistics Test World",
            "runtime_status": "STOPPED",
            "simulation_time": "2026-01-01T00:00:00Z",
        }), encoding="utf-8")
        self.engine = SimulationEngine(self.root, self.root / "sandbox/logistics.sqlite3", sandbox=True)
        for org_id, name in (("ACME-001", "Acme"), ("BETA-001", "Beta")):
            self.engine.create_entity(f"org-{org_id}", "organization", {
                "organization_id": org_id, "name": name, "type": "CORPORATION",
                "status": "EXISTING", "agents_enabled": "false",
                "financial_operations_enabled": "false",
            }, status="EXISTING")
        self.company = CompanySimulator(self.engine)
        self.product = self.company.create_product(
            "ACME-001", "Steel assembly", "PHYSICAL_PRODUCT",
            "A physical assembly used for warehouse transfer tests.",
        )
        self.product_id = self.product["product_id"]
        for status in ("PLANNING", "DEVELOPMENT", "PROTOTYPE"):
            self.company.change_product_status(self.product_id, status)
        material = self.company.create_resource("ACME-001", "Steel", "MATERIAL", "pcs", quantity=10)
        self.company.set_product_recipe(self.product_id, [{
            "resource_id": material["resource_id"], "quantity_per_unit": 1,
        }])
        production = self.company.create_production_order(self.product_id, 10)
        self.company.start_production_order(production["production_order_id"])
        self.company.complete_production_order(production["production_order_id"])
        self.company.change_product_status(self.product_id, "AVAILABLE", release_note="Released for logistics tests.")
        self.logistics = LogisticsSimulator(self.engine)
        self.source = self.logistics.create_warehouse("ACME-001", "Central warehouse", "North industrial district")
        self.destination = self.logistics.create_warehouse("ACME-001", "Regional warehouse", "South industrial district")
        self.logistics.initialize_stock(self.source["warehouse_id"], self.product_id, 8)

    def tearDown(self):
        self.temp.cleanup()

    def test_internal_transfer_moves_stock_and_replays(self):
        transfer = self.logistics.create_transfer(
            self.source["warehouse_id"], self.destination["warehouse_id"],
            self.product_id, 5, reason="Rebalance regional inventory.",
        )
        self.assertEqual(transfer["status"], "PREPARING")
        self.logistics.dispatch_transfer(transfer["transfer_id"], note="Vehicle departed.")
        self.assertEqual(self.logistics.warehouse_inventory(self.source["warehouse_id"])["items"][0]["quantity"], 3)
        self.assertEqual(self.logistics.warehouse_inventory(self.destination["warehouse_id"])["items"], [])
        self.logistics.receive_transfer(transfer["transfer_id"], note="Goods counted and received.")
        self.assertEqual(self.logistics.warehouse_inventory(self.destination["warehouse_id"])["items"][0]["quantity"], 5)
        self.assertEqual(self.logistics._transfer(transfer["transfer_id"])["status"], "RECEIVED")
        self.engine.store.verify()

        replay = SimulationEngine(self.root, self.root / "sandbox/logistics.sqlite3", sandbox=True)
        logistics = LogisticsSimulator(replay)
        self.assertEqual(logistics.warehouse_inventory(self.source["warehouse_id"])["items"][0]["quantity"], 3)
        self.assertEqual(logistics.warehouse_inventory(self.destination["warehouse_id"])["items"][0]["quantity"], 5)
        self.assertEqual(logistics.list_transfers()[0]["status"], "RECEIVED")

    def test_preparing_transfers_reserve_source_quantity(self):
        first = self.logistics.create_transfer(
            self.source["warehouse_id"], self.destination["warehouse_id"],
            self.product_id, 5, reason="First regional replenishment.",
        )
        inventory = self.logistics.warehouse_inventory(self.source["warehouse_id"])["items"][0]
        self.assertEqual(inventory["reserved_quantity"], 5)
        self.assertEqual(inventory["transfer_reserved_quantity"], 5)
        self.assertEqual(inventory["available_quantity"], 3)
        with self.assertRaisesRegex(SimulationError, "Only 3 units"):
            self.logistics.create_transfer(
                self.source["warehouse_id"], self.destination["warehouse_id"],
                self.product_id, 4, reason="Second regional replenishment.",
            )
        self.logistics.cancel_transfer(first["transfer_id"], "Regional demand was revised.")
        second = self.logistics.create_transfer(
            self.source["warehouse_id"], self.destination["warehouse_id"],
            self.product_id, 8, reason="Full stock transfer after cancellation.",
        )
        self.assertEqual(second["status"], "PREPARING")

    def test_transfer_cannot_cross_organizations_or_repeat_receipt(self):
        other = self.logistics.create_warehouse("BETA-001", "Beta warehouse", "Beta industrial area")
        with self.assertRaisesRegex(SimulationError, "one organization"):
            self.logistics.create_transfer(
                self.source["warehouse_id"], other["warehouse_id"],
                self.product_id, 1, reason="Invalid cross-company movement.",
            )
        transfer = self.logistics.create_transfer(
            self.source["warehouse_id"], self.destination["warehouse_id"],
            self.product_id, 1, reason="Single unit transfer.",
        )
        self.logistics.dispatch_transfer(transfer["transfer_id"])
        self.logistics.receive_transfer(transfer["transfer_id"])
        with self.assertRaisesRegex(SimulationError, "Only in-transit"):
            self.logistics.receive_transfer(transfer["transfer_id"])

    def test_in_transit_stock_cannot_be_allocated_twice(self):
        transfer = self.logistics.create_transfer(
            self.source["warehouse_id"], self.destination["warehouse_id"],
            self.product_id, 5, reason="Prevent duplicate allocation while in transit.",
        )
        self.logistics.dispatch_transfer(transfer["transfer_id"])
        extra = self.logistics.create_warehouse("ACME-001", "Overflow warehouse", "East industrial district")
        with self.assertRaisesRegex(SimulationError, "Only 2 unallocated units"):
            self.logistics.initialize_stock(extra["warehouse_id"], self.product_id, 3)

    def test_destination_capacity_includes_pending_incoming_transfers(self):
        limited = self.logistics.create_warehouse(
            "ACME-001", "Small warehouse", "West industrial district", capacity_units=4,
        )
        with self.assertRaisesRegex(SimulationError, "capacity"):
            self.logistics.create_transfer(
                self.source["warehouse_id"], limited["warehouse_id"],
                self.product_id, 5, reason="Would exceed destination capacity.",
            )
        self.logistics.create_transfer(
            self.source["warehouse_id"], limited["warehouse_id"],
            self.product_id, 4, reason="Fits exactly into destination capacity.",
        )
        with self.assertRaisesRegex(SimulationError, "capacity"):
            self.logistics.create_transfer(
                self.source["warehouse_id"], limited["warehouse_id"],
                self.product_id, 1, reason="Would exceed reserved incoming capacity.",
            )

    def _create_followup_production(self, quantity):
        material = self.company.create_resource(
            "ACME-001", "Additional steel", "MATERIAL", "pcs", quantity=quantity,
        )
        self.company.set_product_recipe(self.product_id, [{
            "resource_id": material["resource_id"], "quantity_per_unit": 1,
        }])
        order = self.company.create_production_order(self.product_id, quantity)
        self.company.start_production_order(order["production_order_id"])
        return order, material

    def test_completed_production_is_received_in_default_warehouse_and_replays(self):
        order, _ = self._create_followup_production(3)
        completed = self.company.complete_production_order(order["production_order_id"])
        self.assertEqual(completed["status"], "COMPLETED")
        self.assertEqual(completed["warehouse_id"], self.source["warehouse_id"])
        inventory = self.logistics.warehouse_inventory(self.source["warehouse_id"])["items"][0]
        self.assertEqual(inventory["quantity"], 11)
        self.assertEqual(self.company._get_product(self.product_id)["stock_quantity"], 13)
        movement = self.logistics.list_movements(self.source["warehouse_id"])[-1]
        self.assertEqual(movement["movement_type"], "PRODUCTION_RECEIVED")
        self.assertEqual(movement["quantity"], 3)

        replay = SimulationEngine(self.root, self.root / "sandbox/logistics.sqlite3", sandbox=True)
        replay_logistics = LogisticsSimulator(replay)
        replay_inventory = replay_logistics.warehouse_inventory(self.source["warehouse_id"])["items"][0]
        self.assertEqual(replay_inventory["quantity"], 11)

    def test_default_production_warehouse_uses_creation_order_not_name_sort(self):
        earlier = self.source["warehouse_id"]
        self.logistics.create_warehouse("ACME-001", "Aardvark warehouse", "New site")
        order, _ = self._create_followup_production(1)
        completed = self.company.complete_production_order(order["production_order_id"])
        self.assertEqual(completed["warehouse_id"], earlier)
        self.assertEqual(
            self.logistics.warehouse_inventory(earlier)["items"][0]["quantity"],
            9,
        )

    def test_completed_production_can_target_an_explicit_warehouse(self):
        order, _ = self._create_followup_production(2)
        completed = self.company.complete_production_order(
            order["production_order_id"], warehouse_id=self.destination["warehouse_id"],
        )
        self.assertEqual(completed["warehouse_id"], self.destination["warehouse_id"])
        self.assertEqual(
            self.logistics.warehouse_inventory(self.destination["warehouse_id"])["items"][0]["quantity"],
            2,
        )
        self.assertEqual(
            self.logistics.warehouse_inventory(self.source["warehouse_id"])["items"][0]["quantity"],
            8,
        )

    def test_production_receipt_rejects_foreign_or_over_capacity_warehouse(self):
        order, material = self._create_followup_production(3)
        foreign = self.logistics.create_warehouse("BETA-001", "Beta production warehouse", "Beta site")
        count_before = self.engine.store.count()
        with self.assertRaisesRegex(SimulationError, "product organization"):
            self.company.complete_production_order(
                order["production_order_id"], warehouse_id=foreign["warehouse_id"],
            )
        limited = self.logistics.create_warehouse(
            "ACME-001", "Production overflow", "East site", capacity_units=2,
        )
        count_before_capacity = self.engine.store.count()
        with self.assertRaisesRegex(SimulationError, "capacity"):
            self.company.complete_production_order(
                order["production_order_id"], warehouse_id=limited["warehouse_id"],
            )
        self.assertEqual(self.engine.store.count(), count_before_capacity)
        self.assertEqual(self.company._get_production_order(order["production_order_id"])["status"], "IN_PROGRESS")
        self.assertEqual(self.company._get_resource(material["resource_id"])["reserved"], 3)
        self.assertEqual(self.company._get_product(self.product_id)["stock_quantity"], 10)

    def test_production_completion_append_failure_keeps_materials_and_warehouse_unchanged(self):
        order, material = self._create_followup_production(3)
        count_before = self.engine.store.count()
        original_append = self.engine.store.append

        def fail_append(*args, **kwargs):
            raise StoreError("simulated production receipt interruption")

        self.engine.store.append = fail_append
        try:
            with self.assertRaises(SimulationError):
                self.company.complete_production_order(order["production_order_id"])
        finally:
            self.engine.store.append = original_append

        self.assertEqual(self.engine.store.count(), count_before)
        self.assertEqual(self.company._get_production_order(order["production_order_id"])["status"], "IN_PROGRESS")
        self.assertEqual(self.company._get_resource(material["resource_id"])["quantity"], 3)
        self.assertEqual(self.company._get_resource(material["resource_id"])["reserved"], 3)
        self.assertEqual(self.company._get_product(self.product_id)["stock_quantity"], 10)
        self.assertEqual(
            self.logistics.warehouse_inventory(self.source["warehouse_id"])["items"][0]["quantity"],
            8,
        )

    def test_customer_order_reserves_and_delivers_from_warehouse_atomically(self):
        order = self.company.create_customer_order(
            "ACME-001", self.product_id, 6, "Regional customer",
        )
        self.company.accept_customer_order(order["order_id"])
        inventory = self.logistics.warehouse_inventory(self.source["warehouse_id"])["items"][0]
        self.assertEqual(inventory["quantity"], 8)
        self.assertEqual(inventory["reserved_quantity"], 6)
        self.assertEqual(inventory["available_quantity"], 2)

        self.company.deliver_customer_order(order["order_id"], delivery_note="Delivered to customer.")
        inventory = self.logistics.warehouse_inventory(self.source["warehouse_id"])["items"][0]
        self.assertEqual(inventory["quantity"], 2)
        self.assertEqual(inventory["reserved_quantity"], 0)
        self.assertEqual(inventory["available_quantity"], 2)
        self.assertEqual(self.company._get_product(self.product_id)["stock_quantity"], 4)

        replay = SimulationEngine(self.root, self.root / "sandbox/logistics.sqlite3", sandbox=True)
        replay_logistics = LogisticsSimulator(replay)
        replay_inventory = replay_logistics.warehouse_inventory(self.source["warehouse_id"])["items"][0]
        self.assertEqual(replay_inventory["quantity"], 2)
        self.assertEqual(replay_inventory["reserved_quantity"], 0)

    def test_customer_order_allocates_fifo_across_multiple_warehouses(self):
        self.logistics.initialize_stock(self.destination["warehouse_id"], self.product_id, 2)
        order = self.company.create_customer_order(
            "ACME-001", self.product_id, 9, "Multi-warehouse customer",
        )
        self.company.accept_customer_order(order["order_id"])
        reservation = self.logistics._state()["customer_reservations"][order["order_id"]]
        self.assertEqual(
            reservation["allocations"],
            [
                {"warehouse_id": self.source["warehouse_id"], "product_id": self.product_id, "quantity": 8},
                {"warehouse_id": self.destination["warehouse_id"], "product_id": self.product_id, "quantity": 1},
            ],
        )

    def test_customer_order_cancellation_releases_warehouse_reservation(self):
        order = self.company.create_customer_order(
            "ACME-001", self.product_id, 5, "Customer cancelling",
        )
        self.company.accept_customer_order(order["order_id"])
        self.company.cancel_customer_order(order["order_id"], "Customer cancelled the order.")
        inventory = self.logistics.warehouse_inventory(self.source["warehouse_id"])["items"][0]
        self.assertEqual(inventory["quantity"], 8)
        self.assertEqual(inventory["reserved_quantity"], 0)
        self.assertEqual(inventory["available_quantity"], 8)

    def test_customer_order_cannot_bypass_existing_warehouse_stock_shortage(self):
        order = self.company.create_customer_order(
            "ACME-001", self.product_id, 9, "Customer requiring more stock",
        )
        with self.assertRaisesRegex(SimulationError, "Insufficient warehouse stock"):
            self.company.accept_customer_order(order["order_id"])
        self.assertEqual(self.company._get_customer_order(order["order_id"])["status"], "REQUESTED")

    def test_customer_orders_and_internal_transfers_share_reservation_limits(self):
        order = self.company.create_customer_order(
            "ACME-001", self.product_id, 5, "Customer with reserved stock",
        )
        self.company.accept_customer_order(order["order_id"])
        with self.assertRaisesRegex(SimulationError, "Only 3 units"):
            self.logistics.create_transfer(
                self.source["warehouse_id"], self.destination["warehouse_id"],
                self.product_id, 4, reason="Must respect customer reservation.",
            )

        self.company.cancel_customer_order(order["order_id"], "Customer released reserved stock.")
        transfer = self.logistics.create_transfer(
            self.source["warehouse_id"], self.destination["warehouse_id"],
            self.product_id, 5, reason="Transfer reservation before customer order.",
        )
        next_order = self.company.create_customer_order(
            "ACME-001", self.product_id, 4, "Customer after transfer reservation",
        )
        with self.assertRaisesRegex(SimulationError, "Insufficient warehouse stock"):
            self.company.accept_customer_order(next_order["order_id"])
        self.assertEqual(self.company._get_customer_order(next_order["order_id"])["status"], "REQUESTED")
        self.logistics.cancel_transfer(transfer["transfer_id"], "Release transfer reservation.")

    def test_customer_order_acceptance_append_failure_is_atomic(self):
        order = self.company.create_customer_order(
            "ACME-001", self.product_id, 4, "Atomicity customer",
        )
        count_before = self.engine.store.count()
        original_append = self.engine.store.append

        def fail_append(*args, **kwargs):
            raise StoreError("simulated acceptance interruption")

        self.engine.store.append = fail_append
        try:
            with self.assertRaises(SimulationError):
                self.company.accept_customer_order(order["order_id"])
        finally:
            self.engine.store.append = original_append

        self.assertEqual(self.engine.store.count(), count_before)
        self.assertEqual(self.company._get_customer_order(order["order_id"])["status"], "REQUESTED")
        inventory = self.logistics.warehouse_inventory(self.source["warehouse_id"])["items"][0]
        self.assertEqual(inventory["reserved_quantity"], 0)
        self.assertEqual(self.company._get_product(self.product_id)["stock_reserved"], 0)

    def test_dispatch_append_failure_does_not_remove_source_stock(self):
        transfer = self.logistics.create_transfer(
            self.source["warehouse_id"], self.destination["warehouse_id"],
            self.product_id, 2, reason="Atomic dispatch failure test.",
        )
        count_before = self.engine.store.count()
        original_append = self.engine.store.append

        def fail_append(*args, **kwargs):
            raise StoreError("simulated dispatch interruption")

        self.engine.store.append = fail_append
        try:
            with self.assertRaises(SimulationError):
                self.logistics.dispatch_transfer(transfer["transfer_id"])
        finally:
            self.engine.store.append = original_append

        self.assertEqual(self.engine.store.count(), count_before)
        self.assertEqual(self.logistics._transfer(transfer["transfer_id"])["status"], "PREPARING")
        self.assertEqual(self.logistics.warehouse_inventory(self.source["warehouse_id"])["items"][0]["quantity"], 8)


if __name__ == "__main__":
    unittest.main()
