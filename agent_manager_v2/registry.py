from __future__ import annotations

import csv
import json
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .world import audit_world_configuration
from .organization_audit import audit_society_and_organizations

REQUIRED_MEMORY_FILES = ("index.md", "pamiec.md", "osobowosc.md", "profil.json")
AGENT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$")


@dataclass
class AuditReport:
    agents: list[dict[str, str]] = field(default_factory=list)
    organizations: dict[str, dict[str, str]] = field(default_factory=dict)
    hr_records: dict[str, dict[str, str]] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    status_counts: Counter = field(default_factory=Counter)
    launchable_agents: list[str] = field(default_factory=list)
    launchability_reasons: dict[str, list[str]] = field(default_factory=dict)
    world_status: str = "UNKNOWN"
    module_count: int = 0
    position_count: int = 0
    organization_audit_counts: dict[str, int] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors

    def summary(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "agent_count": len(self.agents),
            "unique_agent_ids": len({a.get("agent_id", "") for a in self.agents}),
            "hr_count": len(self.hr_records),
            "status_counts": dict(self.status_counts),
            "launchable_count": len(self.launchable_agents),
            "blocked_agent_count": sum(bool(reasons) for reasons in self.launchability_reasons.values()),
            "launch_blockers": dict(Counter(
                reason
                for reasons in self.launchability_reasons.values()
                for reason in reasons
            )),
            "world_status": self.world_status,
            "module_count": self.module_count,
            "position_count": self.position_count,
            "organization_audit_counts": self.organization_audit_counts,
            "errors": self.errors,
            "warnings": self.warnings,
        }


class RegistryLoader:
    """Read-only loader. It never writes registry, HR or memory files."""

    def __init__(self, root: Path):
        self.root = Path(root).resolve()

    @staticmethod
    def _read_csv(path: Path) -> list[dict[str, str]]:
        if not path.is_file():
            raise FileNotFoundError(f"Missing required CSV: {path}")
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            return list(csv.DictReader(stream))

    @staticmethod
    def _read_json(path: Path) -> dict[str, Any]:
        with path.open("r", encoding="utf-8") as stream:
            value = json.load(stream)
        if not isinstance(value, dict):
            raise ValueError(f"JSON root must be an object: {path}")
        return value

    def load(self) -> AuditReport:
        report = AuditReport()
        try:
            agents = self._read_csv(self.root / "society/registry/agents.csv")
            org_rows = self._read_csv(self.root / "organizations/REGISTRY.csv")
        except (OSError, ValueError, csv.Error) as exc:
            report.errors.append(str(exc))
            return report

        report.agents = agents
        ids = [row.get("agent_id", "").strip() for row in agents]
        duplicates = sorted({item for item in ids if item and ids.count(item) > 1})
        if duplicates:
            report.errors.append("Duplicate agent IDs: " + ", ".join(duplicates))
        if any(not item or not AGENT_ID_RE.fullmatch(item) for item in ids):
            report.errors.append("One or more agent IDs are empty or invalid.")

        for row in org_rows:
            org_id = row.get("organization_id", "").strip()
            if not org_id:
                report.errors.append("Organization registry contains an empty organization_id.")
            elif org_id in report.organizations:
                report.errors.append(f"Duplicate organization ID: {org_id}")
            else:
                report.organizations[org_id] = row

        hr_files = sorted((self.root / "organizations/corporations").glob("*/HR/pracownicy.csv"))
        for path in hr_files:
            try:
                rows = self._read_csv(path)
            except (OSError, ValueError, csv.Error) as exc:
                report.errors.append(str(exc))
                continue
            org_id = path.parts[-3]
            for hr_row in rows:
                employee_id = hr_row.get("employee_id", "").strip()
                if not employee_id:
                    report.errors.append(f"Empty employee_id in {path.relative_to(self.root)}")
                    continue
                if employee_id in report.hr_records:
                    report.errors.append(f"Employee appears in multiple HR records: {employee_id}")
                else:
                    normalized = dict(hr_row)
                    normalized["_organization_id"] = org_id
                    report.hr_records[employee_id] = normalized

        for row in agents:
            agent_id = row.get("agent_id", "").strip()
            if not agent_id:
                continue
            employment_status = row.get("employment_status", "").strip()
            report.status_counts[employment_status or "(empty)"] += 1

            memory_rel = row.get("memory_path", "").strip().rstrip("/")
            expected_rel = f"personal_memory/{agent_id}"
            if memory_rel != expected_rel:
                report.errors.append(f"{agent_id}: memory_path must be {expected_rel}/, got {memory_rel!r}")
            memory_dir = (self.root / expected_rel).resolve()
            if self.root not in memory_dir.parents:
                report.errors.append(f"{agent_id}: memory path escapes repository root.")
                continue

            for filename in REQUIRED_MEMORY_FILES:
                if not (memory_dir / filename).is_file():
                    report.errors.append(f"{agent_id}: missing memory file {filename}")

            profile_path = memory_dir / "profil.json"
            if profile_path.is_file():
                try:
                    profile = self._read_json(profile_path)
                    if profile.get("agent_id") != agent_id:
                        report.errors.append(f"{agent_id}: profil.json agent_id mismatch.")
                except (OSError, ValueError, json.JSONDecodeError) as exc:
                    report.errors.append(f"{agent_id}: invalid profil.json: {exc}")

            # Unemployed people may retain a historical HR identifier. It is not
            # a live HR relationship and must not be required to resolve.
            hr_id = row.get("hr_employee_id", "").strip()
            if employment_status == "unemployed":
                if hr_id and hr_id in report.hr_records:
                    report.errors.append(f"{agent_id}: unemployed agent still appears in an HR register.")
            elif hr_id:
                hr = report.hr_records.get(hr_id)
                if hr is None:
                    report.errors.append(f"{agent_id}: active/pending HR reference {hr_id} does not exist.")
                else:
                    if hr.get("employment_status", "").strip() != employment_status:
                        report.errors.append(f"{agent_id}: Society/HR employment status mismatch.")
                    if hr.get("_organization_id") not in report.organizations:
                        report.errors.append(f"{agent_id}: HR organization is missing from organization registry.")
            elif employment_status != "unemployed":
                report.errors.append(f"{agent_id}: non-unemployed agent has no HR employee reference.")

            current_org = row.get("current_organization_id", "").strip()
            if current_org and current_org not in report.organizations:
                report.errors.append(f"{agent_id}: unknown current organization {current_org}.")
            pending_org = row.get("pending_organization_id", "").strip()
            if pending_org and pending_org not in report.organizations:
                report.errors.append(f"{agent_id}: unknown pending organization {pending_org}.")

            org = report.organizations.get(current_org, {})
            blockers = []
            if employment_status != "active_working_assignment":
                blockers.append(
                    f"employment_status={employment_status or '(empty)'} "
                    "(wymagane active_working_assignment)"
                )
            if not current_org:
                blockers.append("brak current_organization_id")
            elif current_org not in report.organizations:
                blockers.append(f"nieznana organizacja: {current_org}")
            elif org.get("agents_enabled", "").strip().lower() != "true":
                blockers.append(f"organizacja {current_org} ma agents_enabled=false")
            runtime_status = row.get("runtime_status", "").strip()
            if runtime_status != "verified":
                blockers.append(
                    f"tożsamość runtime niepotwierdzona (runtime_status={runtime_status or '(empty)'}, wymagane verified)"
                )
            report.launchability_reasons[agent_id] = blockers
            if not blockers:
                report.launchable_agents.append(agent_id)

        org_audit = audit_society_and_organizations(self.root, agents, report.organizations, report.hr_records)
        report.errors.extend(org_audit.errors)
        report.warnings.extend(org_audit.warnings)
        report.position_count = org_audit.position_count
        report.organization_audit_counts = org_audit.counts

        world_audit = audit_world_configuration(self.root)
        report.errors.extend(world_audit.errors)
        report.warnings.extend(world_audit.warnings)
        report.module_count = world_audit.module_count
        world = world_audit.world
        if world is None:
            report.launchable_agents.clear()
            return report

        report.world_status = world.get("runtime_status", "UNKNOWN")
        if report.world_status != "RUNNING":
            report.warnings.append(
                "World simulation is not RUNNING; standalone agent work cycles remain available."
            )
        if world.get("agent_autostart_enabled") is not False:
            report.warnings.append("Autostart is not explicitly false; review before runtime.")
        if world.get("financial_operations_enabled") is not False:
            report.warnings.append("Financial operations are enabled; finance runtime is not part of this manager.")

        return report
