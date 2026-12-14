import type { Member } from "@/lib/api";

import { membershipStatus } from "../membershipStatus";
import DashboardIcon from "../icons";
import styles from "../dashboard.module.css";

export default function MembershipStatusStrip({ member }: { member: Member }) {
  const { exited, financial, label, since } = membershipStatus(member);

  return (
    <section className={styles.statusStrip} aria-label="Membership status">
      <span
        className={`${styles.statusIcon} ${financial && !exited ? "" : styles.statusIconMuted}`}
      >
        <DashboardIcon name="shield" size={18} />
      </span>
      <div className={styles.statusStripText}>
        <p className={styles.statusLabel}>{label}</p>
        <p className={styles.statusSince}>{since}</p>
      </div>
      {member.loan_restricted && (
        <span className={`${styles.chip} ${styles.chipDanger}`}>Loans restricted</span>
      )}
    </section>
  );
}
