import Link from "next/link";
import type { ReactNode } from "react";

import styles from "./StatCard.module.css";

export default function StatCard({
  label,
  value,
  hint,
  href,
  emphasis = false,
}: {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  href?: string;
  emphasis?: boolean;
}) {
  const content = (
    <>
      <span className={styles.label}>{label}</span>
      <strong className={styles.value}>{value}</strong>
      {hint ? <span className={styles.hint}>{hint}</span> : null}
    </>
  );

  const cardClass = `${styles.card} ${emphasis ? styles.emphasis : ""}`;

  if (href) {
    return (
      <Link href={href} className={`${cardClass} ${styles.link}`}>
        {content}
      </Link>
    );
  }
  return <div className={cardClass}>{content}</div>;
}
