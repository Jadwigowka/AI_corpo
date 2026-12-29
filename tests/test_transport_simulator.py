from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from simulator.engine import SimulationEngine, SimulationError
from simulator.transport import TransportSimulator


class TransportSimulatorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "core").mkdir()
        (self.root / "core/WORLD_CONFIG.json").write_text(json.dumps({
            "world_id": "AI-SOCIETY-TRANSPORT-TEST",
            "name": "Transport Test World",
            "runtime_status": "STOPPED",
            "simulation_time": "2026-01-01T00:00:00Z",
        }), encoding="utf-8")
        self.engine = SimulationEngine(
            self.root, self.root / "sandbox/transport.sqlite3", sandbox=True,
        )
        self.engine.create_entity("org-LOG-001", "organization", {
            "organization_id": "LOG-001", "name": "Logistics Group",
            "type": "CORPORATION", "status": "EXISTING",
            "agents_enabled": "false", "financial_operations_enabled": "false",
        }, status="EXISTING")
        self.transport = TransportSimulator(self.engine)
        self.carrier = self.transport.create_carrier("LOG-001", "North Road Logistics")
        self.vehicle = self.transport.create_vehicle(
            self.carrier["carrier_id"], "Truck 01", "TRUCK", 100,
            registration="WX 12345",
        )
        self.route = self.transport.create_route(
            self.carrier["carrier_id"], "Warsaw", "Gdansk", 340, 2,
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_capacity_and_carrier_ownership_are_enforced(self):
        with self.assertRaisesRegex(SimulationError, "exceeds vehicle capacity"):
            self.transport.create_shipment(
                self.carrier["carrier_id"], self.vehicle["vehicle_id"],
                self.route["route_id"], "Steel", 101,
            )
        other = self.transport.create_carrier("LOG-001", "Other Carrier")
        with self.assertRaisesRegex(SimulationError, "must belong to the carrier"):
            self.transport.create_shipment(
                other["carrier_id"], self.vehicle["vehicle_id"],
                self.route["route_id"], "Steel", 10,
            )

    def test_vehicle_cannot_be_double_booked_while_in_transit(self):
        first = self.transport.create_shipment(
            self.carrier["carrier_id"], self.vehicle["vehicle_id"],
            self.route["route_id"], "Steel", 40,
        )
        second = self.transport.create_shipment(
            self.carrier["carrier_id"], self.vehicle["vehicle_id"],
            self.route["route_id"], "Copper", 20,
        )
        self.transport.dispatch_shipment(first["shipment_id"])
        with self.assertRaisesRegex(SimulationError, "already assigned"):
            self.transport.dispatch_shipment(second["shipment_id"])

    def test_delay_incident_arrival_claim_and_replay(self):
        shipment = self.transport.create_shipment(
            self.carrier["carrier_id"], self.vehicle["vehicle_id"],
            self.route["route_id"], "Steel components", 50,
            reference_type="DELIVERY_NOTE", reference_id="transfer-001",
        )
        self.transport.dispatch_shipment(shipment["shipment_id"])
        delayed = self.transport.delay_shipment(
            shipment["shipment_id"], 1.5, note="Road closure",
        )
        self.assertEqual(delayed["delay_hours"], 1.5)
        with self.assertRaisesRegex(SimulationError, "not been reached"):
            self.transport.arrive_shipment(shipment["shipment_id"])
        incident = self.transport.report_incident(
            shipment["shipment_id"], damaged_quantity=3, lost_quantity=2,
            note="Cargo shifted during transit",
        )
        self.assertEqual((incident["damaged_quantity"], incident["lost_quantity"]), (3, 2))
        with self.assertRaisesRegex(SimulationError, "exceed the shipment quantity"):
            self.transport.report_incident(
                shipment["shipment_id"], lost_quantity=46,
                note="Incorrect duplicate report",
            )
        self.engine.advance_time(hours=3.5)
        arrived = self.transport.arrive_shipment(shipment["shipment_id"])
        self.assertEqual(arrived["status"], "DELIVERED_WITH_ISSUE")
        claim = self.transport.create_claim(shipment["shipment_id"], "Request review of damaged and missing cargo.")
        decided = self.transport.decide_claim(
            claim["claim_id"], True, "Incident evidence accepted.",
        )
        self.assertEqual(decided["status"], "ACCEPTED")
        self.engine.store.verify()

        replay = SimulationEngine(
            self.root, self.root / "sandbox/transport.sqlite3", sandbox=True,
        )
        replay_transport = TransportSimulator(replay)
        self.assertEqual(replay_transport.list_shipments()[0]["status"], "DELIVERED_WITH_ISSUE")
        self.assertEqual(replay_transport.list_shipments()[0]["delay_hours"], 1.5)
        self.assertEqual(replay_transport.list_claims()[0]["status"], "ACCEPTED")

    def test_pre_dispatch_cancellation_and_claim_rules(self):
        shipment = self.transport.create_shipment(
            self.carrier["carrier_id"], self.vehicle["vehicle_id"],
            self.route["route_id"], "Machine parts", 10,
        )
        cancelled = self.transport.cancel_shipment(
            shipment["shipment_id"], "Customer cancelled the collection.",
        )
        self.assertEqual(cancelled["status"], "CANCELLED")
        with self.assertRaisesRegex(SimulationError, "requires a delivered shipment"):
            self.transport.create_claim(shipment["shipment_id"], "Invalid claim.")


    def test_warehouse_transfer_uses_transport_and_quarantines_damaged_cargo(self):
        from simulator.companies import CompanySimulator
        from simulator.logistics import LogisticsSimulator
        from simulator.store import StoreError

        company = CompanySimulator(self.engine)
        product = company.create_product(
            "LOG-001", "Steel parts", "PHYSICAL_PRODUCT",
            "Physical parts for warehouse freight integration.",
        )
        for status in ("PLANNING", "DEVELOPMENT", "PROTOTYPE"):
            company.change_product_status(product["product_id"], status)
        material = company.create_resource(
            "LOG-001", "Steel", "MATERIAL", "pcs", quantity=8,
        )
        company.set_product_recipe(product["product_id"], [{
            "resource_id": material["resource_id"], "quantity_per_unit": 1,
        }])
        production = company.create_production_order(product["product_id"], 8)
        company.start_production_order(production["production_order_id"])
        company.complete_production_order(production["production_order_id"])
        company.change_product_status(
            product["product_id"], "AVAILABLE", release_note="Released for transport integration.",
        )

        logistics = LogisticsSimulator(self.engine)
        source = logistics.create_warehouse("LOG-001", "Source warehouse", "Warsaw")
        destination = logistics.create_warehouse("LOG-001", "Destination warehouse", "Gdansk")
        logistics.initialize_stock(source["warehouse_id"], product["product_id"], 8)
        transfer = logistics.create_transfer(
            source["warehouse_id"], destination["warehouse_id"],
            product["product_id"], 5, reason="Send stock to regional warehouse.",
        )
        shipment = self.transport.create_warehouse_transfer_shipment(
            transfer["transfer_id"], self.carrier["carrier_id"],
            self.vehicle["vehicle_id"], self.route["route_id"],
        )
        self.assertEqual(
            logistics._transfer(transfer["transfer_id"])["transport_shipment_id"],
            shipment["shipment_id"],
        )
        with self.assertRaisesRegex(SimulationError, "assigned to freight"):
            logistics.dispatch_transfer(transfer["transfer_id"])

        count_before_dispatch = self.engine.store.count()
        original_append = self.engine.store.append

        def fail_append(*args, **kwargs):
            raise StoreError("simulated freight append interruption")

        self.engine.store.append = fail_append
        try:
            with self.assertRaisesRegex(SimulationError, "freight append interruption"):
                self.transport.dispatch_shipment(shipment["shipment_id"])
        finally:
            self.engine.store.append = original_append

        self.assertEqual(self.engine.store.count(), count_before_dispatch)
        self.assertEqual(logistics._transfer(transfer["transfer_id"])["status"], "PREPARING")
        self.assertEqual(
            logistics.warehouse_inventory(source["warehouse_id"])["items"][0]["quantity"], 8,
        )
        self.assertEqual(self.transport._shipment(shipment["shipment_id"])["status"], "PREPARING")

        self.transport.dispatch_shipment(shipment["shipment_id"], note="Truck departed.")
        self.assertEqual(logistics._transfer(transfer["transfer_id"])["status"], "IN_TRANSIT")
        with self.assertRaisesRegex(SimulationError, "receive it through the transport shipment"):
            logistics.receive_transfer(transfer["transfer_id"])
        self.assertEqual(
            logistics.warehouse_inventory(source["warehouse_id"])["items"][0]["quantity"], 3,
        )
        self.assertEqual(logistics.warehouse_inventory(destination["warehouse_id"])["items"], [])

        self.engine.advance_time(hours=2)
        self.transport.report_incident(
            shipment["shipment_id"], damaged_quantity=1, lost_quantity=1,
            note="Two units were affected during transit.",
        )
        count_before_arrival = self.engine.store.count()
        self.engine.store.append = fail_append
        try:
            with self.assertRaisesRegex(SimulationError, "freight append interruption"):
                self.transport.arrive_shipment(shipment["shipment_id"])
        finally:
            self.engine.store.append = original_append

        self.assertEqual(self.engine.store.count(), count_before_arrival)
        self.assertEqual(self.transport._shipment(shipment["shipment_id"])["status"], "IN_TRANSIT")
        self.assertEqual(logistics._transfer(transfer["transfer_id"])["status"], "IN_TRANSIT")
        self.assertEqual(logistics.warehouse_inventory(destination["warehouse_id"])["items"], [])
        self.assertEqual(company._get_product(product["product_id"])["stock_quantity"], 8)

        arrived = self.transport.arrive_shipment(
            shipment["shipment_id"], note="Received and inspected.",
        )
        self.assertEqual(arrived["status"], "DELIVERED_WITH_ISSUE")
        linked_transfer = logistics._transfer(transfer["transfer_id"])
        self.assertEqual(linked_transfer["status"], "RECEIVED_WITH_ISSUE")
        self.assertEqual(linked_transfer["transport_shipment_id"], shipment["shipment_id"])
        destination_item = logistics.warehouse_inventory(destination["warehouse_id"])["items"][0]
        self.assertEqual(destination_item["quantity"], 3)
        self.assertEqual(destination_item["damaged_quantity"], 1)
        self.assertEqual(destination_item["total_quantity"], 4)
        self.assertEqual(destination_item["available_quantity"], 3)
        self.assertEqual(company._get_product(product["product_id"])["stock_quantity"], 6)
        self.assertEqual(
            [item["movement_type"] for item in logistics.list_movements(destination["warehouse_id"])],
            ["TRANSFER_RECEIVED", "TRANSFER_DAMAGED_RECEIVED", "TRANSFER_LOST_IN_TRANSIT"],
        )

        claim = self.transport.create_claim(
            shipment["shipment_id"], "Review one damaged and one missing unit.",
        )
        self.assertEqual(claim["status"], "OPEN")
        self.engine.store.verify()

        replay = SimulationEngine(
            self.root, self.root / "sandbox/transport.sqlite3", sandbox=True,
        )
        replay_company = CompanySimulator(replay)
        replay_logistics = LogisticsSimulator(replay)
        replay_transport = TransportSimulator(replay)
        self.assertEqual(replay_company._get_product(product["product_id"])["stock_quantity"], 6)
        replay_item = replay_logistics.warehouse_inventory(destination["warehouse_id"])["items"][0]
        self.assertEqual((replay_item["quantity"], replay_item["damaged_quantity"]), (3, 1))
        self.assertEqual(replay_logistics._transfer(transfer["transfer_id"])["status"], "RECEIVED_WITH_ISSUE")
        self.assertEqual(replay_transport._shipment(shipment["shipment_id"])["status"], "DELIVERED_WITH_ISSUE")


    def test_intercompany_delivery_and_return_use_freight_and_replay(self):
        from simulator.companies import CompanySimulator
        from simulator.intercompany import IntercompanySimulator
        from simulator.logistics import LogisticsSimulator
        from simulator.store import StoreError

        self.engine.create_entity("org-BUY-001", "organization", {
            "organization_id": "BUY-001", "name": "Buyer Company",
            "type": "CORPORATION", "status": "EXISTING",
            "agents_enabled": "false", "financial_operations_enabled": "false",
        }, status="EXISTING")
        company = CompanySimulator(self.engine)
        product = company.create_product(
            "LOG-001", "Precision valves", "PHYSICAL_PRODUCT",
            "Physical valves for intercompany freight tests.",
        )
        for status in ("PLANNING", "DEVELOPMENT", "PROTOTYPE"):
            company.change_product_status(product["product_id"], status)
        material = company.create_resource(
            "LOG-001", "Valve alloy", "MATERIAL", "pcs", quantity=8,
        )
        company.set_product_recipe(product["product_id"], [{
            "resource_id": material["resource_id"], "quantity_per_unit": 1,
        }])
        production = company.create_production_order(product["product_id"], 8)
        company.start_production_order(production["production_order_id"])
        company.complete_production_order(production["production_order_id"])
        company.change_product_status(
            product["product_id"], "AVAILABLE", release_note="Released for intercompany freight.",
        )

        logistics = LogisticsSimulator(self.engine)
        supplier_warehouse = logistics.create_warehouse("LOG-001", "Supplier stock", "Warsaw", capacity_units=10)
        buyer_warehouse = logistics.create_warehouse("BUY-001", "Buyer stock", "Gdansk", capacity_units=4)
        logistics.initialize_stock(supplier_warehouse["warehouse_id"], product["product_id"], 8)
        trade = IntercompanySimulator(self.engine)

        order = trade.create_order("BUY-001", "LOG-001", product["product_id"], 5)
        trade.accept_order(order["order_id"])
        trade_shipment = trade.create_shipment(order["order_id"])
        wrong_route = self.transport.create_route(
            self.carrier["carrier_id"], "Lodz", "Wroclaw", 220, 2,
        )
        with self.assertRaisesRegex(SimulationError, "Route origin must match"):
            self.transport.create_intercompany_freight_shipment(
                trade_shipment["shipment_id"], self.carrier["carrier_id"],
                self.vehicle["vehicle_id"], wrong_route["route_id"],
            )
        cancelled_freight = self.transport.create_intercompany_freight_shipment(
            trade_shipment["shipment_id"], self.carrier["carrier_id"],
            self.vehicle["vehicle_id"], self.route["route_id"],
        )
        self.transport.cancel_shipment(
            cancelled_freight["shipment_id"], "Carrier was changed before dispatch.",
        )
        self.assertNotIn(
            "transport_shipment_id", trade._get_shipment(trade_shipment["shipment_id"]),
        )
        freight = self.transport.create_intercompany_freight_shipment(
            trade_shipment["shipment_id"], self.carrier["carrier_id"],
            self.vehicle["vehicle_id"], self.route["route_id"],
        )
        self.assertEqual(
            trade._get_shipment(trade_shipment["shipment_id"])["transport_shipment_id"],
            freight["shipment_id"],
        )
        with self.assertRaisesRegex(SimulationError, "assigned to freight"):
            trade.dispatch_shipment(trade_shipment["shipment_id"])

        self.transport.dispatch_shipment(freight["shipment_id"])
        supplier_item = logistics.warehouse_inventory(supplier_warehouse["warehouse_id"])["items"][0]
        self.assertEqual(supplier_item["quantity"], 3)
        self.engine.advance_time(hours=2)
        self.transport.report_incident(
            freight["shipment_id"], damaged_quantity=1, lost_quantity=1,
            note="One valve damaged and one missing.",
        )
        with self.assertRaisesRegex(SimulationError, "assigned to freight"):
            trade.deliver_shipment(trade_shipment["shipment_id"])

        count_before_delivery = self.engine.store.count()
        original_append = self.engine.store.append

        def fail_append(*args, **kwargs):
            raise StoreError("simulated intercompany freight arrival interruption")

        self.engine.store.append = fail_append
        try:
            with self.assertRaisesRegex(SimulationError, "intercompany freight arrival interruption"):
                self.transport.arrive_shipment(freight["shipment_id"])
        finally:
            self.engine.store.append = original_append

        self.assertEqual(self.engine.store.count(), count_before_delivery)
        self.assertEqual(self.transport._shipment(freight["shipment_id"])["status"], "IN_TRANSIT")
        self.assertEqual(trade._get_shipment(trade_shipment["shipment_id"])["status"], "IN_TRANSIT")
        self.assertEqual(trade._get_order(order["order_id"])["status"], "ACCEPTED")
        self.assertEqual(logistics.warehouse_inventory(buyer_warehouse["warehouse_id"])["items"], [])
        self.assertEqual(company._get_product(product["product_id"])["stock_quantity"], 8)

        delivered = self.transport.arrive_shipment(freight["shipment_id"])
        self.assertEqual(delivered["status"], "DELIVERED_WITH_ISSUE")
        self.assertEqual(trade._get_order(order["order_id"])["status"], "DELIVERED")
        self.assertEqual(trade.incoming_inventory("BUY-001")[0]["quantity_received"], 4)
        self.assertEqual(company._get_product(product["product_id"])["stock_quantity"], 3)
        buyer_item = logistics.warehouse_inventory(buyer_warehouse["warehouse_id"])["items"][0]
        self.assertEqual(
            (buyer_item["quantity"], buyer_item["damaged_quantity"], buyer_item["total_quantity"]),
            (3, 1, 4),
        )

        returned = trade.create_return(order["order_id"], 2, "Buyer returns two usable valves.")
        trade.decide_return(returned["return_id"], True)
        return_shipment = trade.create_return_shipment(returned["return_id"])
        return_route = self.transport.create_route(
            self.carrier["carrier_id"], "Gdansk", "Warsaw", 340, 2,
        )
        wrong_return_route = self.transport.create_route(
            self.carrier["carrier_id"], "Warsaw", "Gdansk", 340, 2,
        )
        with self.assertRaisesRegex(SimulationError, "Route origin must match"):
            self.transport.create_intercompany_return_freight_shipment(
                return_shipment["shipment_id"], self.carrier["carrier_id"],
                self.vehicle["vehicle_id"], wrong_return_route["route_id"],
            )
        cancelled_return_freight = self.transport.create_intercompany_return_freight_shipment(
            return_shipment["shipment_id"], self.carrier["carrier_id"],
            self.vehicle["vehicle_id"], return_route["route_id"],
        )
        self.transport.cancel_shipment(
            cancelled_return_freight["shipment_id"], "Reverse carrier was changed.",
        )
        self.assertNotIn(
            "transport_shipment_id", trade._get_return_shipment(return_shipment["shipment_id"]),
        )
        return_freight = self.transport.create_intercompany_return_freight_shipment(
            return_shipment["shipment_id"], self.carrier["carrier_id"],
            self.vehicle["vehicle_id"], return_route["route_id"],
        )
        with self.assertRaisesRegex(SimulationError, "assigned to freight"):
            trade.dispatch_return_shipment(return_shipment["shipment_id"])
        self.transport.dispatch_shipment(return_freight["shipment_id"])
        buyer_after_dispatch = logistics.warehouse_inventory(buyer_warehouse["warehouse_id"])["items"][0]
        self.assertEqual(buyer_after_dispatch["quantity"], 1)
        self.engine.advance_time(hours=2)
        self.transport.report_incident(
            return_freight["shipment_id"], damaged_quantity=1, lost_quantity=1,
            note="One returned valve arrived damaged and one was lost.",
        )
        count_before_return = self.engine.store.count()
        self.engine.store.append = fail_append
        try:
            with self.assertRaisesRegex(SimulationError, "intercompany freight arrival interruption"):
                self.transport.arrive_shipment(return_freight["shipment_id"])
        finally:
            self.engine.store.append = original_append

        self.assertEqual(self.engine.store.count(), count_before_return)
        self.assertEqual(self.transport._shipment(return_freight["shipment_id"])["status"], "IN_TRANSIT")
        self.assertEqual(trade._get_return(returned["return_id"])["status"], "ACCEPTED")
        self.assertEqual(
            logistics.warehouse_inventory(supplier_warehouse["warehouse_id"])["items"][0]["quantity"],
            3,
        )

        arrived_return = self.transport.arrive_shipment(return_freight["shipment_id"])
        self.assertEqual(arrived_return["status"], "DELIVERED_WITH_ISSUE")
        self.assertEqual(trade._get_return(returned["return_id"])["status"], "DELIVERED")
        self.assertEqual(trade.incoming_inventory("BUY-001")[0]["quantity_received"], 2)
        supplier_after_return = logistics.warehouse_inventory(supplier_warehouse["warehouse_id"])["items"][0]
        self.assertEqual(
            (supplier_after_return["quantity"], supplier_after_return["damaged_quantity"], supplier_after_return["total_quantity"]),
            (3, 1, 4),
        )
        self.assertEqual(company._get_product(product["product_id"])["stock_quantity"], 3)
        self.engine.store.verify()

        replay = SimulationEngine(
            self.root, self.root / "sandbox/transport.sqlite3", sandbox=True,
        )
        replay_trade = IntercompanySimulator(replay)
        replay_logistics = LogisticsSimulator(replay)
        replay_company = CompanySimulator(replay)
        replay_transport = TransportSimulator(replay)
        self.assertEqual(replay_trade._get_order(order["order_id"])["status"], "DELIVERED")
        self.assertEqual(replay_trade._get_return(returned["return_id"])["status"], "DELIVERED")
        self.assertEqual(replay_trade.incoming_inventory("BUY-001")[0]["quantity_received"], 2)
        self.assertEqual(replay_company._get_product(product["product_id"])["stock_quantity"], 3)
        self.assertEqual(replay_transport._shipment(return_freight["shipment_id"])["status"], "DELIVERED_WITH_ISSUE")
        replay_supplier_item = replay_logistics.warehouse_inventory(supplier_warehouse["warehouse_id"])["items"][0]
        self.assertEqual((replay_supplier_item["quantity"], replay_supplier_item["damaged_quantity"]), (3, 1))
        replay_buyer_item = replay_logistics.warehouse_inventory(buyer_warehouse["warehouse_id"])["items"][0]
        self.assertEqual((replay_buyer_item["quantity"], replay_buyer_item["damaged_quantity"]), (1, 1))


    def test_intercompany_arrival_blocks_until_physical_cargo_fits_capacity(self):
        from simulator.companies import CompanySimulator
        from simulator.intercompany import IntercompanySimulator
        from simulator.logistics import LogisticsSimulator
        from simulator.store import StoreError

        self.engine.create_entity("org-CAP-001", "organization", {
            "organization_id": "CAP-001", "name": "Capacity Buyer",
            "type": "CORPORATION", "status": "EXISTING",
            "agents_enabled": "false", "financial_operations_enabled": "false",
        }, status="EXISTING")
        company = CompanySimulator(self.engine)
        product = company.create_product(
            "LOG-001", "Compact pump", "PHYSICAL_PRODUCT",
            "Physical pumps for receiving capacity validation.",
        )
        for status in ("PLANNING", "DEVELOPMENT", "PROTOTYPE"):
            company.change_product_status(product["product_id"], status)
        material = company.create_resource(
            "LOG-001", "Pump alloy", "MATERIAL", "pcs", quantity=2,
        )
        company.set_product_recipe(product["product_id"], [{
            "resource_id": material["resource_id"], "quantity_per_unit": 1,
        }])
        production = company.create_production_order(product["product_id"], 2)
        company.start_production_order(production["production_order_id"])
        company.complete_production_order(production["production_order_id"])
        company.change_product_status(
            product["product_id"], "AVAILABLE", release_note="Released for capacity test.",
        )

        logistics = LogisticsSimulator(self.engine)
        supplier_warehouse = logistics.create_warehouse("LOG-001", "Capacity source", "Warsaw")
        buyer_warehouse = logistics.create_warehouse(
            "CAP-001", "Capacity destination", "Gdansk", capacity_units=1,
        )
        logistics.initialize_stock(supplier_warehouse["warehouse_id"], product["product_id"], 2)
        trade = IntercompanySimulator(self.engine)
        order = trade.create_order("CAP-001", "LOG-001", product["product_id"], 2)
        trade.accept_order(order["order_id"])
        trade_shipment = trade.create_shipment(order["order_id"])
        freight = self.transport.create_intercompany_freight_shipment(
            trade_shipment["shipment_id"], self.carrier["carrier_id"],
            self.vehicle["vehicle_id"], self.route["route_id"],
        )
        self.transport.dispatch_shipment(freight["shipment_id"])
        self.engine.advance_time(hours=2)

        count_before_blocked_arrival = self.engine.store.count()
        original_append = self.engine.store.append

        def fail_append(*args, **kwargs):
            raise StoreError("capacity failure must not append")

        with self.assertRaisesRegex(SimulationError, "Buyer warehouse capacity"):
            self.transport.arrive_shipment(freight["shipment_id"])
        self.assertEqual(self.engine.store.count(), count_before_blocked_arrival)
        self.assertEqual(self.transport._shipment(freight["shipment_id"])["status"], "IN_TRANSIT")
        self.assertEqual(trade._get_shipment(trade_shipment["shipment_id"])["status"], "IN_TRANSIT")
        self.assertEqual(logistics.warehouse_inventory(buyer_warehouse["warehouse_id"])["items"], [])
        self.assertEqual(company._get_product(product["product_id"])["stock_quantity"], 2)

        self.transport.report_incident(
            freight["shipment_id"], lost_quantity=1, note="One pump was lost in transit.",
        )
        count_before_arrival = self.engine.store.count()
        self.engine.store.append = fail_append
        try:
            with self.assertRaisesRegex(SimulationError, "capacity failure must not append"):
                self.transport.arrive_shipment(freight["shipment_id"])
        finally:
            self.engine.store.append = original_append

        self.assertEqual(self.engine.store.count(), count_before_arrival)
        self.assertEqual(self.transport._shipment(freight["shipment_id"])["status"], "IN_TRANSIT")
        arrived = self.transport.arrive_shipment(freight["shipment_id"])
        self.assertEqual(arrived["status"], "DELIVERED_WITH_ISSUE")
        received = logistics.warehouse_inventory(buyer_warehouse["warehouse_id"])["items"][0]
        self.assertEqual((received["quantity"], received["available_quantity"]), (1, 1))
        self.assertEqual(company._get_product(product["product_id"])["stock_quantity"], 0)
        self.assertEqual(trade.incoming_inventory("CAP-001")[0]["quantity_received"], 1)

        replay = SimulationEngine(
            self.root, self.root / "sandbox/transport.sqlite3", sandbox=True,
        )
        replay_logistics = LogisticsSimulator(replay)
        replay_trade = IntercompanySimulator(replay)
        replay_transport = TransportSimulator(replay)
        replay_received = replay_logistics.warehouse_inventory(buyer_warehouse["warehouse_id"])["items"][0]
        self.assertEqual(replay_received["quantity"], 1)
        self.assertEqual(replay_trade.incoming_inventory("CAP-001")[0]["quantity_received"], 1)
        self.assertEqual(replay_transport._shipment(freight["shipment_id"])["status"], "DELIVERED_WITH_ISSUE")
