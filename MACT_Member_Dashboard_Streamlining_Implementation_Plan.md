# MACT Cooperative Manager — Member Dashboard Streamlining

## Implementation Plan (for agreement — not yet approved for code)

**Status:** Accepted decisions integrated (2026-12-01) — awaiting final go-ahead to implement
**Scope:** Member-facing dashboard only. Frontend-only. No backend, schema, API-contract, permission, or business-rule changes.
**References:** `MACT_Member_Dashboard_Streamlining_Blueprint_and_Codex_Prompt.md` (Part A blueprint + mockup), owner directive of 2026-12-01 (per-card eye-icon visibility toggle).

---

## 1. Phase-1 findings (verified against the current tree at `96fd754`)

### 1.1 Current member surface

- The member app is **one long page**: `frontend/app/dashboard/page.tsx` → `components/dashboard/DashboardView/index.tsx`. There are **no member routes** for Savings, Loans, Profile, or Statements. The only other frontend routes are auth pages, the landing page, and the `(admin)` group.
- `MemberShell` already renders desktop sidebar nav and a mobile bottom bar, but every item is an **anchor on `/dashboard`** (`#overview #savings #loans #activity #notifications`), not a destination.
- Home currently stacks (in order): welcome + date chip, `BalanceVisibilityControls` bar + `SummaryCards`, a two-column split (`AccountOverview`, `RecentActivity` | `MembershipCard`, `ProfilePhotoCard`, `QuickLinks`, `NotificationsCard`), `RestrictionBanner`, full `ContributionCard` (savings detail), full Loans section (`ApplyForLoan`, `ApplicationsSection`, `LoansSection`), `NotificationPreferencesCard`, footer attribution.

### 1.2 Authoritative member data sources (all exist; all server-scoped)

| Summary | Source already in use by `useDashboardPage` | Server scoping |
| --- | --- | --- |
| Savings balance | `getMySavings()` → `members.py` `/me/savings` | self-only, no permission code |
| Outstanding loan | `getMemberLoanBalance(member.id)` → `loans.py:394` `/loans/member/{id}/balance` | 403 for MEMBER unless `member_id == user.member_id` — verified |
| Deductions | `getMyDeductions(month)` → `/me/deductions` | self-only |
| Membership record/status | `getMyMemberRecord()` → `/me` | self-only |
| Recent activity | `summary.activity` from the member dashboard payload | member-scoped |
| Notifications | `getNotifications({ limit: 3 })` + `NotificationBell` | self-only |
| Profile photo | `/me/photo` PUT/DELETE (workstream H) | self-only |

### 1.3 Gaps found (reported per blueprint §3/§8-phase-1.8)

1. **Dividends — no member-scoped data.** `backend/app/routers/dividends.py` exposes only admin endpoints gated on `dividend.view`, which is granted only to Treasurer/Secretary/Auditor — never to the MEMBER role. The `DashboardDividends` block in `backend/app/dashboard.py:583` is part of the **admin** dashboard only.
   → **A "My Dividends" card or headline summary cannot be built frontend-only from authoritative data.** Per blueprint §2.2/§2.5 ("only if supported"), the plan **omits dividends from the member dashboard** and records it as a genuine gap. A member-scoped `/me/dividends` endpoint would be a backend change requiring separate §11 approval (small: one self-scoped read reusing `DividendAllocation`).
2. **Statements — no member destination.** `PrintableSchedule` exists only inside the deductions admin feature. No member-facing statement route or endpoint exists.
   → **Owner decision: the Statements quick-action tile is dropped from this iteration** (three tiles for now), and a real member statement is proposed as a separate follow-up in §6.
3. **Dedicated Savings/Loans/Profile destinations do not exist.** This plan creates them as **frontend-only routes** that reuse the existing section components and hooks (no new endpoints).

### 1.4 Icons

`components/dashboard/icons.tsx` (`DashboardIcon`) is a hand-rolled inline-SVG set: `overview savings loans activity contribution notifications settings plus check chevron calendar eye eyeOff`. It already covers **eye/eyeOff** (needed for the visibility toggle) and savings/loans/activity equivalents, but not the mockup's handshake, bar-chart, shield, document, or circular-arrows glyphs.
→ Plan: keep the existing family and style (stroke-based inline SVG); add the few missing glyphs matching the mockup's meanings; no emoji, no new icon library. Where an existing icon already carries the mockup meaning (`contribution` → savings/piggy, `loans` → loans), reuse it.

---

## 2. Target design

### 2.1 Home (`/dashboard`) — concise overview, per mockup

Top to bottom, mobile-first single column; desktop uses the existing MemberShell sidebar with a wider content measure (2-up card grids where natural, no stretched mobile cards):

1. **Header/welcome** — cooperative identity and avatar already in `MemberShell`/`CooperativeBrand`; welcome line `Welcome, <lastNameFirst>` + subtitle (kept), date chip dropped on mobile to reduce height.
2. **Headline summary cards** — **Savings** and **Outstanding loan** (2-up grid; dividends omitted per §1.3-1). Values from §1.2 sources; loading/empty states never show fabricated amounts.
3. **Membership status strip** — compact row reusing `MembershipCard`'s status logic + shield icon; actual `status` field, never inferred from login.
4. **Quick actions (3 tiles this iteration)** — Apply for a loan (opens the existing apply flow only if the eligibility checks pass, same as today), Make repayment → `/dashboard/loans`, Savings request → `/dashboard/savings`. The mockup's fourth tile (Statements) is **omitted** per owner decision; the grid auto-fits three tiles and reserves the pattern so a Statements tile drops in when §6 lands. Tiles navigate; no duplicated workflows.
5. **My Finances** — cards for **My Savings**, **My Loans**, **My Deductions**, each showing the member's own balance and a "View details" link to its page. Dividends omitted (§1.3-1).
6. **Recent activity** — existing `RecentActivity`, capped at 3–5 rows, "See all" → `/dashboard/savings` transaction history (the member's real history destination).
7. **No** notifications list, contribution table, applications list, loans table, or preferences card on Home.

### 2.2 New member routes (frontend-only)

All under `app/dashboard/`, all wrapped in the same `BalanceVisibilityProvider` + `MemberShell` layout, reusing existing components/hooks unchanged in behavior:

| Route | Contents (relocated from Home) |
| --- | --- |
| `/dashboard/savings` | `ContributionCard` (monthly savings + contribution history), savings change-request status/details, `AccountOverview` savings detail |
| `/dashboard/loans` | `ApplyForLoan`, `ApplicationsSection`, `LoansSection` (incl. repayment schedules/history), `RestrictionBanner`, loans-disabled panel preserved |
| `/dashboard/profile` | `MembershipCard`, `ProfilePhotoCard`, `NotificationPreferencesCard`, notification history list (relocated from Home, keeps read/unread behavior), logout |

Detail features moved off Home keep every existing mutation, validation, and permission check — components move, logic does not change.

### 2.3 Navigation

- `MemberShell` SECTIONS become route-aware: **Home / Savings / Loans / Profile** with mockup icons; active state by pathname (not first-item default); desktop sidebar + mobile bottom bar both driven from the same list; safe-area padding preserved on the bottom bar; anchors replaced across `QuickLinks`, "View details" and empty-state links.
- Notification **bell stays in the shell header** with unread indicator (unchanged logic).

### 2.4 Balance visibility — owner directive

Replace the three-button `BalanceVisibilityControls` bar:

- Every card that renders a money value (`SummaryCards`, My Finances cards, membership/overview rows) gets an **eye/eye-off icon button in its top-right corner**.
- **State remains per-category in `BalanceVisibilityProvider`** (sessionStorage `mact_balance_visibility`, booleans-only — unchanged). The eye on a Savings card toggles the `savings` category everywhere; it is not per-card state.
  - Rationale: the same balance must never be visible on one card and masked on another; per-card state would also reintroduce the leak surface workstream D closed (derived comparisons are already suppressed when either side is hidden — that rule stays).
- Accessibility: `aria-label` ("Hide savings balance"/"Show savings balance"), ≥44px touch target, focus ring, hover-only accent per house UI rules.
- `moneyText`/`maskedText` funnel is untouched; only the control placement changes. `BalanceVisibilityControls` is deleted (no compat shim).

## 3. What is explicitly NOT changing

- Admin dashboard, admin nav, `(admin)` routes.
- Any backend file, endpoint, permission, schema, migration, or calculation.
- Loan application/repayment/savings-request/notification business rules.
- Cashbook/Assets/Liabilities/ledger: not surfaced anywhere in the member UI.
- Platform attribution footer: retained (moved to Home only).

## 4. Execution phases

1. **Prep (no visual change):** add missing icons; convert `MemberShell` nav to route-aware; add the three new pages rendering relocated sections so old and new coexist momentarily; verify all existing features reachable on the new pages.
2. **Home rebuild:** compose Home per §2.1; strip relocated sections from Home; remove `NotificationsCard` + `BalanceVisibilityControls` from Home; switch QuickLinks to route links.
3. **Visibility toggle:** implement per-card eye (§2.4), remove old control bar, update D-workstream tests to the new control surface.
4. **Responsive + a11y pass:** mobile-first spacing, no horizontal overflow at 320/768/1280, safe-area insets, focus states.
5. **Verification:**
   - `tsc --noEmit`, `next build`, targeted Vitest files, then the **full frontend suite solo** (parallel-run flake rule stands).
   - Existing backend suite untouched → not re-run unless a file surprises us.
   - Browser checks on **http://localhost:3000 only**: member login → Home loads with real seeded values; each quick action navigates; savings/loans/profile detail intact; bell + unread + preferences work; eye toggles per category across cards and persists on reload within the tab; a second logged-in session cannot see another member's data (values come from `/me*` endpoints already covered by backend tests); mobile (390px) vs mockup comparison + desktop screenshots.
   - Implementation report section (§41) + handover notes per blueprint §12.

Estimated touched files: ~18–24 frontend files (3 new pages under app/dashboard, ~10 moved/edited components, icons, MemberShell, BalanceVisibility, dashboard.module.css, ~6 test files). No backend paths.

## 5. Owner decisions (resolved 2026-12-01)

1. **Dividends on member Home** — **omitted entirely**; no backend change in this programme. A member-scoped dividend read stays a documented gap.
2. **Statements quick action** — **tile dropped for this iteration**; a real member statement is proposed in §6 for separate approval.
3. **Eye-toggle state model** — **per-card eye icon, shared per-category state** in `BalanceVisibilityProvider`.
4. **Navigation** — **separate routes** `/dashboard/savings`, `/dashboard/loans`, `/dashboard/profile` (the blueprint's dedicated-pages requirement); the bottom nav navigates for real and deep-links work; single-page anchors rejected (they would leave Home long again).

## 6. Recommended follow-up (NOT part of this implementation — needs separate go-ahead)

**Real member statement — frontend-only.** A `/dashboard/statement` page assembled entirely from endpoints members already access:

- Header: cooperative identity (`CooperativeBrand`) + member identity from `/me` (name, PSN, status).
- Savings section: balance and monthly rows from `/me/savings` plus the member's own deduction lines (`/me/deductions`).
- Loans section: outstanding balance from `/loans/member/{id}/balance` and the repayment schedule/history the Loans page already renders.
- Print: reuse the established printable-sheet styling and branded print-header convention (nav hidden in print), so it prints like the admin `PrintableSchedule` but contains only the signed-in member's own data.
- When it lands, the reserved fourth Quick Action tile points at `/dashboard/statement`, restoring the mockup's four tiles.

Estimated ~4–6 frontend files as a follow-up task; no new endpoints, formulas, or permissions.

Accepting §1–§5 authorizes implementation in the §4 phases only; the §6 statement follow-up stays parked. No commits, pushes, or deploys unless explicitly asked.
