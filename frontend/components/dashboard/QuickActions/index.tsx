import Link from "next/link";

import type { DashboardIconName } from "../icons";
import DashboardIcon from "../icons";
import styles from "../dashboard.module.css";

export default function QuickActions({ loansEnabled }: { loansEnabled: boolean }) {
  const tiles: Array<{ href: string; label: string; icon: DashboardIconName }> = [];

  if (loansEnabled) {
    tiles.push(
      { href: "/dashboard/loans", label: "Apply for a loan", icon: "document" },
      { href: "/dashboard/loans", label: "Make a repayment", icon: "refresh" }
    );
  }
  tiles.push({ href: "/dashboard/savings", label: "Savings request", icon: "contribution" });

  return (
    <section className={styles.panel}>
      <div className={styles.panelHead}>
        <h2 className={styles.panelTitle}>Quick actions</h2>
      </div>
      <div className={styles.actionGrid}>
        {tiles.map((tile) => (
          <Link key={tile.label} href={tile.href} className={styles.actionTile}>
            <span className={styles.actionIcon}>
              <DashboardIcon name={tile.icon} size={20} />
            </span>
            <span className={styles.actionLabel}>{tile.label}</span>
          </Link>
        ))}
      </div>
    </section>
  );
}
