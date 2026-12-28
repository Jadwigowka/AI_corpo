from __future__ import annotations

import csv
import io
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
        if agent["employment_status"] != "active_working_assignment":
            raise DomainValidationError(
                f"HIRED application {application_id}: Society employment status is not active."
            )
        if agent["current_organization_id"] != organization_id or agent["pending_organization_id"]:
            raise DomainValidationError(
                f"HIRED application {application_id}: Society organization links are inconsistent."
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
        if employee["employment_status"] != "active_working_assignment":
            raise DomainValidationError(
                f"HIRED application {application_id}: HR employment status is not active."
            )
        if employee["verification_status"] != "employment_confirmed":
            raise DomainValidationError(
                f"HIRED application {application_id}: HR employment verification is missing."
            )
        if (
            employee["role"] != application["position_title_snapshot"]
            or employee["role"] != agent["current_role"]
            or employee["department"] != agent["current_department"]
            or employee["manager_id"] != agent["manager_id"]
            or not employee["department"]
        ):
            raise DomainValidationError(
                f"HIRED application {application_id}: HR, Society and application job details do not match."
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
            or position["occupancy_status"] != f"occupied:{hr_employee_id}"
            or position["verification_status"] != "employment_confirmed"
        ):
            raise DomainValidationError(
                f"HIRED application {application_id}: position occupancy does not match the hired employee."
            )
