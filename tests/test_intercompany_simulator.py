from __future__ import annotations

import unittest

from simulator.companies import CompanySimulator
from simulator.engine import SimulationEngine, SimulationError
from simulator.intercompany import IntercompanySimulator

from tests.test_simulator_companies import CompanySimulatorTests


class IntercompanySimulatorTests(CompanySimulatorTests):
    def setUp(self):
        super().setUp()
        self.engine.create_entity("org-BETA-001", "organization", {
            "organization_id": "BETA-001",
            "name": "Beta Supplier",
            "type": "CORPORATION",
            "status": "EXISTING",
            "agents_enabled": "false",
            "financial_operations_enabled": "false",
        }, status="EXISTING")
        self.supplier_product = self.company.create_product(
            "BETA-001", "Steel component", "PHYSICAL_PRODUCT",
            "A physical component supplied to another company.",
        )
        product_id = self.supplier_product["product_id"]
        for status in ("PLANNING", "DEVELOPMENT", "PROTOTYPE"):
            self.company.change_product_status(product_id, status)
        material = self.company.create_resource(
            "BETA-001", "Steel", "MATERIAL", "pcs", quantity=8,
        )
        self.company.set_product_recipe(product_id, [{
            "resource_id": material["resource_id"], "quantity_per_unit": 1,
        }])
        production = self.company.create_production_order(product_id, 8)
        self.company.start_production_order(production["production_order_id"])
        self.company.complete_production_order(production["production_order_id"])
        self.company.change_product_status(
            product_id, "AVAILABLE", release_note="Supplier stock released.",
        )
        self.trade = IntercompanySimulator(self.engine)

    def test_intercompany_order_shipment_and_inventory_replay(self):
        order = self.trade.create_order(
            "ACME-001", "BETA-001", self.supplier_product["product_id"], 5,
        )
        self.assertEqual(order["status"], "REQUESTED")
        accepted = self.trade.accept_order(order["order_id"])
        self.assertEqual(accepted["status"], "ACCEPTED")
        self.assertEqual(self.company._get_product(self.supplier_product["product_id"])["stock_reserved"], 5)
        shipment = self.trade.create_shipment(order["order_id"])
        self.assertEqual(shipment["status"], "PREPARING")
        shipment = self.trade.dispatch_shipment(shipment["shipment_id"], note="Truck departed.")
        self.assertEqual(shipment["status"], "IN_TRANSIT")
        shipment = self.trade.deliver_shipment(shipment["shipment_id"], note="Received by buyer.")
        self.assertEqual(shipment["status"], "DELIVERED")
        self.assertEqual(self.trade.list_orders()[0]["status"], "DELIVERED")
        self.assertEqual(self.trade.incoming_inventory("ACME-001")[0]["quantity_received"], 5)
        stock = self.company._get_product(self.supplier_product["product_id"])
        self.assertEqual(stock["stock_quantity"], 3)
        self.assertEqual(stock["stock_reserved"], 0)
        self.engine.store.verify()
        replayed = SimulationEngine(self.root, self.root / "sandbox/company.sqlite3", sandbox=True)
        replay_trade = IntercompanySimulator(replayed)
        self.assertEqual(replay_trade.list_orders()[0]["status"], "DELIVERED")
        self.assertEqual(replay_trade.list_shipments()[0]["status"], "DELIVERED")
        self.assertEqual(replay_trade.incoming_inventory("ACME-001")[0]["quantity_received"], 5)
        replay_company = CompanySimulator(replayed)
        self.assertEqual(replay_company._get_product(self.supplier_product["product_id"])["stock_quantity"], 3)

    def test_rejection_releases_supplier_stock(self):
        order = self.trade.create_order(
            "ACME-001", "BETA-001", self.supplier_product["product_id"], 4,
        )
        rejected = self.trade.reject_order(order["order_id"], "Supplier capacity unavailable.")
        self.assertEqual(rejected["status"], "REJECTED")
        stock = self.company._get_product(self.supplier_product["product_id"])
        self.assertEqual(stock["stock_reserved"], 0)
        self.assertEqual(stock["stock_quantity"], 8)

    def test_dispatched_shipment_cannot_be_cancelled(self):
        order = self.trade.create_order(
            "ACME-001", "BETA-001", self.supplier_product["product_id"], 2,
        )
        self.trade.accept_order(order["order_id"])
        shipment = self.trade.create_shipment(order["order_id"])
        self.trade.dispatch_shipment(shipment["shipment_id"])
        with self.assertRaisesRegex(SimulationError, "dispatched shipment"):
            self.trade.cancel_order(order["order_id"], "Cannot cancel after dispatch.")
