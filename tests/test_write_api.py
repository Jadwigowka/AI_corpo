import unittest

from agent_manager_v2.write_api import (
    DomainCommand,
    DomainCommandType,
    DomainSnapshot,
    DomainWritePlanner,
    PlanConflictError,
    PlanStatus,
    PlanValidationError,
)


HEAD = "a" * 40


def command(**overrides):
    values = {
        "operation_id": "OP-00000001",
        "command_type": DomainCommandType.CREATE_APPLICATION,
        "actor_id": "ADMIN-001",
        "actor_organization": "AI-CORPO-000",
        "reason": "Approved recruitment test",
        "expected_head_sha": HEAD,
        "expected_record_versions": {"AGENT-001": "v1"},
    }
    values.update(overrides)
    return DomainCommand(**values)


class DomainWritePlannerTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = DomainSnapshot(
            commit_sha=HEAD,
            files={"society/applications/APPLICATIONS.csv": "application_id,agent_id\n"},
            record_versions={"AGENT-001": "v1"},
        )
        self.planner = DomainWritePlanner()

    def test_builds_plan_without_mutating_snapshot(self):
        original = dict(self.snapshot.files)
        plan = self.planner.build_plan(
            command(),
            self.snapshot,
            {"society/applications/APPLICATIONS.csv": "application_id,agent_id\nAPP-1,AGENT-001\n"},
        )
        self.assertEqual(plan.operation_id, "OP-00000001")
        self.assertEqual(plan.base_commit_sha, HEAD)
        self.assertEqual(len(plan.changes), 1)
        self.assertEqual(plan.status, PlanStatus.READY)
        self.assertEqual(dict(self.snapshot.files), original)

    def test_rejects_stale_repository_head(self):
        with self.assertRaises(PlanConflictError):
            self.planner.build_plan(
                command(expected_head_sha="b" * 40),
                self.snapshot,
                {"society/applications/APPLICATIONS.csv": "changed"},
            )

    def test_rejects_stale_record_version(self):
        with self.assertRaises(PlanConflictError):
            self.planner.build_plan(
                command(expected_record_versions={"AGENT-001": "v0"}),
                self.snapshot,
                {"society/applications/APPLICATIONS.csv": "changed"},
            )

    def test_rejects_hr_or_unapproved_paths(self):
        with self.assertRaises(PlanValidationError):
            self.planner.build_plan(
                command(),
                self.snapshot,
                {"organizations/corporations/AI-CORPO-000/HR/pracownicy.csv": "corrupt"},
            )

    def test_command_type_limits_target_file(self):
        with self.assertRaises(PlanValidationError):
            self.planner.build_plan(
                command(command_type=DomainCommandType.CREATE_RECRUITMENT_OPENING),
                self.snapshot,
                {"society/applications/APPLICATIONS.csv": "changed"},
            )

    def test_rejects_empty_reason_and_invalid_operation_id(self):
        for changes in (
            {"reason": ""},
            {"operation_id": "x"},
        ):
            values = {
                "operation_id": "OP-00000001",
                "command_type": DomainCommandType.CREATE_APPLICATION,
                "actor_id": "ADMIN-001",
                "actor_organization": "AI-CORPO-000",
                "reason": "Test",
                "expected_head_sha": HEAD,
                "expected_record_versions": {},
            }
            values.update(changes)
            with self.subTest(changes=changes):
                with self.assertRaises(PlanValidationError):
                    self.planner.build_plan(
                        DomainCommand(**values),
                        self.snapshot,
                        {"society/applications/APPLICATIONS.csv": "changed"},
                    )

    def test_rejects_noop_change(self):
        with self.assertRaises(PlanValidationError):
            self.planner.build_plan(
                command(),
                self.snapshot,
                {"society/applications/APPLICATIONS.csv": "application_id,agent_id\n"},
            )

    def test_snapshot_copies_and_freezes_input_mappings(self):
        files = {"society/applications/APPLICATIONS.csv": "before"}
        versions = {"AGENT-001": "v1"}
        snapshot = DomainSnapshot(HEAD, files, versions)
        files["society/applications/APPLICATIONS.csv"] = "after"
        versions["AGENT-001"] = "v2"

        self.assertEqual(
            snapshot.files["society/applications/APPLICATIONS.csv"],
            "before",
        )
        self.assertEqual(snapshot.record_versions["AGENT-001"], "v1")
        with self.assertRaises(TypeError):
            snapshot.files["new"] = "value"

    def test_command_copies_and_freezes_expected_versions(self):
        versions = {"AGENT-001": "v1"}
        item = command(expected_record_versions=versions)
        versions["AGENT-001"] = "v2"

        self.assertEqual(item.expected_record_versions["AGENT-001"], "v1")
        with self.assertRaises(TypeError):
            item.expected_record_versions["AGENT-002"] = "v1"

    def test_plan_hash_includes_proposed_file_content(self):
        first = self.planner.build_plan(
            command(),
            self.snapshot,
            {"society/applications/APPLICATIONS.csv": "application_id,agent_id\nAPP-1,AGENT-001\n"},
        )
        second = self.planner.build_plan(
            command(),
            self.snapshot,
            {"society/applications/APPLICATIONS.csv": "application_id,agent_id\nAPP-2,AGENT-001\n"},
        )

        self.assertEqual(first.command_sha256, second.command_sha256)
        self.assertNotEqual(first.plan_sha256, second.plan_sha256)


if __name__ == "__main__":
    unittest.main()
