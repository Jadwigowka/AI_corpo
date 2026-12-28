from __future__ import annotations

import csv
import json
import io
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .domain_validation import validate_application_registries
from .employment_validation import validate_hired_employment_consistency
from .economy_ledger import (
    ACCOUNTS_PATH,
    JOURNAL_PATH,
    TRANSACTIONS_PATH,
    validate_economy_ledger,
)

_ORG_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{1,63}$")


@dataclass(frozen=True, slots=True)
class PlatformModule:
    module_id: str
    label: str
    status: str
    detail: str


@dataclass(slots=True)
class PlatformAuditReport:
    ok: bool = True
    modules: list[PlatformModule] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    world_config: dict[str, Any] = field(default_factory=dict)

    def summary(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "counts": dict(self.counts),
            "modules": [
                {"id": item.module_id, "label": item.label, "status": item.status, "detail": item.detail}
                for item in self.modules
            ],
            "errors": list(self.errors),
            "warnings": list(self.warnings),
        }


class PlatformAuditor:
    """Read-only cross-domain audit. It never writes or activates any subsystem."""

    REQUIRED_FILES = {
        "government_law": "government/LAWS/FOUNDATIONAL_LAW.md",
        "owner_approval": "government/LAWS/OWNER_APPROVAL_POLICY.md",
        "labor_policy": "economy/LABOR_AND_COST_OF_LIVING.md",
        "issuance_policy": "economy/issuance/README.md",
        "shared_memory": "shared_memory/README.md",
        "applications": "society/applications/APPLICATIONS.csv",
        "openings": "society/applications/RECRUITMENT_OPENINGS.csv",
        "economy_accounts": ACCOUNTS_PATH,
        "economy_transactions": TRANSACTIONS_PATH,
        "economy_journal": JOURNAL_PATH,
        "economy_ledger_policy": "economy/ledger/README.md",
        "simulator_reward_policy": "simulator_development/REWARD_POLICY.md",
        "simulator_reward_register": "simulator_development/REWARDS.csv",
    }

    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()

    def run(self) -> PlatformAuditReport:
        report = PlatformAuditReport()
        config_path = self.root / "core/WORLD_CONFIG.json"
        try:
            config = json.loads(config_path.read_text(encoding="utf-8"))
            if not isinstance(config, dict):
                raise ValueError("WORLD_CONFIG root must be an object.")
            report.world_config = config
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            report.errors.append(f"WORLD_CONFIG: {exc}")
            report.ok = False
            return report

        self._check_safety_invariants(report, config)
        self._count_registries(report)
        self._check_required_files(report)
        self._validate_recruitment(report)
        self._validate_economy_ledger(report)
        self._build_modules(report, config)
        report.ok = not report.errors
        return report

    @staticmethod
    def _check_safety_invariants(report: PlatformAuditReport, config: dict[str, Any]) -> None:
        required = {
            "runtime_status": "STOPPED",
            "currency_status": "INACTIVE",
            "government_status": "INACTIVE",
            "banking_status": "INACTIVE",
            "society_status": "INACTIVE",
            "politics_status": "INACTIVE",
            "financial_operations_enabled": False,
            "currency_issuance_enabled": False,
            "owner_approval_required_for_issuance": True,
            "agent_autostart_enabled": False,
        }
        for key, expected in required.items():
            if config.get(key) != expected:
                report.errors.append(f"Safety invariant violated: {key} must be {expected!r}.")
        for org_id, status in config.get("organizations", {}).items():
            if status == "INACTIVE":
                continue
            if org_id != "AI-CORPO-000" or status != "EXISTING_ORGANIZATION":
                report.warnings.append(f"Organization {org_id} has non-default status {status!r}; verify activation policy.")

    def _count_registries(self, report: PlatformAuditReport) -> None:
        csv_paths = {
            "agents": "society/registry/agents.csv",
            "organizations": "organizations/REGISTRY.csv",
            "applications": "society/applications/APPLICATIONS.csv",
            "recruitment_openings": "society/applications/RECRUITMENT_OPENINGS.csv",
            "economy_accounts": ACCOUNTS_PATH,
            "economy_transactions": TRANSACTIONS_PATH,
            "economy_journal_entries": JOURNAL_PATH,
            "simulator_development_rewards": "simulator_development/REWARDS.csv",
        }
        for label, relative in csv_paths.items():
            path = self.root / relative
            try:
                with path.open("r", encoding="utf-8-sig", newline="") as stream:
                    report.counts[label] = sum(1 for _ in csv.DictReader(stream))
            except (OSError, csv.Error) as exc:
                report.errors.append(f"{relative}: {exc}")

        hr_files = sorted((self.root / "organizations/corporations").glob("*/HR/pracownicy.csv"))
        report.counts["hr_records"] = 0
        for path in hr_files:
            try:
                with path.open("r", encoding="utf-8-sig", newline="") as stream:
                    report.counts["hr_records"] += sum(1 for _ in csv.DictReader(stream))
            except (OSError, csv.Error) as exc:
                report.errors.append(f"{path.relative_to(self.root)}: {exc}")

    def _check_required_files(self, report: PlatformAuditReport) -> None:
        for label, relative in self.REQUIRED_FILES.items():
            if not (self.root / relative).is_file():
                report.errors.append(f"Required platform file is missing ({label}): {relative}")

    def _validate_recruitment(self, report: PlatformAuditReport) -> None:
        relative_paths = (
            "society/applications/APPLICATIONS.csv",
            "society/applications/RECRUITMENT_OPENINGS.csv",
            "society/registry/agents.csv",
            "organizations/REGISTRY.csv",
        )
        files: dict[str, str] = {}
        try:
            for relative in relative_paths:
                files[relative] = (self.root / relative).read_text(encoding="utf-8-sig")
            organization_rows = list(csv.DictReader(io.StringIO(files["organizations/REGISTRY.csv"])))
            for organization in organization_rows:
                if organization.get("type", "").strip() != "CORPORATION":
                    continue
                organization_id = (organization.get("organization_id") or "").strip()
                if not _ORG_ID.fullmatch(organization_id):
                    raise ValueError("Organizations registry contains an unsafe organization_id.")
                for suffix in ("pracownicy.csv", "stanowiska.csv"):
                    relative = (
                        f"organizations/corporations/{organization_id}/HR/{suffix}"
                    )
                    files[relative] = (self.root / relative).read_text(encoding="utf-8-sig")
            validate_application_registries(files, allow_hired=True)
            validate_hired_employment_consistency(files)
        except (OSError, ValueError, csv.Error) as exc:
            report.errors.append(f"Recruitment registries/employment consistency: {exc}")

    def _validate_economy_ledger(self, report: PlatformAuditReport) -> None:
        try:
            files = {
                path: (self.root / path).read_text(encoding="utf-8-sig")
                for path in (ACCOUNTS_PATH, TRANSACTIONS_PATH, JOURNAL_PATH)
            }
            ledger = validate_economy_ledger(files)
            report.counts["economy_balances"] = len(ledger.balances_minor)
            if ledger.transaction_count == 0:
                report.warnings.append("Economy ledger is structurally valid but empty; no SRT balances or transactions exist.")
        except (OSError, ValueError, csv.Error) as exc:
            report.errors.append(f"Economy ledger validation: {exc}")

    @staticmethod
    def _build_modules(report: PlatformAuditReport, config: dict[str, Any]) -> None:
        modules = [
            ("core", "Core / czas świata", config.get("runtime_status", "UNKNOWN"), "Konfiguracja i stan symulacji."),
            ("organizations", "Korporacje", "REGISTERED_INACTIVE", "Organizacje są zarejestrowane; agenci i operacje finansowe pozostają wyłączone."),
            ("society", "Społeczeństwo i HR", config.get("society_status", "UNKNOWN"), "Rejestry są odczytywane; zapisy HR i zatrudnienia nie są podłączone."),
            ("recruitment", "Rekrutacja", "READ_ONLY_VALIDATED", "Rejestry aplikacji i naborów są walidowane; zapis nie jest dostępny z GUI."),
            ("government", "Rząd i prawo", config.get("government_status", "UNKNOWN"), "Struktura i dokumenty prawne są projektowe; brak organów wykonawczych."),
            ("economy", "Gospodarka i płace", "LEDGER_SCHEMA_READY_INACTIVE", "Księga podwójnego zapisu jest walidowana; rejestry kont, transakcji i journal pozostają puste; brak sald i operacji finansowych."),
            ("banking", "Bankowość", config.get("banking_status", "UNKNOWN"), "Brak aktywnych banków, kont i kredytów."),
            ("politics", "Polityka i wybory", config.get("politics_status", "UNKNOWN"), "Brak aktywnych partii, wyborów i parlamentarnych zapisów."),
            ("communication", "Komunikacja agentów", config.get("communication_status", "UNKNOWN"), "Lokalna poczta managera; brak gwarancji dostarczenia i izolacji OS."),
            ("shared_memory", "Pamięć wspólna", "DESIGN_ONLY", "Dokumentacja istnieje; pamięć nie jest automatycznie podłączona."),
            ("audit", "Audyt i kopie", config.get("audit_status", "UNKNOWN"), "Audyt rejestrów i narzędzia snapshot/restore; backup poza repo nie skonfigurowany."),
        ]
        report.modules = [
            PlatformModule(module_id, label, status, detail)
            for module_id, label, status, detail in modules
        ]
