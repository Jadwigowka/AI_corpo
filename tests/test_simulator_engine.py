from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from simulator.bootstrap import seed_registry_snapshot
from simulator.engine import SimulationEngine, SimulationError
from simulator.store import ZERO_HASH, EventStore, IntegrityError, StoreError


class SimulationEngineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "core").mkdir()
        (self.root / "core/WORLD_CONFIG.json").write_text(json.dumps({
            "world_id": "AI-SOCIETY-TEST",
            "name": "Test World",
            "runtime_status": "RUNNING",
            "simulation_time": "2026-01-01T00:00:00Z",
        }), encoding="utf-8")
        self.database = self.root / "state/world.sqlite3"
        self.engine = SimulationEngine(self.root, self.database)

    def tearDown(self):
        self.temp.cleanup()

    def test_world_initializes_and_state_replays(self):
        state = self.engine.replay()
        self.assertEqual(state["world_id"], "AI-SOCIETY-TEST")
        self.assertEqual(state["simulation_time"], "2026-01-01T00:00:00.000000Z")
        self.assertEqual(state["sequence"], 1)

    def test_entity_create_update_status_and_replay(self):
        self.engine.create_entity("AGENT-001", "agent", {"department": "Technical"})
        self.engine.update_entity("AGENT-001", {"role": "Programmer"})
        self.engine.change_entity_status("AGENT-001", "ON_LEAVE", "test event")
        replayed = self.engine.replay()
        agent = replayed["entities"]["AGENT-001"]
        self.assertEqual(agent["entity_type"], "agent")
        self.assertEqual(agent["attributes"], {"department": "Technical", "role": "Programmer"})
        self.assertEqual(agent["status"], "ON_LEAVE")

    def test_scheduled_events_execute_in_due_time_then_id_order(self):
        first_due = datetime(2026, 1, 1, 1, tzinfo=timezone.utc)
        second_due = datetime(2026, 1, 1, 2, tzinfo=timezone.utc)
        self.engine.schedule("entity.created", {
            "entity_id": "AGENT-002", "entity_type": "agent", "attributes": {"name": "A"}
        }, second_due, "schedule-b")
        self.engine.schedule("entity.created", {
            "entity_id": "AGENT-001", "entity_type": "agent", "attributes": {"name": "B"}
        }, first_due, "schedule-a")
        result = self.engine.advance_time(hours=3)
        self.assertEqual(result["events_executed"], ["schedule-a", "schedule-b"])
        self.assertEqual(self.engine.state["entities"]["AGENT-001"]["attributes"]["name"], "B")
        self.assertEqual(self.engine.state["entities"]["AGENT-002"]["attributes"]["name"], "A")
        self.assertEqual(self.engine.state["scheduled_events"], {})

    def test_invalid_scheduled_event_is_failed_without_corrupting_history(self):
        self.engine.schedule(
            "entity.updated",
            {"entity_id": "MISSING-ENTITY", "attributes": {"name": "x"}},
            datetime(2026, 1, 1, 1, tzinfo=timezone.utc),
            "bad-update",
        )
        result = self.engine.advance_time(hours=2)
        self.assertEqual(result["events_executed"], [])
        self.assertEqual(result["events_failed"][0]["schedule_id"], "bad-update")
        self.assertEqual(self.engine.state["scheduled_events"], {})
        self.assertEqual(len(self.engine.state["failed_events"]), 1)
        self.assertTrue(self.engine.audit()["ok"])

    def test_invalid_direct_write_does_not_append_event(self):
        before = self.engine.store.count()
        with self.assertRaises(SimulationError):
            self.engine.update_entity("MISSING-ENTITY", {"name": "x"})
        self.assertEqual(self.engine.store.count(), before)

    def test_cancelled_event_never_executes(self):
        schedule_id = self.engine.schedule(
            "notice.created",
            {"message": "hello"},
            datetime(2026, 1, 1, 1, tzinfo=timezone.utc),
            "notice-1",
        )
        self.engine.cancel_scheduled(schedule_id, "cancel test")
        self.engine.advance_time(hours=2)
        self.assertEqual(self.engine.state["executed_events"], [])
        self.assertEqual(len(self.engine.state["cancelled_events"]), 1)

    def test_time_cannot_move_backwards_or_be_zero(self):
        with self.assertRaises(SimulationError):
            self.engine.advance_time(hours=0)
        with self.assertRaises(SimulationError):
            self.engine.schedule("notice.created", {}, "2025-12-31T23:00:00Z")

    def test_world_runtime_gate_blocks_live_simulation_when_stopped(self):
        config_path = self.root / "core/WORLD_CONFIG.json"
        data = json.loads(config_path.read_text(encoding="utf-8"))
        data["runtime_status"] = "STOPPED"
        config_path.write_text(json.dumps(data), encoding="utf-8")
        engine = SimulationEngine(self.root, self.database)
        with self.assertRaises(SimulationError):
            engine.advance_time(hours=1)

    def test_sandbox_runs_while_world_is_stopped_and_is_separate(self):
        config_path = self.root / "core/WORLD_CONFIG.json"
        data = json.loads(config_path.read_text(encoding="utf-8"))
        data["runtime_status"] = "STOPPED"
        config_path.write_text(json.dumps(data), encoding="utf-8")
        sandbox_db = self.root / "sandbox/sandbox.sqlite3"
        sandbox = SimulationEngine(self.root, sandbox_db, sandbox=True)
        sandbox.advance_time(hours=4)
        live = SimulationEngine(self.root, self.database)
        self.assertEqual(sandbox.simulation_time, datetime(2026, 1, 1, 4, tzinfo=timezone.utc))
        self.assertEqual(live.simulation_time, datetime(2026, 1, 1, 0, tzinfo=timezone.utc))

    def test_event_log_is_append_only(self):
        with self.assertRaises(sqlite3.DatabaseError):
            with sqlite3.connect(self.database) as connection:
                connection.execute("UPDATE events SET event_type='tampered' WHERE sequence=1")
        with self.assertRaises(sqlite3.DatabaseError):
            with sqlite3.connect(self.database) as connection:
                connection.execute("DELETE FROM events WHERE sequence=1")

    def test_hash_chain_detects_tampering(self):
        self.engine.create_entity("ORG-001", "organization", {"name": "Example"})
        with sqlite3.connect(self.database) as connection:
            connection.execute("DROP TRIGGER events_no_update")
            connection.execute("UPDATE events SET payload_json='{}' WHERE sequence=2")
        with self.assertRaises(IntegrityError):
            EventStore(self.database).verify()

    def test_registry_bootstrap_is_sandbox_only_and_read_only(self):
        (self.root / "society/registry").mkdir(parents=True)
        (self.root / "organizations/corporations/AI-CORPO-000/HR").mkdir(parents=True)
        (self.root / "society/registry/agents.csv").write_text(
            "agent_id,employment_status,current_organization_id,current_role,runtime_status\n"
            "AGENT-001,active_working_assignment,AI-CORPO-000,Programmer,verified\n"
            "AGENT-002,unemployed,,,not_verified\n",
            encoding="utf-8",
        )
        (self.root / "organizations/REGISTRY.csv").write_text(
            "organization_id,name,type,status,industry,agents_enabled,financial_operations_enabled\n"
            "AI-CORPO-000,AI_corpo,CORPORATION,EXISTING,AI_AGENT_COMPANY,true,false\n",
            encoding="utf-8",
        )
        (self.root / "organizations/corporations/AI-CORPO-000/HR/pracownicy.csv").write_text(
            "employee_id,role,department,manager_id,employment_status,start_date,verification_status\n"
            "AGENT-001,Programmer,Technical,CEO-001,active_working_assignment,,verified\n",
            encoding="utf-8",
        )
        (self.root / "organizations/corporations/AI-CORPO-000/HR/stanowiska.csv").write_text(
            "position_id,department,role,quantity,occupancy_status,verification_status\n"
            "TECH-01,Technical,Programmer,1,filled,verified\n",
            encoding="utf-8",
        )
        sandbox = SimulationEngine(self.root, self.root / "sandbox/db.sqlite3", sandbox=True)
        result = seed_registry_snapshot(sandbox)
        self.assertEqual(result["created"], {"agents": 2, "organizations": 1, "employees": 1, "positions": 1})
        self.assertEqual(sandbox.state["entities"]["agent-AGENT-001"]["status"], "REGISTERED")
        self.assertEqual(sandbox.state["entities"]["org-AI-CORPO-000"]["attributes"]["financial_operations_enabled"], "false")
        self.assertEqual(sandbox.state["entities"]["employment-AI-CORPO-000-AGENT-001"]["status"], "active_working_assignment")
        self.assertEqual(sandbox.state["entities"]["position-AI-CORPO-000-TECH-01"]["entity_type"], "position")
        again = seed_registry_snapshot(sandbox)
        self.assertEqual(again["created"], {"agents": 0, "organizations": 0, "employees": 0, "positions": 0})
        with self.assertRaises(SimulationError):
            seed_registry_snapshot(self.engine)


    def test_registry_bootstrap_refreshes_changed_runtime_and_employment_status(self):
        (self.root / "society/registry").mkdir(parents=True)
        (self.root / "organizations/corporations/AI-CORPO-000/HR").mkdir(parents=True)
        agents_path = self.root / "society/registry/agents.csv"
        hr_path = self.root / "organizations/corporations/AI-CORPO-000/HR/pracownicy.csv"
        (self.root / "organizations/REGISTRY.csv").write_text(
            "organization_id,name,type,status,industry,agents_enabled,financial_operations_enabled\n"
            "AI-CORPO-000,AI_corpo,CORPORATION,EXISTING,AI_AGENT_COMPANY,true,false\n",
            encoding="utf-8",
        )
        agents_path.write_text(
            "agent_id,employment_status,current_organization_id,runtime_status\n"
            "AGENT-001,accepted_pending_start,AI-CORPO-000,not_verified\n",
            encoding="utf-8",
        )
        hr_path.write_text(
            "employee_id,role,department,employment_status,start_date,verification_status\n"
            "AGENT-001,Programmer,Technical,accepted_pending_start,,accepted\n",
            encoding="utf-8",
        )
        sandbox = SimulationEngine(self.root, self.root / "sandbox/sync.sqlite3", sandbox=True)
        first = seed_registry_snapshot(sandbox)
        self.assertEqual(first["created"]["agents"], 1)
        self.assertEqual(first["created"]["employees"], 1)

        agents_path.write_text(
            "agent_id,employment_status,current_organization_id,runtime_status\n"
            "AGENT-001,active_working_assignment,AI-CORPO-000,verified\n",
            encoding="utf-8",
        )
        hr_path.write_text(
            "employee_id,role,department,employment_status,start_date,verification_status\n"
            "AGENT-001,Programmer,Technical,active_working_assignment,2026-01-01,verified\n",
            encoding="utf-8",
        )
        second = seed_registry_snapshot(sandbox)
        self.assertEqual(second["updated"]["agents"], 1)
        self.assertEqual(second["updated"]["employees"], 1)
        self.assertEqual(
            sandbox.state["entities"]["agent-AGENT-001"]["attributes"]["runtime_status"],
            "verified",
        )
        self.assertEqual(
            sandbox.state["entities"]["employment-AI-CORPO-000-AGENT-001"]["attributes"]["employment_status"],
            "active_working_assignment",
        )
        self.assertTrue(sandbox.audit()["ok"])


    def test_stale_engine_cannot_append_over_a_newer_event_head(self):
        stale = SimulationEngine(self.root, self.database)
        self.engine.create_entity("ORG-001", "organization", {"name": "First writer"})
        with self.assertRaisesRegex(SimulationError, "Concurrent simulation update"):
            stale.create_entity("ORG-002", "organization", {"name": "Stale writer"})
        self.assertEqual(stale.store.count(), 2)
        fresh = SimulationEngine(self.root, self.database)
        fresh.create_entity("ORG-002", "organization", {"name": "Fresh writer"})
        replayed = fresh.replay()
        self.assertIn("ORG-001", replayed["entities"])
        self.assertIn("ORG-002", replayed["entities"])
        self.assertEqual(fresh.store.count(), 3)


    def test_event_store_rejects_repeated_initialization_using_stale_empty_head(self):
        store = EventStore(self.database)
        with self.assertRaisesRegex(StoreError, "Concurrent simulation update"):
            store.append(
                "AI-SOCIETY-TEST",
                "2026-01-01T00:00:00Z",
                "world.created",
                {
                    "world_id": "AI-SOCIETY-TEST",
                    "simulation_time": "2026-01-01T00:00:00.000000Z",
                },
                expected_previous_hash=ZERO_HASH,
            )
        self.assertEqual(store.count(), 1)
        self.assertTrue(store.verify()["ok"])

    def test_snapshot_matches_event_hash(self):
        self.engine.create_entity("ORG-001", "organization", {})
        self.engine.store.save_snapshot(
            self.engine.state["sequence"],
            self.engine.state,
            self.engine.state["last_event_hash"],
        )
        snapshot = self.engine.store.latest_snapshot()
        self.assertIsNotNone(snapshot)
        self.assertEqual(snapshot[0], self.engine.state["sequence"])


if __name__ == "__main__":
    unittest.main()
