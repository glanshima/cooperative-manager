# MACT Cooperative Manager — Controlled Remediation Test Report

**Report date:** 2026-11-30
**Scope:** Workstreams A–I of the controlled remediation programme. Only checks actually executed are listed; nothing here is claimed as passing without a run.

## 1. Test environment

- Offline sandbox per `LOCAL_TESTING_AND_PRE_PUSH.md`: embedded PostgreSQL (pgserver) on `127.0.0.1:55432`; `mact_local` (seeded sample data + applied migrations) for the app and smoke test, `mact_test` for pytest.
- Backend: FastAPI on the repo venv (`backend/.venv`), pytest suite with per-test rollback.
- Frontend: Next.js 16.4.6, Vitest 5.1.0 + React Testing Library + jsdom on Windows; dev server `http://localhost:3000`; production build for route verification.
- Browser verification used the in-app browser against `http://localhost:3000` only — production was never used for UI checks.
- All sample data (fixture members, `smoke_nok_admin`, smoke artifacts) exists only in the sandbox.

## 2. Final integration gate (pre-merge, 2026-11-30, tree = D+H+I on top of A/B/C/E/F/G)

| Gate | Command | Result |
|---|---|---|
| Backend full suite | `DATABASE_URL="postgresql://postgres:@127.0.0.1:55432/mact_test" .venv/Scripts/python.exe -m pytest -q` | **564 passed**, 0 failed, 0 skipped (10:59, exit 0) |
| Migration idempotency | `backend/.venv/Scripts/python.exe scripts/apply_manual_migrations.py` (sandbox) | Clean: "29 file(s) applied, 1 already applied"; ordered set includes the F and H migrations |
| E2E smoke | `backend/.venv/Scripts/python.exe scripts/smoke_test.py --base-url http://127.0.0.1:8000 --conflict-admin-user smoke_nok_admin --conflict-admin-pass 'SmokeNok#2026'` | **10/10** (incl. NOK conflicted reads + 409 writes). Sandbox-only workaround: `NO_PROXY="localhost,127.0.0.1"` because machine-level `NO_PROXY` contains `[::1]`, which httpx 0.27.2 cannot parse. Artifacts left: pending application `SMOKE-20261130214418-430262`, one inert draft deduction for `MCT-0001` |
| Frontend full suite | `npm test` (run solo) | **413 passed (59 files)**, exit 0 |
| Typecheck | `npx tsc --noEmit` | Clean |
| Production build | `npm run build` | Completed, 25 routes |
| Diff review | manual review of the 46-file D/H/I diff | Matches approved scope; no secrets; `frontend/tsconfig.tsbuildinfo` excluded |

## 3. Per-workstream targeted suites (re-run 2026-11-30 on the merged tree)

Backend — `DATABASE_URL=…/mact_test … python -m pytest <files> --tb=no -q`:

| Workstream | Files | Result |
|---|---|---|
| A | `test_repayment_submission_workflow.py`, `test_notifications.py` | **27 passed** |
| B | `test_contribution_changes.py` | **22 passed** |
| G | `test_loan_application_lifecycle.py`, `test_loan_application_workflow.py`, `test_loan_fees.py`, `test_cashbook.py`, `test_admin_dashboard.py` | **64 passed** |
| C | `test_first_login_credentials.py`, `test_auth.py`, `test_login_state_reconciliation.py` | **37 passed** |
| F | `test_session_timeouts.py` | **16 passed** |
| H | `test_profile_photo.py` | **12 passed** |
| G (suspension) | `test_loan_application_suspension.py` | **13 passed** |

Frontend — `npx vitest run <paths>`:

| Workstream | Suites | Result |
|---|---|---|
| A | `components/loan-repayments` | **4 passed** |
| B | `components/dashboard/ContributionCard` | **11 passed** |
| C | `app/change-password`, `components/members/MemberCredentialDeliveryModal` | **5 passed (2 files)** |
| D | `components/dashboard/BalanceVisibility`, `components/dashboard/LoansSection` | **9 passed** |
| E | `components/ui/PasswordInput` | **5 passed** |
| F | `components/auth/SessionProvider`, `lib/api/client.test.ts` | **21 passed (2 files)** |
| H | `ui/MemberAvatar`, `ui/MemberPhotoEditor` | **11 passed (2 files)** |
| I | `components/notifications` (incl. `NotificationBell`) | **10 passed** |

G's suspension rules carry their own dedicated suite (`test_loan_application_suspension.py`, re-run green above); all these files also run inside the 564-test full suite.

## 4. Historical gates recorded at slice completion

- **G baseline (universal fee / staged workflow, §36.6):** focused backend 52 passed; full backend **492 passed**; migration applied twice to `mact_test` with the duplicate-obligation SQLSTATE `23505` verified on rollback; frontend **328 passed**; tsc + build clean; smoke **10/10**; browser pass (wizard steps, 44 px targets, fee snapshot).
- **G suspension release:** verified locally, merged `224d5b4`, deployed and **verified in production 2026-11-29** by the owner's go-ahead; the wizard auto-submit defect (`bbab5cf`) was reproduced first, then covered by a regression test.
- **F:** pre-commit local gate all green — backend **552 tests**, frontend **392 tests**, `npx tsc --noEmit`, production build — after a six-finding security review was remediated.
- **D:** focused `BalanceVisibility` 4/4, `DashboardView` 8/8, `LoansSection` 5/5; full frontend 56/57 files with the only failure the known `MemberSettlementPanel` parallel-load timeout that passes standalone; tsc clean; build 25 routes.
- **H:** `test_profile_photo.py` 12/12; frontend `MemberAvatar` 6/6, `MemberPhotoEditor` 5/5, touched suites 68/68; full frontend 411 passed.
- **I:** `NotificationBell` 10/10 including zero-mutation-on-close assertions; full frontend 413 passed.

## 5. Failed, skipped, blocked tests

- **Failed (final state):** none. Every gate above exited green on the merged tree.
- **Flake documented:** `MemberSettlementPanel` failed once in a folder-parallel frontend run (machine's known slow-jsdom first-test timeout) and passed standalone; the solo full run (413/413) is the authoritative result. Not a code defect and no test was weakened.
- **Skipped/blocked:** none in the suites above. pytest's normal DATABASE_URL guard means the suite skips entirely if `DATABASE_URL` is unset — every run here exported it explicitly.
- **Not run (and not claimed):**
  - Stage 2 throwaway-Neon-branch verification for the C and H migrations (schema changes) — the migrations were exercised only against the sandbox; the F migration was deliberately reserved to the owner.
  - Any test against production databases or deployments.
  - Automated mobile-emulator suites; responsive behavior was checked manually (below).
  - Real email sends for C setup links (verification used the established mocked-Resend pattern).

## 6. Regression results

- The full backend suite grew from 492 (G baseline) → 552 (after F) → **564** (after C/H) with no pre-existing test deleted or weakened; the full frontend suite grew from 328 → 392 → **413** the same way.
- Smoke test remains 10/10 with the conflict fixture, confirming the NOK conflicted-read/409-write policy survived the entire programme, including the H editor-hiding change.
- Migration runner re-run proves idempotency of all 30 registered files on the sandbox.

## 7. Manual verification (browser, `http://localhost:3000`)

- **D:** per-category masking with no digit leakage; comparison bars suppressed; RecentActivity stayed visible; sessionStorage held exactly `{"savings":true,"loans":false,"deductions":false}` and rehydrated after reload; 44 px toggles wrapping at narrow width (§37.3).
- **H:** member upload → preview → save (503 surfaced verbatim without a blob token; success against a sandbox-only stub rig), monogram→photo flip in shell and card, remove restored the monogram; admin directory/modal flow; conflicted record correctly hides the editor based on the backend `conflicted` flag (§38.3).
- **I:** real click on "Close notifications" hid the panel and focused the bell with the badge still "4"; network log showed GETs only; before/after server snapshot byte-identical; forced 240 px panel kept the control fully visible (§39.3).
- **A/B/E/C/F:** verified at their slice times — verifier queue and submission notice, NULL-amount request state, eye toggles on all auth fields, one-time credential modal with Copy, session warning/Continue and cross-tab logout respectively.

## 8. Remaining risks

- **Deployment gap:** `main` contains C/F/H code whose production migrations are not yet applied (F reserved to the owner; C and H pending). Deploying the merge before applying those migrations would break the affected features — ordering matters: migration first.
- **F fail-closed cutover:** existing live sessions lacking provable state force reauthentication at the next login boundary; expected UX churn once.
- **H privacy/storage:** production photo delivery depends on the Vercel Blob token staying confidential; no CDN caching by design (no-store), trading latency for confidentiality.
- **B account confirmation:** the specific PSN 32100 record was never inspected; if the member is not financial-classified, the dashboard (correctly) still hides the action.
- **Machine-level `NO_PROXY`** containing `[::1]` breaks httpx 0.27.2 in sandbox scripts; the per-command override is documented but permanent environment cleanup is owner-side.
