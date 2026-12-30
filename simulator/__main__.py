from __future__ import annotations

import argparse
import json
from getpass import getpass
from datetime import timedelta
from pathlib import Path

from .bootstrap import seed_registry_snapshot
from .companies import CompanySimulator
from .company_finance import CompanyFinanceSimulator
from .economy import EconomySimulator
from .government import GovernmentError, GovernmentSimulator
from .government_execution import GovernmentExecutionError, GovernmentExecutionSimulator
from .engine import SimulationEngine, SimulationError
from .intercompany import IntercompanySimulator
from .legislation import LegislationError, LegislationSimulator
from .logistics import LogisticsSimulator
from .politics import PoliticsError, PoliticsSimulator
from .payroll import PayrollSimulator
from .parliament import ParliamentError, ParliamentSimulator
from .transport import TransportSimulator
from .world_report import WorldReportSimulator
from .store import IntegrityError, utc_iso


def _json(value) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2))


def main() -> int:
    parser = argparse.ArgumentParser(description="AI Society deterministic simulation engine")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--status", action="store_true", help="Show world or sandbox status")
    modes.add_argument("--audit", action="store_true", help="Verify event log integrity and replay")
    modes.add_argument("--sandbox-step-hours", type=float, metavar="HOURS", help="Advance isolated sandbox time")
    modes.add_argument("--sandbox-step-days", type=float, metavar="DAYS", help="Advance isolated sandbox time")
    modes.add_argument("--sandbox-seed-registries", action="store_true", help="Import read-only registry snapshots into the isolated sandbox")
    modes.add_argument("--gui", action="store_true", help="Open the local company simulation window in an isolated sandbox")
    modes.add_argument("--sandbox-company-report", action="store_true", help="Show company, workforce and work-queue reports")
    modes.add_argument("--sandbox-company-finance-report", nargs="?", const="*", metavar="ORG_ID", help="Show read-only SRT ledger financial statements for one organization or all organizations")
    modes.add_argument("--sandbox-world-report", action="store_true", help="Show one read-only report across companies, company finances, payroll, public budget, economy, politics, parliament, government and laws")
    modes.add_argument("--sandbox-configure-owner-auth", action="store_true", help="Configure the local owner secret for treasury and issuance approvals")
    modes.add_argument("--sandbox-economy-report", action="store_true", help="Show SRT accounts and balances in the isolated sandbox")
    modes.add_argument("--sandbox-payroll-report", action="store_true", help="Show owner-approved salary policies and completed payroll batches")
    modes.add_argument("--sandbox-payroll-set-salary", nargs=5, metavar=("ORG_ID", "EMPLOYEE_ID", "MONTHLY_MINOR", "EFFECTIVE_MONTH", "APPROVAL_REFERENCE"), help="Set an owner-approved monthly salary in SRT minor units")
    modes.add_argument("--sandbox-payroll-set-tax-policy", nargs=7, metavar=("POLICY_ID", "ORG_ID", "RATE_BPS", "EFFECTIVE_MONTH", "GOV_ACCOUNT_ID", "TAX_LAW_ID", "APPROVAL_REFERENCE"), help="Set owner-approved payroll withholding backed by an active TAXATION law")
    modes.add_argument("--sandbox-payroll-reverse-withholding", nargs=2, metavar=("TRANSACTION_ID", "REASON"), help="Reverse an owner-authorized payroll withholding transfer")
    modes.add_argument("--sandbox-payroll-preview", nargs=3, metavar=("ORG_ID", "PERIOD", "SOURCE_ACCOUNT_ID"), help="Preview payroll costs and available funds without posting payments")
    modes.add_argument("--sandbox-payroll-run", nargs=3, metavar=("ORG_ID", "PERIOD", "SOURCE_ACCOUNT_ID"), help="Execute an owner-authorized monthly SRT payroll batch")
    modes.add_argument("--sandbox-public-budget-report", action="store_true", help="Show government SRT budget balances, reservations, tax receipts and expenditures")
    modes.add_argument("--sandbox-banking-report", action="store_true", help="Show bank accounts, loan commitments, outstanding principal and interest estimates")
    modes.add_argument("--sandbox-politics-report", action="store_true", help="Show sandbox political parties and election status")
    modes.add_argument("--sandbox-politics-create-party", nargs=4, metavar=("PARTY_ID", "NAME", "PLATFORM", "APPROVAL_REFERENCE"), help="Create an owner-approved sandbox political party")
    modes.add_argument("--sandbox-politics-create-election", nargs=7, metavar=("ELECTION_ID", "TITLE", "SEATS", "THRESHOLD_BPS", "OPENS_AT", "CLOSES_AT", "APPROVAL_REFERENCE"), help="Create an owner-approved sandbox election")
    modes.add_argument("--sandbox-politics-register-candidate", nargs=5, metavar=("ELECTION_ID", "CANDIDATE_ID", "PARTY_ID", "DISPLAY_NAME", "PROGRAM"), help="Register a candidate in a DRAFT election")
    modes.add_argument("--sandbox-politics-register-voter", nargs=2, metavar=("ELECTION_ID", "VOTER_REFERENCE"), help="Issue a one-use voter token; the token is shown only once")
    modes.add_argument("--sandbox-politics-open-election", metavar="ELECTION_ID", help="Open a scheduled election after candidate and voter registration")
    modes.add_argument("--sandbox-politics-cast-ballot", nargs=2, metavar=("ELECTION_ID", "CANDIDATE_ID"), help="Cast a ballot using a hidden one-use voter token")
    modes.add_argument("--sandbox-politics-close-election", metavar="ELECTION_ID", help="Close an election after its configured end time")
    modes.add_argument("--sandbox-politics-certify-election", metavar="ELECTION_ID", help="Certify and freeze the audited election result")
    modes.add_argument("--sandbox-politics-results", metavar="ELECTION_ID", help="Show the certified election result")
    modes.add_argument("--sandbox-parliament-report", action="store_true", help="Show elected parliament and bills in the sandbox")
    modes.add_argument("--sandbox-parliament-create", nargs=4, metavar=("PARLIAMENT_ID", "ELECTION_ID", "TERM_START", "TERM_END"), help="Form a parliament from a certified election result")
    modes.add_argument("--sandbox-parliament-register-member-token", nargs=2, metavar=("PARLIAMENT_ID", "MEMBER_ID"), help="Issue a one-use credential to an elected parliament member")
    modes.add_argument("--sandbox-parliament-introduce-bill", nargs=5, metavar=("PARLIAMENT_ID", "BILL_ID", "TITLE", "CATEGORY", "BILL_TEXT"), help="Introduce a bill using an elected member credential")
    modes.add_argument("--sandbox-parliament-open-bill-vote", nargs=5, metavar=("BILL_ID", "OPENS_AT", "CLOSES_AT", "QUORUM_BPS", "PASSAGE_BPS"), help="Owner-authorize parliamentary bill voting")
    modes.add_argument("--sandbox-parliament-cast-bill-vote", nargs=2, metavar=("BILL_ID", "CHOICE"), help="Cast FOR, AGAINST or ABSTAIN using a hidden member token")
    modes.add_argument("--sandbox-parliament-close-bill-vote", metavar="BILL_ID", help="Close a parliamentary bill vote after its deadline")
    modes.add_argument("--sandbox-parliament-certify-bill-vote", metavar="BILL_ID", help="Certify the recorded parliamentary bill vote")
    modes.add_argument("--sandbox-parliament-bill", metavar="BILL_ID", help="Show a sandbox bill and its vote status")
    modes.add_argument("--sandbox-government-report", action="store_true", help="Show sandbox cabinets and confidence vote results")
    modes.add_argument("--sandbox-government-execution-report", action="store_true", help="Show ministry directive execution progress in the company work queue")
    modes.add_argument("--sandbox-government-execute-directive", nargs=3, metavar=("DIRECTIVE_ID", "ORG_ID", "DEPARTMENT"), help="Create an owner-authorized company work item for an approved ministry directive")
    modes.add_argument("--sandbox-government-assign-directive", nargs=2, metavar=("DIRECTIVE_ID", "EMPLOYEE_ID"), help="Assign an approved directive work item to an active employee of its target organization")
    modes.add_argument("--sandbox-government", metavar="GOVERNMENT_ID", help="Show a sandbox government cabinet")
    modes.add_argument("--sandbox-government-propose", nargs=5, metavar=("GOVERNMENT_ID", "PARLIAMENT_ID", "PRIME_MINISTER_ID", "MINISTERS_JSON", "APPROVAL_REFERENCE"), help="Propose an elected-member cabinet for parliamentary confidence")
    modes.add_argument("--sandbox-government-open-confidence-vote", nargs=5, metavar=("GOVERNMENT_ID", "OPENS_AT", "CLOSES_AT", "QUORUM_BPS", "PASSAGE_BPS"), help="Owner-authorize a parliamentary cabinet confidence vote")
    modes.add_argument("--sandbox-government-cast-confidence-vote", nargs=2, metavar=("GOVERNMENT_ID", "CHOICE"), help="Cast FOR, AGAINST or ABSTAIN using an elected member token")
    modes.add_argument("--sandbox-government-close-confidence-vote", metavar="GOVERNMENT_ID", help="Close a confidence vote after its configured deadline")
    modes.add_argument("--sandbox-government-certify-confidence-vote", metavar="GOVERNMENT_ID", help="Certify the confidence vote and determine whether the cabinet takes office")
    modes.add_argument("--sandbox-government-open-no-confidence-vote", nargs=6, metavar=("GOVERNMENT_ID", "MOTION_ID", "OPENS_AT", "CLOSES_AT", "QUORUM_BPS", "PASSAGE_BPS"), help="Owner-authorize a parliamentary no-confidence vote against an active cabinet")
    modes.add_argument("--sandbox-government-cast-no-confidence-vote", nargs=3, metavar=("GOVERNMENT_ID", "MOTION_ID", "CHOICE"), help="Cast FOR, AGAINST or ABSTAIN on a no-confidence motion using a parliament token")
    modes.add_argument("--sandbox-government-close-no-confidence-vote", nargs=2, metavar=("GOVERNMENT_ID", "MOTION_ID"), help="Close a no-confidence vote after its configured deadline")
    modes.add_argument("--sandbox-government-certify-no-confidence-vote", nargs=2, metavar=("GOVERNMENT_ID", "MOTION_ID"), help="Certify a no-confidence vote and dismiss a cabinet if it passes")
    modes.add_argument("--sandbox-government-ministries", metavar="GOVERNMENT_ID", help="List cabinet-derived ministries and their elected ministers")
    modes.add_argument("--sandbox-government-ministry-directive", metavar="DIRECTIVE_ID", help="Show a ministry directive and its approval status")
    modes.add_argument("--sandbox-government-propose-ministry-directive", nargs=8, metavar=("GOVERNMENT_ID", "PORTFOLIO", "DIRECTIVE_ID", "TITLE", "INSTRUCTION", "TARGET", "LAW_ID", "REQUEST_REFERENCE"), help="Propose a ministerial directive backed by an active law")
    modes.add_argument("--sandbox-government-approve-ministry-directive", nargs=2, metavar=("DIRECTIVE_ID", "APPROVAL_REFERENCE"), help="Owner-authorize a proposed ministry directive")
    modes.add_argument("--sandbox-government-reject-ministry-directive", nargs=2, metavar=("DIRECTIVE_ID", "REASON"), help="Owner-reject a proposed ministry directive")
    modes.add_argument("--sandbox-laws-report", action="store_true", help="Show promulgated legal acts and their sandbox effective status")
    modes.add_argument("--sandbox-promulgate-bill", nargs=5, metavar=("BILL_ID", "LAW_ID", "CATEGORY", "PUBLICATION_REFERENCE", "EFFECTIVE_AT"), help="Owner-authorize publication of a certified PASSED parliamentary bill")
    modes.add_argument("--sandbox-law", metavar="LAW_ID", help="Show a promulgated legal act and its current status")
    modes.add_argument("--sandbox-repeal-law", nargs=3, metavar=("LAW_ID", "REASON", "REPEAL_REFERENCE"), help="Owner-authorize repeal of a sandbox legal act")
    modes.add_argument("--sandbox-economy-create-loan-contract", nargs=14, metavar=("LOAN_ID", "BANK_ID", "BANK_CASH_ACCOUNT_ID", "BANK_LOAN_ASSET_ACCOUNT_ID", "BANK_INTEREST_REVENUE_ACCOUNT_ID", "BORROWER_OWNER_TYPE", "BORROWER_OWNER_ID", "BORROWER_CASH_ACCOUNT_ID", "BORROWER_LOAN_LIABILITY_ACCOUNT_ID", "BORROWER_INTEREST_EXPENSE_ACCOUNT_ID", "PRINCIPAL_MINOR", "ANNUAL_INTEREST_BPS", "TERM_DAYS", "APPROVAL_REFERENCE"), help="Approve and reserve a bank loan before disbursement")
    modes.add_argument("--sandbox-economy-disburse-loan", metavar="LOAN_ID", help="Disburse an approved SRT bank loan")
    modes.add_argument("--sandbox-economy-repay-loan", nargs=3, metavar=("LOAN_ID", "PAYMENT_MINOR", "PAYMENT_REFERENCE"), help="Record a bank loan repayment with interest and principal split")
    modes.add_argument("--sandbox-economy-cancel-loan-contract", nargs=2, metavar=("LOAN_ID", "REASON"), help="Cancel an undisbursed bank loan and release reserved cash")
    modes.add_argument("--sandbox-economy-open-bank-deposit-account", nargs=9, metavar=("DEPOSIT_ACCOUNT_ID", "BANK_ID", "BANK_CASH_ACCOUNT_ID", "BANK_DEPOSIT_LIABILITY_ACCOUNT_ID", "CUSTOMER_OWNER_TYPE", "CUSTOMER_OWNER_ID", "CUSTOMER_CASH_ACCOUNT_ID", "CUSTOMER_DEPOSIT_ASSET_ACCOUNT_ID", "APPROVAL_REFERENCE"), help="Owner-authorize a linked customer deposit asset and bank deposit liability")
    modes.add_argument("--sandbox-economy-deposit", nargs=3, metavar=("DEPOSIT_ACCOUNT_ID", "AMOUNT_MINOR", "PAYMENT_REFERENCE"), help="Deposit customer SRT cash into a linked bank account")
    modes.add_argument("--sandbox-economy-withdraw", nargs=3, metavar=("DEPOSIT_ACCOUNT_ID", "AMOUNT_MINOR", "PAYMENT_REFERENCE"), help="Withdraw SRT cash from a linked customer bank deposit account")
    modes.add_argument("--sandbox-economy-open-bank-capital-account", nargs=9, metavar=("CAPITAL_ACCOUNT_ID", "BANK_ID", "BANK_CASH_ACCOUNT_ID", "BANK_EQUITY_ACCOUNT_ID", "INVESTOR_OWNER_TYPE", "INVESTOR_OWNER_ID", "INVESTOR_CASH_ACCOUNT_ID", "INVESTOR_INVESTMENT_ASSET_ACCOUNT_ID", "APPROVAL_REFERENCE"), help="Owner-authorize a bank equity and investor capital account relationship")
    modes.add_argument("--sandbox-economy-contribute-bank-capital", nargs=3, metavar=("CAPITAL_ACCOUNT_ID", "AMOUNT_MINOR", "CONTRIBUTION_REFERENCE"), help="Post a signed investor capital contribution into bank cash and equity")
    modes.add_argument("--sandbox-economy-open-account", nargs=4, metavar=("ACCOUNT_ID", "OWNER_TYPE", "OWNER_ID", "ACTOR_ID"), help="Open a zero-balance SRT asset account in the isolated sandbox")
    modes.add_argument("--sandbox-economy-open-account-typed", nargs=5, metavar=("ACCOUNT_ID", "OWNER_TYPE", "OWNER_ID", "ACCOUNT_TYPE", "ACTOR_ID"), help="Open a typed SRT account (ASSET, LIABILITY, EQUITY, REVENUE or EXPENSE)")
    modes.add_argument("--sandbox-economy-transfer", nargs=5, metavar=("SOURCE_ID", "DESTINATION_ID", "AMOUNT_MINOR", "ACTOR_ID", "OPERATION_ID"), help="Transfer existing SRT funds in the isolated sandbox")
    modes.add_argument("--sandbox-economy-init-circulation-account", action="store_true", help="Create the zero-balance central-bank circulation liability account")
    modes.add_argument("--sandbox-economy-request-issuance", nargs=7, metavar=("REQUEST_ID", "REQUESTER_ID", "BENEFICIARY_ACCOUNT_ID", "AMOUNT_MINOR", "PURPOSE", "JUSTIFICATION", "REFERENCE"), help="Submit an SRT issuance proposal; does not create money")
    modes.add_argument("--sandbox-economy-approve-issuance", nargs=3, metavar=("REQUEST_ID", "OWNER_CONFIRMATION", "APPROVAL_REFERENCE"), help="Approve exact SRT issuance terms as the local owner operator")
    modes.add_argument("--sandbox-economy-execute-issuance", nargs=2, metavar=("REQUEST_ID", "EXECUTION_CONFIRMATION"), help="Execute a previously approved SRT issuance as the local owner operator")
    modes.add_argument("--sandbox-economy-create-reward-contract", nargs=7, metavar=("WORK_ITEM_ID", "AGENT_ID", "AGENT_ACCOUNT_ID", "BUDGET_ACCOUNT_ID", "AMOUNT_MINOR", "ACCEPTANCE_CRITERIA", "APPROVAL_REFERENCE"), help="Approve and reserve a fixed development reward before the assigned agent starts work")
    modes.add_argument("--sandbox-economy-pay-development-reward", metavar="WORK_ITEM_ID", help="Retry an owner-approved reward payout after the contracted task was accepted")
    modes.add_argument("--sandbox-economy-set-product-price", nargs=4, metavar=("PRODUCT_ID", "SELLER_ACCOUNT_ID", "UNIT_PRICE_MINOR", "APPROVAL_REFERENCE"), help="Set an owner-approved SRT price for an available company product")
    modes.add_argument("--sandbox-economy-set-sales-tax-policy", nargs=5, metavar=("POLICY_ID", "RATE_BPS", "GOVERNMENT_ACCOUNT_ID", "LEGAL_BASIS_LAW_ID", "APPROVAL_REFERENCE"), help="Set a sales tax rate backed by an active promulgated TAXATION law")
    modes.add_argument("--sandbox-economy-collect-sales-tax", metavar="SALE_EVENT_ID", help="Collect the signed sales tax assessment for one settled sale")
    modes.add_argument("--sandbox-economy-cancel-reward-contract", nargs=2, metavar=("WORK_ITEM_ID", "REASON"), help="Cancel an unpaid reward contract and release its reserved funds")
    modes.add_argument("--sandbox-economy-create-public-expenditure", nargs=9, metavar=("CONTRACT_ID", "BUDGET_ACCOUNT_ID", "PAYEE_ACCOUNT_ID", "AMOUNT_MINOR", "CATEGORY", "PURPOSE", "DELIVERABLE", "LEGAL_BASIS_LAW_ID", "APPROVAL_REFERENCE"), help="Approve a government expenditure under an active promulgated PUBLIC_FINANCE law")
    modes.add_argument("--sandbox-economy-pay-public-expenditure", nargs=2, metavar=("CONTRACT_ID", "ACCEPTANCE_REFERENCE"), help="Pay an approved public expenditure after owner acceptance of the deliverable")
    modes.add_argument("--sandbox-economy-cancel-public-expenditure", nargs=2, metavar=("CONTRACT_ID", "REASON"), help="Cancel an unpaid public expenditure and release the budget reservation")
    modes.add_argument("--sandbox-run-days", type=int, metavar="DAYS", help="Run deterministic company-day cycles in the isolated sandbox")
    modes.add_argument("--sandbox-list-work-items", action="store_true", help="List sandbox work items")
    modes.add_argument("--sandbox-suggest-work-item-assignees", metavar="WORK_ITEM_ID", help="Suggest verified employees based on skills, department and workload")
    modes.add_argument("--sandbox-list-employee-skill-profiles", action="store_true", help="List sandbox employee skill profiles")
    modes.add_argument("--sandbox-set-employee-skill-profile", nargs=3, metavar=("ORG_ID", "EMPLOYEE_ID", "SKILLS_JSON"), help="Set employee skills from a JSON array")
    modes.add_argument("--sandbox-list-employee-trainings", action="store_true", help="List sandbox employee training records")
    modes.add_argument("--sandbox-training-program-catalog", nargs="?", const="", metavar="SKILL", help="List read-only training programmes, optionally filtered by skill")
    modes.add_argument("--sandbox-create-employee-training", nargs=5, metavar=("ORG_ID", "EMPLOYEE_ID", "SKILL", "TARGET_LEVEL", "TITLE"), help="Create a planned employee training record")
    modes.add_argument("--sandbox-start-employee-training", metavar="TRAINING_ID", help="Start a planned employee training")
    modes.add_argument("--sandbox-complete-employee-training-module", nargs=4, metavar=("TRAINING_ID", "EMPLOYEE_ID", "MODULE_ID", "EVIDENCE"), help="Record evidence for one training module")
    modes.add_argument("--sandbox-assess-employee-training", metavar="TRAINING_ID", help="Show read-only completeness assessment for submitted training evidence")
    modes.add_argument("--sandbox-training-review-checklist", metavar="TRAINING_ID", help="Show read-only curriculum criteria and stable IDs for human review")
    modes.add_argument("--sandbox-submit-employee-training", nargs=3, metavar=("TRAINING_ID", "EMPLOYEE_ID", "EVIDENCE"), help="Submit completed training evidence for review")
    modes.add_argument("--sandbox-review-employee-training", nargs=2, metavar=("TRAINING_ID", "DECISION"), help="Review employee training: ACCEPTED or REJECTED")
    modes.add_argument("--sandbox-list-performance-reviews", action="store_true", help="List sandbox employee performance reviews")
    modes.add_argument("--sandbox-list-collaboration-events", action="store_true", help="List documented collaboration events in the sandbox")
    modes.add_argument("--sandbox-skill-training-recommendations", nargs="?", const="ALL", metavar="ORG_ID", help="Suggest training or skill verification from open task requirements; read-only")
    modes.add_argument("--sandbox-skill-gap-report", nargs="?", const="ALL", metavar="ORG_ID", help="Compare open task skill requirements with active employees’ verified skills")
    modes.add_argument("--sandbox-department-efficiency-report", nargs=3, metavar=("ORG_ID_OR_ALL", "PERIOD_START", "PERIOD_END"), help="Show read-only department workload, delivery and verified-skill coverage for a closed period")
    modes.add_argument("--sandbox-collaboration-report", nargs=3, metavar=("ORG_ID_OR_ALL", "PERIOD_START", "PERIOD_END"), help="Show read-only collaboration report by employee and department for a closed period")
    modes.add_argument("--sandbox-compare-collaboration-periods", nargs=5, metavar=("ORG_ID_OR_ALL", "FIRST_START", "FIRST_END", "SECOND_START", "SECOND_END"), help="Compare collaboration reports for two closed periods")
    modes.add_argument("--sandbox-record-collaboration-event", nargs=5, metavar=("WORK_ITEM_ID", "EVENT_TYPE", "ACTOR_ID", "OTHER_EMPLOYEE_ID", "EVIDENCE"), help="Record a documented collaboration event; does not change task assignment")
    modes.add_argument("--sandbox-get-performance-evidence", nargs=4, metavar=("ORG_ID", "EMPLOYEE_ID", "PERIOD_START", "PERIOD_END"), help="Calculate read-only performance evidence for a period")
    modes.add_argument("--sandbox-create-performance-review", nargs=4, metavar=("ORG_ID", "EMPLOYEE_ID", "PERIOD_START", "PERIOD_END"), help="Create a performance review with an evidence snapshot")
    modes.add_argument("--sandbox-submit-performance-review", nargs=4, metavar=("REVIEW_ID", "RATINGS_JSON", "EVIDENCE_JSON", "EVALUATOR_ID"), help="Submit four scored dimensions and evidence notes")
    modes.add_argument("--sandbox-finalize-performance-review", nargs=2, metavar=("REVIEW_ID", "DECISION"), help="Accept or reject a submitted performance review")
    modes.add_argument("--sandbox-list-promotion-positions", action="store_true", help="List sandbox positions and career-policy status")
    modes.add_argument("--sandbox-list-position-career-requirements", action="store_true", help="List configured sandbox career requirements")
    modes.add_argument("--sandbox-set-position-career-requirements", nargs=2, metavar=("POSITION_ENTITY_ID", "REQUIREMENTS_JSON"), help="Configure promotion criteria for a vacant position")
    modes.add_argument("--sandbox-recommend-promotions", nargs="?", const="ALL", metavar="POSITION_ENTITY_ID", help="Recommend eligible employees for vacant positions")
    modes.add_argument("--sandbox-list-promotion-proposals", action="store_true", help="List promotion proposals")
    modes.add_argument("--sandbox-create-promotion-proposal", nargs=2, metavar=("POSITION_ENTITY_ID", "EMPLOYEE_ID"), help="Create a proposal for an eligible employee")
    modes.add_argument("--sandbox-review-promotion-proposal", nargs=2, metavar=("PROPOSAL_ID", "DECISION"), help="Approve or reject a proposal for HR review")
    modes.add_argument("--sandbox-set-work-item-required-skills", nargs=2, metavar=("WORK_ITEM_ID", "SKILLS_JSON"), help="Set task skill requirements from a JSON array")
    modes.add_argument("--sandbox-create-work-item", nargs=2, metavar=("ORG_ID", "TITLE"), help="Create a work item for an organization")
    modes.add_argument("--sandbox-assign-work-item", nargs=2, metavar=("WORK_ITEM_ID", "AGENT_ID"), help="Assign a work item to an active employee")
    modes.add_argument("--sandbox-start-work-item", metavar="WORK_ITEM_ID", help="Start a work item as its verified assignee")
    modes.add_argument("--sandbox-complete-work-item", nargs=2, metavar=("WORK_ITEM_ID", "AGENT_ID"), help="Submit a work result as its assigned agent")
    modes.add_argument("--sandbox-review-work-item", nargs=2, metavar=("WORK_ITEM_ID", "DECISION"), help="Review a submitted task: ACCEPTED or CHANGES_REQUESTED")
    modes.add_argument("--sandbox-cancel-work-item", metavar="WORK_ITEM_ID", help="Cancel an unfinished work item")
    modes.add_argument("--sandbox-list-projects", action="store_true", help="List sandbox company projects")
    modes.add_argument("--sandbox-create-project", nargs=2, metavar=("ORG_ID", "TITLE"), help="Create a sandbox company project")
    modes.add_argument("--sandbox-project-status", nargs=2, metavar=("PROJECT_ID", "STATUS"), help="Change project status")
    modes.add_argument("--sandbox-create-milestone", nargs=2, metavar=("PROJECT_ID", "TITLE"), help="Add a project milestone")
    modes.add_argument("--sandbox-milestone-status", nargs=2, metavar=("MILESTONE_ID", "STATUS"), help="Change milestone status")
    modes.add_argument("--sandbox-list-resources", action="store_true", help="List sandbox organization resources")
    modes.add_argument("--sandbox-create-resource", nargs=2, metavar=("ORG_ID", "NAME"), help="Create a non-financial resource record")
    modes.add_argument("--sandbox-adjust-resource", nargs=2, metavar=("RESOURCE_ID", "DELTA"), help="Adjust resource quantity")
    modes.add_argument("--sandbox-reserve-resource", nargs=2, metavar=("RESOURCE_ID", "QUANTITY"), help="Reserve resource quantity")
    modes.add_argument("--sandbox-release-reservation", metavar="RESERVATION_ID", help="Release reserved resource quantity")
    modes.add_argument("--sandbox-consume-reservation", metavar="RESERVATION_ID", help="Consume reserved resource quantity")
    modes.add_argument("--sandbox-list-products", action="store_true", help="List sandbox products and services")
    modes.add_argument("--sandbox-create-product", nargs=2, metavar=("ORG_ID", "NAME"), help="Create a product or service record")
    modes.add_argument("--sandbox-product-status", nargs=2, metavar=("PRODUCT_ID", "STATUS"), help="Change product lifecycle status")
    modes.add_argument("--sandbox-set-product-recipe", nargs=2, metavar=("PRODUCT_ID", "COMPONENTS_JSON"), help="Set product recipe from a JSON array")
    modes.add_argument("--sandbox-list-production-orders", action="store_true", help="List sandbox production orders")
    modes.add_argument("--sandbox-set-product-reorder-policy", nargs=3, metavar=("PRODUCT_ID", "REORDER_POINT", "TARGET_STOCK"), help="Set finished-stock reorder point and target")
    modes.add_argument("--sandbox-list-production-recommendations", action="store_true", help="Show material-aware finished-stock production recommendations")
    modes.add_argument("--sandbox-create-recommended-production-order", metavar="PRODUCT_ID", help="Create a production order from an actionable recommendation")
    modes.add_argument("--sandbox-create-production-order", nargs=2, metavar=("PRODUCT_ID", "QUANTITY"), help="Create a material-reserved production order")
    modes.add_argument("--sandbox-start-production-order", metavar="ORDER_ID", help="Start a reserved production order")
    modes.add_argument("--sandbox-complete-production-order", metavar="ORDER_ID", help="Complete production and consume reserved materials")
    modes.add_argument("--sandbox-cancel-production-order", metavar="ORDER_ID", help="Cancel production and release material reservations")
    modes.add_argument("--sandbox-list-customer-orders", action="store_true", help="List sandbox customer orders")
    modes.add_argument("--sandbox-create-customer-order", nargs=3, metavar=("PRODUCT_ID", "QUANTITY", "BUYER"), help="Create a non-financial customer order")
    modes.add_argument("--sandbox-create-priced-customer-order", nargs=4, metavar=("PRODUCT_ID", "QUANTITY", "BUYER", "BUYER_ACCOUNT_ID"), help="Create an SRT-priced customer order using the current frozen product price")
    modes.add_argument("--sandbox-accept-customer-order", metavar="ORDER_ID", help="Accept order and reserve finished stock")
    modes.add_argument("--sandbox-deliver-customer-order", metavar="ORDER_ID", help="Deliver accepted order and deduct finished stock")
    modes.add_argument("--sandbox-cancel-customer-order", metavar="ORDER_ID", help="Cancel a requested or accepted customer order")
    modes.add_argument("--sandbox-list-intercompany-orders", action="store_true", help="List sandbox inter-company orders")
    modes.add_argument("--sandbox-create-intercompany-order", nargs=4, metavar=("BUYER_ORG", "SUPPLIER_ORG", "PRODUCT_ID", "QUANTITY"), help="Create an inter-company order, optionally with frozen SRT payment terms")
    modes.add_argument("--sandbox-accept-intercompany-order", metavar="ORDER_ID", help="Accept an inter-company order and reserve supplier stock")
    modes.add_argument("--sandbox-reject-intercompany-order", metavar="ORDER_ID", help="Reject an inter-company order")
    modes.add_argument("--sandbox-cancel-intercompany-order", metavar="ORDER_ID", help="Cancel an inter-company order before dispatch")
    modes.add_argument("--sandbox-list-intercompany-shipments", action="store_true", help="List inter-company shipments")
    modes.add_argument("--sandbox-create-intercompany-shipment", metavar="ORDER_ID", help="Prepare shipment for an accepted inter-company order")
    modes.add_argument("--sandbox-dispatch-intercompany-shipment", metavar="SHIPMENT_ID", help="Dispatch a prepared inter-company shipment")
    modes.add_argument("--sandbox-deliver-intercompany-shipment", metavar="SHIPMENT_ID", help="Confirm receipt of an in-transit shipment")
    modes.add_argument("--sandbox-list-incoming-inventory", action="store_true", help="List received inter-company inventory")
    modes.add_argument("--sandbox-list-intercompany-returns", action="store_true", help="List inter-company return requests")
    modes.add_argument("--sandbox-create-intercompany-return", nargs=3, metavar=("ORDER_ID", "QUANTITY", "REASON"), help="Request a non-financial return")
    modes.add_argument("--sandbox-accept-intercompany-return", metavar="RETURN_ID", help="Accept a return request")
    modes.add_argument("--sandbox-reject-intercompany-return", metavar="RETURN_ID", help="Reject a return request")
    modes.add_argument("--sandbox-list-intercompany-return-shipments", action="store_true", help="List return shipments")
    modes.add_argument("--sandbox-create-intercompany-return-shipment", metavar="RETURN_ID", help="Prepare an accepted return shipment")
    modes.add_argument("--sandbox-dispatch-intercompany-return-shipment", metavar="SHIPMENT_ID", help="Dispatch a prepared return shipment")
    modes.add_argument("--sandbox-deliver-intercompany-return-shipment", metavar="SHIPMENT_ID", help="Confirm supplier receipt of a return")
    modes.add_argument("--sandbox-list-warehouses", action="store_true", help="List sandbox warehouses")
    modes.add_argument("--sandbox-create-warehouse", nargs=3, metavar=("ORG_ID", "NAME", "LOCATION"), help="Create a warehouse")
    modes.add_argument("--sandbox-initialize-warehouse-stock", nargs=3, metavar=("WAREHOUSE_ID", "PRODUCT_ID", "QUANTITY"), help="Allocate unassigned product stock to a warehouse")
    modes.add_argument("--sandbox-list-warehouse-inventory", action="store_true", help="List warehouse inventory")
    modes.add_argument("--sandbox-list-warehouse-transfers", action="store_true", help="List internal warehouse transfers")
    modes.add_argument("--sandbox-create-warehouse-transfer", nargs=4, metavar=("SOURCE_ID", "DESTINATION_ID", "PRODUCT_ID", "QUANTITY"), help="Create an internal warehouse transfer")
    modes.add_argument("--sandbox-dispatch-warehouse-transfer", metavar="TRANSFER_ID", help="Dispatch a prepared warehouse transfer")
    modes.add_argument("--sandbox-receive-warehouse-transfer", metavar="TRANSFER_ID", help="Receive an in-transit warehouse transfer")
    modes.add_argument("--sandbox-cancel-warehouse-transfer", metavar="TRANSFER_ID", help="Cancel a transfer before dispatch")
    modes.add_argument("--sandbox-list-transport-carriers", action="store_true", help="List sandbox transport carriers")
    modes.add_argument("--sandbox-create-transport-carrier", nargs=2, metavar=("ORG_ID", "NAME"), help="Register a sandbox transport carrier")
    modes.add_argument("--sandbox-list-transport-vehicles", action="store_true", help="List sandbox transport vehicles")
    modes.add_argument("--sandbox-create-transport-vehicle", nargs=4, metavar=("CARRIER_ID", "NAME", "TYPE", "CAPACITY"), help="Register a carrier vehicle")
    modes.add_argument("--sandbox-list-transport-routes", action="store_true", help="List sandbox transport routes")
    modes.add_argument("--sandbox-create-transport-route", nargs=5, metavar=("CARRIER_ID", "ORIGIN", "DESTINATION", "DISTANCE_KM", "HOURS"), help="Create a carrier route")
    modes.add_argument("--sandbox-list-freight-shipments", action="store_true", help="List freight shipments")
    modes.add_argument("--sandbox-create-freight-shipment", nargs=5, metavar=("CARRIER_ID", "VEHICLE_ID", "ROUTE_ID", "CARGO", "QUANTITY"), help="Prepare a freight shipment")
    modes.add_argument("--sandbox-create-transfer-freight", nargs=4, metavar=("TRANSFER_ID", "CARRIER_ID", "VEHICLE_ID", "ROUTE_ID"), help="Assign a carrier and vehicle to a warehouse transfer")
    modes.add_argument("--sandbox-create-intercompany-freight", nargs=4, metavar=("SHIPMENT_ID", "CARRIER_ID", "VEHICLE_ID", "ROUTE_ID"), help="Assign freight transport to an intercompany delivery")
    modes.add_argument("--sandbox-create-intercompany-return-freight", nargs=4, metavar=("RETURN_SHIPMENT_ID", "CARRIER_ID", "VEHICLE_ID", "ROUTE_ID"), help="Assign freight transport to an intercompany return")
    modes.add_argument("--sandbox-dispatch-freight-shipment", metavar="SHIPMENT_ID", help="Dispatch a prepared freight shipment")
    modes.add_argument("--sandbox-delay-freight-shipment", nargs=2, metavar=("SHIPMENT_ID", "HOURS"), help="Record a freight delay")
    modes.add_argument("--sandbox-report-freight-incident", nargs=3, metavar=("SHIPMENT_ID", "DAMAGED", "LOST"), help="Report damaged or lost cargo; use --description for the incident note")
    modes.add_argument("--sandbox-arrive-freight-shipment", metavar="SHIPMENT_ID", help="Confirm arrival after ETA")
    modes.add_argument("--sandbox-list-transport-claims", action="store_true", help="List transport claims")
    modes.add_argument("--sandbox-create-transport-claim", nargs=2, metavar=("SHIPMENT_ID", "DESCRIPTION"), help="Open a claim for a damaged or lost shipment")
    modes.add_argument("--sandbox-decide-transport-claim", nargs=2, metavar=("CLAIM_ID", "DECISION"), help="Decide a claim: ACCEPTED or REJECTED")
    parser.add_argument("--sandbox", action="store_true", help="Use isolated sandbox database")
    parser.add_argument("--department", default="General", help="Department for a new work item")
    parser.add_argument("--project-id", default=None, help="Optional project link for a new work item")
    parser.add_argument("--milestone-id", default=None, help="Optional milestone link for a new work item")
    parser.add_argument("--resource-category", choices=("HARDWARE", "SOFTWARE_LICENSE", "MATERIAL", "FACILITY", "OTHER"), default="OTHER")
    parser.add_argument("--resource-unit", default="pcs")
    parser.add_argument("--resource-quantity", type=int, default=0)
    parser.add_argument("--resource-reorder-level", type=int, default=0)
    parser.add_argument("--quantity", type=int, help="Quantity for a reservation release or consumption")
    parser.add_argument("--resource-reason", default="Manual resource operation.")
    parser.add_argument("--product-type", choices=("DIGITAL_PRODUCT", "PHYSICAL_PRODUCT", "SERVICE"), default="SERVICE")
    parser.add_argument("--release-note", default="")
    parser.add_argument("--description", default="Task created for the company sandbox.")
    parser.add_argument("--economy-reference", default="MANUAL-SANDBOX-TRANSFER", help="Approval or audit reference for a sandbox SRT transfer")
    parser.add_argument("--buyer-account-id", default=None, help="Optional buyer organization SRT account for a priced inter-company order")
    parser.add_argument("--priority", choices=("LOW", "NORMAL", "HIGH", "URGENT"), default="NORMAL")
    parser.add_argument("--due-hours", type=float, help="Optional due interval from current simulation time")
    parser.add_argument("--result", default="Completed in the controlled company sandbox.")
    parser.add_argument("--warehouse-id", help="Optional destination warehouse for completed production")
    parser.add_argument("--reason", default="Cancelled in the controlled company sandbox.")
    parser.add_argument("--training-feedback", default="", help="Reviewer feedback for an employee training")
    parser.add_argument("--training-criteria", default=None, help="JSON object mapping curriculum criterion IDs to MET/NOT_MET/NEEDS_MORE_EVIDENCE decisions")
    parser.add_argument("--promotion-feedback", default="", help="Reviewer feedback for a promotion proposal")
    parser.add_argument("--performance-review-feedback", default="", help="Owner feedback when finalizing a performance review")
    args = parser.parse_args()

    sandbox_mode = (
        args.sandbox_seed_registries
        or args.sandbox_company_report
        or args.sandbox_company_finance_report is not None
        or args.sandbox_world_report
        or args.sandbox_configure_owner_auth
        or args.sandbox_economy_report
        or args.sandbox_payroll_report
        or args.sandbox_payroll_set_salary is not None
        or args.sandbox_payroll_set_tax_policy is not None
        or args.sandbox_payroll_reverse_withholding is not None
        or args.sandbox_payroll_preview is not None
        or args.sandbox_payroll_run is not None
        or args.sandbox_public_budget_report
        or args.sandbox_banking_report
        or args.sandbox_economy_create_loan_contract is not None
        or args.sandbox_economy_disburse_loan is not None
        or args.sandbox_economy_repay_loan is not None
        or args.sandbox_economy_cancel_loan_contract is not None
        or args.sandbox_economy_open_bank_deposit_account is not None
        or args.sandbox_economy_deposit is not None
        or args.sandbox_economy_withdraw is not None
        or args.sandbox_economy_open_bank_capital_account is not None
        or args.sandbox_economy_contribute_bank_capital is not None
        or args.sandbox_economy_open_account is not None
        or args.sandbox_economy_open_account_typed is not None
        or args.sandbox_economy_transfer is not None
        or args.sandbox_economy_init_circulation_account
        or args.sandbox_economy_request_issuance is not None
        or args.sandbox_economy_approve_issuance is not None
        or args.sandbox_economy_execute_issuance is not None
        or args.sandbox_economy_create_reward_contract is not None
        or args.sandbox_economy_pay_development_reward is not None
        or args.sandbox_economy_cancel_reward_contract is not None
        or args.sandbox_economy_create_public_expenditure is not None
        or args.sandbox_economy_pay_public_expenditure is not None
        or args.sandbox_economy_cancel_public_expenditure is not None
        or args.sandbox_economy_set_product_price is not None
        or args.sandbox_economy_set_sales_tax_policy is not None
        or args.sandbox_economy_collect_sales_tax is not None
        or args.sandbox_politics_report
        or args.sandbox_politics_create_party is not None
        or args.sandbox_politics_create_election is not None
        or args.sandbox_politics_register_candidate is not None
        or args.sandbox_politics_register_voter is not None
        or args.sandbox_politics_open_election is not None
        or args.sandbox_politics_cast_ballot is not None
        or args.sandbox_politics_close_election is not None
        or args.sandbox_politics_certify_election is not None
        or args.sandbox_politics_results is not None
        or args.sandbox_parliament_report
        or args.sandbox_parliament_create is not None
        or args.sandbox_parliament_register_member_token is not None
        or args.sandbox_parliament_introduce_bill is not None
        or args.sandbox_parliament_open_bill_vote is not None
        or args.sandbox_parliament_cast_bill_vote is not None
        or args.sandbox_parliament_close_bill_vote is not None
        or args.sandbox_parliament_certify_bill_vote is not None
        or args.sandbox_parliament_bill is not None
        or args.sandbox_government_report
        or args.sandbox_government_execution_report
        or args.sandbox_government_execute_directive is not None
        or args.sandbox_government_assign_directive is not None
        or args.sandbox_government is not None
        or args.sandbox_government_propose is not None
        or args.sandbox_government_open_confidence_vote is not None
        or args.sandbox_government_cast_confidence_vote is not None
        or args.sandbox_government_close_confidence_vote is not None
        or args.sandbox_government_certify_confidence_vote is not None
        or args.sandbox_government_open_no_confidence_vote is not None
        or args.sandbox_government_cast_no_confidence_vote is not None
        or args.sandbox_government_close_no_confidence_vote is not None
        or args.sandbox_government_certify_no_confidence_vote is not None
        or args.sandbox_government_ministries is not None
        or args.sandbox_government_ministry_directive is not None
        or args.sandbox_government_propose_ministry_directive is not None
        or args.sandbox_government_approve_ministry_directive is not None
        or args.sandbox_government_reject_ministry_directive is not None
        or args.sandbox_laws_report
        or args.sandbox_promulgate_bill is not None
        or args.sandbox_law is not None
        or args.sandbox_repeal_law is not None
        or args.sandbox_run_days is not None
        or args.sandbox_list_work_items
        or args.sandbox_suggest_work_item_assignees is not None
        or args.sandbox_list_employee_skill_profiles
        or args.sandbox_set_employee_skill_profile is not None
        or args.sandbox_list_employee_trainings
        or args.sandbox_training_program_catalog is not None
        or args.sandbox_create_employee_training is not None
        or args.sandbox_start_employee_training is not None
        or args.sandbox_complete_employee_training_module is not None
        or args.sandbox_assess_employee_training is not None
        or args.sandbox_training_review_checklist is not None
        or args.sandbox_submit_employee_training is not None
        or args.sandbox_review_employee_training is not None
        or args.sandbox_list_performance_reviews
        or args.sandbox_list_collaboration_events
        or args.sandbox_record_collaboration_event is not None
        or args.sandbox_get_performance_evidence is not None
        or args.sandbox_create_performance_review is not None
        or args.sandbox_submit_performance_review is not None
        or args.sandbox_finalize_performance_review is not None
        or args.sandbox_list_promotion_positions
        or args.sandbox_list_position_career_requirements
        or args.sandbox_set_position_career_requirements is not None
        or args.sandbox_recommend_promotions is not None
        or args.sandbox_list_promotion_proposals
        or args.sandbox_create_promotion_proposal is not None
        or args.sandbox_review_promotion_proposal is not None
        or args.sandbox_set_work_item_required_skills is not None
        or args.sandbox_create_work_item is not None
        or args.sandbox_assign_work_item is not None
        or args.sandbox_start_work_item is not None
        or args.sandbox_complete_work_item is not None
        or args.sandbox_review_work_item is not None
        or args.sandbox_cancel_work_item is not None
        or args.sandbox_list_projects
        or args.sandbox_create_project is not None
        or args.sandbox_project_status is not None
        or args.sandbox_create_milestone is not None
        or args.sandbox_milestone_status is not None
        or args.sandbox_list_resources
        or args.sandbox_create_resource is not None
        or args.sandbox_adjust_resource is not None
        or args.sandbox_reserve_resource is not None
        or args.sandbox_release_reservation is not None
        or args.sandbox_consume_reservation is not None
        or args.sandbox_list_products
        or args.sandbox_create_product is not None
        or args.sandbox_product_status is not None
        or args.sandbox_set_product_recipe is not None
        or args.sandbox_list_production_orders
        or args.sandbox_set_product_reorder_policy is not None
        or args.sandbox_list_production_recommendations
        or args.sandbox_create_recommended_production_order is not None
        or args.sandbox_create_production_order is not None
        or args.sandbox_start_production_order is not None
        or args.sandbox_complete_production_order is not None
        or args.sandbox_cancel_production_order is not None
        or args.sandbox_list_customer_orders
        or args.sandbox_create_customer_order is not None
        or args.sandbox_create_priced_customer_order is not None
        or args.sandbox_accept_customer_order is not None
        or args.sandbox_deliver_customer_order is not None
        or args.sandbox_cancel_customer_order is not None
        or args.sandbox_list_intercompany_orders
        or args.sandbox_create_intercompany_order is not None
        or args.sandbox_accept_intercompany_order is not None
        or args.sandbox_reject_intercompany_order is not None
        or args.sandbox_cancel_intercompany_order is not None
        or args.sandbox_list_intercompany_shipments
        or args.sandbox_create_intercompany_shipment is not None
        or args.sandbox_dispatch_intercompany_shipment is not None
        or args.sandbox_deliver_intercompany_shipment is not None
        or args.sandbox_list_incoming_inventory
        or args.sandbox_list_intercompany_returns
        or args.sandbox_create_intercompany_return is not None
        or args.sandbox_accept_intercompany_return is not None
        or args.sandbox_reject_intercompany_return is not None
        or args.sandbox_list_intercompany_return_shipments
        or args.sandbox_create_intercompany_return_shipment is not None
        or args.sandbox_dispatch_intercompany_return_shipment is not None
        or args.sandbox_deliver_intercompany_return_shipment is not None
        or args.sandbox_list_warehouses
        or args.sandbox_create_warehouse is not None
        or args.sandbox_initialize_warehouse_stock is not None
        or args.sandbox_list_warehouse_inventory
        or args.sandbox_list_warehouse_transfers
        or args.sandbox_create_warehouse_transfer is not None
        or args.sandbox_dispatch_warehouse_transfer is not None
        or args.sandbox_receive_warehouse_transfer is not None
        or args.sandbox_cancel_warehouse_transfer is not None
        or args.sandbox_list_transport_carriers
        or args.sandbox_create_transport_carrier is not None
        or args.sandbox_list_transport_vehicles
        or args.sandbox_create_transport_vehicle is not None
        or args.sandbox_list_transport_routes
        or args.sandbox_create_transport_route is not None
        or args.sandbox_list_freight_shipments
        or args.sandbox_create_freight_shipment is not None
        or args.sandbox_create_transfer_freight is not None
        or args.sandbox_create_intercompany_freight is not None
        or args.sandbox_create_intercompany_return_freight is not None
        or args.sandbox_dispatch_freight_shipment is not None
        or args.sandbox_delay_freight_shipment is not None
        or args.sandbox_report_freight_incident is not None
        or args.sandbox_arrive_freight_shipment is not None
        or args.sandbox_list_transport_claims
        or args.sandbox_create_transport_claim is not None
        or args.sandbox_decide_transport_claim is not None
        or args.sandbox_step_hours is not None
        or args.sandbox_step_days is not None
    )
    use_sandbox = args.sandbox or sandbox_mode

    try:
        if args.gui:
            from .desktop import open_company_simulator
            open_company_simulator(args.root)
            return 0
        engine = SimulationEngine(args.root, sandbox=use_sandbox)
        if args.status:
            result = engine.status()
        elif args.audit:
            result = engine.audit()
        elif args.sandbox_seed_registries:
            result = seed_registry_snapshot(engine)
        elif args.sandbox_step_hours is not None:
            result = engine.advance_time(hours=args.sandbox_step_hours)
        elif args.sandbox_step_days is not None:
            result = engine.advance_time(days=args.sandbox_step_days)
        elif args.sandbox_configure_owner_auth:
            owner_secret = getpass("Set local owner authorization secret: ")
            owner_secret_confirm = getpass("Confirm local owner authorization secret: ")
            result = EconomySimulator(engine).configure_owner_auth(
                owner_secret,
                owner_secret_confirm,
            )
        elif args.sandbox_economy_report:
            result = EconomySimulator(engine).report()
        elif args.sandbox_payroll_report:
            result = PayrollSimulator(engine).report()
        elif args.sandbox_payroll_set_salary is not None:
            organization_id, employee_id, monthly_minor, effective_month, approval_reference = args.sandbox_payroll_set_salary
            owner_secret = getpass("Owner authorization secret: ")
            result = PayrollSimulator(engine).set_salary(
                organization_id, employee_id, int(monthly_minor), effective_month,
                approval_reference, owner_secret,
            )
        elif args.sandbox_payroll_set_tax_policy is not None:
            policy_id, organization_id, rate_bps, effective_month, government_account_id, legal_basis_law_id, approval_reference = args.sandbox_payroll_set_tax_policy
            owner_secret = getpass("Owner authorization secret: ")
            result = PayrollSimulator(engine).set_withholding_policy(
                policy_id, organization_id, int(rate_bps), effective_month,
                government_account_id, legal_basis_law_id, approval_reference,
                owner_secret,
            )
        elif args.sandbox_payroll_reverse_withholding is not None:
            transaction_id, reason = args.sandbox_payroll_reverse_withholding
            owner_secret = getpass("Owner authorization secret: ")
            result = EconomySimulator(engine).reverse_payroll_withholding(
                transaction_id, reason, owner_secret,
            )
        elif args.sandbox_payroll_preview is not None:
            organization_id, period, source_account_id = args.sandbox_payroll_preview
            result = PayrollSimulator(engine).preview(
                organization_id, period, source_account_id,
            )
        elif args.sandbox_payroll_run is not None:
            organization_id, period, source_account_id = args.sandbox_payroll_run
            owner_secret = getpass("Owner authorization secret: ")
            result = PayrollSimulator(engine).run(
                organization_id, period, source_account_id, owner_secret,
            )
        elif args.sandbox_public_budget_report:
            result = EconomySimulator(engine).public_budget_report()
        elif args.sandbox_banking_report:
            result = EconomySimulator(engine).banking_report()
        elif args.sandbox_politics_report:
            result = PoliticsSimulator(engine).report()
        elif args.sandbox_politics_create_party is not None:
            party_id, name, platform, approval_reference = args.sandbox_politics_create_party
            owner_secret = getpass("Owner authorization secret: ")
            result = PoliticsSimulator(engine).create_party(
                party_id, name, platform, approval_reference, owner_secret
            )
        elif args.sandbox_politics_create_election is not None:
            election_id, title, seats_text, threshold_text, opens_at, closes_at, approval_reference = args.sandbox_politics_create_election
            owner_secret = getpass("Owner authorization secret: ")
            result = PoliticsSimulator(engine).create_election(
                election_id,
                title,
                int(seats_text),
                int(threshold_text),
                opens_at,
                closes_at,
                approval_reference,
                owner_secret,
            )
        elif args.sandbox_politics_register_candidate is not None:
            election_id, candidate_id, party_id, display_name, program = args.sandbox_politics_register_candidate
            owner_secret = getpass("Owner authorization secret: ")
            result = PoliticsSimulator(engine).register_candidate(
                election_id,
                candidate_id,
                party_id,
                display_name,
                program,
                owner_secret,
            )
        elif args.sandbox_politics_register_voter is not None:
            election_id, voter_reference = args.sandbox_politics_register_voter
            owner_secret = getpass("Owner authorization secret: ")
            result = PoliticsSimulator(engine).register_voter(
                election_id,
                voter_reference,
                owner_secret,
            )
        elif args.sandbox_politics_open_election is not None:
            owner_secret = getpass("Owner authorization secret: ")
            result = PoliticsSimulator(engine).open_election(
                args.sandbox_politics_open_election,
                owner_secret,
            )
        elif args.sandbox_politics_cast_ballot is not None:
            election_id, candidate_id = args.sandbox_politics_cast_ballot
            voter_token = getpass("Voter token (input hidden): ")
            result = PoliticsSimulator(engine).cast_ballot(
                election_id,
                voter_token,
                candidate_id,
            )
        elif args.sandbox_politics_close_election is not None:
            owner_secret = getpass("Owner authorization secret: ")
            result = PoliticsSimulator(engine).close_election(
                args.sandbox_politics_close_election,
                owner_secret,
            )
        elif args.sandbox_politics_certify_election is not None:
            owner_secret = getpass("Owner authorization secret: ")
            result = PoliticsSimulator(engine).certify_election(
                args.sandbox_politics_certify_election,
                owner_secret,
            )
        elif args.sandbox_politics_results is not None:
            result = PoliticsSimulator(engine).get_election_result(
                args.sandbox_politics_results
            )
        elif args.sandbox_parliament_report:
            result = ParliamentSimulator(engine).report()
        elif args.sandbox_parliament_create is not None:
            parliament_id, election_id, term_start, term_end = args.sandbox_parliament_create
            owner_secret = getpass("Owner authorization secret: ")
            result = ParliamentSimulator(engine).create_parliament(
                parliament_id,
                election_id,
                term_start,
                term_end,
                owner_secret,
            )
        elif args.sandbox_parliament_register_member_token is not None:
            parliament_id, member_id = args.sandbox_parliament_register_member_token
            owner_secret = getpass("Owner authorization secret: ")
            result = ParliamentSimulator(engine).register_member_token(
                parliament_id,
                member_id,
                owner_secret,
            )
        elif args.sandbox_parliament_introduce_bill is not None:
            parliament_id, bill_id, title, category, bill_text = args.sandbox_parliament_introduce_bill
            member_token = getpass("Parliament member token (input hidden): ")
            result = ParliamentSimulator(engine).introduce_bill(
                parliament_id,
                bill_id,
                title,
                bill_text,
                category,
                member_token,
            )
        elif args.sandbox_parliament_open_bill_vote is not None:
            bill_id, opens_at, closes_at, quorum_text, passage_text = args.sandbox_parliament_open_bill_vote
            owner_secret = getpass("Owner authorization secret: ")
            result = ParliamentSimulator(engine).open_bill_vote(
                bill_id,
                opens_at,
                closes_at,
                int(quorum_text),
                int(passage_text),
                owner_secret,
            )
        elif args.sandbox_parliament_cast_bill_vote is not None:
            bill_id, choice = args.sandbox_parliament_cast_bill_vote
            member_token = getpass("Parliament member token (input hidden): ")
            result = ParliamentSimulator(engine).cast_bill_vote(
                bill_id,
                member_token,
                choice,
            )
        elif args.sandbox_parliament_close_bill_vote is not None:
            owner_secret = getpass("Owner authorization secret: ")
            result = ParliamentSimulator(engine).close_bill_vote(
                args.sandbox_parliament_close_bill_vote,
                owner_secret,
            )
        elif args.sandbox_parliament_certify_bill_vote is not None:
            owner_secret = getpass("Owner authorization secret: ")
            result = ParliamentSimulator(engine).certify_bill_vote(
                args.sandbox_parliament_certify_bill_vote,
                owner_secret,
            )
        elif args.sandbox_parliament_bill is not None:
            result = ParliamentSimulator(engine).get_bill(
                args.sandbox_parliament_bill
            )
        elif args.sandbox_government_report:
            result = GovernmentSimulator(engine).report()
        elif args.sandbox_government_execution_report:
            result = GovernmentExecutionSimulator(engine).report()
        elif args.sandbox_government_execute_directive is not None:
            directive_id, organization_id, department = args.sandbox_government_execute_directive
            owner_secret = getpass("Owner authorization secret: ")
            result = GovernmentExecutionSimulator(engine).execute_directive(
                directive_id, organization_id, department, owner_secret,
            )
        elif args.sandbox_government_assign_directive is not None:
            directive_id, employee_id = args.sandbox_government_assign_directive
            owner_secret = getpass("Owner authorization secret: ")
            result = GovernmentExecutionSimulator(engine).assign_directive(
                directive_id, employee_id, owner_secret,
            )
        elif args.sandbox_government is not None:
            result = GovernmentSimulator(engine).get_government(
                args.sandbox_government
            )
        elif args.sandbox_government_propose is not None:
            government_id, parliament_id, prime_minister_id, ministers_json, approval_reference = args.sandbox_government_propose
            ministers = json.loads(ministers_json)
            owner_secret = getpass("Owner authorization secret: ")
            result = GovernmentSimulator(engine).propose_government(
                government_id,
                parliament_id,
                prime_minister_id,
                ministers,
                approval_reference,
                owner_secret,
            )
        elif args.sandbox_government_open_confidence_vote is not None:
            government_id, opens_at, closes_at, quorum_text, passage_text = args.sandbox_government_open_confidence_vote
            owner_secret = getpass("Owner authorization secret: ")
            result = GovernmentSimulator(engine).open_confidence_vote(
                government_id,
                opens_at,
                closes_at,
                int(quorum_text),
                int(passage_text),
                owner_secret,
            )
        elif args.sandbox_government_cast_confidence_vote is not None:
            government_id, choice = args.sandbox_government_cast_confidence_vote
            member_token = getpass("Parliament member token (input hidden): ")
            result = GovernmentSimulator(engine).cast_confidence_vote(
                government_id,
                member_token,
                choice,
            )
        elif args.sandbox_government_close_confidence_vote is not None:
            owner_secret = getpass("Owner authorization secret: ")
            result = GovernmentSimulator(engine).close_confidence_vote(
                args.sandbox_government_close_confidence_vote,
                owner_secret,
            )
        elif args.sandbox_government_certify_confidence_vote is not None:
            owner_secret = getpass("Owner authorization secret: ")
            result = GovernmentSimulator(engine).certify_confidence_vote(
                args.sandbox_government_certify_confidence_vote,
                owner_secret,
            )
        elif args.sandbox_government_open_no_confidence_vote is not None:
            government_id, motion_id, opens_at, closes_at, quorum_text, passage_text = args.sandbox_government_open_no_confidence_vote
            owner_secret = getpass("Owner authorization secret: ")
            result = GovernmentSimulator(engine).open_no_confidence_vote(
                government_id,
                motion_id,
                opens_at,
                closes_at,
                int(quorum_text),
                int(passage_text),
                owner_secret,
            )
        elif args.sandbox_government_cast_no_confidence_vote is not None:
            government_id, motion_id, choice = args.sandbox_government_cast_no_confidence_vote
            member_token = getpass("Parliament member token (input hidden): ")
            result = GovernmentSimulator(engine).cast_no_confidence_vote(
                government_id,
                motion_id,
                member_token,
                choice,
            )
        elif args.sandbox_government_close_no_confidence_vote is not None:
            government_id, motion_id = args.sandbox_government_close_no_confidence_vote
            owner_secret = getpass("Owner authorization secret: ")
            result = GovernmentSimulator(engine).close_no_confidence_vote(
                government_id,
                motion_id,
                owner_secret,
            )
        elif args.sandbox_government_certify_no_confidence_vote is not None:
            government_id, motion_id = args.sandbox_government_certify_no_confidence_vote
            owner_secret = getpass("Owner authorization secret: ")
            result = GovernmentSimulator(engine).certify_no_confidence_vote(
                government_id,
                motion_id,
                owner_secret,
            )
        elif args.sandbox_government_ministries is not None:
            result = GovernmentSimulator(engine).get_ministries(
                args.sandbox_government_ministries
            )
        elif args.sandbox_government_ministry_directive is not None:
            result = GovernmentSimulator(engine).get_ministry_directive(
                args.sandbox_government_ministry_directive
            )
        elif args.sandbox_government_propose_ministry_directive is not None:
            government_id, portfolio, directive_id, title, instruction, target, law_id, request_reference = args.sandbox_government_propose_ministry_directive
            minister_token = getpass("Assigned minister parliament token (input hidden): ")
            result = GovernmentSimulator(engine).propose_ministry_directive(
                government_id,
                portfolio,
                directive_id,
                title,
                instruction,
                target,
                law_id,
                request_reference,
                minister_token,
            )
        elif args.sandbox_government_approve_ministry_directive is not None:
            directive_id, approval_reference = args.sandbox_government_approve_ministry_directive
            owner_secret = getpass("Owner authorization secret: ")
            result = GovernmentSimulator(engine).approve_ministry_directive(
                directive_id,
                approval_reference,
                owner_secret,
            )
        elif args.sandbox_government_reject_ministry_directive is not None:
            directive_id, rejection_reason = args.sandbox_government_reject_ministry_directive
            owner_secret = getpass("Owner authorization secret: ")
            result = GovernmentSimulator(engine).reject_ministry_directive(
                directive_id,
                rejection_reason,
                owner_secret,
            )
        elif args.sandbox_laws_report:
            result = LegislationSimulator(engine).report()
        elif args.sandbox_promulgate_bill is not None:
            bill_id, law_id, category, publication_reference, effective_at = args.sandbox_promulgate_bill
            owner_secret = getpass("Owner authorization secret: ")
            result = LegislationSimulator(engine).promulgate_bill(
                bill_id,
                law_id,
                category,
                publication_reference,
                effective_at,
                owner_secret,
            )
        elif args.sandbox_law is not None:
            result = LegislationSimulator(engine).get_law(args.sandbox_law)
        elif args.sandbox_repeal_law is not None:
            law_id, reason, repeal_reference = args.sandbox_repeal_law
            owner_secret = getpass("Owner authorization secret: ")
            result = LegislationSimulator(engine).repeal_law(
                law_id,
                reason,
                repeal_reference,
                owner_secret,
            )
        elif args.sandbox_economy_create_loan_contract is not None:
            (
                loan_id,
                bank_id,
                bank_cash_account_id,
                bank_loan_asset_account_id,
                bank_interest_revenue_account_id,
                borrower_owner_type,
                borrower_owner_id,
                borrower_cash_account_id,
                borrower_loan_liability_account_id,
                borrower_interest_expense_account_id,
                principal_text,
                rate_text,
                term_text,
                approval_reference,
            ) = args.sandbox_economy_create_loan_contract
            owner_secret = getpass("Owner authorization secret: ")
            result = EconomySimulator(engine).create_bank_loan_contract(
                loan_id,
                bank_id,
                bank_cash_account_id,
                bank_loan_asset_account_id,
                bank_interest_revenue_account_id,
                borrower_owner_type,
                borrower_owner_id,
                borrower_cash_account_id,
                borrower_loan_liability_account_id,
                borrower_interest_expense_account_id,
                int(principal_text),
                int(rate_text),
                int(term_text),
                approval_reference,
                owner_secret,
            )
        elif args.sandbox_economy_disburse_loan is not None:
            owner_secret = getpass("Owner authorization secret: ")
            result = EconomySimulator(engine).disburse_bank_loan(
                args.sandbox_economy_disburse_loan,
                owner_secret,
            )
        elif args.sandbox_economy_repay_loan is not None:
            loan_id, payment_text, payment_reference = args.sandbox_economy_repay_loan
            owner_secret = getpass("Owner authorization secret: ")
            result = EconomySimulator(engine).repay_bank_loan(
                loan_id,
                int(payment_text),
                payment_reference,
                owner_secret,
            )
        elif args.sandbox_economy_cancel_loan_contract is not None:
            loan_id, cancellation_reason = args.sandbox_economy_cancel_loan_contract
            owner_secret = getpass("Owner authorization secret: ")
            result = EconomySimulator(engine).cancel_bank_loan_contract(
                loan_id,
                owner_secret,
                cancellation_reason,
            )
        elif args.sandbox_economy_open_bank_deposit_account is not None:
            (
                deposit_account_id,
                bank_id,
                bank_cash_account_id,
                bank_deposit_liability_account_id,
                customer_owner_type,
                customer_owner_id,
                customer_cash_account_id,
                customer_deposit_asset_account_id,
                approval_reference,
            ) = args.sandbox_economy_open_bank_deposit_account
            owner_secret = getpass("Owner authorization secret: ")
            result = EconomySimulator(engine).create_bank_deposit_account(
                deposit_account_id,
                bank_id,
                bank_cash_account_id,
                bank_deposit_liability_account_id,
                customer_owner_type,
                customer_owner_id,
                customer_cash_account_id,
                customer_deposit_asset_account_id,
                approval_reference,
                owner_secret,
            )
        elif args.sandbox_economy_deposit is not None:
            deposit_account_id, amount_text, payment_reference = args.sandbox_economy_deposit
            owner_secret = getpass("Owner authorization secret: ")
            result = EconomySimulator(engine).deposit_to_bank(
                deposit_account_id,
                int(amount_text),
                payment_reference,
                owner_secret,
            )
        elif args.sandbox_economy_withdraw is not None:
            deposit_account_id, amount_text, payment_reference = args.sandbox_economy_withdraw
            owner_secret = getpass("Owner authorization secret: ")
            result = EconomySimulator(engine).withdraw_from_bank(
                deposit_account_id,
                int(amount_text),
                payment_reference,
                owner_secret,
            )
        elif args.sandbox_economy_open_bank_capital_account is not None:
            (
                capital_account_id,
                bank_id,
                bank_cash_account_id,
                bank_equity_account_id,
                investor_owner_type,
                investor_owner_id,
                investor_cash_account_id,
                investor_investment_asset_account_id,
                approval_reference,
            ) = args.sandbox_economy_open_bank_capital_account
            owner_secret = getpass("Owner authorization secret: ")
            result = EconomySimulator(engine).create_bank_capital_account(
                capital_account_id,
                bank_id,
                bank_cash_account_id,
                bank_equity_account_id,
                investor_owner_type,
                investor_owner_id,
                investor_cash_account_id,
                investor_investment_asset_account_id,
                approval_reference,
                owner_secret,
            )
        elif args.sandbox_economy_contribute_bank_capital is not None:
            capital_account_id, amount_text, contribution_reference = args.sandbox_economy_contribute_bank_capital
            owner_secret = getpass("Owner authorization secret: ")
            result = EconomySimulator(engine).contribute_bank_capital(
                capital_account_id,
                int(amount_text),
                contribution_reference,
                owner_secret,
            )
        elif args.sandbox_economy_open_account_typed is not None:
            account_id, owner_type, owner_id, account_type, actor_id = args.sandbox_economy_open_account_typed
            result = EconomySimulator(engine).open_account(
                account_id,
                owner_type,
                owner_id,
                actor_id,
                account_type=account_type,
            )
        elif args.sandbox_economy_open_account is not None:
            account_id, owner_type, owner_id, actor_id = args.sandbox_economy_open_account
            result = EconomySimulator(engine).open_account(
                account_id, owner_type, owner_id, actor_id,
            )
        elif args.sandbox_economy_transfer is not None:
            source_id, destination_id, amount_text, actor_id, operation_id = args.sandbox_economy_transfer
            owner_secret = getpass("Owner authorization secret: ")
            result = EconomySimulator(engine).transfer(
                source_id,
                destination_id,
                int(amount_text),
                actor_id,
                operation_id,
                args.economy_reference,
                args.description,
                owner_secret=owner_secret,
            )
        elif args.sandbox_economy_init_circulation_account:
            owner_secret = getpass("Owner authorization secret: ")
            result = EconomySimulator(engine).open_circulation_account("OWNER", owner_secret)
        elif args.sandbox_economy_request_issuance is not None:
            request_id, requester_id, beneficiary_id, amount_text, purpose, justification, reference = args.sandbox_economy_request_issuance
            result = EconomySimulator(engine).request_issuance(
                request_id,
                requester_id,
                beneficiary_id,
                int(amount_text),
                purpose,
                justification,
                reference,
            )
        elif args.sandbox_economy_approve_issuance is not None:
            request_id, confirmation, approval_reference = args.sandbox_economy_approve_issuance
            owner_secret = getpass("Owner authorization secret: ")
            result = EconomySimulator(engine).approve_issuance(
                request_id,
                owner_secret,
                confirmation,
                approval_reference,
            )
        elif args.sandbox_economy_execute_issuance is not None:
            request_id, confirmation = args.sandbox_economy_execute_issuance
            owner_secret = getpass("Owner authorization secret: ")
            result = EconomySimulator(engine).execute_issuance(
                request_id,
                owner_secret,
                confirmation,
            )
        elif args.sandbox_economy_set_product_price is not None:
            product_id, seller_account_id, amount_text, approval_reference = args.sandbox_economy_set_product_price
            owner_secret = getpass("Owner authorization secret: ")
            result = EconomySimulator(engine).set_product_price(
                product_id,
                seller_account_id,
                int(amount_text),
                approval_reference,
                owner_secret,
            )
        elif args.sandbox_economy_set_sales_tax_policy is not None:
            policy_id, rate_text, government_account_id, legal_basis_law_id, approval_reference = args.sandbox_economy_set_sales_tax_policy
            owner_secret = getpass("Owner authorization secret: ")
            result = EconomySimulator(engine).set_sales_tax_policy(
                policy_id,
                int(rate_text),
                government_account_id,
                legal_basis_law_id,
                approval_reference,
                owner_secret,
            )
        elif args.sandbox_economy_collect_sales_tax is not None:
            owner_secret = getpass("Owner authorization secret: ")
            result = EconomySimulator(engine).collect_sales_tax(
                args.sandbox_economy_collect_sales_tax,
                owner_secret,
            )
        elif args.sandbox_economy_create_reward_contract is not None:
            work_item_id, agent_id, agent_account_id, budget_account_id, amount_text, criteria, approval_reference = args.sandbox_economy_create_reward_contract
            owner_secret = getpass("Owner authorization secret: ")
            result = EconomySimulator(engine).create_development_reward_contract(
                work_item_id,
                agent_id,
                agent_account_id,
                budget_account_id,
                int(amount_text),
                criteria,
                approval_reference,
                owner_secret,
            )
        elif args.sandbox_economy_pay_development_reward is not None:
            owner_secret = getpass("Owner authorization secret: ")
            result = EconomySimulator(engine).pay_development_reward(
                args.sandbox_economy_pay_development_reward,
                owner_secret,
            )
        elif args.sandbox_economy_cancel_reward_contract is not None:
            work_item_id, cancellation_reason = args.sandbox_economy_cancel_reward_contract
            owner_secret = getpass("Owner authorization secret: ")
            result = EconomySimulator(engine).cancel_development_reward_contract(
                work_item_id,
                owner_secret,
                cancellation_reason,
            )
        elif args.sandbox_economy_create_public_expenditure is not None:
            contract_id, budget_id, payee_id, amount_text, category, purpose, deliverable, legal_basis_law_id, approval_reference = args.sandbox_economy_create_public_expenditure
            owner_secret = getpass("Owner authorization secret: ")
            result = EconomySimulator(engine).create_public_expenditure_contract(
                contract_id,
                budget_id,
                payee_id,
                int(amount_text),
                category,
                purpose,
                deliverable,
                legal_basis_law_id,
                approval_reference,
                owner_secret,
            )
        elif args.sandbox_economy_pay_public_expenditure is not None:
            contract_id, acceptance_reference = args.sandbox_economy_pay_public_expenditure
            owner_secret = getpass("Owner authorization secret: ")
            result = EconomySimulator(engine).pay_public_expenditure_contract(
                contract_id,
                owner_secret,
                acceptance_reference,
            )
        elif args.sandbox_economy_cancel_public_expenditure is not None:
            contract_id, cancellation_reason = args.sandbox_economy_cancel_public_expenditure
            owner_secret = getpass("Owner authorization secret: ")
            result = EconomySimulator(engine).cancel_public_expenditure_contract(
                contract_id,
                owner_secret,
                cancellation_reason,
            )
        else:
            company = CompanySimulator(engine)
            trade = IntercompanySimulator(engine)
            logistics = LogisticsSimulator(engine)
            transport = TransportSimulator(engine)
            if args.sandbox_world_report:
                result = WorldReportSimulator(engine).report()
            elif args.sandbox_company_report:
                result = company.report()
            elif args.sandbox_company_finance_report is not None:
                organization_id = (
                    None if args.sandbox_company_finance_report == "*"
                    else args.sandbox_company_finance_report
                )
                result = CompanyFinanceSimulator(engine).report(organization_id)
            elif args.sandbox_run_days is not None:
                result = company.run_days(args.sandbox_run_days)
            elif args.sandbox_list_work_items:
                result = {"work_items": company.list_work_items()}
            elif args.sandbox_list_employee_skill_profiles:
                result = {"employee_skill_profiles": company.list_employee_skill_profiles()}
            elif args.sandbox_set_employee_skill_profile is not None:
                organization_id, employee_id, skills_json = args.sandbox_set_employee_skill_profile
                result = company.set_employee_skill_profile(
                    organization_id, employee_id, json.loads(skills_json),
                )
            elif args.sandbox_list_employee_trainings:
                result = {"employee_trainings": company.list_employee_trainings()}
            elif args.sandbox_create_employee_training is not None:
                organization_id, employee_id, skill, target_level, title = args.sandbox_create_employee_training
                result = company.create_employee_training(
                    organization_id, employee_id, skill, int(target_level), title,
                )
            elif args.sandbox_start_employee_training is not None:
                result = company.start_employee_training(args.sandbox_start_employee_training)
            elif args.sandbox_complete_employee_training_module is not None:
                training_id, employee_id, module_id, evidence = args.sandbox_complete_employee_training_module
                result = company.complete_employee_training_module(
                    training_id, employee_id, module_id, evidence,
                )
            elif args.sandbox_assess_employee_training is not None:
                result = company.get_employee_training_assessment(args.sandbox_assess_employee_training)
            elif args.sandbox_training_review_checklist is not None:
                result = company.get_employee_training_review_checklist(args.sandbox_training_review_checklist)
            elif args.sandbox_submit_employee_training is not None:
                training_id, employee_id, evidence = args.sandbox_submit_employee_training
                result = company.submit_employee_training(training_id, employee_id, evidence)
            elif args.sandbox_review_employee_training is not None:
                training_id, decision = args.sandbox_review_employee_training
                criterion_results = json.loads(args.training_criteria) if args.training_criteria else None
                result = company.review_employee_training(
                    training_id, decision, reviewer_id="OWNER", feedback=args.training_feedback,
                    criterion_results=criterion_results,
                )
            elif args.sandbox_training_program_catalog is not None:
                skill = args.sandbox_training_program_catalog or None
                result = company.get_training_program_catalog(skill)
            elif args.sandbox_list_collaboration_events:
                result = {"collaboration_events": company.list_employee_collaboration_events()}
            elif args.sandbox_skill_training_recommendations is not None:
                organization_id = args.sandbox_skill_training_recommendations
                result = company.get_skill_training_recommendations(
                    organization_id=None if organization_id.upper() == "ALL" else organization_id,
                )
            elif args.sandbox_skill_gap_report is not None:
                organization_id = args.sandbox_skill_gap_report
                result = company.get_skill_gap_report(
                    organization_id=None if organization_id.upper() == "ALL" else organization_id,
                )
            elif args.sandbox_department_efficiency_report is not None:
                organization_id, period_start, period_end = args.sandbox_department_efficiency_report
                result = company.get_department_efficiency_report(
                    period_start, period_end,
                    organization_id=None if organization_id.upper() == "ALL" else organization_id,
                )
            elif args.sandbox_collaboration_report is not None:
                organization_id, period_start, period_end = args.sandbox_collaboration_report
                result = company.get_collaboration_report(
                    period_start, period_end,
                    organization_id=None if organization_id.upper() == "ALL" else organization_id,
                )
            elif args.sandbox_compare_collaboration_periods is not None:
                organization_id, first_start, first_end, second_start, second_end = args.sandbox_compare_collaboration_periods
                result = company.compare_collaboration_periods(
                    first_start, first_end, second_start, second_end,
                    organization_id=None if organization_id.upper() == "ALL" else organization_id,
                )
            elif args.sandbox_record_collaboration_event is not None:
                work_item_id, event_type, actor_id, other_employee_id, evidence = args.sandbox_record_collaboration_event
                result = company.record_employee_collaboration_event(
                    work_item_id, event_type, actor_id, other_employee_id, evidence,
                )
            elif args.sandbox_list_performance_reviews:
                result = {"performance_reviews": company.list_employee_performance_reviews()}
            elif args.sandbox_get_performance_evidence is not None:
                organization_id, employee_id, period_start, period_end = args.sandbox_get_performance_evidence
                result = company.get_employee_performance_evidence(
                    organization_id, employee_id, period_start, period_end,
                )
            elif args.sandbox_create_performance_review is not None:
                organization_id, employee_id, period_start, period_end = args.sandbox_create_performance_review
                result = company.create_employee_performance_review(
                    organization_id, employee_id, period_start, period_end,
                )
            elif args.sandbox_submit_performance_review is not None:
                review_id, ratings_json, evidence_json, evaluator_id = args.sandbox_submit_performance_review
                result = company.submit_employee_performance_review(
                    review_id, json.loads(ratings_json), json.loads(evidence_json),
                    evaluator_id=evaluator_id,
                )
            elif args.sandbox_finalize_performance_review is not None:
                review_id, decision = args.sandbox_finalize_performance_review
                result = company.finalize_employee_performance_review(
                    review_id, decision, reviewer_id="OWNER",
                    feedback=args.performance_review_feedback,
                )
            elif args.sandbox_list_promotion_positions:
                result = {"promotion_positions": company.list_promotion_positions()}
            elif args.sandbox_list_position_career_requirements:
                result = {"position_career_requirements": company.list_position_career_requirements()}
            elif args.sandbox_set_position_career_requirements is not None:
                position_entity_id, requirements_json = args.sandbox_set_position_career_requirements
                result = company.set_position_career_requirements(
                    position_entity_id, json.loads(requirements_json),
                )
            elif args.sandbox_recommend_promotions is not None:
                position_entity_id = args.sandbox_recommend_promotions
                result = {
                    "recommendations": company.recommend_promotions(
                        None if position_entity_id == "ALL" else position_entity_id,
                    ),
                    "proposals_created": False,
                    "hr_changed": False,
                }
            elif args.sandbox_list_promotion_proposals:
                result = {"promotion_proposals": company.list_promotion_proposals()}
            elif args.sandbox_create_promotion_proposal is not None:
                position_entity_id, employee_id = args.sandbox_create_promotion_proposal
                result = company.create_promotion_proposal(position_entity_id, employee_id)
            elif args.sandbox_review_promotion_proposal is not None:
                proposal_id, decision = args.sandbox_review_promotion_proposal
                result = company.review_promotion_proposal(
                    proposal_id, decision, reviewer_id="OWNER",
                    feedback=args.promotion_feedback,
                )
            elif args.sandbox_set_work_item_required_skills is not None:
                work_item_id, skills_json = args.sandbox_set_work_item_required_skills
                result = company.set_work_item_required_skills(
                    work_item_id, json.loads(skills_json),
                )
            elif args.sandbox_suggest_work_item_assignees is not None:
                result = {
                    "work_item_id": args.sandbox_suggest_work_item_assignees,
                    "suggestions": company.suggest_work_item_assignees(
                        args.sandbox_suggest_work_item_assignees,
                    ),
                    "assignment_performed": False,
                }
            elif args.sandbox_list_projects:
                result = {"projects": company.list_projects()}
            elif args.sandbox_create_project is not None:
                organization_id, title = args.sandbox_create_project
                result = company.create_project(organization_id, title, args.description)
            elif args.sandbox_project_status is not None:
                project_id, status = args.sandbox_project_status
                result = company.change_project_status(project_id, status)
            elif args.sandbox_create_milestone is not None:
                project_id, title = args.sandbox_create_milestone
                due_at = None
                if args.due_hours is not None:
                    if args.due_hours <= 0:
                        raise SimulationError("--due-hours must be positive.")
                    due_at = utc_iso(engine.simulation_time + timedelta(hours=args.due_hours))
                result = company.create_milestone(
                    project_id,
                    title,
                    args.description,
                    due_at=due_at,
                )
            elif args.sandbox_milestone_status is not None:
                milestone_id, status = args.sandbox_milestone_status
                result = company.change_milestone_status(
                    milestone_id,
                    status,
                    reason=args.reason,
                )
            elif args.sandbox_list_products:
                result = {"products": company.list_products()}
            elif args.sandbox_create_product is not None:
                organization_id, name = args.sandbox_create_product
                result = company.create_product(
                    organization_id,
                    name,
                    args.product_type,
                    args.description,
                    project_id=args.project_id,
                )
            elif args.sandbox_product_status is not None:
                product_id, status = args.sandbox_product_status
                result = company.change_product_status(
                    product_id,
                    status,
                    release_note=args.release_note,
                )
            elif args.sandbox_set_product_recipe is not None:
                product_id, components_json = args.sandbox_set_product_recipe
                try:
                    components = json.loads(components_json)
                except json.JSONDecodeError as exc:
                    raise SimulationError(f"Invalid recipe JSON: {exc}") from exc
                result = company.set_product_recipe(product_id, components)
            elif args.sandbox_list_production_orders:
                result = {"production_orders": company.list_production_orders()}
            elif args.sandbox_set_product_reorder_policy is not None:
                product_id, reorder_text, target_text = args.sandbox_set_product_reorder_policy
                result = company.set_product_reorder_policy(
                    product_id, int(reorder_text), int(target_text),
                )
            elif args.sandbox_list_production_recommendations:
                result = {"production_recommendations": company.production_recommendations()}
            elif args.sandbox_create_recommended_production_order is not None:
                result = company.create_recommended_production_order(
                    args.sandbox_create_recommended_production_order,
                )
            elif args.sandbox_create_production_order is not None:
                product_id, quantity_text = args.sandbox_create_production_order
                result = company.create_production_order(
                    product_id,
                    int(quantity_text),
                    project_id=args.project_id,
                    reason=args.resource_reason,
                )
            elif args.sandbox_start_production_order is not None:
                result = company.start_production_order(args.sandbox_start_production_order)
            elif args.sandbox_complete_production_order is not None:
                result = company.complete_production_order(
                    args.sandbox_complete_production_order,
                    result_note=args.result,
                    warehouse_id=args.warehouse_id,
                )
            elif args.sandbox_cancel_production_order is not None:
                result = company.cancel_production_order(
                    args.sandbox_cancel_production_order,
                    args.reason,
                )
            elif args.sandbox_list_customer_orders:
                result = {"customer_orders": company.list_customer_orders()}
            elif args.sandbox_create_customer_order is not None:
                product_id, quantity_text, buyer = args.sandbox_create_customer_order
                due_at = None
                if args.due_hours is not None:
                    if args.due_hours <= 0:
                        raise SimulationError("--due-hours must be positive.")
                    due_at = utc_iso(engine.simulation_time + timedelta(hours=args.due_hours))
                product = company._get_product(product_id)
                result = company.create_customer_order(
                    product["organization_id"], product_id, int(quantity_text), buyer,
                    due_at=due_at,
                )
            elif args.sandbox_create_priced_customer_order is not None:
                product_id, quantity_text, buyer, buyer_account_id = args.sandbox_create_priced_customer_order
                due_at = None
                if args.due_hours is not None:
                    if args.due_hours <= 0:
                        raise SimulationError("--due-hours must be positive.")
                    due_at = utc_iso(engine.simulation_time + timedelta(hours=args.due_hours))
                product = company._get_product(product_id)
                result = company.create_customer_order(
                    product["organization_id"],
                    product_id,
                    int(quantity_text),
                    buyer,
                    due_at=due_at,
                    buyer_account_id=buyer_account_id,
                )
            elif args.sandbox_accept_customer_order is not None:
                result = company.accept_customer_order(args.sandbox_accept_customer_order)
            elif args.sandbox_deliver_customer_order is not None:
                order = company._get_customer_order(args.sandbox_deliver_customer_order)
                owner_secret = None
                if order.get("buyer_account_id"):
                    owner_secret = getpass("Owner authorization secret to settle SRT customer sale: ")
                result = company.deliver_customer_order(
                    args.sandbox_deliver_customer_order,
                    delivery_note=args.result,
                    owner_secret=owner_secret,
                )
            elif args.sandbox_cancel_customer_order is not None:
                result = company.cancel_customer_order(
                    args.sandbox_cancel_customer_order,
                    args.reason,
                )
            elif args.sandbox_list_intercompany_orders:
                result = {"intercompany_orders": trade.list_orders()}
            elif args.sandbox_create_intercompany_order is not None:
                buyer_org, supplier_org, product_id, quantity_text = args.sandbox_create_intercompany_order
                result = trade.create_order(
                    buyer_org,
                    supplier_org,
                    product_id,
                    int(quantity_text),
                    buyer_account_id=args.buyer_account_id,
                )
            elif args.sandbox_accept_intercompany_order is not None:
                result = trade.accept_order(args.sandbox_accept_intercompany_order)
            elif args.sandbox_reject_intercompany_order is not None:
                result = trade.reject_order(args.sandbox_reject_intercompany_order, args.reason)
            elif args.sandbox_cancel_intercompany_order is not None:
                result = trade.cancel_order(args.sandbox_cancel_intercompany_order, args.reason)
            elif args.sandbox_list_intercompany_shipments:
                result = {"shipments": trade.list_shipments()}
            elif args.sandbox_create_intercompany_shipment is not None:
                result = trade.create_shipment(args.sandbox_create_intercompany_shipment)
            elif args.sandbox_dispatch_intercompany_shipment is not None:
                result = trade.dispatch_shipment(args.sandbox_dispatch_intercompany_shipment, note=args.result)
            elif args.sandbox_deliver_intercompany_shipment is not None:
                shipment = trade._get_shipment(args.sandbox_deliver_intercompany_shipment)
                order = trade._get_order(shipment["order_id"])
                owner_secret = None
                if order.get("buyer_account_id"):
                    owner_secret = getpass("Owner authorization secret to settle inter-company SRT delivery: ")
                result = trade.deliver_shipment(
                    args.sandbox_deliver_intercompany_shipment,
                    note=args.result,
                    owner_secret=owner_secret,
                )
            elif args.sandbox_list_intercompany_returns:
                result = {"returns": trade.list_returns()}
            elif args.sandbox_create_intercompany_return is not None:
                order_id, quantity_text, reason = args.sandbox_create_intercompany_return
                result = trade.create_return(order_id, int(quantity_text), reason)
            elif args.sandbox_accept_intercompany_return is not None:
                result = trade.decide_return(args.sandbox_accept_intercompany_return, True)
            elif args.sandbox_reject_intercompany_return is not None:
                result = trade.decide_return(args.sandbox_reject_intercompany_return, False, args.reason)
            elif args.sandbox_list_intercompany_return_shipments:
                result = {"return_shipments": trade.list_return_shipments()}
            elif args.sandbox_create_intercompany_return_shipment is not None:
                result = trade.create_return_shipment(args.sandbox_create_intercompany_return_shipment)
            elif args.sandbox_dispatch_intercompany_return_shipment is not None:
                result = trade.dispatch_return_shipment(args.sandbox_dispatch_intercompany_return_shipment, note=args.result)
            elif args.sandbox_deliver_intercompany_return_shipment is not None:
                result = trade.deliver_return_shipment(args.sandbox_deliver_intercompany_return_shipment, note=args.result)
            elif args.sandbox_list_warehouses:
                result = {"warehouses": logistics.list_warehouses()}
            elif args.sandbox_create_warehouse is not None:
                organization_id, name, location = args.sandbox_create_warehouse
                result = logistics.create_warehouse(organization_id, name, location)
            elif args.sandbox_initialize_warehouse_stock is not None:
                warehouse_id, product_id, quantity_text = args.sandbox_initialize_warehouse_stock
                result = logistics.initialize_stock(warehouse_id, product_id, int(quantity_text), note=args.result)
            elif args.sandbox_list_warehouse_inventory:
                result = {"inventory": logistics.list_inventory()}
            elif args.sandbox_list_warehouse_transfers:
                result = {"transfers": logistics.list_transfers()}
            elif args.sandbox_create_warehouse_transfer is not None:
                source_id, destination_id, product_id, quantity_text = args.sandbox_create_warehouse_transfer
                result = logistics.create_transfer(source_id, destination_id, product_id, int(quantity_text), reason=args.reason)
            elif args.sandbox_dispatch_warehouse_transfer is not None:
                result = logistics.dispatch_transfer(args.sandbox_dispatch_warehouse_transfer, note=args.result)
            elif args.sandbox_receive_warehouse_transfer is not None:
                result = logistics.receive_transfer(args.sandbox_receive_warehouse_transfer, note=args.result)
            elif args.sandbox_cancel_warehouse_transfer is not None:
                result = logistics.cancel_transfer(args.sandbox_cancel_warehouse_transfer, args.reason)
            elif args.sandbox_list_transport_carriers:
                result = {"carriers": transport.list_carriers()}
            elif args.sandbox_create_transport_carrier is not None:
                organization_id, name = args.sandbox_create_transport_carrier
                result = transport.create_carrier(organization_id, name)
            elif args.sandbox_list_transport_vehicles:
                result = {"vehicles": transport.list_vehicles()}
            elif args.sandbox_create_transport_vehicle is not None:
                carrier_id, name, vehicle_type, capacity_text = args.sandbox_create_transport_vehicle
                result = transport.create_vehicle(carrier_id, name, vehicle_type, int(capacity_text))
            elif args.sandbox_list_transport_routes:
                result = {"routes": transport.list_routes()}
            elif args.sandbox_create_transport_route is not None:
                carrier_id, origin, destination, distance_text, hours_text = args.sandbox_create_transport_route
                result = transport.create_route(
                    carrier_id, origin, destination, float(distance_text), float(hours_text),
                )
            elif args.sandbox_list_freight_shipments:
                result = {"freight_shipments": transport.list_shipments()}
            elif args.sandbox_create_freight_shipment is not None:
                carrier_id, vehicle_id, route_id, cargo, quantity_text = args.sandbox_create_freight_shipment
                result = transport.create_shipment(
                    carrier_id, vehicle_id, route_id, cargo, int(quantity_text),
                )
            elif args.sandbox_create_transfer_freight is not None:
                transfer_id, carrier_id, vehicle_id, route_id = args.sandbox_create_transfer_freight
                result = transport.create_warehouse_transfer_shipment(
                    transfer_id, carrier_id, vehicle_id, route_id,
                )
            elif args.sandbox_create_intercompany_freight is not None:
                trade_shipment_id, carrier_id, vehicle_id, route_id = args.sandbox_create_intercompany_freight
                result = transport.create_intercompany_freight_shipment(
                    trade_shipment_id, carrier_id, vehicle_id, route_id,
                )
            elif args.sandbox_create_intercompany_return_freight is not None:
                return_shipment_id, carrier_id, vehicle_id, route_id = args.sandbox_create_intercompany_return_freight
                result = transport.create_intercompany_return_freight_shipment(
                    return_shipment_id, carrier_id, vehicle_id, route_id,
                )
            elif args.sandbox_dispatch_freight_shipment is not None:
                result = transport.dispatch_shipment(args.sandbox_dispatch_freight_shipment, note=args.result)
            elif args.sandbox_delay_freight_shipment is not None:
                shipment_id, hours_text = args.sandbox_delay_freight_shipment
                result = transport.delay_shipment(
                    shipment_id, float(hours_text), note=args.reason,
                )
            elif args.sandbox_report_freight_incident is not None:
                shipment_id, damaged_text, lost_text = args.sandbox_report_freight_incident
                result = transport.report_incident(
                    shipment_id, damaged_quantity=int(damaged_text),
                    lost_quantity=int(lost_text), note=args.description,
                )
            elif args.sandbox_arrive_freight_shipment is not None:
                freight = transport._shipment(args.sandbox_arrive_freight_shipment)
                owner_secret = None
                if freight["reference_type"] == "INTERCOMPANY_SHIPMENT":
                    linked = IntercompanySimulator(engine)._get_shipment(freight["reference_id"])
                    trade_order = IntercompanySimulator(engine)._get_order(linked["order_id"])
                    if (
                        trade_order.get("buyer_account_id")
                        and not freight["damaged_quantity"]
                        and not freight["lost_quantity"]
                    ):
                        owner_secret = getpass(
                            "Owner authorization secret to settle inter-company freight delivery: "
                        )
                result = transport.arrive_shipment(
                    args.sandbox_arrive_freight_shipment,
                    note=args.result,
                    owner_secret=owner_secret,
                )
            elif args.sandbox_list_transport_claims:
                result = {"transport_claims": transport.list_claims()}
            elif args.sandbox_create_transport_claim is not None:
                shipment_id, description = args.sandbox_create_transport_claim
                result = transport.create_claim(shipment_id, description)
            elif args.sandbox_decide_transport_claim is not None:
                claim_id, decision = args.sandbox_decide_transport_claim
                if decision not in {"ACCEPTED", "REJECTED"}:
                    raise SimulationError("Claim decision must be ACCEPTED or REJECTED.")
                result = transport.decide_claim(
                    claim_id, decision == "ACCEPTED", args.reason,
                )
            elif args.sandbox_list_incoming_inventory:
                result = {"incoming_inventory": trade.incoming_inventory()}
            elif args.sandbox_list_resources:
                result = {"resources": company.list_resources()}
            elif args.sandbox_create_resource is not None:
                organization_id, name = args.sandbox_create_resource
                result = company.create_resource(
                    organization_id,
                    name,
                    args.resource_category,
                    args.resource_unit,
                    quantity=args.resource_quantity,
                    reorder_level=args.resource_reorder_level,
                    description=args.description,
                )
            elif args.sandbox_adjust_resource is not None:
                resource_id, delta_text = args.sandbox_adjust_resource
                result = company.adjust_resource_stock(
                    resource_id,
                    int(delta_text),
                    args.resource_reason,
                )
            elif args.sandbox_reserve_resource is not None:
                resource_id, quantity_text = args.sandbox_reserve_resource
                result = company.reserve_resource(
                    resource_id,
                    int(quantity_text),
                    project_id=args.project_id,
                    reason=args.resource_reason,
                )
            elif args.sandbox_release_reservation is not None:
                result = company.release_resource_reservation(
                    args.sandbox_release_reservation,
                    args.quantity,
                    args.resource_reason,
                )
            elif args.sandbox_consume_reservation is not None:
                result = company.consume_resource_reservation(
                    args.sandbox_consume_reservation,
                    args.quantity,
                    reason=args.resource_reason,
                )
            elif args.sandbox_create_work_item is not None:
                organization_id, title = args.sandbox_create_work_item
                due_at = None
                if args.due_hours is not None:
                    if args.due_hours <= 0:
                        raise SimulationError("--due-hours must be positive.")
                    due_at = utc_iso(engine.simulation_time + timedelta(hours=args.due_hours))
                result = company.create_work_item(
                    organization_id,
                    title,
                    args.description,
                    args.department,
                    priority=args.priority,
                    due_at=due_at,
                    project_id=args.project_id,
                    milestone_id=args.milestone_id,
                )
            elif args.sandbox_assign_work_item is not None:
                work_item_id, agent_id = args.sandbox_assign_work_item
                result = company.assign_work_item(work_item_id, agent_id)
            elif args.sandbox_start_work_item is not None:
                result = company.start_work_item(args.sandbox_start_work_item)
            elif args.sandbox_complete_work_item is not None:
                work_item_id, agent_id = args.sandbox_complete_work_item
                result = company.submit_work_item(work_item_id, agent_id, args.result)
            elif args.sandbox_review_work_item is not None:
                work_item_id, decision = args.sandbox_review_work_item
                feedback = args.reason if decision == "CHANGES_REQUESTED" else ""
                owner_secret = None
                if decision == "ACCEPTED":
                    economy = EconomySimulator(engine)
                    reward_contract = economy.get_development_reward_contract(work_item_id)
                    if reward_contract is not None and reward_contract["status"] != "CANCELLED":
                        owner_secret = getpass("Owner authorization secret to accept and pay the contracted reward: ")
                result = company.review_work_item(
                    work_item_id,
                    decision,
                    feedback,
                    owner_secret=owner_secret,
                )
            else:
                result = company.cancel_work_item(args.sandbox_cancel_work_item, args.reason)
        _json(result)
        return 0
    except (GovernmentExecutionError, GovernmentError, LegislationError, ParliamentError, PoliticsError, SimulationError, IntegrityError, OSError, ValueError) as exc:
        print(f"SIMULATION ERROR: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
