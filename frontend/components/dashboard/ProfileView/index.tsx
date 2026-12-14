import type { DashboardPageModel } from "../hooks/useDashboardPage";
import MembershipCard from "../MembershipCard";
import MemberShell from "../MemberShell";
import NotificationPreferencesCard from "../NotificationPreferences";
import NotificationsCard from "../NotificationsCard";
import ProfilePhotoCard from "../ProfilePhotoCard";

import styles from "../dashboard.module.css";

export default function ProfileView({ model }: { model: DashboardPageModel }) {
  const { member, summary, auth } = model;

  return (
    <MemberShell member={member} user={auth.user} onLogout={auth.logout}>
      <main className={styles.content}>
        <div className={styles.welcome}>
          <div>
            <h1 className={styles.welcomeTitle}>Profile</h1>
            <p className={styles.welcomeNote}>
              Your membership details, photo, notifications, and email preferences.
            </p>
          </div>
        </div>

        {member ? (
          <div className={styles.stack}>
            <MembershipCard member={member} />
            <ProfilePhotoCard member={member} onUpdated={model.setMember} />
            <section id="notifications" className={`${styles.section} ${styles.anchor}`}>
              <h2 className={styles.sectionTitle}>Notifications</h2>
              <NotificationsCard page={summary.notifications} />
            </section>
            <section id="preferences" className={`${styles.section} ${styles.anchor}`}>
              <NotificationPreferencesCard />
            </section>
          </div>
        ) : (
          <div className={styles.panel} style={{ marginTop: 22 }}>
            <h2 className={styles.panelTitle}>Member record unavailable</h2>
            <p className={styles.panelNote}>
              We could not load your membership details. Refresh the page or contact the office.
            </p>
          </div>
        )}
      </main>
    </MemberShell>
  );
}
