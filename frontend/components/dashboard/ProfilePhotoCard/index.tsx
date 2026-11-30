"use client";

import MemberPhotoEditor from "@/components/ui/MemberPhotoEditor";
import type { Member } from "@/lib/api";

import styles from "../dashboard.module.css";

export default function ProfilePhotoCard({
  member,
  onUpdated,
}: {
  member: Member;
  onUpdated: (updated: Member) => void;
}) {
  return (
    <section className={styles.panel}>
      <div className={styles.panelHead}>
        <h2 className={styles.panelTitle}>Profile photo</h2>
      </div>
      <p className={styles.panelNote}>
        Your photo is shown on this dashboard and, to officials with member access, in the member
        directory.
      </p>
      <MemberPhotoEditor member={member} scope="self" onUpdated={onUpdated} />
    </section>
  );
}
