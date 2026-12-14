import PlatformAttribution from "@/components/branding/PlatformAttribution";
import StatusMessage from "@/components/ui/StatusMessage";
import { lastNameFirst } from "@/lib/names";
import type { DashboardPageModel } from "../hooks/useDashboardPage";
import { BalanceVisibilityProvider } from "../BalanceVisibility";
import MembershipStatusStrip from "../MembershipStatusStrip";
import MemberShell from "../MemberShell";
import MyFinances from "../MyFinances";
import QuickActions from "../QuickActions";
import RecentActivity from "../RecentActivity";
import SummaryCards from "../SummaryCards";
import DashboardIcon from "../icons";

import styles from "../dashboard.module.css";

export default function DashboardView({ model }: { model: DashboardPageModel }) {
  const { member, summary, auth } = model;
  const displayName = member ? lastNameFirst(member.name) : null;
  const today = new Date().toLocaleDateString(undefined, {
    weekday: "long",
    day: "numeric",
    month: "long",
    year: "numeric",
  });

  return (
    <BalanceVisibilityProvider>
      <MemberShell member={member} user={auth.user} onLogout={auth.logout}>
        <main className={styles.content}>
          <div id="overview" className={`${styles.welcome} ${styles.anchor}`}>
            <div>
              <h1 className={styles.welcomeTitle}>
                {displayName ? `Welcome, ${displayName}` : "My Dashboard"}
              </h1>
              <p className={styles.welcomeNote}>
                Your savings, loans and payroll deductions at a glance.
              </p>
            </div>
            <span className={styles.dateChip}>
              <DashboardIcon name="calendar" size={16} />
              {today}
            </span>
          </div>

          {model.feedback.error && (
            <StatusMessage tone="error">{model.feedback.error}</StatusMessage>
          )}
          {model.feedback.success && (
            <StatusMessage tone="success">{model.feedback.success}</StatusMessage>
          )}

          {member && (
            <>
              <MembershipStatusStrip member={member} />
              <SummaryCards
                savings={summary.savings}
                loanBalance={summary.loanBalance}
                loansEnabled={model.loansEnabled}
              />
              <QuickActions loansEnabled={model.loansEnabled} />

              <div className={styles.split}>
                <div className={styles.stack}>
                  <RecentActivity
                    items={summary.activity.slice(0, 5)}
                    moreHref="/dashboard/loans"
                  />
                </div>
                <div className={styles.stack}>
                  <MyFinances
                    savings={summary.savings}
                    loanBalance={summary.loanBalance}
                    deductions={summary.deductions}
                    loansEnabled={model.loansEnabled}
                    deductionsEnabled={model.deductionsEnabled}
                  />
                </div>
              </div>
            </>
          )}

          {!member && (
            <div className={styles.panel} style={{ marginTop: 22 }}>
              <h2 className={styles.panelTitle}>Member record unavailable</h2>
              <p className={styles.panelNote}>
                We could not load your membership details. Refresh the page or contact the office.
              </p>
            </div>
          )}

          <footer className={styles.footer}>
            <PlatformAttribution />
          </footer>
        </main>
      </MemberShell>
    </BalanceVisibilityProvider>
  );
}
