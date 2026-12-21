"use client";

import { useState } from "react";
import Link from "next/link";

import { formatMoney } from "@/components/deductions/labels";
import Modal from "@/components/ui/Modal";
import MemberAvatar from "@/components/ui/MemberAvatar";
import StatusMessage from "@/components/ui/StatusMessage";
import { lastNameFirst } from "@/lib/names";
import { hasAnyPermission, hasPermission } from "@/lib/permissions";
import { type DashboardPeriodKey } from "@/lib/api";

import StatCard from "../StatCard";
import TrendChart from "../TrendChart";
import type { AdminDashboardPageModel } from "../hooks/useAdminDashboardPage";
import styles from "./AdminDashboardView.module.css";

const PERIOD_OPTIONS: { key: DashboardPeriodKey; label: string }[] = [
  { key: "this_month", label: "This month" },
  { key: "last_month", label: "Last month" },
  { key: "last_six_months", label: "Last 6 months" },
  { key: "this_year", label: "This year" },
  { key: "last_year", label: "Last year" },
];

// Mirrors the action permissions the backend uses to decide which work
// queues a caller may see. An empty list is only reassuring when the
// account can act on at least one queue.
const ACTION_PERMISSIONS = [
  "loan.review",
  "disbursement.submit",
  "repayment.verify",
  "loan.fee_verify",
  "deduction.submit",
  "deduction.confirm",
  "savings.settle",
  "dividend.pay",
];

function money(value: string | null | undefined): string {
  return value == null ? "—" : `₦${formatMoney(value)}`;
}

function day(value: string): string {
  return new Date(`${value}T00:00:00`).toLocaleDateString(undefined, {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

function when(value: string): string {
  return new Date(value).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

function eventTone(eventType: string): string {
  if (eventType.includes("login_succeeded")) return "success";
  if (eventType.includes("login_failed")) return "danger";
  if (eventType.includes("password") || eventType.includes("recovery")) return "warning";
  if (eventType.includes("repayment") || eventType.includes("payment")) return "info";
  if (eventType.includes("logout")) return "muted";
  return "neutral";
}

function queueDescription(key: string, amount?: string | null): string {
  if (key === "applications_review") return "Requires committee approval";
  if (key === "disbursements") return "Ready for treasury payout";
  if (key === "deduction_drafts") return "Pending payroll schedule lock";
  return amount ? `Pending total · ${money(amount)}` : "Awaiting your action";
}

export default function AdminDashboardView({
  model,
  onLogout = () => {},
}: {
  model: AdminDashboardPageModel;
  onLogout?: () => void;
}) {
  const [profileOpen, setProfileOpen] = useState(false);
  const { user } = model.auth;
  const data = model.data;
  const headingName = user ? lastNameFirst(user.member_name) ?? user.username : null;
  const chartData = data?.cashflow ?? (data?.trend ? {
    granularity: "month" as const,
    labels: data.trend.months.map((month) => {
      const [year, monthNumber] = month.split("-").map(Number);
      return new Date(year, monthNumber - 1, 1).toLocaleDateString(undefined, { month: "short" });
    }),
    savings: data.trend.savings,
    repayments: data.trend.repayments,
  } : null);

  const canAct = user ? hasAnyPermission(user.permissions, ACTION_PERMISSIONS) : false;
  const hasPeriodFigures = Boolean(
    data && (data.members || data.savings || data.loans || data.deductions || data.cashflow)
  );
  const hasSnapshotFigures = Boolean(
    data && (data.members || data.savings || data.loans || data.cashbook || data.dividends)
  );
  const hasMovementFigures = Boolean(
    data && (data.members || data.savings || data.loans || data.deductions)
  );
  const isEmpty =
    !data ||
    (!hasSnapshotFigures &&
      !hasMovementFigures &&
      data.queues.length === 0 &&
      data.activity === null &&
      data.trend === null);

  return (
    <main className="page page--1200">
      <header className={styles.executiveHeader}>
        <div className={styles.executiveIdentity}>
          <button
            type="button"
            className={styles.profileTrigger}
            aria-label="Open administrator profile"
            onClick={() => setProfileOpen(true)}
          >
            <MemberAvatar
              memberId={user?.member_id}
              hasPhoto={user?.member_has_photo ?? false}
              lastName={user?.member_last_name}
              name={user?.member_name ?? user?.username}
              size={48}
            />
            <span className={styles.onlineDot} aria-label="Signed in" />
          </button>
          <div className={styles.greetingBlock}>
            <div className={styles.greetingLine}>
              <h1>{headingName ? `Welcome, ${headingName}` : "Admin Dashboard"}</h1>
              <span className={styles.adminBadge}>Admin</span>
            </div>
            {data ? (
              <p>
                Balances are current · Period figures count transactions dated {day(data.period.start)} – {day(data.period.end)}
              </p>
            ) : (
              <p>Cooperative operations overview</p>
            )}
          </div>
        </div>
        <div className={styles.headerTools}>
          {hasPeriodFigures && (
            <div className={styles.periodGroup} role="group" aria-label="Reporting period">
              {PERIOD_OPTIONS.map((option) => (
                <button
                  key={option.key}
                  type="button"
                  className={styles.periodButton}
                  aria-pressed={model.period === option.key}
                  onClick={() => model.setPeriod(option.key)}
                >
                  {option.label}
                </button>
              ))}
            </div>
          )}
          {model.refreshing && <span className={styles.updating} aria-live="polite">Updating…</span>}
        </div>
      </header>

      {profileOpen && user && (
        <Modal
          title="Administrator Profile"
          onClose={() => setProfileOpen(false)}
          closeLabel="Close administrator profile"
          maxWidth={520}
        >
          <div className={styles.profileDetails}>
            <MemberAvatar
              memberId={user.member_id}
              hasPhoto={user.member_has_photo ?? false}
              lastName={user.member_last_name}
              name={user.member_name ?? user.username}
              size={112}
              alt={`${user.member_name ?? user.username}'s profile photo`}
            />
            <dl className={styles.profileGrid}>
              <div><dt>Full name</dt><dd>{user.member_name || "Not linked to a member record"}</dd></div>
              <div><dt>Username</dt><dd>{user.username}</dd></div>
              {user.member_psn && <div><dt>PSN</dt><dd>{user.member_psn}</dd></div>}
              <div><dt>Account</dt><dd>Administrator</dd></div>
            </dl>
            <div className={styles.profileActions}>
              <Link className="btn btn-secondary" href="/change-password">Change password</Link>
              <button className="btn btn-danger" type="button" onClick={onLogout}>Log out</button>
            </div>
          </div>
        </Modal>
      )}

      {model.error && (
        <StatusMessage tone="error" onDismiss={model.dismissError} dismissLabel="Dismiss error">
          {data ? "Could not refresh the dashboard" : "Could not load the dashboard"}: {model.error}
          {data ? " — the figures below are from the previous load." : ""}
        </StatusMessage>
      )}

      {!data ? (
        <section className={styles.panel}>
          <p className={styles.empty}>The dashboard could not be loaded.</p>
          <div className={styles.panelActions}>
            <button type="button" onClick={model.reload}>
              Try again
            </button>
          </div>
        </section>
      ) : isEmpty ? (
        <section className={styles.panel}>
          <p className={styles.empty}>
            No dashboard figures are available to this account yet. Module screens remain
            available from the menu; ask an administrator if you expect figures here.
          </p>
        </section>
      ) : (
        <>
          {hasPeriodFigures && (
            <p className={styles.caption}>
              Balances above are current; activity below follows the selected date range.
            </p>
          )}

          {hasSnapshotFigures && (
            <section className={styles.section}>
              <div className={styles.sectionHead}>
                <h2 className={styles.sectionTitle}>At a glance</h2>
              </div>
              <div className={`${styles.statGrid} ${styles.snapshotGrid}`}>
                {data.members && (
                  <StatCard
                    label="Members"
                    value={data.members.total.toLocaleString()}
                    emphasis
                    hint={
                      <>
                        {data.members.financial.toLocaleString()} financial ·{" "}
                        {data.members.non_financial.toLocaleString()} non-financial
                        {data.members.exited > 0
                          ? ` · ${data.members.exited.toLocaleString()} exited`
                          : ""}
                      </>
                    }
                    href="/members"
                  />
                )}
                {data.savings && (
                  <StatCard
                    label="Savings balance"
                    value={money(data.savings.total)}
                    emphasis
                    hint="Confirmed savings less reversals and exit payouts"
                  />
                )}
                {data.loans && (
                  <StatCard
                    label="Outstanding loans"
                    value={money(data.loans.outstanding)}
                    emphasis
                    hint={
                      <>
                        {data.loans.active_count.toLocaleString()} active · includes interest
                        {data.loans.defaulted_count > 0
                          ? ` · ${data.loans.defaulted_count.toLocaleString()} defaulted`
                          : ""}
                      </>
                    }
                    href="/loans"
                  />
                )}
                {data.cashbook && (
                  <StatCard
                    label="Cash & bank"
                    value={data.cashbook.books_open ? money(data.cashbook.total) : "—"}
                    emphasis
                    hint={
                      data.cashbook.books_open
                        ? `Cash ${money(data.cashbook.cash)} · Bank ${money(data.cashbook.bank)}`
                        : "Cashbook books not opened yet"
                    }
                    href="/admin/cashbook"
                  />
                )}
                {data.dividends && (
                  <StatCard
                    label="Dividends unpaid"
                    value={money(data.dividends.unpaid_net)}
                    emphasis
                    hint={
                      data.dividends.last_declared_year != null
                        ? `Last declared ${data.dividends.last_declared_year} · pool ${money(
                            data.dividends.last_pool
                          )}`
                        : "No declared run yet"
                    }
                    href="/admin/dividends"
                  />
                )}
              </div>
            </section>
          )}

          {(data.queues.length > 0 || canAct) && (
            <section className={styles.section}>
              <div className={styles.sectionHead}>
                <h2 className={styles.sectionTitle}>Needs attention</h2>
                {data.queues.length > 0 && (
                  <span className={styles.queueSummary}>
                    {data.queues.reduce((total, item) => total + item.count, 0).toLocaleString()} pending
                  </span>
                )}
              </div>
              <div className={styles.queueGrid}>
                {data.queues.length === 0 ? (
                  <p className={`${styles.panel} ${styles.empty}`}>Nothing is waiting on you right now.</p>
                ) : (
                  data.queues.map((item) => (
                    <Link key={item.key} href={item.href} className={styles.queueCard}>
                      <span className={styles.queueDot} aria-hidden="true" />
                      <span className={styles.queueCardBody}>
                        <span className={styles.queueLabel}>{item.label}</span>
                        <span className={styles.queueDescription}>{queueDescription(item.key, item.amount)}</span>
                      </span>
                      <span className={styles.queueCount}>{item.count.toLocaleString()}</span>
                      <span className={styles.queueChevron} aria-hidden="true">›</span>
                    </Link>
                  ))
                )}
              </div>
            </section>
          )}

          {hasMovementFigures && (
            <section className={styles.section}>
              <div className={styles.sectionHead}>
                <h2 className={styles.sectionTitle}>{data.period.label} · Period Activity</h2>
              </div>
              <div className={`${styles.statGrid} ${styles.movementGrid}`}>
                {data.members && (
                  <StatCard
                    label="New members"
                    value={data.members.joined.toLocaleString()}
                    hint="Joined in this period"
                  />
                )}
                {data.savings && (
                  <>
                    <StatCard
                      label="Savings collected"
                      value={money(data.savings.collected)}
                      hint="Confirmed savings posted in this period"
                    />
                    <StatCard
                      label="Savings paid out"
                      value={money(data.savings.paid_out)}
                      hint="Exit settlements paid in this period"
                    />
                  </>
                )}
                {data.loans && (
                  <StatCard
                    label="Loans disbursed"
                    value={money(data.loans.disbursed)}
                    hint={`${data.loans.disbursed_count.toLocaleString()} loan${
                      data.loans.disbursed_count === 1 ? "" : "s"
                    } · principal`}
                  />
                )}
                {data.loans?.repayments && (
                  <StatCard
                    label="Repayments verified"
                    value={money(data.loans.repayments.amount)}
                    hint={`${data.loans.repayments.count.toLocaleString()} payment${
                      data.loans.repayments.count === 1 ? "" : "s"
                    }`}
                  />
                )}
                {data.deductions && (
                  <StatCard
                    label="Deductions confirmed"
                    value={money(data.deductions.confirmed_total)}
                    hint={`${data.deductions.confirmed_members.toLocaleString()} member${
                      data.deductions.confirmed_members === 1 ? "" : "s"
                    }`}
                    href="/admin/deductions"
                  />
                )}
              </div>
            </section>
          )}

          {(chartData || data.activity) && (
            <section className={styles.section}>
              <div className={`${styles.activitySplit} ${!chartData ? styles.activityOnly : ""}`}>
                {chartData && (
                  <div>
                    <div className={styles.sectionHead}>
                      <h2 className={styles.sectionTitle}>
                        {data.cashflow ? `${data.period.label} · Cashflow` : "Last 6 months"}
                      </h2>
                    </div>
                    <div className={styles.panel}>
                      <TrendChart trend={chartData} />
                    </div>
                  </div>
                )}
                {data.activity && (
                  <div>
                    <div className={styles.sectionHead}>
                      <h2 className={styles.sectionTitle}>Recent activity</h2>
                      {user && hasPermission(user.permissions, "audit.view") && (
                        <Link href="/admin/audit" className={styles.sectionLink}>View audit log</Link>
                      )}
                    </div>
                    <div className={styles.panel}>
                      {data.activity.length === 0 ? (
                        <p className={styles.empty}>No activity has been recorded yet.</p>
                      ) : (
                        <ul className={styles.activityList}>
                          {data.activity.map((event, index) => (
                            <li key={`${event.timestamp}-${index}`} className={styles.activityItem}>
                              <span className={`${styles.activityDot} ${styles[eventTone(event.event_type)]}`} aria-hidden="true" />
                              <span className={styles.activityText}>
                                <span className={styles.activityActor}>{event.actor}</span>{" "}
                                {event.event_type.replace(/[._]+/g, " ")}
                              </span>
                              <time className={styles.activityTime} dateTime={event.timestamp}>{when(event.timestamp)}</time>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                  </div>
                )}
              </div>
            </section>
          )}
        </>
      )}
    </main>
  );
}
