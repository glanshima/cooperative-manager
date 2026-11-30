# MACT Cooperative Manager — Controlled Remediation Implementation Report

**Report date:** 2026-11-30
**Controlling prompt:** `D:\desktop\Koppera prompts\New folder\MACT Cooperative Manager.md`
**Baseline assessment:** `MACT_Controlled_Remediation_PreImplementation_Assessment.md` (2026-11-27, Phase 0 approved baseline)
**Branch:** implemented on `feature/mact-controlled-remediation-a-i`; merged into `main` as `54c9d36`, report follow-up `762ed2f` (2026-11-30)

## 1. Summary of work completed

All nine workstreams A–I are closed: each was implemented, verified as already compliant, or (where noted) verified at repository level with an explicitly unverified account-level item.

| Workstream | Outcome | Commit(s) |
|---|---|---|
| A — Repayment submission notifications | Implemented (submission notice, audit, idempotency, recipient filtering, verifier queue access) | `0ebf5be` (PR #4, merged `4454cb4`) |
| B — Savings increase-request consistency | Implemented (NULL-amount "not yet set" state; root cause was a frontend contradiction) | `0ebf5be` |
| C — First-login credential delivery | Implemented (email setup link + server-generated temporary password lifecycle) | `422dd38` |
| D — Independent balance visibility | Implemented (presentation-only session controls) | `637031c` |
| E — Password visibility | Implemented (shared accessible `PasswordInput` across all fields) | `0ebf5be` |
| F — Session timeout and authentication security | Implemented (server-authoritative idle + absolute expiry, continue-session, cross-tab coordination) | `49ab171` |
| G — Loan lifecycle and Cashbook receipts | Implemented (locking, idempotent cancellation, terminal-state review, receipt policy, historical views, count fix); suspension/fee-expiry release extends it | `0ebf5be`, `1045a16`+`bbab5cf` (merged `224d5b4`, deployed and verified in production 2026-11-29) |
| H — Member profile pictures | Implemented (authenticated upload/replace/delete + avatar fallback) | `3c5b9da` |
| I — Notification-panel close control | Implemented (visible non-mutating close in the panel header) | `4ee1811` |

The pre-existing universal loan-fee / staged-application slice (`46246af`, merged `a62320c`, production migration applied 2026-11-27) was treated as completed baseline and not reimplemented.

## 2. Changes made under each workstream

### A — Repayment submission notifications
- Submission now queues a permission-scoped staff notification (`repayment.verify`) inside the same transaction, linking to `/admin/loan-repayments?status=awaiting_verification`.
- A submission audit event is written without receipt contents or secrets.
- Submission uses the existing idempotency foundation; the frontend sends a stable per-attempt key so retries neither duplicate the repayment nor multiply notices.
- `notify_staff` recipients are filtered by both `is_active` and `account_status == ACTIVE`.
- Verifiers without broad `repayment.view` gained narrowly scoped pending-queue/detail/evidence access; general history read boundaries were not widened.

### B — Savings increase-request consistency
- Verified root cause: `ContributionCard` returned early when the stored amount was falsy, hiding the request action from eligible financial members whose amount is not yet set — contradicting the intentional backend allowance. No PSN-specific logic exists.
- Removed the falsy early return; a clear "not yet set" amount state renders while the request action stays available to financial members.
- `NULL` is handled safely in the request modal and history display; pending-request disabling, settings minimum validation, and next-month messaging are preserved.
- Request-history load failures are surfaced instead of silently behaving as "no pending request".
- The contradictory frontend test was replaced with coverage for a financial member whose amount is `NULL`.
- Account-level state for PSN 32100 remains **unverified** — no authorised account access was performed; the repository-level finding is that the fixed defect fully explains the reported symptom.

### C — First-login credential delivery
- New `credential_service.py`: token purpose/delivery metadata extends the hashed `PasswordResetToken` flow (backward-compatible purpose default).
- Admin-initiated **30-minute, single-use, hashed email setup link** for members with a valid email; issuing a replacement invalidates older setup tokens; email delivery outcome is persisted and returned to the admin — no silent fallback to a temporary password.
- Members **without email** get a **server-generated 24-hour temporary password**: only the hash plus issuance/expiry metadata is stored, the plaintext is returned once, and it is shown in an accessible one-time modal with Copy and explicit dismissal (`MemberCredentialDeliveryModal`). The old `window.prompt` path is gone.
- The existing `/change-password` page became token-aware: a valid setup token authorizes setting the first password without a current password (components split into `ChangePasswordContent` / `PasswordChangeForm`).
- `must_change_password` is enforced at the backend authentication boundary (only setup/change endpoints exempt); accounts stay `PENDING` until setup succeeds; member password reset and credential replacement revoke sessions; legacy temporary-password accounts require forced reset.
- PostgreSQL-backed rate limiting for credential issuance/login; locked/inactive login responses no longer leak account existence.
- Audit events for issuance, replacement, delivery failure, setup completion, expiry, and rejection — never secrets. Migration: `scripts/manual_migration_2026_11_first_login_credentials.sql` (+ rollback).

### D — Independent balance visibility
- New `components/dashboard/BalanceVisibility/`: a session-only provider with three independent toggles — **Savings**, **Loans**, **Deductions** — all defaulting to visible; state lives in `sessionStorage` key `mact_balance_visibility` storing **only the three booleans, never amounts**.
- A shared mask helper ("••••••") applied through one funnel (`moneyText`/`maskedText`) so hidden digits never appear in DOM text, titles, or accessible names. Consumed by SummaryCards, AccountOverview, ContributionCard, MembershipCard, and LoansSection.
- Derived comparisons disappear whenever either side is hidden (comparison bars, "Savings cover your loan balance", the "to savings" breakdown). Labels, statuses, dates, links and actions stay usable; historical transaction amounts in Recent activity remain visible per approved decision 7.

### E — Password visibility
- New shared `ui/PasswordInput`: hidden by default, per-field independent show/hide eye control (`type="button"`, meaningful label, pressed state), preserved value, no form submission on toggle, correct `current-password`/`new-password` autocomplete and explicit labels.
- Replaced all eight previously audited password inputs (login, change-password ×3, reset-password ×2, staff create, staff reset row) and the C first-login fields; the unmasked member temporary-password prompt was replaced by the C modal.

### F — Session timeout and authentication security
- `AuthSession` gained activity metadata and persisted revocation reasons; `session_service.py` centralises validation.
- Authentication is now fail-closed for new tokens: a matching session row is required, with session/user binding, revocation, `expires_at`, and idle checks all enforced (previously missing/expired session rows were accepted).
- Policy per approved decision 5: **eight-hour absolute** lifetime; idle limits **15 minutes (admin) / 30 minutes (member)** derived from the authenticated database user's role; meaningful activity is explicit user interaction or a backend-validated **continue-session** call that updates only the activity deadline and never the absolute one.
- Notification polling, refresh, and retries never count as activity and never call continue-session.
- Frontend `SessionProvider` adds a five-minute warning/countdown modal with explicit Continue, and coordinates expiry/logout across tabs via a browser channel with the database session as authority.
- Legacy sessions without provable state require reauthentication. Migrations: `scripts/manual_migration_2026_11_session_timeouts.sql` (+ rollback). Implemented, hardened after a six-finding security review, committed `49ab171`.

### G — Loan lifecycle and Cashbook receipts (remaining defects)
- Cancellation and rescheduling take a row lock on the application; cancellation is retry-idempotent (concurrent duplicates cannot multiply notifications or audit events); rescheduling writes an audit event.
- Terminal payment-status semantics: payment-evidence review after cancellation/rejection no longer overwrites the terminal application status; approved verification creates the receipt, rejected verification retains evidence and the terminal state.
- Cashbook receipt policy per approved decision 1: a positive application-fee verification is **blocked** whenever the Cashbook module is disabled, unopened, or the period is locked (zero-fee verification stays a no-op); the existing `LOAN_FEE` posting identity is reused; no historical backfill.
- Admin UI gained dedicated Pending, Approved/awaiting-disbursement, Rejected, Cancelled and All views; cancelled applications are excluded from the default active queue.
- Corrected the dashboard approved-awaiting-disbursement count (`resulting_loan_id IS NULL` added).
- Extended by the 2026-11-29 suspension release (`1045a16`, merged `224d5b4`, deployed and verified in production): application suspension/resume, verified application fees remain usable through their financial year with expiry, every member application opener routes through the same resettable four-step wizard, and `bbab5cf` fixed a wizard defect where a Continue click could submit the form.

### H — Member profile pictures
- Backend: `members.photo_url` (additive migration), five photo routes in `members.py` (self PUT/DELETE, admin PUT/DELETE behind `member.update` plus the conflict-of-interest guard, and an authenticated byte GET with `Cache-Control: no-store`), Pillow re-encode in `profile_photo.py` (PNG/JPEG/WebP ≤ 5 MB, 2048 px longest edge, EXIF/metadata stripped), `has_photo` booleans on member DTOs — stored URLs are never exposed — and `profile_photo.upload` / `profile_photo.remove` audit events.
- Frontend: `ui/MemberAvatar` (Unicode-safe monogram from `last_name`, image-with-monogram-fallback, broken-image recovery), `ui/MemberPhotoEditor` (self/admin scope, preview, Save/Replace/Remove, dismissible auto-clearing feedback), dashboard `ProfilePhotoCard`, avatar display in the member shell, directory rows, and details modal; editors hidden for `conflicted` records.
- Delivery is authenticated-only: `<img>` cannot carry a bearer token, so the client fetches bytes into an object URL and revokes it on unmount; every failure path degrades to the monogram.

### I — Notification-panel close control
- The portalled panel header ends with the shared `ui/CloseButton` ("Close notifications"), wired to the existing non-mutating `close(true)`; header close and Escape restore focus to the bell; outside click leaves focus where the user clicked.
- Closing performs zero mutations and zero refetches; header wrapping keeps the control usable at narrow widths. No backend, permission, audit, or migration change.

## 3. Business rules preserved

- Governance model `User → Office/Position → Role → Permissions` untouched; super-admin bypass stays explicit; no user-management or multi-tenancy redesign.
- Next-of-kin conflict policy unchanged: conflicted records stay visible and flagged read-only for the linked officer, money-recognition and discretionary deduction writes stay blocked; the H editor consumes the same flag.
- Loan economics unchanged: one canonical fee, excluded from all loan mathematics, frozen approval terms, no second fee for application-derived loans, no automatic historical backfill.
- Repayment submission still has no automatic financial effect; verification remains permission-gated, row-locked, and idempotent.
- Savings requests keep financial-member eligibility, settings minimum, single pending request, approval permissions, and next-month effective dates.
- No new authentication system: C/E/F extend the existing JWT + `AuthSession` + bcrypt + lockout architecture.
- Double-entry Cashbook remains the single ledger; no second chart of accounts was introduced.

## 4. Technical decisions and rationale

- **Presentation-only D:** backend authorization was audited as already correct, so visibility state never crosses the API; sessionStorage holds booleans only to keep amounts out of browser storage.
- **Session-authoritative F:** the database session row is the single source of truth; the browser channel only mirrors deadlines for UX. Idle thresholds key off the authenticated role, not the token claim, to prevent claim spoofing.
- **One flow for C:** token-aware `/change-password` instead of a parallel first-login page, reusing hashed single-use tokens, row locking, and session revocation already proven by password recovery.
- **Authenticated bytes for H:** member photos are personal data, so unlike public branding logos they are served only through a bearer-token route; server-side Pillow re-encode neutralises malicious uploads (polyglots, oversized, metadata).
- **Reuse over replacement:** A uses the existing notification/audit/idempotency services; I reuses `CloseButton` and the existing close helper; E's single `PasswordInput` prevents eight divergent implementations.
- **Migration discipline:** every schema change is an additive, idempotent `scripts/manual_migration_2026_11_*.sql` registered in `ORDERED_MIGRATIONS`; rollback scripts accompany the auth-sensitive ones (C, F, G-suspension).

## 5. Database changes

| Migration | Workstream | Content | Applied |
|---|---|---|---|
| `manual_migration_2026_11_universal_loan_fee.sql` | G baseline | fee snapshot/approval-term columns, `fee_paid_via_application` + backfill, duplicate-obligation trigger | Sandbox + **production (2026-11-27, verified)** |
| `manual_migration_2026_11_loan_application_suspension.sql` (+ rollback) | G | suspension/resume state and fee financial-year expiry | Sandbox + **production (deployed with `224d5b4`, verified 2026-11-29)** |
| `manual_migration_2026_11_first_login_credentials.sql` (+ rollback) | C | token purpose/delivery/issuance metadata | Sandbox only — **production application pending (owner)** |
| `manual_migration_2026_11_session_timeouts.sql` (+ rollback) | F | session activity/revocation-reason columns | Sandbox only — **production application reserved to the owner personally** |
| `manual_migration_2026_11_profile_photo.sql` | H | `members.photo_url` | Sandbox only — **production application pending (owner)** |

No destructive or data-rewriting migration exists in this program; `Base.metadata.create_all()` remains insufficient by design and every new column/table travels through the ordered runner.

## 6. Configuration requirements

- **F:** session policy values (absolute 8 h, idle 15/30 min, warning lead) are documented in `backend/.env.example` and default server-side; deployment needs no new secret.
- **C:** email setup links require the already-configured Resend sender; temporary-password delivery degrades to the one-time modal only for members without email.
- **H:** requires the existing Vercel Blob write token in the backend environment; Pillow (`pillow==13.0.0`) was added to `backend/requirements.txt`.
- **Frontend:** no new environment variables; existing `NEXT_PUBLIC_API_URL` wiring unchanged.

## 7. Known limitations

- **B:** PSN 32100's account-level state was not inspected (no authorised account access); the fix addresses the only repository-level cause.
- **F:** unprovable legacy sessions force reauthentication at first chance — an intentional, user-visible consequence of closing the fail-open path.
- **H:** no rollback script accompanies the profile-photo migration (single additive nullable column; reversible by dropping the column manually); byte serving routes each image fetch through the API rather than a CDN.
- **D:** visibility is session-scoped by approved design; a new tab starts visible again until the owner approves persistence.
- **Deployment state:** the merge (`54c9d36`, `762ed2f`) is pushed to `main`; F/C/H production migrations and the Vercel redeploy of this merge are owner-side actions and have **not** been performed by this agent. Production currently runs at most through `224d5b4`.
