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
            reference_type="WAREHOUSE_TRANSFER", reference_id="transfer-001",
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
