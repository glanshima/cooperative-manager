import StatusMessage from "@/components/ui/StatusMessage";
import type { DashboardPageModel } from "../hooks/useDashboardPage";
import ApplicationsSection from "../ApplicationsSection";
import ApplyForLoan from "../ApplyForLoan";
import { BalanceVisibilityProvider } from "../BalanceVisibility";
import LoansSection from "../LoansSection";
import MemberShell from "../MemberShell";
import RestrictionBanner from "../RestrictionBanner";

import styles from "../dashboard.module.css";

export default function LoansView({ model }: { model: DashboardPageModel }) {
  const { member, auth } = model;

  return (
    <BalanceVisibilityProvider>
      <MemberShell member={member} user={auth.user} onLogout={auth.logout}>
        <main className={styles.content}>
          <div className={`${styles.welcome} ${styles.anchor}`}>
            <div>
              <h1 className={styles.welcomeTitle}>Loans</h1>
              <p className={styles.welcomeNote}>
                Your applications, active loans, repayment schedules, and repayments.
              </p>
            </div>
          </div>

          {model.feedback.error && (
            <StatusMessage tone="error">{model.feedback.error}</StatusMessage>
          )}
          {model.feedback.success && (
            <StatusMessage tone="success">{model.feedback.success}</StatusMessage>
          )}

          {member?.loan_restricted && model.loansEnabled && (
            <RestrictionBanner settings={model.settings} />
          )}

          {model.loansEnabled ? (
            <section id="loans" className={`${styles.section} ${styles.anchor}`}>
              <ApplyForLoan apply={model.apply} member={member} />
              <ApplicationsSection applications={model.applications} />
              <LoansSection loans={model.loans} />
            </section>
          ) : (
            <div className={styles.disabledPanel}>
              <h2>Loans module disabled</h2>
              <p>
                The Loans module has been disabled by an administrator. Loan applications and
                repayments are unavailable until it is re-enabled.
              </p>
            </div>
          )}
        </main>
      </MemberShell>
    </BalanceVisibilityProvider>
  );
}
