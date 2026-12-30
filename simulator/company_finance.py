from __future__ import annotations

from collections import defaultdict
from typing import Any

from .economy import EconomySimulator
from .engine import SimulationEngine, SimulationError
from .store import utc_iso


_ACCOUNT_TYPES = ("ASSET", "LIABILITY", "EQUITY", "REVENUE", "EXPENSE")


def _format_signed_srt(amount_minor: int) -> str:
    sign = "-" if amount_minor < 0 else ""
    absolute = abs(amount_minor)
    return f"{sign}{absolute // 100}.{absolute % 100:02d}"


class CompanyFinanceSimulator:
    """Read-only organization financial statements derived from the SRT ledger."""

    def __init__(self, engine: SimulationEngine):
        if not engine.sandbox:
            raise SimulationError(
                "Company financial reporting is restricted to the isolated sandbox."
            )
        self.engine = engine
        self.economy = EconomySimulator(engine)

    def _organizations(self) -> list[dict[str, Any]]:
        organizations = []
        for entity in self.engine.state["entities"].values():
            if entity.get("entity_type") != "organization":
                continue
            attributes = entity.get("attributes", {})
            organization_id = attributes.get("organization_id")
            if not isinstance(organization_id, str) or not organization_id.strip():
                continue
            organizations.append({
                "organization_id": organization_id,
                "name": attributes.get("name") or organization_id,
                "type": attributes.get("type", ""),
                "status": attributes.get("status", entity.get("status", "")),
                "financial_operations_enabled": (
                    str(attributes.get("financial_operations_enabled", "")).lower()
                    == "true"
                ),
            })
        return sorted(organizations, key=lambda item: item["organization_id"])

    def _organization_report(
        self,
        organization: dict[str, Any],
        accounts: list[dict[str, Any]],
        transactions: list[dict[str, Any]],
        entries: list[dict[str, Any]],
        ledger: Any,
    ) -> dict[str, Any]:
        organization_id = organization["organization_id"]
        organization_accounts = [
            account for account in accounts
            if account["owner_type"] == "ORGANIZATION"
            and account["owner_id"] == organization_id
        ]
        account_ids = {item["account_id"] for item in organization_accounts}
        account_index = {item["account_id"]: item for item in organization_accounts}

        balances: dict[str, int] = {account_type: 0 for account_type in _ACCOUNT_TYPES}
        account_rows = []
        for account in sorted(organization_accounts, key=lambda item: item["account_id"]):
            balance = ledger.balances_minor.get(account["account_id"], 0)
            balances[account["account_type"]] += balance
            account_rows.append({
                "account_id": account["account_id"],
                "account_type": account["account_type"],
                "status": account["status"],
                "balance_minor": balance,
                "balance_srt": _format_signed_srt(balance),
            })

        transaction_index = {item["transaction_id"]: item for item in transactions}
        entries_by_transaction: dict[str, list[dict[str, str]]] = defaultdict(list)
        account_movement: dict[str, dict[str, int]] = defaultdict(
            lambda: {"debit_postings_minor": 0, "credit_postings_minor": 0}
        )
        for entry in entries:
            if entry["account_id"] not in account_ids:
                continue
            amount = int(entry["amount_minor"])
            if entry["side"] == "DEBIT":
                account_movement[entry["account_id"]]["debit_postings_minor"] += amount
            else:
                account_movement[entry["account_id"]]["credit_postings_minor"] += amount
            entries_by_transaction[entry["transaction_id"]].append(entry)

        activity_by_type: dict[str, dict[str, int]] = defaultdict(
            lambda: {
                "transaction_count": 0,
                "asset_inflows_minor": 0,
                "asset_outflows_minor": 0,
                "net_asset_change_minor": 0,
            }
        )
        involved_transactions = []
        transaction_count = 0
        for transaction_id, organization_entries in sorted(entries_by_transaction.items()):
            transaction = transaction_index[transaction_id]
            transaction_count += 1
            transaction_type = transaction["transaction_type"]
            asset_delta = 0
            for entry in organization_entries:
                account = account_index[entry["account_id"]]
                if account["account_type"] != "ASSET":
                    continue
                amount = int(entry["amount_minor"])
                asset_delta += amount if entry["side"] == "DEBIT" else -amount

            activity = activity_by_type[transaction_type]
            activity["transaction_count"] += 1
            activity["net_asset_change_minor"] += asset_delta
            if asset_delta > 0:
                activity["asset_inflows_minor"] += asset_delta
            elif asset_delta < 0:
                activity["asset_outflows_minor"] += -asset_delta

            involved_transactions.append({
                "transaction_id": transaction_id,
                "operation_id": transaction["operation_id"],
                "timestamp": transaction["timestamp"],
                "transaction_type": transaction_type,
                "reference": transaction["reference"],
                "asset_inflow_minor": max(0, asset_delta),
                "asset_outflow_minor": max(0, -asset_delta),
                "net_asset_change_minor": asset_delta,
            })

        account_movement_rows = []
        for account in account_rows:
            movement = account_movement[account["account_id"]]
            account_movement_rows.append({
                **account,
                **movement,
                "net_posting_change_minor": (
                    movement["debit_postings_minor"]
                    - movement["credit_postings_minor"]
                    if account["account_type"] in {"ASSET", "EXPENSE"}
                    else movement["credit_postings_minor"]
                    - movement["debit_postings_minor"]
                ),
            })

        assets = balances["ASSET"]
        liabilities = balances["LIABILITY"]
        equity = balances["EQUITY"]
        revenue = balances["REVENUE"]
        expenses = balances["EXPENSE"]
        recorded_result = revenue - expenses
        accounting_residual = assets + expenses - liabilities - equity - revenue
        asset_inflows = sum(
            item["asset_inflows_minor"] for item in activity_by_type.values()
        )
        asset_outflows = sum(
            item["asset_outflows_minor"] for item in activity_by_type.values()
        )

        return {
            **organization,
            "currency": "SRT",
            "account_count": len(account_rows),
            "accounts": account_rows,
            "account_movements": account_movement_rows,
            "balance_sheet": {
                "assets_minor": assets,
                "assets_srt": _format_signed_srt(assets),
                "liabilities_minor": liabilities,
                "liabilities_srt": _format_signed_srt(liabilities),
                "equity_minor": equity,
                "equity_srt": _format_signed_srt(equity),
                "net_assets_minor": assets - liabilities,
                "net_assets_srt": _format_signed_srt(assets - liabilities),
            },
            "income_statement": {
                "recorded_revenue_minor": revenue,
                "recorded_revenue_srt": _format_signed_srt(revenue),
                "recorded_expenses_minor": expenses,
                "recorded_expenses_srt": _format_signed_srt(expenses),
                "recorded_result_minor": recorded_result,
                "recorded_result_srt": _format_signed_srt(recorded_result),
                "complete_profitability_statement": False,
            },
            "ledger_reconciliation": {
                "accounting_identity_residual_minor": accounting_residual,
                "accounting_identity_residual_srt": _format_signed_srt(accounting_residual),
                "accounting_identity_balanced": accounting_residual == 0,
                "basis": "POSTED_ACCOUNT_BALANCES_ONLY",
            },
            "asset_activity": {
                "transaction_count": transaction_count,
                "gross_inflows_minor": asset_inflows,
                "gross_inflows_srt": _format_signed_srt(asset_inflows),
                "gross_outflows_minor": asset_outflows,
                "gross_outflows_srt": _format_signed_srt(asset_outflows),
                "net_change_minor": asset_inflows - asset_outflows,
                "net_change_srt": _format_signed_srt(asset_inflows - asset_outflows),
                "by_transaction_type": {
                    key: {
                        **value,
                        "asset_inflows_srt": _format_signed_srt(value["asset_inflows_minor"]),
                        "asset_outflows_srt": _format_signed_srt(value["asset_outflows_minor"]),
                        "net_asset_change_srt": _format_signed_srt(value["net_asset_change_minor"]),
                    }
                    for key, value in sorted(activity_by_type.items())
                },
                "transactions": involved_transactions,
            },
            "reporting_limitations": [
                "Revenue and expenses include only balances posted to REVENUE and EXPENSE accounts.",
                "Priced customer and intercompany settlements recognize seller revenue and buyer purchase expense in the same signed journal transaction.",
                "Payroll payments recognize gross employer wage expense and gross employee wage income; employee withholding expense, employer tax payable and government tax revenue are posted through the signed payroll and remittance journals.",
                "The recorded result is not a complete profit-and-loss statement until production costs, inventory consumption, cost of goods sold and other business flows post their accounting recognition entries.",
                "Inventory quantities and physical assets are not valued by this ledger report.",
            ],
            "official_world_modified": False,
        }

    def report(self, organization_id: str | None = None) -> dict[str, Any]:
        organizations = self._organizations()
        if organization_id is not None:
            if not isinstance(organization_id, str) or not organization_id.strip():
                raise SimulationError("organization_id must be a non-empty string.")
            organizations = [
                item for item in organizations
                if item["organization_id"] == organization_id.strip()
            ]
            if not organizations:
                raise SimulationError(f"Unknown organization: {organization_id}")

        accounts, transactions, entries, ledger = self.economy._load_snapshot()
        reports = [
            self._organization_report(
                organization, accounts, transactions, entries, ledger,
            )
            for organization in organizations
        ]
        balance_fields = {
            "ASSET": ("balance_sheet", "assets_minor"),
            "LIABILITY": ("balance_sheet", "liabilities_minor"),
            "EQUITY": ("balance_sheet", "equity_minor"),
            "REVENUE": ("income_statement", "recorded_revenue_minor"),
            "EXPENSE": ("income_statement", "recorded_expenses_minor"),
        }
        type_totals = {
            account_type: sum(
                item[section][field] for item in reports
            )
            for account_type, (section, field) in balance_fields.items()
        }
        totals = {
            "organizations": len(reports),
            "organizations_with_accounts": sum(item["account_count"] > 0 for item in reports),
            "accounts": sum(item["account_count"] for item in reports),
            "asset_balances_minor": type_totals["ASSET"],
            "liability_balances_minor": type_totals["LIABILITY"],
            "equity_balances_minor": type_totals["EQUITY"],
            "recorded_revenue_minor": type_totals["REVENUE"],
            "recorded_expenses_minor": type_totals["EXPENSE"],
            "recorded_result_minor": type_totals["REVENUE"] - type_totals["EXPENSE"],
            "asset_inflows_minor": sum(item["asset_activity"]["gross_inflows_minor"] for item in reports),
            "asset_outflows_minor": sum(item["asset_activity"]["gross_outflows_minor"] for item in reports),
        }
        for key in (
            "asset_balances_minor",
            "liability_balances_minor",
            "equity_balances_minor",
            "recorded_revenue_minor",
            "recorded_expenses_minor",
            "recorded_result_minor",
            "asset_inflows_minor",
            "asset_outflows_minor",
        ):
            totals[key.replace("_minor", "_srt")] = _format_signed_srt(totals[key])

        result = {
            "mode": "SANDBOX",
            "simulation_time": utc_iso(self.engine.simulation_time),
            "currency": "SRT",
            "statement_basis": "POSTED_ACCOUNT_BALANCES_ONLY",
            "organizations": reports,
            "totals": totals,
            "complete_profitability_reporting": False,
            "official_world_modified": False,
        }
        if organization_id is not None:
            result["organization"] = reports[0]
        return result
