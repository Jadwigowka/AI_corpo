from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class AgentIdentity:
    agent_id: str
    social_status: str
    employment_status: str
    hr_employee_id: str = ""
    current_organization_id: str = ""
    pending_organization_id: str = ""
    current_department: str = ""
    current_role: str = ""
    manager_id: str = ""
    career_interest_department: str = ""
    career_interest_role: str = ""
    preferred_organization_id: str = ""
    preferred_department: str = ""
    preferred_role: str = ""
    runtime_status: str = ""
    memory_path: str = ""
    source_reference: str = ""

    @classmethod
    def from_row(cls, row: dict[str, str]) -> "AgentIdentity":
        return cls(**{
            field: row.get(field, "").strip()
            for field in cls.__dataclass_fields__
        })

    @property
    def is_unemployed(self) -> bool:
        return self.employment_status == "unemployed"


@dataclass(frozen=True, slots=True)
class Organization:
    organization_id: str
    name: str
    type: str
    status: str
    industry: str = ""
    profile_path: str = ""
    agents_enabled: bool = False
    financial_operations_enabled: bool = False

    @classmethod
    def from_row(cls, row: dict[str, str]) -> "Organization":
        return cls(
            organization_id=row.get("organization_id", "").strip(),
            name=row.get("name", "").strip(),
            type=row.get("type", "").strip(),
            status=row.get("status", "").strip(),
            industry=row.get("industry", "").strip(),
            profile_path=row.get("profile_path", "").strip(),
            agents_enabled=row.get("agents_enabled", "").strip().lower() == "true",
            financial_operations_enabled=row.get("financial_operations_enabled", "").strip().lower() == "true",
        )


@dataclass(frozen=True, slots=True)
class EmploymentRecord:
    employee_id: str
    organization_id: str
    role: str
    department: str
    manager_id: str
    employment_status: str
    start_date: str = ""
    verification_status: str = ""
    source_reference: str = ""

    @classmethod
    def from_row(cls, row: dict[str, str]) -> "EmploymentRecord":
        return cls(
            employee_id=row.get("employee_id", "").strip(),
            organization_id=row.get("_organization_id", "").strip(),
            role=row.get("role", "").strip(),
            department=row.get("department", "").strip(),
            manager_id=row.get("manager_id", "").strip(),
            employment_status=row.get("employment_status", "").strip(),
            start_date=row.get("start_date", "").strip(),
            verification_status=row.get("verification_status", "").strip(),
            source_reference=row.get("source_reference", "").strip(),
        )


@dataclass(frozen=True, slots=True)
class Position:
    position_id: str
    organization_id: str
    department: str
    title: str
    quantity: int = 1
    occupancy_status: str = "vacant"
    verification_status: str = ""
    source_reference: str = ""
    manager_role: str = ""

    @classmethod
    def from_row(cls, organization_id: str, row: dict[str, str]) -> "Position":
        position_id = row.get("position_id", "").strip() or row.get("role_id", "").strip()
        title = row.get("role", "").strip() or row.get("title", "").strip()
        quantity_value = row.get("quantity", "1").strip() or "1"
        return cls(
            position_id=position_id,
            organization_id=organization_id,
            department=row.get("department", "").strip(),
            title=title,
            quantity=int(quantity_value),
            occupancy_status=row.get("occupancy_status", "").strip() or row.get("status", "").strip() or "vacant",
            verification_status=row.get("verification_status", "").strip(),
            source_reference=row.get("source_reference", "").strip(),
            manager_role=row.get("manager_role", "").strip(),
        )
