from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from datetime import date
from typing import Mapping

from .authorization import AuthenticatedActor
from .domain_validation import (
    APPLICATION_FIELDS,
    OPENING_FIELDS,
    ORGANIZATIONS_REGISTRY_PATH,
    SOCIETY_REGISTRY_PATH,
    validate_application_registries,
)
from .employment_validation import (
    HR_EMPLOYEE_FIELDS,
    HR_POSITION_FIELDS,
    ORGANIZATION_FIELDS,
    SOCIETY_FIELDS,
    validate_hired_employment_consistency,
)
from .write_api import DomainCommand, DomainCommandType, DomainSnapshot


class EmploymentCommandError(ValueError):
    pass


_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{2,95}$")
_ORG_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{1,63}$")


@dataclass(frozen=True, slots=True)
class HireInput:
    application_id: str
    organization_id: str
    start_date: str
    approved_at: str
    approved_by: str
    approval_reference: str
    manager_id: str
    notes: str = ""


def _read_csv(path: str, content: str, fields: tuple[str, ...]) -> list[dict[str, str]]:
    reader = csv.DictReader(io.StringIO(content, newline=""))
    if tuple(reader.fieldnames or ()) != fields:
        raise EmploymentCommandError(f"{path}: CSV header does not match canonical schema.")
    rows = []
    for line_number, row in enumerate(reader, start=2):
        if None in row:
            raise EmploymentCommandError(f"{path}:{line_number}: unexpected extra CSV fields.")
        rows.append({key: value or "" for key, value in row.items()})
    return rows


def _write_csv(rows: list[dict[str, str]], fields: tuple[str, ...]) -> str:
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=fields, lineterminator="\n", extrasaction="raise")
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue()


def _required_date(value: str, label: str) -> date:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise EmploymentCommandError(f"{label} must use YYYY-MM-DD format.") from exc


def create_hire_proposal(files: Mapping[str, str], item: HireInput) -> dict[str, str]:
    """Build four coordinated CSV replacements. This function never writes to disk or GitHub."""
    if not _ORG_ID.fullmatch(item.organization_id):
        raise EmploymentCommandError("A valid organization_id is required.")
    if not _ID.fullmatch(item.application_id):
        raise EmploymentCommandError("A valid application_id is required.")
    if not item.approved_by.strip() or not item.approval_reference.strip():
        raise EmploymentCommandError("Hire approval requires an approver and a reference.")
    if not item.manager_id.strip():
        raise EmploymentCommandError("A direct manager or the BOARD root must be selected.")
    approval_date = _required_date(item.approved_at, "approved_at")
    start_date = _required_date(item.start_date, "start_date")
    if start_date < approval_date:
        raise EmploymentCommandError("Employment start_date cannot precede the approval date.")

    employees_path = f"organizations/corporations/{item.organization_id}/HR/pracownicy.csv"
    positions_path = f"organizations/corporations/{item.organization_id}/HR/stanowiska.csv"
    required_paths = (
        "society/applications/APPLICATIONS.csv",
        "society/applications/RECRUITMENT_OPENINGS.csv",
        SOCIETY_REGISTRY_PATH,
        ORGANIZATIONS_REGISTRY_PATH,
        employees_path,
        positions_path,
    )
    missing = [path for path in required_paths if path not in files]
    if missing:
        raise EmploymentCommandError("Snapshot is missing required files: " + ", ".join(missing))

    validate_application_registries(files)
    applications = _read_csv(
        "society/applications/APPLICATIONS.csv",
        files["society/applications/APPLICATIONS.csv"],
        APPLICATION_FIELDS,
    )
    openings = _read_csv(
        "society/applications/RECRUITMENT_OPENINGS.csv",
        files["society/applications/RECRUITMENT_OPENINGS.csv"],
        OPENING_FIELDS,
    )
    agents = _read_csv(SOCIETY_REGISTRY_PATH, files[SOCIETY_REGISTRY_PATH], SOCIETY_FIELDS)
    organizations = _read_csv(
        ORGANIZATIONS_REGISTRY_PATH, files[ORGANIZATIONS_REGISTRY_PATH], ORGANIZATION_FIELDS
    )
    employees = _read_csv(employees_path, files[employees_path], HR_EMPLOYEE_FIELDS)
    positions = _read_csv(positions_path, files[positions_path], HR_POSITION_FIELDS)

    application = next(
        (row for row in applications if row["application_id"] == item.application_id),
        None,
    )
    if application is None:
        raise EmploymentCommandError("Application does not exist.")
    if application["status"] != "ACCEPTED_PENDING_HR":
        raise EmploymentCommandError("Only an accepted offer awaiting HR may be hired.")
    if application["organization_id"] != item.organization_id:
        raise EmploymentCommandError("Hire organization does not match the application.")
    if not application["offer_reference"].strip() or not application["expires_at"].strip():
        raise EmploymentCommandError("Accepted application must retain an offer reference and expiry date.")
    if _required_date(application["expires_at"], "offer expires_at") < approval_date:
        raise EmploymentCommandError("The accepted offer expired before this hire approval.")
    opening = next(
        (row for row in openings if row["opening_id"] == application["opening_id"]),
        None,
    )
    if opening is None:
        raise EmploymentCommandError("The application recruitment opening is missing.")
    if (
        opening["organization_id"] != item.organization_id
        or opening["position_id"] != application["position_id"]
    ):
        raise EmploymentCommandError("Application and recruitment opening do not match.")

    organization = next(
        (row for row in organizations if row["organization_id"] == item.organization_id),
        None,
    )
    if organization is None or organization["type"] != "CORPORATION":
        raise EmploymentCommandError("Target organization must be a registered corporation.")
    if organization["status"] not in {"EXISTING", "ACTIVE"}:
        raise EmploymentCommandError("Cannot hire into an inactive, suspended or archived corporation.")

    agent = next((row for row in agents if row["agent_id"] == application["agent_id"]), None)
    if agent is None:
        raise EmploymentCommandError("Applicant does not exist in the Society registry.")
    if agent["social_status"] != "resident" or agent["employment_status"] != "unemployed":
        raise EmploymentCommandError("Only an unemployed resident can be hired through this workflow.")
    if agent["current_organization_id"] or agent["pending_organization_id"]:
        raise EmploymentCommandError("Applicant already has a current or pending organization.")
    employee_id = agent["hr_employee_id"].strip() or agent["agent_id"]
    if any(row["employee_id"] == employee_id for row in employees):
        raise EmploymentCommandError("This HR employee ID already exists in the target corporation.")
    for path, content in files.items():
        if path.startswith("organizations/corporations/") and path.endswith("/HR/pracownicy.csv"):
            org_rows = _read_csv(path, content, HR_EMPLOYEE_FIELDS)
            if path != employees_path and any(row["employee_id"] == employee_id for row in org_rows):
                raise EmploymentCommandError("This HR employee ID already exists in another corporation.")

    matches = [row for row in positions if row["position_id"] == application["position_id"]]
    if len(matches) != 1:
        raise EmploymentCommandError("The requested position must exist exactly once.")
    position = matches[0]
    if position["occupancy_status"].lower() != "vacant":
        raise EmploymentCommandError("The position is not marked as vacant.")
    try:
        quantity = int(position["quantity"])
    except (TypeError, ValueError) as exc:
        raise EmploymentCommandError("Position quantity must be a positive integer.") from exc
    if quantity != 1:
        raise EmploymentCommandError("Atomic hire currently requires a single-seat position record.")
    if (
        position["role"] != application["position_title_snapshot"]
        or opening["position_title_snapshot"] != position["role"]
        or position["department"] == ""
    ):
        raise EmploymentCommandError("Application, opening and HR position details do not match.")

    managers = {row["employee_id"]: row for row in employees}
    if item.manager_id != "BOARD":
        manager = managers.get(item.manager_id)
        if manager is None:
            raise EmploymentCommandError("Selected manager does not exist in the target corporation HR register.")
        if manager["employment_status"] not in {
            "active_working_assignment",
            "role_recorded_launch_unverified",
        }:
            raise EmploymentCommandError("Selected manager does not have an active or verified role assignment.")
    if item.manager_id == employee_id:
        raise EmploymentCommandError("An employee cannot be their own manager.")

    has_started = start_date <= approval_date
    employment_status = (
        "active_working_assignment" if has_started else "accepted_pending_start"
    )
    verification_status = (
        "employment_confirmed" if has_started else "employment_pending_start"
    )
    new_employee = {field: "" for field in HR_EMPLOYEE_FIELDS}
    new_employee.update({
        "employee_id": employee_id,
        "role": position["role"],
        "department": position["department"],
        "manager_id": item.manager_id,
        "employment_status": employment_status,
        "start_date": item.start_date,
        "verification_status": verification_status,
        "source_reference": f"application:{item.application_id}; approval:{item.approval_reference}",
        "notes": item.notes.strip(),
    })
    employees.append(new_employee)

    agent.update({
        "hr_employee_id": employee_id,
        "employment_status": employment_status,
        "current_organization_id": item.organization_id if has_started else "",
        "pending_organization_id": "" if has_started else item.organization_id,
        "current_department": position["department"] if has_started else "",
        "current_role": position["role"] if has_started else "",
        "manager_id": item.manager_id if has_started else "",
        "source_reference": f"employment approval:{item.approval_reference}",
    })

    application["status"] = "HIRED"
    application["status_updated_at"] = item.approved_at
    application["decision_by"] = item.approved_by
    previous_note = application["decision_note"].strip()
    hire_note = f"Employment authorized; reference {item.approval_reference}."
    application["decision_note"] = (previous_note + " " + hire_note).strip()

    position["occupancy_status"] = (
        f"occupied:{employee_id}" if has_started else f"obsadzone_wstepnie:{employee_id}"
    )
    position["verification_status"] = verification_status
    position_note = position["notes"].strip()
    position["notes"] = (position_note + f" Hired employee: {employee_id}.").strip()

    proposed = {
        "society/applications/APPLICATIONS.csv": _write_csv(applications, APPLICATION_FIELDS),
        SOCIETY_REGISTRY_PATH: _write_csv(agents, SOCIETY_FIELDS),
        employees_path: _write_csv(employees, HR_EMPLOYEE_FIELDS),
        positions_path: _write_csv(positions, HR_POSITION_FIELDS),
    }
    complete = dict(files)
    complete.update(proposed)
    validate_application_registries(complete, allow_hired=True)
    validate_hired_employment_consistency(complete)
    return proposed


def build_hire_command(
    snapshot: DomainSnapshot,
    item: HireInput,
    actor: AuthenticatedActor,
    *,
    operation_id: str,
    reason: str,
) -> tuple[DomainCommand, dict[str, str]]:
    """Bind the hire proposal to snapshot versions and an authenticated organization."""
    if actor.organization_id != item.organization_id:
        raise EmploymentCommandError("Authenticated actor must belong to the hiring organization.")
    if actor.actor_id != item.approved_by:
        raise EmploymentCommandError("The hire approver must match the authenticated actor.")

    proposed = create_hire_proposal(snapshot.files, item)
    applications = _read_csv(
        "society/applications/APPLICATIONS.csv",
        snapshot.files["society/applications/APPLICATIONS.csv"],
        APPLICATION_FIELDS,
    )
    application = next(
        row for row in applications if row["application_id"] == item.application_id
    )
    agent_id = application["agent_id"]
    position_id = application["position_id"]
    expected_keys = (
        f"application:{item.application_id}",
        f"agent:{agent_id}",
        f"position:{item.organization_id}:{position_id}",
    )
    missing = [key for key in expected_keys if key not in snapshot.record_versions]
    if missing:
        raise EmploymentCommandError(
            "Snapshot is missing concurrency versions: " + ", ".join(missing)
        )

    command = DomainCommand(
        operation_id=operation_id,
        command_type=DomainCommandType.HIRE_AGENT,
        actor_id=actor.actor_id,
        actor_organization=actor.organization_id,
        reason=reason,
        expected_head_sha=snapshot.commit_sha,
        expected_record_versions={
            key: snapshot.record_versions[key] for key in expected_keys
        },
    )
    return command, proposed



@dataclass(frozen=True, slots=True)
class StartEmploymentInput:
    agent_id: str
    organization_id: str
    effective_date: str
    confirmed_by: str
    confirmation_reference: str
    notes: str = ""


def create_employment_start_proposal(
    files: Mapping[str, str],
    item: StartEmploymentInput,
) -> dict[str, str]:
    """Prepare a pending-start confirmation. It does not activate the agent runtime."""
    if not _ID.fullmatch(item.agent_id):
        raise EmploymentCommandError("A valid agent_id is required.")
    if not _ORG_ID.fullmatch(item.organization_id):
        raise EmploymentCommandError("A valid organization_id is required.")
    effective_date = _required_date(item.effective_date, "effective_date")
    if not item.confirmed_by.strip() or not item.confirmation_reference.strip():
        raise EmploymentCommandError("Start confirmation requires an approver and a reference.")

    employees_path = f"organizations/corporations/{item.organization_id}/HR/pracownicy.csv"
    positions_path = f"organizations/corporations/{item.organization_id}/HR/stanowiska.csv"
    required_paths = (
        SOCIETY_REGISTRY_PATH,
        ORGANIZATIONS_REGISTRY_PATH,
        employees_path,
        positions_path,
    )
    missing = [path for path in required_paths if path not in files]
    if missing:
        raise EmploymentCommandError("Snapshot is missing required files: " + ", ".join(missing))

    agents = _read_csv(SOCIETY_REGISTRY_PATH, files[SOCIETY_REGISTRY_PATH], SOCIETY_FIELDS)
    organizations = _read_csv(
        ORGANIZATIONS_REGISTRY_PATH,
        files[ORGANIZATIONS_REGISTRY_PATH],
        ORGANIZATION_FIELDS,
    )
    employees = _read_csv(employees_path, files[employees_path], HR_EMPLOYEE_FIELDS)
    positions = _read_csv(positions_path, files[positions_path], HR_POSITION_FIELDS)

    agent = next((row for row in agents if row["agent_id"] == item.agent_id), None)
    if agent is None:
        raise EmploymentCommandError("Agent does not exist in Society.")
    if (
        agent["social_status"] != "resident"
        or agent["employment_status"] != "accepted_pending_start"
        or agent["current_organization_id"]
        or agent["pending_organization_id"] != item.organization_id
    ):
        raise EmploymentCommandError("Agent is not in the accepted-pending-start state for this organization.")
    employee_id = agent["hr_employee_id"].strip()
    if not employee_id:
        raise EmploymentCommandError("Society record has no HR employee link.")
    employee = next((row for row in employees if row["employee_id"] == employee_id), None)
    if employee is None:
        raise EmploymentCommandError("Linked HR employee does not exist.")
    if employee["employment_status"] != "accepted_pending_start":
        raise EmploymentCommandError("HR employee is not in accepted_pending_start state.")
    if employee["verification_status"] not in {"accepted", "employment_pending_start"}:
        raise EmploymentCommandError("HR employee lacks an accepted pending-start verification.")
    start_date = _required_date(employee["start_date"], "HR start_date")
    if start_date > effective_date:
        raise EmploymentCommandError("The scheduled start date has not arrived.")
    if any(
        marker in employee["notes"]
        for marker in ("start_confirmed_on=", "start_confirmation_reference=", "start_confirmed_by=")
    ):
        raise EmploymentCommandError("This HR employee already contains start-confirmation metadata.")

    organization = next(
        (row for row in organizations if row["organization_id"] == item.organization_id),
        None,
    )
    if organization is None or organization["type"] != "CORPORATION" or organization["status"] not in {"EXISTING", "ACTIVE"}:
        raise EmploymentCommandError("Target organization must be a registered operational corporation.")

    manager_id = employee["manager_id"]
    if not manager_id or manager_id == employee_id:
        raise EmploymentCommandError("A valid manager must already be assigned before start confirmation.")
    if manager_id != "BOARD":
        manager = next((row for row in employees if row["employee_id"] == manager_id), None)
        if manager is None or manager["employment_status"] not in {
            "active_working_assignment", "role_recorded_launch_unverified"
        }:
            raise EmploymentCommandError("Assigned manager does not have an active HR assignment.")

    matching_positions = [
        row for row in positions
        if row["role"] == employee["role"] and row["department"] == employee["department"]
        and row["occupancy_status"] == f"obsadzone_wstepnie:{employee_id}"
    ]
    if len(matching_positions) != 1:
        raise EmploymentCommandError("A single provisional position matching this employee must exist.")
    position = matching_positions[0]
    if position["verification_status"] not in {"do_potwierdzenia", "employment_pending_start"}:
        raise EmploymentCommandError("Position does not have a recognized pending-start verification state.")

    employee["employment_status"] = "active_working_assignment"
    employee["verification_status"] = "employment_confirmed"
    confirmation_markers = (
        f"start_confirmed_on={item.effective_date}",
        f"start_confirmation_reference={item.confirmation_reference.strip()}",
        f"start_confirmed_by={item.confirmed_by.strip()}",
    )
    employee["notes"] = ";".join(
        part for part in (employee["notes"].strip(), *confirmation_markers, item.notes.strip()) if part
    )

    agent.update({
        "employment_status": "active_working_assignment",
        "current_organization_id": item.organization_id,
        "pending_organization_id": "",
        "current_department": employee["department"],
        "current_role": employee["role"],
        "manager_id": employee["manager_id"],
        "source_reference": (
            agent["source_reference"].strip()
            + f"; employment start confirmed:{item.confirmation_reference.strip()}"
        ).strip("; "),
    })

    position["occupancy_status"] = f"occupied:{employee_id}"
    position["verification_status"] = "employment_confirmed"
    position["notes"] = (
        position["notes"].strip()
        + f" Start confirmed {item.effective_date}; reference {item.confirmation_reference.strip()}."
    ).strip()

    proposed = {
        SOCIETY_REGISTRY_PATH: _write_csv(agents, SOCIETY_FIELDS),
        employees_path: _write_csv(employees, HR_EMPLOYEE_FIELDS),
        positions_path: _write_csv(positions, HR_POSITION_FIELDS),
    }
    complete = dict(files)
    complete.update(proposed)
    validate_hired_employment_consistency(complete)
    return proposed


def build_employment_start_command(
    snapshot: DomainSnapshot,
    item: StartEmploymentInput,
    actor: AuthenticatedActor,
    *,
    operation_id: str,
    reason: str,
) -> tuple[DomainCommand, dict[str, str]]:
    """Bind the employment-start confirmation to one snapshot and actor."""
    if actor.organization_id != item.organization_id:
        raise EmploymentCommandError("Authenticated actor must belong to the employing organization.")
    if actor.actor_id != item.confirmed_by:
        raise EmploymentCommandError("Start approver must match the authenticated actor.")

    proposed = create_employment_start_proposal(snapshot.files, item)
    agent = next(
        row for row in _read_csv(
            SOCIETY_REGISTRY_PATH, snapshot.files[SOCIETY_REGISTRY_PATH], SOCIETY_FIELDS
        )
        if row["agent_id"] == item.agent_id
    )
    employee_id = agent["hr_employee_id"]
    employees_path = f"organizations/corporations/{item.organization_id}/HR/pracownicy.csv"
    positions_path = f"organizations/corporations/{item.organization_id}/HR/stanowiska.csv"
    employee = next(
        row for row in _read_csv(employees_path, snapshot.files[employees_path], HR_EMPLOYEE_FIELDS)
        if row["employee_id"] == employee_id
    )
    positions = _read_csv(positions_path, snapshot.files[positions_path], HR_POSITION_FIELDS)
    position = next(
        row for row in positions
        if row["role"] == employee["role"]
        and row["department"] == employee["department"]
        and row["occupancy_status"] == f"obsadzone_wstepnie:{employee_id}"
    )
    expected_keys = (
        f"agent:{item.agent_id}",
        f"employee:{item.organization_id}:{employee_id}",
        f"position:{item.organization_id}:{position['position_id']}",
    )
    missing = [key for key in expected_keys if key not in snapshot.record_versions]
    if missing:
        raise EmploymentCommandError(
            "Snapshot is missing employment concurrency versions: " + ", ".join(missing)
        )

    command = DomainCommand(
        operation_id=operation_id,
        command_type=DomainCommandType.CONFIRM_EMPLOYMENT_START,
        actor_id=actor.actor_id,
        actor_organization=actor.organization_id,
        reason=reason,
        expected_head_sha=snapshot.commit_sha,
        expected_record_versions={
            key: snapshot.record_versions[key] for key in expected_keys
        },
    )
    return command, proposed
