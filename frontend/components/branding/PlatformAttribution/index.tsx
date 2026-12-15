import { PLATFORM_NAME } from "@/lib/branding";
import SeasonalKMark from "@/components/branding/SeasonalKMark";

import styles from "./PlatformAttribution.module.css";

interface PlatformAttributionProps {
  tone?: "default" | "inverse";
}

// Discreet platform credit. The cooperative's own identity stays primary;
// this marks the software without competing with it.
export default function PlatformAttribution({
  tone = "default",
}: PlatformAttributionProps) {
  return (
    <p
      className={`${styles.attribution} ${tone === "inverse" ? styles.inverse : ""}`}
    >
      <span>Powered by</span>
      <SeasonalKMark className={styles.symbol} />
      <span className={styles.name}>{PLATFORM_NAME}</span>
      <span aria-hidden="true">|</span>
      <span className={styles.name}>SIDGAKS Tech ©</span>
    </p>
  );
}
