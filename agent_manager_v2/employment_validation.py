from __future__ import annotations

import csv
import io
from datetime import date
from typing import Mapping

from .domain_validation import (
    APPLICATIONS_PATH,
    APPLICATION_FIELDS,
    ORGANIZATIONS_REGISTRY_PATH,
    SOCIETY_REGISTRY_PATH,
    DomainValidationError,
    _read_csv,
)


HR_EMPLOYEE_FIELDS = (
    "employee_id", "role", "department", "manager_id", "employment_status",
    "start_date", "verification_status", "source_reference", "notes",
)
HR_POSITION_FIELDS = (
    "position_id", "department", "role", "quantity", "occupancy_status",
    "verification_status", "source_reference", "notes",
)
SOCIETY_FIELDS = (
    "agent_id", "hr_employee_id", "social_status", "employment_status",
    "current_organization_id", "pending_organization_id", "current_department",
    "current_role", "manager_id", "career_interest_department",
    "career_interest_role", "preferred_organization_id", "preferred_department",
    "preferred_role", "runtime_status", "memory_path", "source_reference",
    "legacy_status", "legacy_notes",
)
ORGANIZATION_FIELDS = (
    "organization_id", "name", "type", "status", "industry", "profile_path",
    "agents_enabled", "financial_operations_enabled",
)


def _rows(path: str, content: str, required_fields: tuple[str, ...]) -> list[dict[str, str]]:
    try:
        reader = csv.DictReader(io.StringIO(content, newline=""))
        header = tuple(reader.fieldnames or ())
        if not set(required_fields).issubset(header):
            raise DomainValidationError(
                f"{path}: missing required columns: {', '.join(sorted(set(required_fields) - set(header)))}"
            )
        result = []
        for line_number, row in enumerate(reader, start=2):
            if None in row:
                raise DomainValidationError(f"{path}:{line_number}: extra CSV columns.")
            result.append({key: value or "" for key, value in row.items()})
        return result
    except csv.Error as exc:
        raise DomainValidationError(f"{path}: malformed CSV.") from exc


def validate_hired_employment_consistency(files: Mapping[str, str]) -> None:
    """Every HIRED application must be backed by exactly matching Society, HR and position data."""
    applications = _read_csv(APPLICATIONS_PATH, files[APPLICATIONS_PATH], APPLICATION_FIELDS)
    hired = [row for row in applications if row["status"] == "HIRED"]
    if not hired:
        return

    for path in (SOCIETY_REGISTRY_PATH, ORGANIZATIONS_REGISTRY_PATH):
        if path not in files:
            raise DomainValidationError(f"HIRED applications require snapshot file {path}.")

    agents = _rows(SOCIETY_REGISTRY_PATH, files[SOCIETY_REGISTRY_PATH], SOCIETY_FIELDS)
    organizations = _rows(
        ORGANIZATIONS_REGISTRY_PATH, files[ORGANIZATIONS_REGISTRY_PATH], ORGANIZATION_FIELDS
    )
    agent_by_id = {}
    for agent in agents:
        agent_id = agent["agent_id"].strip()
        if not agent_id or agent_id in agent_by_id:
            raise DomainValidationError(f"{SOCIETY_REGISTRY_PATH}: empty or duplicate agent_id.")
        agent_by_id[agent_id] = agent

    organization_by_id = {}
    for organization in organizations:
        organization_id = organization["organization_id"].strip()
        if not organization_id or organization_id in organization_by_id:
            raise DomainValidationError(f"{ORGANIZATIONS_REGISTRY_PATH}: empty or duplicate organization_id.")
        organization_by_id[organization_id] = organization

    all_employees: dict[str, tuple[str, dict[str, str]]] = {}
    for path, content in files.items():
        if not path.startswith("organizations/corporations/") or not path.endswith("/HR/pracownicy.csv"):
            continue
        organization_id = path.split("/")[2]
        for employee in _rows(path, content, HR_EMPLOYEE_FIELDS):
            employee_id = employee["employee_id"].strip()
            if not employee_id or employee_id in all_employees:
                raise DomainValidationError(f"{path}: empty or globally duplicated employee_id.")
            all_employees[employee_id] = (organization_id, employee)

    hired_agent_ids: set[str] = set()
    for application in hired:
        application_id = application["application_id"]
        organization_id = application["organization_id"]
        agent_id = application["agent_id"]
        if agent_id in hired_agent_ids:
            raise DomainValidationError(
                f"Agent {agent_id} has more than one current HIRED application; employment history workflow is not implemented."
            )
        hired_agent_ids.add(agent_id)
        if not application["offer_reference"].strip() or not application["expires_at"].strip():
            raise DomainValidationError(
                f"HIRED application {application_id}: offer reference and expiry must be retained."
            )

        organization = organization_by_id.get(organization_id)
        if organization is None or organization["type"] != "CORPORATION":
            raise DomainValidationError(
                f"HIRED application {application_id}: target corporation is missing or invalid."
            )
        agent = agent_by_id.get(agent_id)
        if agent is None:
            raise DomainValidationError(
                f"HIRED application {application_id}: Society agent {agent_id} is missing."
            )
        hr_employee_id = agent["hr_employee_id"].strip()
        if not hr_employee_id:
            raise DomainValidationError(
                f"HIRED application {application_id}: Society HR employee link is empty."
            )
        linked_agents = [
            row for row in agents
            if row["hr_employee_id"].strip() == hr_employee_id
            and row["employment_status"] != "unemployed"
        ]
        if len(linked_agents) != 1 or linked_agents[0]["agent_id"] != agent_id:
            raise DomainValidationError(
                f"HIRED application {application_id}: HR employee ID must link to exactly one current Society agent."
            )
        if agent["social_status"] != "resident":
            raise DomainValidationError(
                f"HIRED application {application_id}: social_status must remain resident."
            )
        if agent["employment_status"] not in {"active_working_assignment", "accepted_pending_start"}:
            raise DomainValidationError(
                f"HIRED application {application_id}: Society employment status is not hired or pending start."
            )

        target = all_employees.get(hr_employee_id)
        if target is None:
            raise DomainValidationError(
                f"HIRED application {application_id}: linked HR employee {hr_employee_id} is missing."
            )
        hr_organization_id, employee = target
        if hr_organization_id != organization_id:
            raise DomainValidationError(
                f"HIRED application {application_id}: HR employee belongs to another organization."
            )
        if employee["employment_status"] != agent["employment_status"]:
            raise DomainValidationError(
                f"HIRED application {application_id}: HR and Society employment statuses do not match."
            )
        if employee["role"] != application["position_title_snapshot"] or not employee["department"]:
            raise DomainValidationError(
                f"HIRED application {application_id}: HR job details do not match the application."
            )
        try:
            approval_date = date.fromisoformat(application["status_updated_at"])
            start_date = date.fromisoformat(employee["start_date"])
        except (TypeError, ValueError) as exc:
            raise DomainValidationError(
                f"HIRED application {application_id}: approval and start dates must be valid ISO dates."
            ) from exc
        if start_date < approval_date:
            raise DomainValidationError(
                f"HIRED application {application_id}: employment start date precedes approval."
            )
        if employee["employment_status"] == "active_working_assignment":
            if (
                employee["verification_status"] != "employment_confirmed"
                or agent["current_organization_id"] != organization_id
                or agent["pending_organization_id"]
                or agent["current_role"] != employee["role"]
                or agent["current_department"] != employee["department"]
                or agent["manager_id"] != employee["manager_id"]
            ):
                raise DomainValidationError(
                    f"HIRED application {application_id}: active Society and HR fields do not match."
                )
            if start_date > approval_date:
                markers = dict(
                    part.split("=", 1)
                    for part in employee["notes"].split(";")
                    if "=" in part
                )
                try:
                    confirmation_date = date.fromisoformat(markers["start_confirmed_on"])
                    confirmation_reference = markers["start_confirmation_reference"].strip()
                    confirmation_actor = markers["start_confirmed_by"].strip()
                except (KeyError, TypeError, ValueError) as exc:
                    raise DomainValidationError(
                        f"HIRED application {application_id}: future start activation requires a recorded confirmation date, actor and reference."
                    ) from exc
                if (
                    confirmation_date < start_date
                    or confirmation_date < approval_date
                    or not confirmation_reference
                    or not confirmation_actor
                ):
                    raise DomainValidationError(
                        f"HIRED application {application_id}: employment start confirmation metadata is invalid."
                    )
            expected_occupancy = f"occupied:{hr_employee_id}"
            expected_verification = "employment_confirmed"
        elif employee["employment_status"] == "accepted_pending_start":
            if (
                employee["verification_status"] not in {"accepted", "employment_pending_start"}
                or start_date <= approval_date
                or agent["current_organization_id"]
                or agent["pending_organization_id"] != organization_id
                or agent["current_role"]
                or agent["current_department"]
                or agent["manager_id"]
            ):
                raise DomainValidationError(
                    f"HIRED application {application_id}: future start must remain pending in Society and HR."
                )
            expected_occupancy = f"obsadzone_wstepnie:{hr_employee_id}"
            expected_verification = employee["verification_status"]
        else:
            raise DomainValidationError(
                f"HIRED application {application_id}: unsupported employment state."
            )

        positions_path = f"organizations/corporations/{organization_id}/HR/stanowiska.csv"
        if positions_path not in files:
            raise DomainValidationError(
                f"HIRED application {application_id}: HR positions register is missing."
            )
        positions = _rows(positions_path, files[positions_path], HR_POSITION_FIELDS)
        matching = [row for row in positions if row["position_id"] == application["position_id"]]
        if len(matching) != 1:
            raise DomainValidationError(
                f"HIRED application {application_id}: position must exist exactly once."
            )
        position = matching[0]
        if (
            position["role"] != employee["role"]
            or position["department"] != employee["department"]
            or position["occupancy_status"] != expected_occupancy
            or position["verification_status"] != expected_verification
        ):
            raise DomainValidationError(
                f"HIRED application {application_id}: position occupancy does not match the hired employee."
            )



def _index_unique(rows: list[dict[str, str]], key: str, label: str) -> dict[str, dict[str, str]]:
    result = {}
    for row in rows:
        value = row.get(key, "").strip()
        if not value or value in result:
            raise DomainValidationError(f"{label}: empty or duplicate {key}.")
        result[value] = row
    return result


def validate_no_unapproved_hire_transition(
    before_files: Mapping[str, str],
    proposed_files: Mapping[str, str],
) -> None:
    """Non-HIRE commands may not create, change or remove a HIRED application."""
    before = _index_unique(
        _read_csv(APPLICATIONS_PATH, before_files[APPLICATIONS_PATH], APPLICATION_FIELDS),
        "application_id",
        APPLICATIONS_PATH,
    )
    after = _index_unique(
        _read_csv(APPLICATIONS_PATH, proposed_files[APPLICATIONS_PATH], APPLICATION_FIELDS),
        "application_id",
        APPLICATIONS_PATH,
    )
    for application_id, old_row in before.items():
        new_row = after.get(application_id)
        if old_row["status"] == "HIRED" and new_row != old_row:
            raise DomainValidationError(
                f"Application {application_id}: HIRED records can only be changed through an authorized employment workflow."
            )
    for application_id, new_row in after.items():
        if new_row["status"] == "HIRED" and application_id not in before:
            raise DomainValidationError(
                f"Application {application_id}: a new HIRED record requires HIRE_AGENT."
            )
        old_row = before.get(application_id)
        if old_row is not None and new_row["status"] == "HIRED" and old_row["status"] != "HIRED":
            raise DomainValidationError(
                f"Application {application_id}: transition to HIRED requires HIRE_AGENT."
            )


def validate_hire_transition(
    before_files: Mapping[str, str],
    proposed_files: Mapping[str, str],
    *,
    actor_id: str,
    organization_id: str,
) -> None:
    """Validate that HIRE_AGENT performs exactly one accepted-to-hired transition and four coordinated changes."""
    applications_path = APPLICATIONS_PATH
    employees_path = f"organizations/corporations/{organization_id}/HR/pracownicy.csv"
    positions_path = f"organizations/corporations/{organization_id}/HR/stanowiska.csv"
    expected_paths = {
        applications_path,
        SOCIETY_REGISTRY_PATH,
        employees_path,
        positions_path,
    }
    if set(proposed_files) != expected_paths:
        raise DomainValidationError(
            "HIRE_AGENT must provide exactly the application, Society, HR employees and positions files."
        )
    for path in expected_paths:
        if path not in before_files:
            raise DomainValidationError(f"HIRE_AGENT snapshot is missing {path}.")

    old_apps = _index_unique(
        _read_csv(applications_path, before_files[applications_path], APPLICATION_FIELDS),
        "application_id",
        applications_path,
    )
    new_apps = _index_unique(
        _read_csv(applications_path, proposed_files[applications_path], APPLICATION_FIELDS),
        "application_id",
        applications_path,
    )
    changed_apps = [
        app_id for app_id in set(old_apps) | set(new_apps)
        if old_apps.get(app_id) != new_apps.get(app_id)
    ]
    if len(changed_apps) != 1:
        raise DomainValidationError("HIRE_AGENT must modify exactly one application.")
    application_id = changed_apps[0]
    old_app = old_apps.get(application_id)
    new_app = new_apps.get(application_id)
    if old_app is None or new_app is None:
        raise DomainValidationError("HIRE_AGENT cannot create or delete an application.")
    if old_app["status"] != "ACCEPTED_PENDING_HR" or new_app["status"] != "HIRED":
        raise DomainValidationError("HIRE_AGENT must transition ACCEPTED_PENDING_HR to HIRED.")
    if new_app["decision_by"] != actor_id:
        raise DomainValidationError("HIRE_AGENT decision_by must match the authenticated actor.")
    permitted_app_changes = {"status", "status_updated_at", "decision_by", "decision_note"}
    changed_fields = {key for key in APPLICATION_FIELDS if old_app[key] != new_app[key]}
    if changed_fields - permitted_app_changes:
        raise DomainValidationError("HIRE_AGENT cannot alter the accepted application identity, offer or position.")
    try:
        approval_date = date.fromisoformat(new_app["status_updated_at"])
        offer_expiry = date.fromisoformat(old_app["expires_at"])
    except (TypeError, ValueError) as exc:
        raise DomainValidationError("HIRE_AGENT requires valid approval and offer-expiry dates.") from exc
    if offer_expiry < approval_date:
        raise DomainValidationError("HIRE_AGENT cannot execute an expired offer.")
    if old_app["organization_id"] != organization_id:
        raise DomainValidationError("HIRE_AGENT application belongs to a different organization.")

    old_agents = _index_unique(
        _rows(SOCIETY_REGISTRY_PATH, before_files[SOCIETY_REGISTRY_PATH], SOCIETY_FIELDS),
        "agent_id",
        SOCIETY_REGISTRY_PATH,
    )
    new_agents = _index_unique(
        _rows(SOCIETY_REGISTRY_PATH, proposed_files[SOCIETY_REGISTRY_PATH], SOCIETY_FIELDS),
        "agent_id",
        SOCIETY_REGISTRY_PATH,
    )
    changed_agents = [
        agent_id for agent_id in set(old_agents) | set(new_agents)
        if old_agents.get(agent_id) != new_agents.get(agent_id)
    ]
    agent_id = old_app["agent_id"]
    if changed_agents != [agent_id] and set(changed_agents) != {agent_id}:
        raise DomainValidationError("HIRE_AGENT must modify exactly the applicant's Society record.")
    old_agent = old_agents.get(agent_id)
    new_agent = new_agents.get(agent_id)
    if old_agent is None or new_agent is None:
        raise DomainValidationError("HIRE_AGENT applicant is missing from Society.")
    if (
        old_agent["social_status"] != "resident"
        or old_agent["employment_status"] != "unemployed"
        or old_agent["current_organization_id"]
        or old_agent["pending_organization_id"]
    ):
        raise DomainValidationError("HIRE_AGENT applicant must be an unassigned unemployed resident.")
    permitted_agent_changes = {
        "hr_employee_id", "employment_status", "current_organization_id",
        "pending_organization_id", "current_department", "current_role",
        "manager_id", "source_reference",
    }
    agent_changes = {
        key for key in SOCIETY_FIELDS if old_agent[key] != new_agent[key]
    }
    if agent_changes - permitted_agent_changes:
        raise DomainValidationError("HIRE_AGENT cannot alter the applicant's identity, memory or runtime status.")
    if (
        not new_agent["hr_employee_id"].strip()
        or new_agent["hr_employee_id"] != (old_agent["hr_employee_id"].strip() or agent_id)
    ):
        raise DomainValidationError("HIRE_AGENT Society HR employee link is incomplete or inconsistent.")

    old_hr_rows = _rows(employees_path, before_files[employees_path], HR_EMPLOYEE_FIELDS)
    new_hr_rows = _rows(employees_path, proposed_files[employees_path], HR_EMPLOYEE_FIELDS)
    old_hr = _index_unique(old_hr_rows, "employee_id", employees_path)
    new_hr = _index_unique(new_hr_rows, "employee_id", employees_path)
    if len(new_hr) != len(old_hr) + 1 or any(new_hr.get(key) != row for key, row in old_hr.items()):
        raise DomainValidationError("HIRE_AGENT must append exactly one new HR employee and preserve existing HR rows.")
    employee_id = new_agent["hr_employee_id"]
    if employee_id in old_hr or employee_id not in new_hr:
        raise DomainValidationError("HIRE_AGENT HR employee ID must be new and match Society.")
    employee = new_hr[employee_id]
    for path, csv_content in before_files.items():
        if path.startswith("organizations/corporations/") and path.endswith("/HR/pracownicy.csv"):
            organization_employees = _rows(path, csv_content, HR_EMPLOYEE_FIELDS)
            if path != employees_path and any(row["employee_id"] == employee_id for row in organization_employees):
                raise DomainValidationError("HIRE_AGENT employee ID already exists in another corporation.")
    if (
        employee["role"] != new_app["position_title_snapshot"]
        or not employee["department"]
    ):
        raise DomainValidationError("HIRE_AGENT new HR employee record does not match the application.")
    manager_id = employee["manager_id"]
    if manager_id == employee_id:
        raise DomainValidationError("An employee cannot manage themselves.")
    if manager_id != "BOARD":
        manager = old_hr.get(manager_id)
        if manager is None or manager["employment_status"] not in {
            "active_working_assignment", "role_recorded_launch_unverified"
        }:
            raise DomainValidationError("HIRE_AGENT manager must have an active HR assignment.")
    try:
        employment_start = date.fromisoformat(employee["start_date"])
    except (TypeError, ValueError) as exc:
        raise DomainValidationError("HIRE_AGENT requires a valid HR start_date.") from exc
    if employment_start < approval_date:
        raise DomainValidationError("HIRE_AGENT start_date cannot precede approval.")
    has_started = employment_start <= approval_date
    expected_status = "active_working_assignment" if has_started else "accepted_pending_start"
    expected_verification = "employment_confirmed" if has_started else "employment_pending_start"
    if (
        employee["employment_status"] != expected_status
        or employee["verification_status"] != expected_verification
    ):
        raise DomainValidationError("HIRE_AGENT HR status and verification must match the employment start date.")
    if has_started:
        if (
            new_agent["employment_status"] != "active_working_assignment"
            or new_agent["current_organization_id"] != organization_id
            or new_agent["pending_organization_id"]
            or new_agent["current_department"] != employee["department"]
            or new_agent["current_role"] != employee["role"]
            or new_agent["manager_id"] != employee["manager_id"]
        ):
            raise DomainValidationError("HIRE_AGENT active Society fields do not match HR.")
        expected_occupancy = f"occupied:{employee_id}"
    else:
        if (
            new_agent["employment_status"] != "accepted_pending_start"
            or new_agent["current_organization_id"]
            or new_agent["pending_organization_id"] != organization_id
            or new_agent["current_department"]
            or new_agent["current_role"]
            or new_agent["manager_id"]
        ):
            raise DomainValidationError("HIRE_AGENT future start must remain pending in Society.")
        expected_occupancy = f"obsadzone_wstepnie:{employee_id}"

    old_positions = _rows(positions_path, before_files[positions_path], HR_POSITION_FIELDS)
    new_positions = _rows(positions_path, proposed_files[positions_path], HR_POSITION_FIELDS)
    old_position_map = _index_unique(old_positions, "position_id", positions_path)
    new_position_map = _index_unique(new_positions, "position_id", positions_path)
    changed_positions = [
        position_id for position_id in set(old_position_map) | set(new_position_map)
        if old_position_map.get(position_id) != new_position_map.get(position_id)
    ]
    position_id = old_app["position_id"]
    if set(changed_positions) != {position_id}:
        raise DomainValidationError("HIRE_AGENT must update exactly the position assigned to the applicant.")
    old_position = old_position_map.get(position_id)
    new_position = new_position_map.get(position_id)
    if old_position is None or new_position is None:
        raise DomainValidationError("HIRE_AGENT position cannot be created or deleted.")
    permitted_position_changes = {"occupancy_status", "verification_status", "notes"}
    position_changes = {
        key for key in HR_POSITION_FIELDS
        if old_position[key] != new_position[key]
    }
    if position_changes - permitted_position_changes:
        raise DomainValidationError("HIRE_AGENT cannot change the approved position definition.")
    if (
        old_position["occupancy_status"].lower() != "vacant"
        or new_position["occupancy_status"] != expected_occupancy
        or new_position["verification_status"] != expected_verification
        or new_position["role"] != employee["role"]
        or new_position["department"] != employee["department"]
    ):
        raise DomainValidationError("HIRE_AGENT position occupancy must move from vacant to the new employee.")

    if ORGANIZATIONS_REGISTRY_PATH not in before_files:
        raise DomainValidationError("HIRE_AGENT organization registry snapshot is missing.")
    organizations = _rows(
        ORGANIZATIONS_REGISTRY_PATH,
        before_files[ORGANIZATIONS_REGISTRY_PATH],
        ORGANIZATION_FIELDS,
    )
    target_org = next(
        (row for row in organizations if row["organization_id"] == organization_id),
        None,
    )
    if target_org is None or target_org["type"] != "CORPORATION" or target_org["status"] not in {"EXISTING", "ACTIVE"}:
        raise DomainValidationError("HIRE_AGENT target corporation must exist and be operationally registered.")



def validate_employment_start_transition(
    before_files: Mapping[str, str],
    proposed_files: Mapping[str, str],
    *,
    actor_id: str,
    organization_id: str,
) -> None:
    """Require one pending employee to be confirmed active across Society, HR and position."""
    employees_path = f"organizations/corporations/{organization_id}/HR/pracownicy.csv"
    positions_path = f"organizations/corporations/{organization_id}/HR/stanowiska.csv"
    expected_paths = {SOCIETY_REGISTRY_PATH, employees_path, positions_path}
    if set(proposed_files) != expected_paths:
        raise DomainValidationError(
            "CONFIRM_EMPLOYMENT_START must update exactly Society, HR employees and positions."
        )
    for path in expected_paths | {ORGANIZATIONS_REGISTRY_PATH}:
        if path not in before_files:
            raise DomainValidationError(f"Employment-start snapshot is missing {path}.")
    if not actor_id.strip():
        raise DomainValidationError("Employment confirmation requires an authenticated actor.")

    old_agents = _index_unique(
        _rows(SOCIETY_REGISTRY_PATH, before_files[SOCIETY_REGISTRY_PATH], SOCIETY_FIELDS),
        "agent_id",
        SOCIETY_REGISTRY_PATH,
    )
    new_agents = _index_unique(
        _rows(SOCIETY_REGISTRY_PATH, proposed_files[SOCIETY_REGISTRY_PATH], SOCIETY_FIELDS),
        "agent_id",
        SOCIETY_REGISTRY_PATH,
    )
    changed_agents = [
        agent_id for agent_id in set(old_agents) | set(new_agents)
        if old_agents.get(agent_id) != new_agents.get(agent_id)
    ]
    if len(changed_agents) != 1:
        raise DomainValidationError("Employment-start confirmation must modify exactly one Society agent.")
    agent_id = changed_agents[0]
    old_agent = old_agents.get(agent_id)
    new_agent = new_agents.get(agent_id)
    if old_agent is None or new_agent is None:
        raise DomainValidationError("Employment-start confirmation cannot create or delete a Society identity.")
    if (
        old_agent["social_status"] != "resident"
        or old_agent["employment_status"] != "accepted_pending_start"
        or old_agent["current_organization_id"]
        or old_agent["pending_organization_id"] != organization_id
    ):
        raise DomainValidationError("Only an accepted, pending-start resident assigned to this organization can start.")

    permitted_agent_changes = {
        "employment_status", "current_organization_id", "pending_organization_id",
        "current_department", "current_role", "manager_id", "source_reference",
    }
    changed_agent_fields = {
        key for key in SOCIETY_FIELDS if old_agent[key] != new_agent[key]
    }
    if changed_agent_fields - permitted_agent_changes:
        raise DomainValidationError("Employment-start confirmation cannot alter identity, memory, preferences or runtime.")
    if (
        new_agent["employment_status"] != "active_working_assignment"
        or new_agent["current_organization_id"] != organization_id
        or new_agent["pending_organization_id"]
        or new_agent["runtime_status"] != old_agent["runtime_status"]
        or new_agent["memory_path"] != old_agent["memory_path"]
        or new_agent["hr_employee_id"] != old_agent["hr_employee_id"]
    ):
        raise DomainValidationError("Society employment-start update is incomplete or changes protected identity data.")

    employees_path = f"organizations/corporations/{organization_id}/HR/pracownicy.csv"
    old_employees = _index_unique(
        _rows(employees_path, before_files[employees_path], HR_EMPLOYEE_FIELDS),
        "employee_id",
        employees_path,
    )
    new_employees = _index_unique(
        _rows(employees_path, proposed_files[employees_path], HR_EMPLOYEE_FIELDS),
        "employee_id",
        employees_path,
    )
    changed_employee_ids = [
        employee_id for employee_id in set(old_employees) | set(new_employees)
        if old_employees.get(employee_id) != new_employees.get(employee_id)
    ]
    employee_id = old_agent["hr_employee_id"].strip()
    if not employee_id or changed_employee_ids != [employee_id] and set(changed_employee_ids) != {employee_id}:
        raise DomainValidationError("Employment-start confirmation must modify exactly the linked HR employee.")
    old_employee = old_employees.get(employee_id)
    new_employee = new_employees.get(employee_id)
    if old_employee is None or new_employee is None:
        raise DomainValidationError("Linked HR employee is missing.")
    if old_employee["employment_status"] != "accepted_pending_start":
        raise DomainValidationError("Only accepted_pending_start HR assignments can be confirmed as started.")
    if old_employee["verification_status"] not in {"accepted", "employment_pending_start"}:
        raise DomainValidationError("HR assignment does not have a recognized pending-start verification status.")
    note_markers = dict(
        part.split("=", 1)
        for part in new_employee["notes"].split(";")
        if "=" in part
    )
    effective_date = note_markers.get("start_confirmed_on", "")
    confirmation_reference = note_markers.get("start_confirmation_reference", "")
    confirmation_actor = note_markers.get("start_confirmed_by", "")
    if confirmation_actor != actor_id or not confirmation_reference:
        raise DomainValidationError("Start-confirmation metadata must match the authenticated actor and include a reference.")
    try:
        confirmed_date = date.fromisoformat(effective_date)
    except (TypeError, ValueError) as exc:
        raise DomainValidationError("Employment confirmation date must use YYYY-MM-DD.") from exc
    try:
        start_date = date.fromisoformat(old_employee["start_date"])
    except (TypeError, ValueError) as exc:
        raise DomainValidationError("HR start_date must be a valid ISO date.") from exc
    if start_date > confirmed_date:
        raise DomainValidationError("The employee's planned start date has not arrived.")
    allowed_employee_changes = {"employment_status", "verification_status", "notes"}
    employee_changes = {
        key for key in HR_EMPLOYEE_FIELDS if old_employee[key] != new_employee[key]
    }
    if employee_changes - allowed_employee_changes:
        raise DomainValidationError("HR start confirmation cannot change the approved employee assignment.")
    if (
        new_employee["employment_status"] != "active_working_assignment"
        or new_employee["verification_status"] != "employment_confirmed"
        or (old_employee["notes"] and not new_employee["notes"].startswith(old_employee["notes"] + ";"))
    ):
        raise DomainValidationError("HR start confirmation changed more than employment status, verification and an appended audit note.")
    note_markers = dict(
        part.split("=", 1)
        for part in new_employee["notes"].split(";")
        if "=" in part
    )
    if (
        note_markers.get("start_confirmed_on") != effective_date
        or note_markers.get("start_confirmation_reference") != confirmation_reference
        or note_markers.get("start_confirmed_by") != actor_id
    ):
        raise DomainValidationError("HR start confirmation must preserve the date, approver and reference.")

    for path, content in before_files.items():
        if path.startswith("organizations/corporations/") and path.endswith("/HR/pracownicy.csv"):
            if path == employees_path:
                continue
            other_employees = _rows(path, content, HR_EMPLOYEE_FIELDS)
            if any(row["employee_id"] == employee_id for row in other_employees):
                raise DomainValidationError("The employee ID is duplicated in another corporation.")

    old_positions = _index_unique(
        _rows(positions_path, before_files[positions_path], HR_POSITION_FIELDS),
        "position_id",
        positions_path,
    )
    new_positions = _index_unique(
        _rows(positions_path, proposed_files[positions_path], HR_POSITION_FIELDS),
        "position_id",
        positions_path,
    )
    changed_positions = [
        position_id for position_id in set(old_positions) | set(new_positions)
        if old_positions.get(position_id) != new_positions.get(position_id)
    ]
    if len(changed_positions) != 1:
        raise DomainValidationError("Employment-start confirmation must update exactly one position.")
    position_id = changed_positions[0]
    old_position = old_positions.get(position_id)
    new_position = new_positions.get(position_id)
    if old_position is None or new_position is None:
        raise DomainValidationError("Employment-start confirmation cannot create or delete a position.")
    allowed_position_changes = {"occupancy_status", "verification_status", "notes"}
    position_changes = {
        key for key in HR_POSITION_FIELDS if old_position[key] != new_position[key]
    }
    if position_changes - allowed_position_changes:
        raise DomainValidationError("Employment-start confirmation cannot change the position definition.")
    if (
        old_position["occupancy_status"] != f"obsadzone_wstepnie:{employee_id}"
        or old_position["verification_status"] not in {"do_potwierdzenia", "employment_pending_start"}
        or new_position["occupancy_status"] != f"occupied:{employee_id}"
        or new_position["verification_status"] != "employment_confirmed"
        or new_position["role"] != new_employee["role"]
        or new_position["department"] != new_employee["department"]
        or (old_position["notes"] and not new_position["notes"].startswith(old_position["notes"]))
    ):
        raise DomainValidationError("Position must transition from provisional to occupied by the same employee while preserving its definition.")

    organizations = _rows(
        ORGANIZATIONS_REGISTRY_PATH,
        before_files[ORGANIZATIONS_REGISTRY_PATH],
        ORGANIZATION_FIELDS,
    )
    organization = next(
        (row for row in organizations if row["organization_id"] == organization_id),
        None,
    )
    if organization is None or organization["type"] != "CORPORATION" or organization["status"] not in {"EXISTING", "ACTIVE"}:
        raise DomainValidationError("Employment-start confirmation requires a registered operational corporation.")
    if (
        new_employee["role"] != new_agent["current_role"]
        or new_employee["department"] != new_agent["current_department"]
        or new_employee["manager_id"] != new_agent["manager_id"]
    ):
        raise DomainValidationError("Confirmed HR and Society role/department/manager fields must match.")
    manager_id = new_employee["manager_id"]
    if manager_id == employee_id:
        raise DomainValidationError("An employee cannot manage themselves.")
    if manager_id != "BOARD":
        manager = old_employees.get(manager_id)
        if manager is None or manager["employment_status"] not in {
            "active_working_assignment", "role_recorded_launch_unverified"
        }:
            raise DomainValidationError("The confirming employee's manager must have an active HR assignment.")
