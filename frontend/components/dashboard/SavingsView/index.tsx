import StatusMessage from "@/components/ui/StatusMessage";
import type { DashboardPageModel } from "../hooks/useDashboardPage";
import AccountOverview from "../AccountOverview";
import { BalanceVisibilityProvider } from "../BalanceVisibility";
import ContributionCard from "../ContributionCard";
import MemberShell from "../MemberShell";

import styles from "../dashboard.module.css";

export default function SavingsView({ model }: { model: DashboardPageModel }) {
  const { member, summary, auth } = model;

  return (
    <BalanceVisibilityProvider>
      <MemberShell member={member} user={auth.user} onLogout={auth.logout}>
        <main className={styles.content}>
          <div id="overview" className={`${styles.welcome} ${styles.anchor}`}>
            <div>
              <h1 className={styles.welcomeTitle}>Savings</h1>
              <p className={styles.welcomeNote}>
                Your savings balance, monthly contributions, and change requests.
              </p>
            </div>
          </div>

          {model.feedback.error && (
            <StatusMessage tone="error">{model.feedback.error}</StatusMessage>
          )}
          {model.feedback.success && (
            <StatusMessage tone="success">{model.feedback.success}</StatusMessage>
          )}

          {member ? (
            <>
              <AccountOverview
                savings={summary.savings}
                loanBalance={summary.loanBalance}
                loansEnabled={model.loansEnabled}
              />
              <section id="savings" className={`${styles.section} ${styles.anchor}`}>
                <ContributionCard member={member} />
              </section>
            </>
          ) : (
            <p className={styles.empty}>Your member record could not be loaded.</p>
          )}
        </main>
      </MemberShell>
    </BalanceVisibilityProvider>
  );
}
