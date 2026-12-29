from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from simulator.companies import CompanySimulator
from simulator.engine import SimulationEngine, SimulationError
from simulator.intercompany import IntercompanySimulator
from simulator.store import StoreError


class IntercompanySimulatorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "core").mkdir()
        (self.root / "core/WORLD_CONFIG.json").write_text(json.dumps({
            "world_id": "AI-SOCIETY-INTERCOMPANY-TEST",
            "name": "Intercompany Test World",
            "runtime_status": "STOPPED",
            "simulation_time": "2026-01-01T00:00:00Z",
        }), encoding="utf-8")
        self.engine = SimulationEngine(
            self.root, self.root / "sandbox/company.sqlite3", sandbox=True,
        )
        for org_id, name in (("ACME-001", "Acme Buyer"), ("BETA-001", "Beta Supplier")):
            self.engine.create_entity(f"org-{org_id}", "organization", {
                "organization_id": org_id, "name": name, "type": "CORPORATION",
                "status": "EXISTING", "agents_enabled": "false",
                "financial_operations_enabled": "false",
            }, status="EXISTING")
        self.company = CompanySimulator(self.engine)
        product = self.company.create_product(
            "BETA-001", "Steel component", "PHYSICAL_PRODUCT",
            "A physical component supplied to another company.",
        )
        self.product_id = product["product_id"]
        for status in ("PLANNING", "DEVELOPMENT", "PROTOTYPE"):
            self.company.change_product_status(self.product_id, status)
        material = self.company.create_resource(
            "BETA-001", "Steel", "MATERIAL", "pcs", quantity=8,
        )
        self.company.set_product_recipe(self.product_id, [{
            "resource_id": material["resource_id"], "quantity_per_unit": 1,
        }])
        production = self.company.create_production_order(self.product_id, 8)
        self.company.start_production_order(production["production_order_id"])
        self.company.complete_production_order(production["production_order_id"])
        self.company.change_product_status(
            self.product_id, "AVAILABLE", release_note="Supplier stock released.",
        )
        self.trade = IntercompanySimulator(self.engine)

    def tearDown(self):
        self.temp.cleanup()

    def test_intercompany_order_shipment_and_inventory_replay(self):
        order = self.trade.create_order("ACME-001", "BETA-001", self.product_id, 5)
        self.assertEqual(order["status"], "REQUESTED")
        self.assertEqual(self.trade.accept_order(order["order_id"])["status"], "ACCEPTED")
        self.assertEqual(self.company._get_product(self.product_id)["stock_reserved"], 5)
        shipment = self.trade.create_shipment(order["order_id"])
        self.assertEqual(shipment["status"], "PREPARING")
        shipment = self.trade.dispatch_shipment(shipment["shipment_id"], note="Truck departed.")
        self.assertEqual(shipment["status"], "IN_TRANSIT")
        shipment = self.trade.deliver_shipment(shipment["shipment_id"], note="Received.")
        self.assertEqual(shipment["status"], "DELIVERED")
        self.assertEqual(self.trade.list_orders()[0]["status"], "DELIVERED")
        self.assertEqual(self.trade.incoming_inventory("ACME-001")[0]["quantity_received"], 5)
        stock = self.company._get_product(self.product_id)
        self.assertEqual((stock["stock_quantity"], stock["stock_reserved"]), (3, 0))
        self.engine.store.verify()
        replayed = SimulationEngine(self.root, self.root / "sandbox/company.sqlite3", sandbox=True)
        replay_trade = IntercompanySimulator(replayed)
        self.assertEqual(replay_trade.list_orders()[0]["status"], "DELIVERED")
        self.assertEqual(replay_trade.list_shipments()[0]["status"], "DELIVERED")
        self.assertEqual(replay_trade.incoming_inventory("ACME-001")[0]["quantity_received"], 5)
        self.assertEqual(CompanySimulator(replayed)._get_product(self.product_id)["stock_quantity"], 3)

    def test_intercompany_trade_moves_stock_between_company_warehouses(self):
        from simulator.logistics import LogisticsSimulator

        logistics = LogisticsSimulator(self.engine)
        supplier_warehouse = logistics.create_warehouse(
            "BETA-001", "Supplier warehouse", "Supplier industrial area",
        )
        buyer_warehouse = logistics.create_warehouse(
            "ACME-001", "Buyer warehouse", "Buyer industrial area",
        )
        logistics.initialize_stock(supplier_warehouse["warehouse_id"], self.product_id, 8)

        order = self.trade.create_order("ACME-001", "BETA-001", self.product_id, 5)
        self.trade.accept_order(order["order_id"])
        supplier_before = logistics.warehouse_inventory(supplier_warehouse["warehouse_id"])["items"][0]
        self.assertEqual(supplier_before["reserved_quantity"], 5)
        shipment = self.trade.create_shipment(order["order_id"])
        self.trade.dispatch_shipment(shipment["shipment_id"])

        supplier_after_dispatch = logistics.warehouse_inventory(supplier_warehouse["warehouse_id"])["items"][0]
        self.assertEqual(supplier_after_dispatch["quantity"], 3)
        self.assertEqual(supplier_after_dispatch["reserved_quantity"], 0)
        self.assertEqual(supplier_after_dispatch["available_quantity"], 3)
        self.assertEqual(logistics.warehouse_inventory(buyer_warehouse["warehouse_id"])["items"], [])

        self.trade.deliver_shipment(shipment["shipment_id"])
        buyer_stock = logistics.warehouse_inventory(buyer_warehouse["warehouse_id"])["items"][0]
        self.assertEqual(buyer_stock["quantity"], 5)
        self.assertEqual(buyer_stock["available_quantity"], 5)
        self.assertEqual(
            logistics.list_movements(supplier_warehouse["warehouse_id"])[-1]["movement_type"],
            "INTERCOMPANY_DISPATCHED",
        )
        self.assertEqual(
            logistics.list_movements(buyer_warehouse["warehouse_id"])[-1]["movement_type"],
            "INTERCOMPANY_RECEIVED",
        )

        replay = SimulationEngine(self.root, self.root / "sandbox/company.sqlite3", sandbox=True)
        replay_logistics = LogisticsSimulator(replay)
        self.assertEqual(
            replay_logistics.warehouse_inventory(supplier_warehouse["warehouse_id"])["items"][0]["quantity"],
            3,
        )
        self.assertEqual(
            replay_logistics.warehouse_inventory(buyer_warehouse["warehouse_id"])["items"][0]["quantity"],
            5,
        )

    def test_intercompany_return_moves_stock_between_company_warehouses(self):
        from simulator.logistics import LogisticsSimulator

        logistics = LogisticsSimulator(self.engine)
        supplier_warehouse = logistics.create_warehouse(
            "BETA-001", "Supplier return warehouse", "Supplier industrial area",
        )
        buyer_warehouse = logistics.create_warehouse(
            "ACME-001", "Buyer return warehouse", "Buyer industrial area",
        )
        logistics.initialize_stock(supplier_warehouse["warehouse_id"], self.product_id, 2)
        logistics.initialize_stock(buyer_warehouse["warehouse_id"], self.product_id, 5)

        order = self.trade.create_order("ACME-001", "BETA-001", self.product_id, 5)
        self.trade.accept_order(order["order_id"])
        shipment = self.trade.create_shipment(order["order_id"])
        self.trade.dispatch_shipment(shipment["shipment_id"])
        self.trade.deliver_shipment(shipment["shipment_id"])

        returned = self.trade.create_return(order["order_id"], 3, "Damaged units")
        buyer_before = logistics.warehouse_inventory(buyer_warehouse["warehouse_id"])["items"][0]
        self.assertEqual(buyer_before["return_reserved_quantity"], 3)
        return_shipment = self.trade.create_return_shipment(returned["return_id"])
        self.trade.dispatch_return_shipment(return_shipment["shipment_id"])
        buyer_after = logistics.warehouse_inventory(buyer_warehouse["warehouse_id"])["items"][0]
        self.assertEqual(buyer_after["quantity"], 2)
        self.assertEqual(buyer_after["return_reserved_quantity"], 0)

        self.trade.deliver_return_shipment(return_shipment["shipment_id"])
        supplier_stock = logistics.warehouse_inventory(supplier_warehouse["warehouse_id"])["items"][0]
        self.assertEqual(supplier_stock["quantity"], 5)
        self.assertEqual(
            logistics.list_movements(buyer_warehouse["warehouse_id"])[-1]["movement_type"],
            "INTERCOMPANY_RETURN_DISPATCHED",
        )
        self.assertEqual(
            logistics.list_movements(supplier_warehouse["warehouse_id"])[-1]["movement_type"],
            "INTERCOMPANY_RETURN_RECEIVED",
        )

        replay = SimulationEngine(self.root, self.root / "sandbox/company.sqlite3", sandbox=True)
        replay_logistics = LogisticsSimulator(replay)
        self.assertEqual(
            replay_logistics.warehouse_inventory(buyer_warehouse["warehouse_id"])["items"][0]["quantity"],
            2,
        )
        self.assertEqual(
            replay_logistics.warehouse_inventory(supplier_warehouse["warehouse_id"])["items"][0]["quantity"],
            5,
        )

    def test_rejection_releases_supplier_stock(self):
        order = self.trade.create_order("ACME-001", "BETA-001", self.product_id, 4)
        rejected = self.trade.reject_order(order["order_id"], "Supplier capacity unavailable.")
        self.assertEqual(rejected["status"], "REJECTED")
        stock = self.company._get_product(self.product_id)
        self.assertEqual((stock["stock_reserved"], stock["stock_quantity"]), (0, 8))

    def test_dispatched_shipment_cannot_be_cancelled(self):
        order = self.trade.create_order("ACME-001", "BETA-001", self.product_id, 2)
        self.trade.accept_order(order["order_id"])
        shipment = self.trade.create_shipment(order["order_id"])
        self.trade.dispatch_shipment(shipment["shipment_id"])
        with self.assertRaisesRegex(SimulationError, "dispatched shipment"):
            self.trade.cancel_order(order["order_id"], "Cannot cancel after dispatch.")

    def test_cancelling_prepared_shipment_releases_reserved_stock(self):
        order = self.trade.create_order("ACME-001", "BETA-001", self.product_id, 3)
        self.trade.accept_order(order["order_id"])
        self.trade.create_shipment(order["order_id"])
        cancelled = self.trade.cancel_order(order["order_id"], "Buyer withdrew before dispatch.")
        self.assertEqual(cancelled["status"], "CANCELLED")
        self.assertEqual(self.trade.list_shipments()[0]["status"], "CANCELLED")
        stock = self.company._get_product(self.product_id)
        self.assertEqual((stock["stock_quantity"], stock["stock_reserved"]), (8, 0))

    def test_delivery_append_failure_leaves_all_projections_unchanged(self):
        order = self.trade.create_order("ACME-001", "BETA-001", self.product_id, 3)
        self.trade.accept_order(order["order_id"])
        shipment = self.trade.create_shipment(order["order_id"])
        self.trade.dispatch_shipment(shipment["shipment_id"])
        before_count = self.engine.store.count()
        original_append = self.engine.store.append

        def fail_append(*args, **kwargs):
            raise StoreError("simulated database interruption")

        self.engine.store.append = fail_append
        try:
            with self.assertRaisesRegex(SimulationError, "simulated database interruption"):
                self.trade.deliver_shipment(shipment["shipment_id"])
        finally:
            self.engine.store.append = original_append

        self.assertEqual(self.engine.store.count(), before_count)
        self.assertEqual(self.trade._get_shipment(shipment["shipment_id"])["status"], "IN_TRANSIT")
        self.assertEqual(self.trade._get_order(order["order_id"])["status"], "ACCEPTED")
        self.assertEqual(self.trade.incoming_inventory("ACME-001"), [])
        stock = self.company._get_product(self.product_id)
        self.assertEqual((stock["stock_quantity"], stock["stock_reserved"]), (8, 3))

    def test_return_flow_restores_supplier_stock_and_reduces_buyer_receipts(self):
        order = self.trade.create_order("ACME-001", "BETA-001", self.product_id, 5)
        self.trade.accept_order(order["order_id"])
        shipment = self.trade.create_shipment(order["order_id"])
        self.trade.dispatch_shipment(shipment["shipment_id"])
        self.trade.deliver_shipment(shipment["shipment_id"])

        returned = self.trade.create_return(order["order_id"], 2, "Two units were damaged.")
        self.assertEqual(returned["status"], "REQUESTED")
        self.assertEqual(self.trade.decide_return(returned["return_id"], True)["status"], "ACCEPTED")
        return_shipment = self.trade.create_return_shipment(returned["return_id"])
        self.assertEqual(return_shipment["status"], "PREPARING")
        self.trade.dispatch_return_shipment(return_shipment["shipment_id"], note="Return sent.")
        self.trade.deliver_return_shipment(return_shipment["shipment_id"], note="Supplier received return.")

        self.assertEqual(self.trade.list_returns()[0]["status"], "DELIVERED")
        self.assertEqual(self.trade.list_return_shipments()[0]["status"], "DELIVERED")
        inventory = self.trade.incoming_inventory("ACME-001")[0]
        self.assertEqual(inventory["quantity_received"], 3)
        self.assertEqual(inventory["quantity_returned"], 2)
        stock = self.company._get_product(self.product_id)
        self.assertEqual((stock["stock_quantity"], stock["stock_reserved"]), (5, 0))

        replayed = SimulationEngine(self.root, self.root / "sandbox/company.sqlite3", sandbox=True)
        replay_trade = IntercompanySimulator(replayed)
        self.assertEqual(replay_trade.incoming_inventory("ACME-001")[0]["quantity_received"], 3)
        self.assertEqual(CompanySimulator(replayed)._get_product(self.product_id)["stock_quantity"], 5)
        self.assertEqual(replay_trade.list_returns()[0]["status"], "DELIVERED")

    def test_return_receipt_append_failure_leaves_stock_unchanged(self):
        order = self.trade.create_order("ACME-001", "BETA-001", self.product_id, 2)
        self.trade.accept_order(order["order_id"])
        shipment = self.trade.create_shipment(order["order_id"])
        self.trade.dispatch_shipment(shipment["shipment_id"])
        self.trade.deliver_shipment(shipment["shipment_id"])
        returned = self.trade.create_return(order["order_id"], 1, "One damaged component.")
        self.trade.decide_return(returned["return_id"], True)
        return_shipment = self.trade.create_return_shipment(returned["return_id"])
        self.trade.dispatch_return_shipment(return_shipment["shipment_id"])
        before_count = self.engine.store.count()
        original_append = self.engine.store.append

        def fail_append(*args, **kwargs):
            raise StoreError("simulated return receipt interruption")

        self.engine.store.append = fail_append
        try:
            with self.assertRaisesRegex(SimulationError, "simulated return receipt interruption"):
                self.trade.deliver_return_shipment(return_shipment["shipment_id"])
        finally:
            self.engine.store.append = original_append

        self.assertEqual(self.engine.store.count(), before_count)
        self.assertEqual(self.trade._get_return_shipment(return_shipment["shipment_id"])["status"], "IN_TRANSIT")
        self.assertEqual(self.trade._get_return(returned["return_id"])["status"], "ACCEPTED")
        self.assertEqual(self.trade.incoming_inventory("ACME-001")[0]["quantity_received"], 2)
        self.assertEqual(self.company._get_product(self.product_id)["stock_quantity"], 6)

    def test_return_quantity_cannot_exceed_unreturned_delivery(self):
        order = self.trade.create_order("ACME-001", "BETA-001", self.product_id, 3)
        self.trade.accept_order(order["order_id"])
        shipment = self.trade.create_shipment(order["order_id"])
        self.trade.dispatch_shipment(shipment["shipment_id"])
        self.trade.deliver_shipment(shipment["shipment_id"])
        self.trade.create_return(order["order_id"], 2, "Damaged components.")
        with self.assertRaisesRegex(SimulationError, "exceeds the delivered quantity"):
            self.trade.create_return(order["order_id"], 2, "Additional damaged components.")

    def test_rejected_return_does_not_change_inventory_or_supplier_stock(self):
        order = self.trade.create_order("ACME-001", "BETA-001", self.product_id, 2)
        self.trade.accept_order(order["order_id"])
        shipment = self.trade.create_shipment(order["order_id"])
        self.trade.dispatch_shipment(shipment["shipment_id"])
        self.trade.deliver_shipment(shipment["shipment_id"])
        returned = self.trade.create_return(order["order_id"], 1, "Wrong specification.")
        self.trade.decide_return(returned["return_id"], False, "Inspection confirms correct specification.")
        self.assertEqual(self.trade.incoming_inventory("ACME-001")[0]["quantity_received"], 2)
        self.assertEqual(self.company._get_product(self.product_id)["stock_quantity"], 6)

    def test_shipment_cannot_be_delivered_twice(self):
        order = self.trade.create_order("ACME-001", "BETA-001", self.product_id, 2)
        self.trade.accept_order(order["order_id"])
        shipment = self.trade.create_shipment(order["order_id"])
        self.trade.dispatch_shipment(shipment["shipment_id"])
        self.trade.deliver_shipment(shipment["shipment_id"])
        with self.assertRaisesRegex(SimulationError, "in-transit"):
            self.trade.deliver_shipment(shipment["shipment_id"])
        self.assertEqual(self.trade.incoming_inventory("ACME-001")[0]["quantity_received"], 2)
