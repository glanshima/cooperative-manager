"use client";

import Link from "next/link";

import type { MemberDeductions, MemberLoanBalance, MemberSavings } from "@/lib/api";
import { monthLabel } from "@/lib/month";

import {
  moneyText,
  useBalanceVisibility,
  VisibilityEye,
  type BalanceCategory,
} from "../BalanceVisibility";
import type { DashboardIconName } from "../icons";
import DashboardIcon from "../icons";
import styles from "../dashboard.module.css";

const DEDUCTION_STATUS: Record<
  NonNullable<MemberDeductions["status"]>,
  { label: string; tone: string }
> = {
  confirmed: { label: "Confirmed", tone: styles.chipConfirmed },
  submitted: { label: "Submitted", tone: styles.chipPending },
  draft: { label: "Draft", tone: styles.chipMuted },
  not_deducted: { label: "Not deducted", tone: styles.chipMuted },
};

function Row({
  icon,
  label,
  hint,
  value,
  chip,
  href,
  category,
}: {
  icon: DashboardIconName;
  label: string;
  hint?: string | null;
  value: string;
  chip?: { label: string; tone: string } | null;
  href?: string;
  category: BalanceCategory;
}) {
  const inner = (
    <>
      <span className={styles.finIcon}>
        <DashboardIcon name={icon} size={18} />
      </span>
      <span className={styles.finBody}>
        <span className={styles.finLabel}>{label}</span>
        {hint && <span className={styles.finHint}>{hint}</span>}
      </span>
      <span className={styles.finAmount}>
        <span className={styles.finValue}>{value}</span>
        {chip && <span className={`${styles.chip} ${chip.tone}`}>{chip.label}</span>}
      </span>
      {href && (
        <span className={styles.finChevron}>
          <DashboardIcon name="chevron" size={15} />
        </span>
      )}
    </>
  );

  return (
    <div className={styles.finRow}>
      {href ? (
        <Link href={href} className={styles.finRowMain}>
          {inner}
        </Link>
      ) : (
        <span className={styles.finRowMain}>{inner}</span>
      )}
      <VisibilityEye category={category} label={label.replace(/^My /, "")} />
    </div>
  );
}

/** Compact navigation rows for the three money areas. Amounts mirror the
 *  server figures; a figure that failed to load says "Unavailable" rather
 *  than showing zero. */
export default function MyFinances({
  savings,
  loanBalance,
  deductions,
  loansEnabled,
  deductionsEnabled,
}: {
  savings: MemberSavings | null;
  loanBalance: MemberLoanBalance | null;
  deductions: MemberDeductions | null;
  loansEnabled: boolean;
  deductionsEnabled: boolean;
}) {
  const { visible } = useBalanceVisibility();
  const status = deductions?.status ? DEDUCTION_STATUS[deductions.status] : null;

  return (
    <section className={styles.panel}>
      <div className={styles.panelHead}>
        <h2 className={styles.panelTitle}>My finances</h2>
      </div>
      <div className={styles.finList}>
        <Row
          icon="savings"
          label="My savings"
          category="savings"
          value={savings ? moneyText(visible.savings, savings.savings_balance) : "Unavailable"}
          href="/dashboard/savings"
        />
        {loansEnabled && (
          <Row
            icon="handshake"
            label="My loans"
            category="loans"
            value={
              loanBalance
                ? moneyText(visible.loans, loanBalance.total_outstanding_balance)
                : "Unavailable"
            }
            href="/dashboard/loans"
          />
        )}
        <Row
          icon="contribution"
          label="My deductions"
          category="deductions"
          hint={deductionsEnabled ? (deductions ? monthLabel(deductions.month) : "This month") : null}
          value={
            !deductionsEnabled
              ? "Deductions are disabled"
              : deductions
              ? moneyText(visible.deductions, deductions.total)
              : "Unavailable"
          }
          chip={deductionsEnabled ? status : null}
        />
      </div>
    </section>
  );
}
