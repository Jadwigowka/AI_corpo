from __future__ import annotations

import csv
from pathlib import Path

from .models import AgentIdentity, EmploymentRecord, Organization, Position
from .registry import AuditReport, RegistryLoader


class DirectoryValidationError(RuntimeError):
    def __init__(self, errors: list[str]):
        self.errors = tuple(errors)
        super().__init__("Society directory cannot load invalid registry data: " + "; ".join(errors))


class SocietyDirectory:
    """Validated, read-only domain view over Society, organization and HR CSV files."""

    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self.audit_report: AuditReport = RegistryLoader(self.root).load()
        if not self.audit_report.ok:
            raise DirectoryValidationError(self.audit_report.errors)

        self._agents = {
            row["agent_id"]: AgentIdentity.from_row(row)
            for row in self.audit_report.agents
        }
        self._organizations = {
            org_id: Organization.from_row(row)
            for org_id, row in self.audit_report.organizations.items()
        }
        self._employment = {
            employee_id: EmploymentRecord.from_row(row)
            for employee_id, row in self.audit_report.hr_records.items()
        }
        self._agent_by_employee = {
            agent.hr_employee_id: agent
            for agent in self._agents.values()
            if agent.hr_employee_id and not agent.is_unemployed
        }
        self._positions = self._load_positions()

    def _load_positions(self) -> dict[str, tuple[Position, ...]]:
        result: dict[str, tuple[Position, ...]] = {}
        for organization_id, organization in self._organizations.items():
            if organization.type != "CORPORATION":
                continue
            path = self.root / "organizations/corporations" / organization_id / "HR/stanowiska.csv"
            with path.open("r", encoding="utf-8-sig", newline="") as stream:
                rows = list(csv.DictReader(stream))
            result[organization_id] = tuple(
                Position.from_row(organization_id, row) for row in rows
            )
        return result

    @property
    def audit_summary(self) -> dict:
        return self.audit_report.summary()

    def get_agent(self, agent_id: str) -> AgentIdentity | None:
        return self._agents.get(agent_id)

    def list_agents(self, employment_status: str | None = None) -> tuple[AgentIdentity, ...]:
        agents = self._agents.values()
        if employment_status is not None:
            agents = (agent for agent in agents if agent.employment_status == employment_status)
        return tuple(sorted(agents, key=lambda agent: agent.agent_id))

    def list_unemployed(self) -> tuple[AgentIdentity, ...]:
        return self.list_agents("unemployed")

    def get_organization(self, organization_id: str) -> Organization | None:
        return self._organizations.get(organization_id)

    def list_organizations(self) -> tuple[Organization, ...]:
        return tuple(sorted(self._organizations.values(), key=lambda org: org.organization_id))

    def get_employment(self, employee_id: str) -> EmploymentRecord | None:
        return self._employment.get(employee_id)

    def get_agent_for_employee(self, employee_id: str) -> AgentIdentity | None:
        return self._agent_by_employee.get(employee_id)

    def list_employees(self, organization_id: str) -> tuple[EmploymentRecord, ...]:
        return tuple(sorted(
            (record for record in self._employment.values() if record.organization_id == organization_id),
            key=lambda record: (record.department, record.role, record.employee_id),
        ))

    def list_positions(self, organization_id: str) -> tuple[Position, ...]:
        return self._positions.get(organization_id, ())

    def get_manager_chain(self, employee_id: str) -> tuple[EmploymentRecord, ...]:
        """Return managers from direct manager upwards; external roots such as Board are omitted."""
        chain: list[EmploymentRecord] = []
        current = self._employment.get(employee_id)
        visited = {employee_id}
        while current and current.manager_id in self._employment:
            manager_id = current.manager_id
            if manager_id in visited:
                raise DirectoryValidationError([f"Manager cycle encountered while resolving {employee_id}."])
            visited.add(manager_id)
            manager = self._employment[manager_id]
            chain.append(manager)
            current = manager
        return tuple(chain)
