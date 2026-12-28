from __future__ import annotations

import base64
import csv
import io
import unittest

from agent_manager_v2.authorization import ActorAuthenticator, AuthorizationPolicy
from agent_manager_v2.domain_write_service import DomainWriteService, DomainWritesDisabled
from agent_manager_v2.write_api import DomainCommand, DomainCommandType
from agent_manager_v2.employment import (
    EmploymentCommandError,
    HireInput,
    StartEmploymentInput,
    build_employment_start_command,
    build_hire_command,
    create_employment_start_proposal,
    create_hire_proposal,
)
from agent_manager_v2.employment_validation import (
    HR_EMPLOYEE_FIELDS,
    HR_POSITION_FIELDS,
    ORGANIZATION_FIELDS,
    SOCIETY_FIELDS,
    validate_hired_employment_consistency,
)
from agent_manager_v2.domain_validation import (
    APPLICATION_FIELDS,
    OPENING_FIELDS,
    ORGANIZATIONS_REGISTRY_PATH,
    SOCIETY_REGISTRY_PATH,
    validate_application_registries,
)
from agent_manager_v2.github_data_adapter import GitHubDataAdapter
from agent_manager_v2.github_snapshot import GitHubSnapshotReader
from agent_manager_v2.write_api import DomainSnapshot, DomainWritePlanner


ORG = "AI-CORPO-000"
APP_PATH = "society/applications/APPLICATIONS.csv"
OPEN_PATH = "society/applications/RECRUITMENT_OPENINGS.csv"
HR_PATH = f"organizations/corporations/{ORG}/HR/pracownicy.csv"
POSITIONS_PATH = f"organizations/corporations/{ORG}/HR/stanowiska.csv"
HEAD = "a" * 40


def write_csv(fields, rows):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue()


def society_row(agent_id, employee_id, status, organization="", department="", role="", manager=""):
    row = {field: "" for field in SOCIETY_FIELDS}
    row.update({
        "agent_id": agent_id,
        "hr_employee_id": employee_id,
        "social_status": "resident",
        "employment_status": status,
        "current_organization_id": organization,
        "current_department": department,
        "current_role": role,
        "manager_id": manager,
        "runtime_status": "not_verified",
        "memory_path": f"personal_memory/{agent_id}/",
    })
    return row


def fixtures():
    application = {field: "" for field in APPLICATION_FIELDS}
    application.update({
        "application_id": "APP-0001",
        "agent_id": "AGENT-0001",
        "organization_id": ORG,
        "opening_id": "OPEN-0001",
        "position_id": "POS-0001",
        "position_title_snapshot": "Engineer",
        "submitted_at": "2026-12-27",
        "status": "ACCEPTED_PENDING_HR",
        "status_updated_at": "2026-12-28",
        "decision_by": "MANAGER-1",
        "decision_note": "Offer accepted.",
        "offer_reference": "OFFER-0001",
        "expires_at": "2026-12-30",
    })
    opening = {field: "" for field in OPENING_FIELDS}
    opening.update({
        "opening_id": "OPEN-0001",
        "organization_id": ORG,
        "position_id": "POS-0001",
        "position_title_snapshot": "Engineer",
        "status": "CLOSED",
        "opened_at": "2026-12-25",
        "approved_by": "MANAGER-1",
        "approval_reference": "OPEN-DEC-1",
    })
    organization = {
        "organization_id": ORG,
        "name": "AI_corpo",
        "type": "CORPORATION",
        "status": "EXISTING",
        "industry": "AI_AGENT_COMPANY",
        "profile_path": f"organizations/corporations/{ORG}/PROFILE.md",
        "agents_enabled": "false",
        "financial_operations_enabled": "false",
    }
    manager_hr = {
        "employee_id": "MANAGER-1",
        "role": "Team Manager",
        "department": "Engineering",
        "manager_id": "BOARD",
        "employment_status": "active_working_assignment",
        "start_date": "2026-12-20",
        "verification_status": "employment_confirmed",
        "source_reference": "test fixture",
        "notes": "",
    }
    manager_agent = society_row(
        "MANAGER-1", "MANAGER-1", "active_working_assignment",
        ORG, "Engineering", "Team Manager", "BOARD",
    )
    applicant_agent = society_row("AGENT-0001", "", "unemployed")
    position = {
        "position_id": "POS-0001",
        "department": "Engineering",
        "role": "Engineer",
        "quantity": "1",
        "occupancy_status": "vacant",
        "verification_status": "not_filled",
        "source_reference": "test fixture",
        "notes": "",
    }
    files = {
        APP_PATH: write_csv(APPLICATION_FIELDS, [application]),
        OPEN_PATH: write_csv(OPENING_FIELDS, [opening]),
        SOCIETY_REGISTRY_PATH: write_csv(SOCIETY_FIELDS, [manager_agent, applicant_agent]),
        ORGANIZATIONS_REGISTRY_PATH: write_csv(ORGANIZATION_FIELDS, [organization]),
        HR_PATH: write_csv(HR_EMPLOYEE_FIELDS, [manager_hr]),
        POSITIONS_PATH: write_csv(HR_POSITION_FIELDS, [position]),
        "audit/DOMAIN_OPERATIONS.jsonl": "",
        "audit/DOMAIN_EVENTS.jsonl": "",
    }
    versions = {
        "application:APP-0001": "1" * 64,
        "agent:AGENT-0001": "2" * 64,
        f"position:{ORG}:POS-0001": "3" * 64,
    }
    return files, versions


def hire_input(**overrides):
    values = {
        "application_id": "APP-0001",
        "organization_id": ORG,
        "start_date": "2026-12-29",
        "approved_at": "2026-12-28",
        "approved_by": "MANAGER-1",
        "approval_reference": "HIRE-DEC-0001",
        "manager_id": "MANAGER-1",
        "notes": "Approved employment test.",
    }
    values.update(overrides)
    return HireInput(**values)


class FakeTransport:
    def __init__(self):
        self.calls = []
        self.tree_entries = []
        self.commit_sha = "e" * 40

    def request(self, method, path, payload=None):
        self.calls.append((method, path, payload))
        if method == "GET" and "/git/ref/" in path:
            return {"object": {"sha": HEAD}}
        if method == "GET" and "/git/commits/" in path:
            return {"tree": {"sha": "b" * 40}}
        if method == "POST" and path.endswith("/git/blobs"):
            return {"sha": "c" * 40}
        if method == "POST" and path.endswith("/git/trees"):
            self.tree_entries = payload["tree"]
            return {"sha": "d" * 40}
        if method == "POST" and path.endswith("/git/commits"):
            return {"sha": self.commit_sha}
        if method == "PATCH" and "/git/refs/" in path:
            return {"object": {"sha": self.commit_sha}}
        raise AssertionError((method, path, payload))


class AtomicEmploymentTests(unittest.TestCase):
    def make_snapshot(self):
        files, versions = fixtures()
        return DomainSnapshot(HEAD, files, versions)

    def test_hire_proposal_updates_all_four_registers_without_mutating_snapshot(self):
        snapshot = self.make_snapshot()
        before = dict(snapshot.files)
        proposal = create_hire_proposal(snapshot.files, hire_input())

        self.assertEqual(set(proposal), {APP_PATH, SOCIETY_REGISTRY_PATH, HR_PATH, POSITIONS_PATH})
        self.assertEqual(dict(snapshot.files), before)

        complete = dict(snapshot.files)
        complete.update(proposal)
        validate_application_registries(complete, allow_hired=True)
        validate_hired_employment_consistency(complete)

        application = next(csv.DictReader(io.StringIO(proposal[APP_PATH])))
        agents = list(csv.DictReader(io.StringIO(proposal[SOCIETY_REGISTRY_PATH])))
        applicant = next(row for row in agents if row["agent_id"] == "AGENT-0001")
        employees = list(csv.DictReader(io.StringIO(proposal[HR_PATH])))
        hired_employee = next(row for row in employees if row["employee_id"] == "AGENT-0001")
        positions = list(csv.DictReader(io.StringIO(proposal[POSITIONS_PATH])))

        self.assertEqual(application["status"], "HIRED")
        self.assertEqual(applicant["employment_status"], "accepted_pending_start")
        self.assertEqual(applicant["current_organization_id"], "")
        self.assertEqual(applicant["pending_organization_id"], ORG)
        self.assertEqual(applicant["runtime_status"], "not_verified")
        self.assertEqual(hired_employee["employment_status"], "accepted_pending_start")
        self.assertEqual(hired_employee["manager_id"], "MANAGER-1")
        self.assertEqual(positions[0]["occupancy_status"], "obsadzone_wstepnie:AGENT-0001")

    def test_hire_on_start_date_marks_active_without_starting_agent_runtime(self):
        snapshot = self.make_snapshot()
        proposal = create_hire_proposal(
            snapshot.files,
            hire_input(start_date="2026-12-28"),
        )
        complete = dict(snapshot.files)
        complete.update(proposal)
        validate_hired_employment_consistency(complete)
        applicant = next(
            row for row in csv.DictReader(io.StringIO(proposal[SOCIETY_REGISTRY_PATH]))
            if row["agent_id"] == "AGENT-0001"
        )
        hired_employee = next(
            row for row in csv.DictReader(io.StringIO(proposal[HR_PATH]))
            if row["employee_id"] == "AGENT-0001"
        )
        position = next(csv.DictReader(io.StringIO(proposal[POSITIONS_PATH])))
        self.assertEqual(applicant["employment_status"], "active_working_assignment")
        self.assertEqual(applicant["current_organization_id"], ORG)
        self.assertEqual(applicant["pending_organization_id"], "")
        self.assertEqual(applicant["runtime_status"], "not_verified")
        self.assertEqual(hired_employee["employment_status"], "active_working_assignment")
        self.assertEqual(position["occupancy_status"], "occupied:AGENT-0001")

    def make_pending_hire_snapshot(self):
        original = self.make_snapshot()
        proposed = create_hire_proposal(original.files, hire_input())
        files = dict(original.files)
        files.update(proposed)
        versions = {
            "agent:AGENT-0001": "4" * 64,
            f"employee:{ORG}:AGENT-0001": "5" * 64,
            f"position:{ORG}:POS-0001": "6" * 64,
        }
        return DomainSnapshot(HEAD, files, versions)

    def test_confirm_employment_start_updates_three_registers_without_starting_runtime(self):
        snapshot = self.make_pending_hire_snapshot()
        item = StartEmploymentInput(
            agent_id="AGENT-0001",
            organization_id=ORG,
            effective_date="2026-12-29",
            confirmed_by="MANAGER-1",
            confirmation_reference="START-DEC-0001",
        )
        proposal = create_employment_start_proposal(snapshot.files, item)
        self.assertEqual(set(proposal), {SOCIETY_REGISTRY_PATH, HR_PATH, POSITIONS_PATH})

        complete = dict(snapshot.files)
        complete.update(proposal)
        validate_hired_employment_consistency(complete)

        agent = next(
            row for row in csv.DictReader(io.StringIO(proposal[SOCIETY_REGISTRY_PATH]))
            if row["agent_id"] == "AGENT-0001"
        )
        employee = next(
            row for row in csv.DictReader(io.StringIO(proposal[HR_PATH]))
            if row["employee_id"] == "AGENT-0001"
        )
        position = next(csv.DictReader(io.StringIO(proposal[POSITIONS_PATH])))

        self.assertEqual(agent["employment_status"], "active_working_assignment")
        self.assertEqual(agent["current_organization_id"], ORG)
        self.assertEqual(agent["pending_organization_id"], "")
        self.assertEqual(agent["runtime_status"], "not_verified")
        self.assertEqual(employee["verification_status"], "employment_confirmed")
        self.assertIn("start_confirmation_reference=START-DEC-0001", employee["notes"])
        self.assertEqual(position["occupancy_status"], "occupied:AGENT-0001")

    def test_confirm_start_is_rejected_before_planned_start_date(self):
        snapshot = self.make_pending_hire_snapshot()
        item = StartEmploymentInput(
            agent_id="AGENT-0001",
            organization_id=ORG,
            effective_date="2026-12-28",
            confirmed_by="MANAGER-1",
            confirmation_reference="START-TOO-EARLY",
        )
        with self.assertRaises(EmploymentCommandError):
            create_employment_start_proposal(snapshot.files, item)

    def test_start_confirmation_command_and_service_are_authorized_and_gated(self):
        snapshot = self.make_pending_hire_snapshot()
        authenticator = ActorAuthenticator("atomic-employment-test-secret-over-32-bytes")
        actor = authenticator.authenticate("MANAGER-1", ORG)
        item = StartEmploymentInput(
            agent_id="AGENT-0001",
            organization_id=ORG,
            effective_date="2026-12-29",
            confirmed_by="MANAGER-1",
            confirmation_reference="START-DEC-0002",
        )
        command, proposal = build_employment_start_command(
            snapshot, item, actor,
            operation_id="OP-START-0001",
            reason="Manager confirmed the employee's first working day.",
        )
        self.assertEqual(command.command_type.value, "CONFIRM_EMPLOYMENT_START")
        self.assertEqual(len(DomainWritePlanner().build_plan(command, snapshot, proposal).changes), 3)

        service = DomainWriteService(
            planner=DomainWritePlanner(),
            authorization=AuthorizationPolicy({
                (ORG, "employment_start_confirm"): frozenset({"MANAGER-1"}),
            }, authenticator),
            adapter=GitHubDataAdapter(FakeTransport(), "Jadwigowka/AI_corpo", "main"),
        )
        prepared = service.prepare(actor, command, snapshot, proposal)
        self.assertEqual(prepared.command_type.value, "CONFIRM_EMPLOYMENT_START")
        with self.assertRaises(DomainWritesDisabled):
            service.execute(
                actor, command, snapshot, proposal,
                timestamp="2026-12-29T08:00:00Z",
            )

    def test_start_confirmation_adapter_commits_three_registers_with_audit(self):
        snapshot = self.make_pending_hire_snapshot()
        authenticator = ActorAuthenticator("atomic-employment-test-secret-over-32-bytes")
        actor = authenticator.authenticate("MANAGER-1", ORG)
        item = StartEmploymentInput(
            agent_id="AGENT-0001",
            organization_id=ORG,
            effective_date="2026-12-29",
            confirmed_by="MANAGER-1",
            confirmation_reference="START-DEC-0003",
        )
        command, proposal = build_employment_start_command(
            snapshot, item, actor,
            operation_id="OP-START-0002",
            reason="Test one-commit start confirmation.",
        )
        plan = DomainWritePlanner().build_plan(command, snapshot, proposal)
        transport = FakeTransport()
        result = GitHubDataAdapter(
            transport, "Jadwigowka/AI_corpo", "main"
        ).commit(plan, operation_ledger='{"operation_id":"x"}\n', audit_log='{"event":"start"}\n')
        self.assertEqual(
            {entry["path"] for entry in transport.tree_entries},
            {SOCIETY_REGISTRY_PATH, HR_PATH, POSITIONS_PATH,
             "audit/DOMAIN_OPERATIONS.jsonl", "audit/DOMAIN_EVENTS.jsonl"},
        )
        self.assertEqual(result.commit_sha, transport.commit_sha)

    def test_hire_requires_accepted_pending_hr_application(self):
        files, _ = fixtures()
        rows = list(csv.DictReader(io.StringIO(files[APP_PATH])))
        rows[0]["status"] = "OFFERED"
        files[APP_PATH] = write_csv(APPLICATION_FIELDS, rows)
        with self.assertRaises(EmploymentCommandError):
            create_hire_proposal(files, hire_input())

    def test_hire_rejects_expired_offer(self):
        files, _ = fixtures()
        with self.assertRaises(EmploymentCommandError):
            create_hire_proposal(files, hire_input(approved_at="2026-12-31"))

    def test_hire_rejects_non_unemployed_applicant(self):
        files, _ = fixtures()
        rows = list(csv.DictReader(io.StringIO(files[SOCIETY_REGISTRY_PATH])))
        rows[1]["employment_status"] = "active_working_assignment"
        rows[1]["current_organization_id"] = ORG
        files[SOCIETY_REGISTRY_PATH] = write_csv(SOCIETY_FIELDS, rows)
        with self.assertRaises(EmploymentCommandError):
            create_hire_proposal(files, hire_input())

    def test_hire_rejects_occupied_or_multi_seat_position(self):
        for field, value in (("occupancy_status", "occupied:OTHER"), ("quantity", "2")):
            files, _ = fixtures()
            rows = list(csv.DictReader(io.StringIO(files[POSITIONS_PATH])))
            rows[0][field] = value
            files[POSITIONS_PATH] = write_csv(HR_POSITION_FIELDS, rows)
            with self.subTest(field=field), self.assertRaises(EmploymentCommandError):
                create_hire_proposal(files, hire_input())

    def test_hire_rejects_unverified_manager_and_inactive_organization(self):
        files, _ = fixtures()
        rows = list(csv.DictReader(io.StringIO(files[HR_PATH])))
        rows[0]["employment_status"] = "accepted_pending_start"
        files[HR_PATH] = write_csv(HR_EMPLOYEE_FIELDS, rows)
        with self.assertRaises(EmploymentCommandError):
            create_hire_proposal(files, hire_input())

        files, _ = fixtures()
        rows = list(csv.DictReader(io.StringIO(files[ORGANIZATIONS_REGISTRY_PATH])))
        rows[0]["status"] = "INACTIVE"
        files[ORGANIZATIONS_REGISTRY_PATH] = write_csv(ORGANIZATION_FIELDS, rows)
        with self.assertRaises(EmploymentCommandError):
            create_hire_proposal(files, hire_input())

    def test_command_is_bound_to_snapshot_versions_and_authenticated_actor(self):
        snapshot = self.make_snapshot()
        authenticator = ActorAuthenticator("atomic-employment-test-secret-over-32-bytes")
        actor = authenticator.authenticate("MANAGER-1", ORG)
        command, proposal = build_hire_command(
            snapshot,
            hire_input(),
            actor,
            operation_id="OP-HIRE-0001",
            reason="Approved offer and verified vacancy.",
        )
        self.assertEqual(command.command_type.value, "HIRE_AGENT")
        self.assertEqual(command.expected_head_sha, HEAD)
        self.assertEqual(set(proposal), {APP_PATH, SOCIETY_REGISTRY_PATH, HR_PATH, POSITIONS_PATH})

    def test_planner_requires_exact_four_register_changes(self):
        snapshot = self.make_snapshot()
        actor = ActorAuthenticator("atomic-employment-test-secret-over-32-bytes").authenticate("MANAGER-1", ORG)
        command, proposal = build_hire_command(
            snapshot, hire_input(), actor,
            operation_id="OP-HIRE-0002",
            reason="Test exact path allowlist.",
        )
        plan = DomainWritePlanner().build_plan(command, snapshot, proposal)
        self.assertEqual(len(plan.changes), 4)
        with self.assertRaises(ValueError):
            DomainWritePlanner().build_plan(command, snapshot, {APP_PATH: proposal[APP_PATH]})

    def test_service_rejects_forged_hire_payload_with_inconsistent_hr(self):
        snapshot = self.make_snapshot()
        authenticator = ActorAuthenticator("atomic-employment-test-secret-over-32-bytes")
        actor = authenticator.authenticate("MANAGER-1", ORG)
        command, proposal = build_hire_command(
            snapshot, hire_input(), actor,
            operation_id="OP-HIRE-0101",
            reason="Test forged inconsistent payload.",
        )
        employees = list(csv.DictReader(io.StringIO(proposal[HR_PATH])))
        hired = next(row for row in employees if row["employee_id"] == "AGENT-0001")
        hired["employment_status"] = "active_working_assignment"
        proposal[HR_PATH] = write_csv(HR_EMPLOYEE_FIELDS, employees)
        service = DomainWriteService(
            planner=DomainWritePlanner(),
            authorization=AuthorizationPolicy({
                (ORG, "employment_admin"): frozenset({"MANAGER-1"}),
            }, authenticator),
            adapter=GitHubDataAdapter(FakeTransport(), "Jadwigowka/AI_corpo", "main"),
        )
        with self.assertRaises(ValueError):
            service.prepare(actor, command, snapshot, proposal)

    def test_non_hire_command_cannot_create_hired_application(self):
        snapshot = self.make_snapshot()
        authenticator = ActorAuthenticator("atomic-employment-test-secret-over-32-bytes")
        actor = authenticator.authenticate("MANAGER-1", ORG)
        policy = AuthorizationPolicy({
            (ORG, "recruitment_decide"): frozenset({"MANAGER-1"}),
        }, authenticator)
        applications = list(csv.DictReader(io.StringIO(snapshot.files[APP_PATH])))
        applications[0]["status"] = "HIRED"
        proposed = {APP_PATH: write_csv(APPLICATION_FIELDS, applications)}
        command = DomainCommand(
            operation_id="OP-HIRE-0102",
            command_type=DomainCommandType.UPDATE_APPLICATION_STATUS,
            actor_id=actor.actor_id,
            actor_organization=actor.organization_id,
            reason="Attempted direct HIRED status change.",
            expected_head_sha=snapshot.commit_sha,
            expected_record_versions={"application:APP-0001": snapshot.record_versions["application:APP-0001"]},
        )
        service = DomainWriteService(
            planner=DomainWritePlanner(),
            authorization=policy,
            adapter=GitHubDataAdapter(FakeTransport(), "Jadwigowka/AI_corpo", "main"),
        )
        with self.assertRaises(ValueError):
            service.prepare(actor, command, snapshot, proposed)

    def test_domain_service_keeps_hire_writes_disabled(self):
        snapshot = self.make_snapshot()
        authenticator = ActorAuthenticator("atomic-employment-test-secret-over-32-bytes")
        actor = authenticator.authenticate("MANAGER-1", ORG)
        command, proposal = build_hire_command(
            snapshot, hire_input(), actor,
            operation_id="OP-HIRE-0003",
            reason="Test disabled-by-default gate.",
        )
        policy = AuthorizationPolicy({
            (ORG, "employment_admin"): frozenset({"MANAGER-1"}),
        }, authenticator)
        transport = FakeTransport()
        service = DomainWriteService(
            planner=DomainWritePlanner(),
            authorization=policy,
            adapter=GitHubDataAdapter(transport, "Jadwigowka/AI_corpo", "main"),
        )
        prepared = service.prepare(actor, command, snapshot, proposal)
        self.assertEqual(prepared.command_type.value, "HIRE_AGENT")
        with self.assertRaises(DomainWritesDisabled):
            service.execute(
                actor, command, snapshot, proposal,
                timestamp="2026-12-28T12:00:00Z",
            )
        self.assertEqual(transport.calls, [])

    def test_adapter_writes_four_registers_and_audit_in_one_commit_tree(self):
        snapshot = self.make_snapshot()
        actor = ActorAuthenticator("atomic-employment-test-secret-over-32-bytes").authenticate("MANAGER-1", ORG)
        command, proposal = build_hire_command(
            snapshot, hire_input(), actor,
            operation_id="OP-HIRE-0004",
            reason="Test single commit.",
        )
        plan = DomainWritePlanner().build_plan(command, snapshot, proposal)
        transport = FakeTransport()
        result = GitHubDataAdapter(
            transport, "Jadwigowka/AI_corpo", "main"
        ).commit(plan, operation_ledger='{"operation_id":"x"}\n', audit_log='{"event":"hire"}\n')

        written = {entry["path"] for entry in transport.tree_entries}
        self.assertEqual(
            written,
            {APP_PATH, SOCIETY_REGISTRY_PATH, HR_PATH, POSITIONS_PATH,
             "audit/DOMAIN_OPERATIONS.jsonl", "audit/DOMAIN_EVENTS.jsonl"},
        )
        self.assertEqual(result.commit_sha, transport.commit_sha)
        patch = next(call for call in transport.calls if call[0] == "PATCH")
        self.assertIs(patch[2]["force"], False)


if __name__ == "__main__":
    unittest.main()



class SnapshotTransport:
    def __init__(self, path_contents):
        self.blobs = {}
        entries = []
        for index, (path, text) in enumerate(path_contents.items(), start=1):
            sha = f"{index:040x}"
            self.blobs[sha] = base64.b64encode(text.encode("utf-8")).decode("ascii")
            entries.append({"path": path, "type": "blob", "sha": sha})
        self.entries = entries

    def request(self, method, path, payload=None):
        if method == "GET" and "/git/ref/" in path:
            return {"object": {"sha": HEAD}}
        if method == "GET" and "/git/commits/" in path:
            return {"tree": {"sha": "b" * 40}}
        if method == "GET" and "/git/trees/" in path:
            return {"truncated": False, "tree": self.entries}
        if method == "GET" and "/git/blobs/" in path:
            sha = path.rsplit("/", 1)[-1]
            return {"content": self.blobs[sha]}
        raise AssertionError((method, path, payload))


class SnapshotReaderTests(unittest.TestCase):
    def test_reads_society_and_all_corporation_hr_registers(self):
        org_fields = ORGANIZATION_FIELDS
        org_rows = [
            {
                "organization_id": org_id,
                "name": org_id,
                "type": "CORPORATION",
                "status": "EXISTING" if org_id == ORG else "INACTIVE",
                "industry": "test",
                "profile_path": "profile.md",
                "agents_enabled": "false",
                "financial_operations_enabled": "false",
            }
            for org_id in (ORG, "CORP-001", "CORP-002")
        ]
        role_position_fields = ("role_id", "title", "department", "manager_role", "status", "notes")
        position_rows = [
            {
                "role_id": "CEO", "title": "Chief Executive Officer",
                "department": "Executive", "manager_role": "Board",
                "status": "vacant", "notes": "",
            }
        ]
        path_contents = {
            APP_PATH: write_csv(APPLICATION_FIELDS, []),
            OPEN_PATH: write_csv(OPENING_FIELDS, []),
            SOCIETY_REGISTRY_PATH: write_csv(SOCIETY_FIELDS, [
                society_row("AGENT-0001", "", "unemployed")
            ]),
            ORGANIZATIONS_REGISTRY_PATH: write_csv(org_fields, org_rows),
            "economy/ledger/ACCOUNTS.csv": "account_id,owner_type,owner_id,currency,account_type,normal_side,status,closed_at\\n",
            "economy/ledger/TRANSACTIONS.csv": "transaction_id,operation_id,actor_id,timestamp,transaction_type,status,reference,description,reverses_transaction_id\\n",
            "economy/ledger/JOURNAL.csv": "entry_id,transaction_id,account_id,side,amount_minor\\n",
            HR_PATH: write_csv(HR_EMPLOYEE_FIELDS, []),
            POSITIONS_PATH: write_csv(HR_POSITION_FIELDS, []),
            f"organizations/corporations/CORP-001/HR/pracownicy.csv": write_csv(HR_EMPLOYEE_FIELDS, []),
            f"organizations/corporations/CORP-001/HR/stanowiska.csv": write_csv(role_position_fields, position_rows),
            f"organizations/corporations/CORP-002/HR/pracownicy.csv": write_csv(HR_EMPLOYEE_FIELDS, []),
            f"organizations/corporations/CORP-002/HR/stanowiska.csv": write_csv(role_position_fields, position_rows),
        }
        reader = GitHubSnapshotReader(
            SnapshotTransport(path_contents), "Jadwigowka/AI_corpo", "main"
        )
        snapshot = reader.read_snapshot()

        self.assertIn(f"organizations/corporations/CORP-001/HR/pracownicy.csv", snapshot.files)
        self.assertIn(f"organizations/corporations/CORP-002/HR/stanowiska.csv", snapshot.files)
        self.assertIn("agent:AGENT-0001", snapshot.record_versions)
        self.assertIn("position:CORP-001:CEO", snapshot.record_versions)
        self.assertEqual(snapshot.files["audit/DOMAIN_EVENTS.jsonl"], "")
