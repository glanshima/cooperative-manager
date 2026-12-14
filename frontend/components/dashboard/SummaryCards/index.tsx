"use client";

import { moneyText, useBalanceVisibility, VisibilityEye } from "../BalanceVisibility";
import type { MemberLoanBalance, MemberSavings } from "@/lib/api";

import DashboardIcon from "../icons";
import styles from "../dashboard.module.css";

/** The two figures a member checks first: what they have saved and what they
 *  still owe. Every number is a server read; null renders as "Unavailable",
 *  never as zero. */
export default function SummaryCards({
  savings,
  loanBalance,
  loansEnabled,
}: {
  savings: MemberSavings | null;
  loanBalance: MemberLoanBalance | null;
  loansEnabled: boolean;
}) {
  const months = savings?.months_contributed ?? 0;
  const activeLoans = loanBalance?.active_loan_count ?? 0;
  const { visible } = useBalanceVisibility();

  return (
    <div className={styles.statGrid}>
      <section className={`${styles.statCard} ${styles.statCardSavings}`}>
        <VisibilityEye category="savings" label="savings" corner />
        <span className={styles.statIcon}>
          <DashboardIcon name="savings" size={20} />
        </span>
        <div className={styles.statBody}>
          <h2 className={styles.statLabel}>Total savings</h2>
          {savings ? (
            <>
              <p className={styles.statValue}>{moneyText(visible.savings, savings.savings_balance)}</p>
              <p className={styles.statHint}>
                {months === 0
                  ? "No confirmed savings yet"
                  : `Across ${months} confirmed month${months === 1 ? "" : "s"}`}
              </p>
            </>
          ) : (
            <>
              <p className={styles.statValueMuted}>Unavailable</p>
              <p className={styles.statHint}>Savings could not be loaded just now.</p>
            </>
          )}
          <a className={styles.statLink} href="/dashboard/savings">
            View savings
          </a>
        </div>
      </section>

      <section className={`${styles.statCard} ${styles.statCardLoans}`}>
        {loansEnabled && <VisibilityEye category="loans" label="loans" corner />}
        <span className={styles.statIcon}>
          <DashboardIcon name="loans" size={20} />
        </span>
        <div className={styles.statBody}>
          <h2 className={styles.statLabel}>Outstanding loan</h2>
          {!loansEnabled ? (
            <>
              <p className={styles.statValueMuted}>Loans are disabled</p>
              <p className={styles.statHint}>An administrator turned the module off.</p>
            </>
          ) : loanBalance ? (
            <>
              <p className={styles.statValue}>
                {moneyText(visible.loans, loanBalance.total_outstanding_balance)}
              </p>
              <p className={styles.statHint}>
                {activeLoans === 0
                  ? "No active loans"
                  : `${activeLoans} active loan${activeLoans === 1 ? "" : "s"}`}
              </p>
              <a className={styles.statLink} href="/dashboard/loans">
                View loans
              </a>
            </>
          ) : (
            <>
              <p className={styles.statValueMuted}>Unavailable</p>
              <p className={styles.statHint}>Your loan balance could not be loaded just now.</p>
            </>
          )}
        </div>
      </section>
    </div>
  );
}
