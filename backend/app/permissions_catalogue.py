"""
Authoritative Phase 1 permission catalogue (spec Section 9), plus a small
set of default roles used only to seed a usable starting point -- roles
and their permission grants remain ordinary, admin-editable configuration
data after seeding (see routers/roles.py), not hard-coded logic.

Every permission code referenced anywhere in the backend (deps.py's
require_permission calls) MUST appear in PERMISSION_CATALOGUE. This is
enforced by scripts/seed_permissions.py failing loudly on drift, and by
tests/test_permission_catalogue.py.
"""

# (code, category, description)
PERMISSION_CATALOGUE = [
    # Members
    ("member.view", "Members", "View member records"),
    ("member.create", "Members", "Create a new member record"),
    ("member.update", "Members", "Edit an existing member record"),
    ("member.deactivate", "Members", "Deactivate or reactivate a member record"),
    # Savings (foundation only -- full savings engine is Phase 4)
    ("savings.view", "Savings", "View savings records"),
    ("savings.request_change", "Savings", "Request a savings amount change"),
    ("savings.approve_change", "Savings", "Approve a savings amount change request"),
    ("savings.reject_change", "Savings", "Reject a savings amount change request"),
    (
        "savings.settle",
        "Savings",
        "Settle an exiting member's savings against loans and record the payout",
    ),
    # Loans
    ("loan.view", "Loans", "View loans and loan applications"),
    ("loan.review", "Loans", "Verify loan-application form-fee payments"),
    ("loan.approve", "Loans", "Approve or reject a loan application decision"),
    ("loan.reject", "Loans", "Reject a loan application decision"),
    ("loan.fee_verify", "Loans", "Verify/reject a separately-paid loan fee payment"),
    # Disbursement
    ("disbursement.prepare", "Disbursement", "Prepare a disbursement/manifest"),
    ("disbursement.approve", "Disbursement", "Approve a prepared disbursement"),
    ("disbursement.submit", "Disbursement", "Submit/execute a disbursement"),
    ("disbursement.reconcile", "Disbursement", "Reconcile a disbursement against bank confirmation"),
    # Repayments
    ("repayment.view", "Repayments", "View loan repayments"),
    ("repayment.record", "Repayments", "Record a repayment"),
    ("repayment.verify", "Repayments", "Verify/reject a submitted repayment"),
    ("repayment.reverse", "Repayments", "Reverse a previously verified repayment"),
    # Payroll deductions
    ("deduction.view", "Deductions", "View monthly payroll deduction records and schedules"),
    ("deduction.create", "Deductions", "Create and edit draft monthly payroll deductions"),
    ("deduction.submit", "Deductions", "Submit or return-to-draft a monthly deduction schedule"),
    ("deduction.confirm", "Deductions", "Confirm payroll deductions were deducted, or mark them not deducted"),
    ("deduction.void", "Deductions", "Void a deduction record, reversing any applied loan credits"),
    # Dividends
    ("dividend.view", "Dividends", "View dividend runs, allocations and payouts"),
    ("dividend.declare", "Dividends", "Compute and declare a fiscal year's dividend"),
    ("dividend.pay", "Dividends", "Record dividend payout batches"),
    # Accounting foundation (full ledger is Phase 3)
    ("accounting.view", "Accounting", "View accounting records"),
    ("accounting.post", "Accounting", "Post an accounting transaction"),
    ("accounting.adjust", "Accounting", "Adjust an accounting transaction"),
    ("accounting.reverse", "Accounting", "Reverse an accounting transaction"),
    ("accounting.reconcile", "Accounting", "Reconcile accounting records"),
    # Reports
    ("report.member", "Reports", "Run member-level reports"),
    ("report.financial", "Reports", "Run financial reports"),
    ("report.accounting", "Reports", "Run accounting reports"),
    ("report.export", "Reports", "Export a report"),

    # Refund management (Phase 2)
    ("refund.view", "Refunds", "View refund cases and reconciliation history"),
    ("refund.reconcile", "Refunds", "Create and revise exact-source refund reconciliations"),
    ("refund.verify", "Refunds", "Independently verify refund reconciliations and evidence"),
    ("refund.initiate", "Refunds", "Initiate a member refund claim"),
    ("refund.approve", "Refunds", "Approve refund claims under configured approval limits"),
    ("refund.transfer_prepare", "Refunds", "Prepare a refund bank transfer"),
    ("refund.transfer_initiate", "Refunds", "Record initiation of an externally executed refund transfer"),
    ("refund.transfer_reconcile", "Refunds", "Reconcile an external refund transfer outcome"),
    ("refund.settle", "Refunds", "Settle an evidenced successful refund transfer"),
    ("refund.recovery", "Refunds", "Manage refund recovery authorizations and receipts"),
    ("refund.case_verify", "Refunds", "Independently verify refund cases"),
    ("refund.recovery_authorize", "Refunds", "Independently authorize recovery cases"),
    ("refund.recovery_receipt_verify", "Refunds", "Independently verify recovery receipts"),
    ("refund.recovery_post", "Refunds", "Post verified recovery receipts through accounting controls"),
    ("refund.reverse", "Refunds", "Authorize and record refund settlement reversals"),
    ("refund.configuration_manage", "Refunds", "Manage versioned cooperative refund configuration"),

    # Administration
    ("admin.user_manage", "Administration", "Create, update, suspend or deactivate user accounts"),
    ("admin.role_manage", "Administration", "Create, update and assign roles"),
    ("admin.permission_manage", "Administration", "View permissions and manage role-permission grants"),
    ("admin.office_manage", "Administration", "Create and update offices/positions"),
    ("admin.settings_manage", "Administration", "Edit cooperative-wide settings"),
    # Branding
    ("branding.view", "Branding", "View the cooperative branding settings"),
    ("branding.manage", "Branding", "Edit the cooperative name, monogram and logo"),
    # Audit
    ("audit.view", "Audit", "View the audit trail"),
    ("audit.export", "Audit", "Export audit events"),
]

PERMISSION_CODES = {code for code, _, _ in PERMISSION_CATALOGUE}

# Default roles seeded on first setup. These are a *starting point*, not a
# lock-in -- an authorized admin (admin.role_manage) can rename, retire, or
# create additional roles, and can change which permissions any role
# grants, through the roles API.
DEFAULT_ROLES = {
    "Super Admin": {
        "description": "Full configuration authority. Reserved for a small number of accounts.",
        "permissions": sorted(PERMISSION_CODES),
    },
    "Loan Officer": {
        "description": "Reviews and decides loan applications; verifies repayments.",
        "permissions": [
            "member.view",
            "loan.view",
            "loan.review",
            "loan.approve",
            "loan.reject",
            "loan.fee_verify",
            "repayment.view",
            "repayment.verify",
            "deduction.view",
            "report.member",
        ],
    },
    "Treasurer": {
        "description": "Handles disbursement, payroll deductions and financial reconciliation.",
        "permissions": [
            "member.view",
            "loan.view",
            "loan.fee_verify",
            "disbursement.prepare",
            "disbursement.approve",
            "disbursement.submit",
            "disbursement.reconcile",
            "deduction.view",
            "deduction.create",
            "deduction.submit",
            "deduction.confirm",
            "deduction.void",
            "savings.view",
            "savings.settle",
            "dividend.view",
            "dividend.declare",
            "dividend.pay",
            "accounting.view",
            "accounting.post",
            "accounting.adjust",
            "accounting.reverse",
            "accounting.reconcile",
            "report.financial",
            "report.accounting",
        ],
    },
    "Secretary": {
        "description": "Maintains member records and savings-change decisions.",
        "permissions": [
            "member.view",
            "member.create",
            "member.update",
            "savings.view",
            "savings.approve_change",
            "savings.reject_change",
            "dividend.view",
            "report.member",
        ],
    },
    "Auditor": {
        "description": "Read-only oversight of financial records and the audit trail.",
        "permissions": [
            "member.view",
            "loan.view",
            "repayment.view",
            "deduction.view",
            "dividend.view",
            "accounting.view",
            "report.financial",
            "report.accounting",
            "audit.view",
            "audit.export",
        ],
    },
}
