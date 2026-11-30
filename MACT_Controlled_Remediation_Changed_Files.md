# MACT Cooperative Manager — Controlled Remediation Changed Files

**Report date:** 2026-11-30
**Programme commits (chronological, all on `main` via merges `4454cb4`, `224d5b4`, `54c9d36`):**
`0ebf5be` (A/B/E/G) · `1045a16`+`bbab5cf`+`db9fdf8` (G suspension) · `422dd38` (C) · `49ab171` (F) · `637031c` (D) · `3c5b9da` (H) · `4ee1811`+`762ed2f` (I + reporting)

No files were deleted by the programme. `frontend/tsconfig.tsbuildinfo` remained deliberately unstaged throughout. Report 1 (`MACT_Controlled_Remediation_PreImplementation_Assessment.md`) was added in `0ebf5be`.

## 1. Workstream A/B/E/G — `0ebf5be` "Close controlled remediation workflow and accessibility gaps"

### Backend

| Status | File | Purpose |
|---|---|---|
| M | `backend/app/audit_service.py` | Audit support for the new repayment-submission and reschedule events (no secrets/receipt contents) |
| M | `backend/app/cashbook.py` | Receipt policy: positive-fee verification blocked when Cashbook disabled/unopened/period-locked; zero-fee stays a no-op |
| M | `backend/app/dashboard.py` | Approved-awaiting-disbursement count now filters `resulting_loan_id IS NULL` |
| M | `backend/app/notification_service.py` | Staff recipients filtered by active flag **and** `account_status == ACTIVE`; permission-scoped submission notices |
| M | `backend/app/routers/loan_applications.py` | Row-locked, idempotent cancellation; reschedule locking + audit; terminal payment-status review without status overwrite |
| M | `backend/app/routers/loan_repayments.py` | Submission emits staff notification + audit, uses the idempotency foundation; narrow pending-queue/detail access for `repayment.verify` |
| M | `backend/tests/test_admin_dashboard.py` | Count-correction coverage |
| M | `backend/tests/test_cashbook.py` | Disabled/unopened/locked-book verification-block coverage |
| A | `backend/tests/test_loan_application_lifecycle.py` | Cancellation/reschedule locking, idempotency, terminal-state payment review |
| M | `backend/tests/test_loan_application_workflow.py` | Updated for lifecycle changes |
| M | `backend/tests/test_notifications.py` | Submission-notice and active-account-recipient coverage |
| A | `backend/tests/test_repayment_submission_workflow.py` | Notice + audit + idempotent retry behavior of submission |

### Frontend

| Status | File | Purpose |
|---|---|---|
| M | `frontend/app/(admin)/admin/loan-repayments/page.tsx` | Accepts the `status=awaiting_verification` deep link from notices/nav |
| M | `frontend/app/change-password/page.tsx` | E: switched to `PasswordInput` |
| M | `frontend/app/globals.css` | E: styling baseline for the shared password field |
| M | `frontend/app/login/page.tsx` | E: `PasswordInput` + correct autocomplete/labels |
| M | `frontend/app/reset-password/page.tsx` | E: both password fields via `PasswordInput` |
| M | `frontend/components/admin-shell/AdminNav/index.test.tsx` | Verifier nav case |
| M | `frontend/components/admin-shell/hooks/useAdminNav.ts` | Loan-repayments entry now offered to `repayment.verify` holders, deep-linked to the pending queue |
| M | `frontend/components/admin-users/CreateStaffForm/index.tsx` | E: `PasswordInput` |
| M | `frontend/components/admin-users/ResetPasswordRow/index.tsx` | E: `PasswordInput` |
| M | `frontend/components/dashboard/ContributionCard/index.tsx` | B: removed the falsy-amount early return; "not yet set" state; NULL-safe modal/history; surfaced history-load errors |
| M | `frontend/components/dashboard/ContributionCard/index.test.tsx` | B: replaced the contradictory test with NULL-amount coverage |
| M | `frontend/components/dashboard/LoansSection/index.tsx` | A: in-flight disable/"Submitting…" state on repayment submission |
| M | `frontend/components/dashboard/LoansSection/index.test.tsx` | Submission-state coverage |
| M | `frontend/components/dashboard/hooks/useDashboardPage.ts` (+ M test) | A: stable per-attempt idempotency key on repayment submission |
| M | `frontend/components/home/HomeView/index.tsx` (+ M test) | Verifier landing link mirrors the nav rule |
| A | `frontend/components/loan-applications/LoanApplicationsView/index.test.tsx` | G: dedicated Pending/Approved/Rejected/Cancelled/All views, cancelled excluded from active queue |
| M | `frontend/components/loan-applications/LoanApplicationsView/index.tsx` | G: the historical admin views themselves |
| M | `frontend/components/loan-applications/hooks/useLoanApplicationsPage.ts` (+ M test) | G: view/tab state and filtering |
| M | `frontend/components/loan-repayments/LoanRepaymentsView/index.tsx` | A: pending-queue presentation for verifiers |
| M | `frontend/components/loan-repayments/hooks/useLoanRepaymentsPage.ts` (+ M test) | A: queue scope handling |
| A | `frontend/components/ui/PasswordInput/index.tsx` | E: shared accessible field — hidden default, independent eye toggle, preserved value, no submit on toggle, autocomplete |
| A | `frontend/components/ui/PasswordInput/index.test.tsx` | E: toggle/independence/keyboard/no-submit tests |
| M | `frontend/lib/api/client.ts` (+ M test) | A: header pass-through so callers can send `Idempotency-Key` |
| M | `frontend/lib/api/repayments.ts` | A: submission call carries the retry key |

## 2. Workstream G extension — suspension release `1045a16` / `bbab5cf` / `db9fdf8` (merged `224d5b4`, deployed 2026-11-29)

| Status | File | Purpose |
|---|---|---|
| M | `backend/app/dashboard.py` | Suspension-aware queue figures |
| A | `backend/app/loan_lifecycle.py` | Suspension/resume service + verified-fee financial-year expiry rules |
| M | `backend/app/models.py` | Application suspension state and fee-expiry columns |
| M | `backend/app/routers/loan_applications.py` | Suspend/resume endpoints and guards |
| M | `backend/app/schemas.py` | Suspension/fee-validity fields on DTOs |
| M | `backend/tests/test_admin_dashboard.py` | Suspension count coverage |
| M | `backend/tests/test_loan_application_lifecycle.py` | Suspension interaction with cancel/reschedule |
| A | `backend/tests/test_loan_application_suspension.py` | Full suspension + FY fee-expiry matrix (335 lines) |
| A | `frontend/components/dashboard/ApplicationsSection/ApplicationScheduleDialog.tsx` (+ A test) | Member reschedule dialog |
| M | `frontend/components/dashboard/ApplicationsSection/index.tsx` (+ A test) | Suspended state presentation and unified wizard openers |
| M | `frontend/components/dashboard/ApplyForLoan/index.tsx` (+ M test, `bbab5cf`) | Distinct button keys so Continue can never submit the form; wizard resets |
| M | `frontend/components/dashboard/DashboardView/index.tsx` (+ M test) | Mounts the schedule dialog/state |
| M | `frontend/components/dashboard/hooks/useDashboardPage.ts` (+ M test) | Suspension/reschedule client calls |
| M | `frontend/components/loan-applications/ApplicationReviewPanel/index.tsx` (+ M test) | Admin suspension/resume controls and fee-validity display |
| M | `frontend/components/loan-applications/LoanApplicationsView/index.tsx` (+ M test) | Suspended queue visibility |
| M | `frontend/components/loan-applications/hooks/useLoanApplicationsPage.ts` (+ M test) | Suspension actions state |
| M | `frontend/lib/api/applications.ts` | Suspend/resume/schedule API calls |
| M | `scripts/apply_manual_migrations.py` | Registers the suspension migration |
| A | `scripts/manual_migration_2026_11_loan_application_suspension.sql` | Additive suspension/fee-expiry schema |
| A | `scripts/rollback_2026_11_loan_application_suspension.sql` | Rollback path |
| M | `scripts/seed_local_sample_data.py` | Sandbox fixtures for suspended applications |

## 3. Workstream C — `422dd38` "Harden first-login credential lifecycle" (28 files)

| Status | File | Purpose |
|---|---|---|
| M | `backend/app/account_lifecycle.py` | Row-locked failure increments; lockout expiry resets the counter |
| A | `backend/app/credential_service.py` | Setup-token + temporary-password issuance, invalidation, expiry, delivery-status, PostgreSQL-backed rate limiting, audit (no secrets) |
| M | `backend/app/deps.py` | Backend-enforced `must_change_password` gate with only setup/change endpoints exempt |
| M | `backend/app/email_utils.py` | Branded setup-link email + persisted delivery outcome |
| M | `backend/app/models.py` | Token purpose/delivery/issuance metadata; temporary-credential storage (hash only) |
| M | `backend/app/routers/auth.py` | Setup-token validation, first-password completion, session revocation on reset/replacement, existence-leak removal from locked/inactive login responses |
| M | `backend/app/schemas.py` | Credential-delivery request/response models |
| M | `backend/tests/test_auth.py` | Gate + revocation + non-leaking login responses |
| A | `backend/tests/test_first_login_credentials.py` | Full C lifecycle (499 lines) |
| M | `backend/tests/test_login_state_reconciliation.py` | Adjusted for fail-closed responses |
| M | `backend/tests/test_nok_conflict_enforcement.py` | Unaffected-policy guard after auth changes |
| M | `backend/tests/test_notifications.py` | Delivery-status interaction |
| A | `frontend/app/change-password/components/ChangePasswordContent.tsx` | Token-aware page split |
| A | `frontend/app/change-password/components/PasswordChangeForm.tsx` | First-password mode (no current password with valid setup token) |
| A | `frontend/app/change-password/page.test.tsx` | Setup-token flows |
| M | `frontend/app/change-password/page.tsx` | Thin route delegating to components |
| A | `frontend/components/members/MemberCredentialDeliveryModal/index.tsx` (+ A test) | One-time temporary-password display with Copy and explicit dismissal |
| M | `frontend/components/members/MemberDetailsModal/index.tsx` (+ M test) | Admin credential-delivery entry point |
| M | `frontend/components/members/MembersView/index.tsx` | Wires the delivery modal |
| M | `frontend/components/members/hooks/useMembersPage.ts` (+ M test) | Replaces `window.prompt` with the API-driven flow |
| M | `frontend/lib/api/auth.ts` | Setup-token verification / first-password endpoints |
| M | `frontend/lib/api/members.ts` | Credential-issuance calls |
| M | `scripts/apply_manual_migrations.py` | Registers the C migration |
| A | `scripts/manual_migration_2026_11_first_login_credentials.sql` | Additive token-metadata columns |
| A | `scripts/rollback_2026_11_first_login_credentials.sql` | Rollback path |

## 4. Workstream F — `49ab171` "Enforce server-authoritative session expiry" (24 files)

| Status | File | Purpose |
|---|---|---|
| M | `backend/.env.example` | Documents the session-policy variables |
| M | `backend/app/auth.py` | Eight-hour absolute token lifetime aligned with the session deadline |
| M | `backend/app/deps.py` | Fail-closed validation: required matching session, user binding, revocation, absolute + idle expiry |
| M | `backend/app/models.py` | `AuthSession` activity metadata and persisted revocation reasons |
| M | `backend/app/routers/auth.py` | Continue-session endpoint (row-locked, activity-only renewal); login issues provable sessions |
| M | `backend/app/schemas.py` | Session deadline fields in responses |
| A | `backend/app/session_service.py` | Central policy engine: role-based idle (15/30 min), absolute expiry, expiry-reason revocation |
| M | `backend/tests/conftest.py` | Fixtures create real `AuthSession` rows (no fail-open reliance) |
| M | `backend/tests/test_loan_application_lifecycle.py` | Session-aware auth plumbing |
| M | `backend/tests/test_loan_fees.py` | Session-aware auth plumbing |
| A | `backend/tests/test_session_timeouts.py` | Idle/absolute/continue/polling-exclusion matrix |
| M | `frontend/app/layout.tsx` | Mounts `SessionProvider` |
| M | `frontend/app/login/login-redirects.test.tsx` | Expiry redirect behavior |
| A | `frontend/components/auth/SessionProvider/index.tsx` (+ A test) | Five-minute warning countdown, explicit Continue, cross-tab coordination, server deadlines as authority |
| A | `frontend/components/auth/SessionProvider/SessionWarningModal.tsx` | The warning dialog |
| M | `frontend/lib/api/auth.ts` | Continue-session call |
| M | `frontend/lib/api/client.ts` (+ M test) | Expiry handling; guarantees polling/retry paths never signal activity |
| A | `frontend/lib/session.ts` | Shared session-deadline utilities/channel |
| M | `frontend/lib/useAuth.ts` | Logout/reauth flow on revocation |
| M | `scripts/apply_manual_migrations.py` | Registers the F migration |
| A | `scripts/manual_migration_2026_11_session_timeouts.sql` | Additive session columns |
| A | `scripts/rollback_2026_11_session_timeouts.sql` | Rollback path |

## 5. Workstream D — `637031c` "Add independent balance visibility controls" (13 files)

| Status | File | Purpose |
|---|---|---|
| M | `frontend/components/dashboard/AccountOverview/index.tsx` | Masks savings/loan figures; suppresses comparison bars when either side is hidden |
| A | `frontend/components/dashboard/BalanceVisibility/index.tsx` | Provider, `useBalanceVisibility`, `moneyText`/`maskedText`, controls bar; booleans-only sessionStorage |
| A | `frontend/components/dashboard/BalanceVisibility/index.test.tsx` | Defaults, independence, storage shape, keyboard |
| M | `frontend/components/dashboard/ContributionCard/index.tsx` | Masks monthly amount, pending request, history, modal hint under the savings toggle |
| M | `frontend/components/dashboard/DashboardView/index.tsx` (+ M test) | Wraps the tree in the provider; renders the controls |
| M | `frontend/components/dashboard/LoansSection/index.tsx` (+ M test) | Masks principal/instalment/balance/fee cells including composite labels |
| M | `frontend/components/dashboard/MembershipCard/index.tsx` | Masks "Monthly savings" |
| M | `frontend/components/dashboard/SummaryCards/index.tsx` | Masks headline balances; "to savings" breakdown needs both toggles |
| M | `frontend/components/dashboard/dashboard.module.css` | Toggle-bar styles: 44 px targets, `aria-pressed` pill, wrapping row, 300 ms transitions |
| M | `frontend/components/dashboard/hooks/useDashboardPage.ts` | Surfaces model data through the visibility provider |
| M | `frontend/components/dashboard/icons.tsx` | `eye` / `eyeOff` icons |

## 6. Workstream H — `3c5b9da` "Add member profile pictures" (25 files)

| Status | File | Purpose |
|---|---|---|
| M | `backend/app/blob_storage.py` | Token-free `fetch_blob` byte reads for authenticated serving |
| M | `backend/app/models.py` | `Member.photo_url` |
| A | `backend/app/profile_photo.py` | Pillow re-encode: format/size/dimension limits, metadata strip, safe filenames |
| M | `backend/app/routers/members.py` | Five photo routes: self PUT/DELETE, admin PUT/DELETE (`member.update` + COI 409), byte GET (no-store, bearer-only) |
| M | `backend/app/schemas.py` | `has_photo` on `MemberOut` / `MemberRelationshipOut` (URL never exposed) |
| M | `backend/app/validation.py` | Shared raster allowlist/magic-byte checks extended for photo reuse |
| M | `backend/requirements.txt` | `pillow==13.0.0` |
| A | `backend/tests/test_profile_photo.py` | 12 tests: validation, re-encode, permissions, COI, audit, byte-serving |
| M | `frontend/components/dashboard/MemberShell/index.tsx` | ASCII `initialsOf` deleted; consumes `MemberAvatar` |
| A | `frontend/components/dashboard/ProfilePhotoCard/index.tsx` | Dashboard photo management card |
| M | `frontend/components/members/MemberDetailsModal/index.tsx` | Mounts the editor when `canManagePhoto && !conflicted` |
| M | `frontend/components/members/MemberTable/index.tsx` | Avatars in directory rows |
| M | `frontend/components/members/MembersView/index.tsx` | Passes photo capability flags |
| M | `frontend/components/members/hooks/useMembersPage.ts` | Admin replace/remove calls + feedback |
| A | `frontend/components/ui/MemberAvatar/index.tsx` (+ A test, + M CSS) | Unicode monogram from `last_name`, object-URL fetch/revoke lifecycle, broken-image fallback |
| A | `frontend/components/ui/MemberPhotoEditor/index.tsx` (+ A test, + M CSS) | Shared self/admin editor: preview, Save/Replace/Remove, dismissible auto-clearing feedback, 409 verbatim surface |
| M | `frontend/lib/api/client.ts` | `apiFetchBlobUrl` — authenticated byte fetch to object URL |
| M | `frontend/lib/api/members.ts` | The five photo API calls |
| A | `frontend/lib/readImageAsBase64.ts` | Client pre-checks (type/size) before upload |
| M | `scripts/apply_manual_migrations.py` | Registers the H migration |
| A | `scripts/manual_migration_2026_11_profile_photo.sql` | Additive `members.photo_url` |

## 7. Workstream I — `4ee1811` "Add a visible close control to the notifications panel"

| Status | File | Purpose |
|---|---|---|
| M | `frontend/components/notifications/NotificationBell/index.tsx` | Header `CloseButton` via the non-mutating `close(true)`; `headerActions` group |
| M | `frontend/components/notifications/NotificationBell/NotificationBell.module.css` | Wrapping header layout at narrow widths |
| M | `frontend/components/notifications/NotificationBell/index.test.tsx` | Focus restoration + zero-mutation/zero-refetch close assertions |
| M | `implementation-report.md` | §37–§39 added in `4ee1811`; §40 + status updates in `762ed2f` |

(The shared `ui/CloseButton` predates workstream I; its sm control renders 26×36 because of the app-wide `button { min-height: 36px }` floor in `globals.css`, which I did not touch.)

## 8. Database migration details

All additive, idempotent, registered in `ORDERED_MIGRATIONS`, applied and re-applied to sandbox `mact_local`/`mact_test`:

1. `manual_migration_2026_11_universal_loan_fee.sql` — G baseline (production applied + verified 2026-11-27)
2. `manual_migration_2026_11_loan_application_suspension.sql` — G (production applied with `224d5b4`; rollback script available)
3. `manual_migration_2026_11_first_login_credentials.sql` — C (production pending; rollback script available)
4. `manual_migration_2026_11_session_timeouts.sql` — F (**owner applies to production personally**; rollback script available)
5. `manual_migration_2026_11_profile_photo.sql` — H (production pending; single nullable column, no rollback script)

## 9. Configuration changes

- `backend/requirements.txt`: `pillow==13.0.0` (H).
- `backend/.env.example`: session-policy variables documented (F); no new required secrets.
- `scripts/apply_manual_migrations.py`: four new ordered registrations (G-suspension, C, F, H).
- `scripts/seed_local_sample_data.py`: sandbox-only fixtures (suspended applications; existing `smoke_nok_admin`).

## 10. Outstanding deployment requirements (owner-side)

1. Apply the **F** production migration (`session_timeouts`) — reserved to the owner.
2. Apply the **C** and **H** production migrations before deploying `main`.
3. Vercel redeploy of `main` at `762ed2f` (currently production trails at `224d5b4`).
4. Confirm the backend environment has the Vercel Blob token (H) and Resend sender (C) already in place — both pre-exist from earlier releases.
5. No production secrets changed; no destructive commands run; no production deployment performed by this agent.
