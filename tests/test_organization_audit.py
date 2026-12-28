import csv
import tempfile
import unittest
from pathlib import Path

from agent_manager_v2.organization_audit import audit_society_and_organizations


class SocietyOrganizationAuditTests(unittest.TestCase):
    def make_root(self, root):
        org = root / "organizations/corporations/ORG-001"
        (org / "HR").mkdir(parents=True)
        (org / "PROFILE.md").write_text("# Test organization", encoding="utf-8")
        with (org / "HR/pracownicy.csv").open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=["employee_id", "role", "department", "manager_id", "employment_status", "verification_status"])
            writer.writeheader()
            writer.writerow({"employee_id": "EMP-001", "role": "Engineer", "department": "Technical", "manager_id": "Board", "employment_status": "active_working_assignment", "verification_status": "verified"})
        with (org / "HR/stanowiska.csv").open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=["position_id", "department", "role", "quantity", "occupancy_status", "verification_status"])
            writer.writeheader()
            writer.writerow({"position_id": "POS-001", "department": "Technical", "role": "Engineer", "quantity": "1", "occupancy_status": "occupied:EMP-001", "verification_status": "verified"})
        agents = [{"agent_id": "AGENT-001", "hr_employee_id": "EMP-001", "social_status": "resident", "employment_status": "active_working_assignment", "current_organization_id": "ORG-001", "pending_organization_id": "", "current_department": "Technical", "current_role": "Engineer", "manager_id": "", "runtime_status": "not_verified", "memory_path": "personal_memory/AGENT-001/"}]
        organizations = {"ORG-001": {"organization_id": "ORG-001", "name": "Test organization", "type": "CORPORATION", "status": "EXISTING", "profile_path": "organizations/corporations/ORG-001/PROFILE.md", "agents_enabled": "false", "financial_operations_enabled": "false"}}
        hr_records = {"EMP-001": {"employee_id": "EMP-001", "role": "Engineer", "department": "Technical", "manager_id": "Board", "employment_status": "active_working_assignment", "verification_status": "verified", "_organization_id": "ORG-001"}}
        return agents, organizations, hr_records

    def audit(self, root, data):
        return audit_society_and_organizations(root, *data)

    def test_valid_records_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); data = self.make_root(root); result = self.audit(root, data)
            self.assertEqual(result.errors, [])
            self.assertEqual(result.position_count, 1)
            self.assertEqual(result.counts["linked_hr_agents"], 1)

    def test_society_hr_status_mismatch_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); data = self.make_root(root); data[0][0]["employment_status"] = "accepted_pending_start"
            result = self.audit(root, data)
            self.assertTrue(any("statuses do not match" in x for x in result.errors))

    def test_society_hr_organization_mismatch_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); data = self.make_root(root); data[0][0]["current_organization_id"] = "OTHER-ORG"
            result = self.audit(root, data)
            self.assertTrue(any("does not match HR organization" in x for x in result.errors))

    def test_missing_hr_to_society_link_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); data = self.make_root(root); data[0].clear()
            result = self.audit(root, data)
            self.assertTrue(any("exactly one Society agent" in x for x in result.errors))

    def test_unknown_manager_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); data = self.make_root(root)
            path = root / "organizations/corporations/ORG-001/HR/pracownicy.csv"
            path.write_text(path.read_text(encoding="utf-8").replace(",Board,", ",MISSING,"), encoding="utf-8")
            result = self.audit(root, data)
            self.assertTrue(any("unknown manager" in x for x in result.errors))

    def test_manager_cycle_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); data = self.make_root(root)
            path = root / "organizations/corporations/ORG-001/HR/pracownicy.csv"
            path.write_text(
                "employee_id,role,department,manager_id,employment_status,verification_status\n"
                "EMP-001,Engineer,Technical,EMP-002,active_working_assignment,verified\n"
                "EMP-002,Manager,Technical,EMP-001,active_working_assignment,verified\n",
                encoding="utf-8",
            )
            data[2]["EMP-002"] = {"employee_id": "EMP-002", "role": "Manager", "department": "Technical", "manager_id": "EMP-001", "employment_status": "active_working_assignment", "verification_status": "verified", "_organization_id": "ORG-001"}
            data[2]["EMP-001"]["manager_id"] = "EMP-002"
            result = self.audit(root, data)
            self.assertTrue(any("manager cycle detected" in x for x in result.errors))

    def test_unknown_position_occupant_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); data = self.make_root(root)
            path = root / "organizations/corporations/ORG-001/HR/stanowiska.csv"
            path.write_text(path.read_text(encoding="utf-8").replace("occupied:EMP-001", "occupied:MISSING"), encoding="utf-8")
            result = self.audit(root, data)
            self.assertTrue(any("unknown occupant" in x for x in result.errors))

    def test_unsafe_profile_path_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); data = self.make_root(root); data[1]["ORG-001"]["profile_path"] = "../outside.md"
            result = self.audit(root, data)
            self.assertTrue(any("profile_path is unsafe" in x for x in result.errors))

    def test_unsafe_organization_id_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); data = self.make_root(root)
            data[1]["../../OUTSIDE"] = data[1].pop("ORG-001")
            result = self.audit(root, data)
            self.assertTrue(any("unsafe organization ID" in x for x in result.errors))

    def test_unregistered_hr_organization_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); data = self.make_root(root); data[2]["EMP-001"]["_organization_id"] = "MISSING-ORG"
            result = self.audit(root, data)
            self.assertTrue(any("unregistered organization" in x for x in result.errors))

    def test_provisional_occupant_is_warning_not_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); data = self.make_root(root)
            path = root / "organizations/corporations/ORG-001/HR/pracownicy.csv"
            path.write_text(
                "employee_id,role,department,manager_id,employment_status,verification_status\n"
                "EMP-001,Engineer,Technical,Board,accepted_pending_start,accepted\n",
                encoding="utf-8",
            )
            data[2]["EMP-001"]["employment_status"] = "accepted_pending_start"
            data[0][0]["employment_status"] = "accepted_pending_start"
            data[0][0]["current_organization_id"] = ""
            data[0][0]["pending_organization_id"] = "ORG-001"
            result = self.audit(root, data)
            self.assertTrue(any("provisional occupant" in x for x in result.warnings))


if __name__ == "__main__":
    unittest.main()
