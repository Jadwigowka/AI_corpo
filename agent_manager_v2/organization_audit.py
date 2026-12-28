from __future__ import annotations

import csv
import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath


EMPLOYMENT_STATUSES = {
    "unemployed", "active_working_assignment", "accepted_pending_start",
    "accepted_conditional_pending_start", "role_recorded_launch_unverified",
}
SOCIAL_STATUSES = {"resident"}
ORGANIZATION_TYPES = {"CORPORATION"}
ORGANIZATION_STATUSES = {"EXISTING", "INACTIVE", "DRAFT", "ACTIVE", "SUSPENDED", "ARCHIVED"}
ROOT_MANAGER_IDS = {"BOARD"}
ORG_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{1,63}$")
ORG_REQUIRED_FIELDS = {
    "organization_id", "name", "type", "status", "profile_path",
    "agents_enabled", "financial_operations_enabled",
}
EMPLOYEE_REQUIRED_FIELDS = {
    "employee_id", "role", "department", "manager_id",
    "employment_status", "verification_status",
}
POSITION_SCHEMAS = (
    {"position_id", "department", "role", "quantity", "occupancy_status", "verification_status"},
    {"role_id", "title", "department", "manager_role", "status"},
)


@dataclass
class OrganizationAudit:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    position_count: int = 0
    counts: dict[str, int] = field(default_factory=dict)


def _read_csv(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        raise FileNotFoundError(f"Missing required CSV: {path}")
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not reader.fieldnames:
            raise ValueError(f"CSV has no header: {path}")
        return list(reader)


def _safe_repo_file(root: Path, relative: str) -> Path | None:
    candidate = PurePosixPath(relative)
    if not relative or candidate.is_absolute() or ".." in candidate.parts or "\\" in relative:
        return None
    resolved = (root / candidate.as_posix()).resolve()
    if root not in resolved.parents:
        return None
    return resolved


def _validate_manager_graph(org_id: str, employees: dict[str, dict[str, str]], errors: list[str]) -> None:
    for employee_id, row in employees.items():
        manager_id = row.get("manager_id", "").strip()
        if manager_id and manager_id.upper() not in ROOT_MANAGER_IDS and manager_id not in employees:
            errors.append(f"{org_id}: {employee_id} references unknown manager {manager_id}.")

    state: dict[str, int] = {}
    def visit(employee_id: str, trail: list[str]) -> None:
        marker = state.get(employee_id, 0)
        if marker == 2:
            return
        if marker == 1:
            errors.append(f"{org_id}: manager cycle detected: {' -> '.join(trail + [employee_id])}.")
            return
        state[employee_id] = 1
        manager_id = employees[employee_id].get("manager_id", "").strip()
        if manager_id in employees:
            visit(manager_id, trail + [employee_id])
        state[employee_id] = 2
    for employee_id in employees:
        if state.get(employee_id, 0) == 0:
            visit(employee_id, [])


def audit_society_and_organizations(root, agents, organizations, hr_records) -> OrganizationAudit:
    """Read-only consistency audit for global identity, organization and HR data."""
    root = Path(root).resolve()
    result = OrganizationAudit()
    agent_by_hr: dict[str, list[dict[str, str]]] = defaultdict(list)

    for agent in agents:
        agent_id = agent.get("agent_id", "").strip()
        if not agent_id:
            continue
        social_status = agent.get("social_status", "").strip()
        employment_status = agent.get("employment_status", "").strip()
        hr_id = agent.get("hr_employee_id", "").strip()
        if social_status not in SOCIAL_STATUSES:
            result.errors.append(f"{agent_id}: unsupported social_status {social_status!r}.")
        if employment_status not in EMPLOYMENT_STATUSES:
            result.errors.append(f"{agent_id}: unsupported employment_status {employment_status!r}.")
        # Unemployed residents may keep a historical HR identifier. It is not
        # a current employment link and must not be resolved against active HR.
        if hr_id and employment_status != "unemployed":
            agent_by_hr[hr_id].append(agent)

    for org_id, org in organizations.items():
        if not ORG_ID_RE.fullmatch(org_id):
            result.errors.append(f"Invalid or unsafe organization ID: {org_id!r}.")
            continue
        missing = sorted(ORG_REQUIRED_FIELDS - set(org))
        if missing:
            result.errors.append(f"{org_id}: organization registry is missing fields: {', '.join(missing)}.")
            continue
        if not org.get("name", "").strip():
            result.errors.append(f"{org_id}: organization name is empty.")
        if org.get("type", "").strip() not in ORGANIZATION_TYPES:
            result.errors.append(f"{org_id}: unsupported organization type {org.get('type')!r}.")
        if org.get("status", "").strip() not in ORGANIZATION_STATUSES:
            result.errors.append(f"{org_id}: unsupported organization status {org.get('status')!r}.")
        for flag in ("agents_enabled", "financial_operations_enabled"):
            if org.get(flag, "").strip().lower() not in {"true", "false"}:
                result.errors.append(f"{org_id}: {flag} must be true or false.")
        profile = _safe_repo_file(root, org.get("profile_path", "").strip())
        if profile is None:
            result.errors.append(f"{org_id}: profile_path is unsafe or empty.")
        elif not profile.is_file():
            result.errors.append(f"{org_id}: organization profile does not exist: {org.get('profile_path')}.")
        if org.get("type", "").strip() != "CORPORATION":
            continue

        org_dir = root / "organizations/corporations" / org_id
        if not org_dir.is_dir():
            result.errors.append(f"{org_id}: corporation directory does not exist.")
            continue
        try:
            employee_rows = _read_csv(org_dir / "HR/pracownicy.csv")
        except (OSError, ValueError, csv.Error) as exc:
            result.errors.append(f"{org_id}: {exc}")
            employee_rows = []
        try:
            position_rows = _read_csv(org_dir / "HR/stanowiska.csv")
        except (OSError, ValueError, csv.Error) as exc:
            result.errors.append(f"{org_id}: {exc}")
            position_rows = []

        employees: dict[str, dict[str, str]] = {}
        for row in employee_rows:
            missing = sorted(EMPLOYEE_REQUIRED_FIELDS - set(row))
            if missing:
                result.errors.append(f"{org_id}: HR employee CSV is missing fields: {', '.join(missing)}.")
                break
            employee_id = row.get("employee_id", "").strip()
            if not employee_id:
                result.errors.append(f"{org_id}: HR contains an empty employee_id.")
                continue
            if employee_id in employees:
                result.errors.append(f"{org_id}: duplicate HR employee_id {employee_id}.")
                continue
            employees[employee_id] = row
            if row.get("employment_status", "").strip() not in EMPLOYMENT_STATUSES:
                result.errors.append(f"{org_id}: {employee_id} has unsupported HR employment_status {row.get('employment_status')!r}.")
        _validate_manager_graph(org_id, employees, result.errors)

        if position_rows:
            headers = set(position_rows[0])
            schema = next((candidate for candidate in POSITION_SCHEMAS if candidate <= headers), None)
            if schema is None:
                result.errors.append(f"{org_id}: unsupported HR positions CSV schema.")
            else:
                position_key = "position_id" if "position_id" in schema else "role_id"
                title_key = "role" if "role" in schema else "title"
                status_key = "occupancy_status" if "occupancy_status" in schema else "status"
                seen_positions: set[str] = set()
                for row in position_rows:
                    position_id = row.get(position_key, "").strip()
                    if not position_id:
                        result.errors.append(f"{org_id}: position has an empty {position_key}.")
                        continue
                    if position_id in seen_positions:
                        result.errors.append(f"{org_id}: duplicate position ID {position_id}.")
                    seen_positions.add(position_id)
                    if not row.get(title_key, "").strip() or not row.get("department", "").strip():
                        result.errors.append(f"{org_id}: position {position_id} has no title or department.")
                    if "quantity" in row:
                        try:
                            if int(row["quantity"]) < 1:
                                raise ValueError
                        except (TypeError, ValueError):
                            result.errors.append(f"{org_id}: position {position_id} has invalid quantity.")
                    occupancy = row.get(status_key, "").strip()
                    if occupancy and occupancy.lower() != "vacant" and ":" in occupancy:
                        occupant_id = occupancy.split(":", 1)[1].strip()
                        if occupant_id and occupant_id not in employees:
                            result.errors.append(f"{org_id}: position {position_id} references unknown occupant {occupant_id}.")
                        elif occupant_id and employees[occupant_id].get("employment_status", "").strip() != "active_working_assignment":
                            result.warnings.append(f"{org_id}: position {position_id} has provisional occupant {occupant_id}; HR employment is not active.")
                    elif occupancy and occupancy.lower() not in {"vacant", "occupied"}:
                        result.warnings.append(f"{org_id}: position {position_id} uses unrecognized occupancy status {occupancy!r}.")
                result.position_count += len(position_rows)

        for employee_id, employee in employees.items():
            linked_agents = agent_by_hr.get(employee_id, [])
            if len(linked_agents) != 1:
                result.errors.append(f"{org_id}: HR employee {employee_id} must map to exactly one Society agent; found {len(linked_agents)}.")
                continue
            agent = linked_agents[0]
            if agent.get("employment_status", "").strip() != employee.get("employment_status", "").strip():
                result.errors.append(f"{employee_id}: Society and HR employment statuses do not match.")
            agent_org = agent.get("current_organization_id", "").strip() or agent.get("pending_organization_id", "").strip()
            if agent_org != org_id:
                result.errors.append(f"{employee_id}: Society organization {agent_org!r} does not match HR organization {org_id}.")

    for hr_id in agent_by_hr:
        if hr_id not in hr_records:
            result.errors.append(f"{hr_id}: Society references an HR record that does not exist.")

    for employee_id, hr in hr_records.items():
        org_id = hr.get("_organization_id", "")
        if org_id not in organizations:
            result.errors.append(f"{employee_id}: HR record belongs to unregistered organization {org_id!r}.")
        linked_agents = agent_by_hr.get(employee_id, [])
        if len(linked_agents) != 1:
            result.errors.append(
                f"{employee_id}: HR record must map to exactly one Society agent; found {len(linked_agents)}."
            )

    result.counts = {
        "agents": len(agents),
        "organizations": len(organizations),
        "hr_employees": len(hr_records),
        "positions": result.position_count,
        "linked_hr_agents": sum(1 for rows in agent_by_hr.values() if rows),
    }
    return result
