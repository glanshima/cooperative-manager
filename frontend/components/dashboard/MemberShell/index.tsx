"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

import CooperativeBrand from "@/components/branding/CooperativeBrand";
import NotificationBell from "@/components/notifications/NotificationBell";
import LogoutControl from "@/components/ui/LogoutControl";
import MemberAvatar from "@/components/ui/MemberAvatar";
import type { CurrentUser, Member } from "@/lib/api";
import { userDisplayName } from "@/lib/names";
import { useMediaQuery } from "@/lib/useMediaQuery";

import DashboardIcon from "../icons";
import type { DashboardIconName } from "../icons";
import styles from "../dashboard.module.css";

const SECTIONS: Array<{ href: string; label: string; icon: DashboardIconName }> = [
  { href: "/dashboard", label: "Home", icon: "overview" },
  { href: "/dashboard/savings", label: "Savings", icon: "savings" },
  { href: "/dashboard/loans", label: "Loans", icon: "loans" },
  { href: "/dashboard/profile", label: "Profile", icon: "profile" },
];

function isActivePath(pathname: string, href: string) {
  // /dashboard must not light up for its own child routes.
  return href === "/dashboard" ? pathname === href : pathname.startsWith(href);
}

export default function MemberShell({
  member,
  user,
  onLogout,
  children,
}: {
  member: Member | null;
  user: CurrentUser | null;
  onLogout: () => void;
  children: ReactNode;
}) {
  // The brand lives in the sidebar on wide screens and in the top bar on
  // tablet and phone widths, never both, so it is announced once.
  const compact = useMediaQuery("(max-width: 1024px)");
  const pathname = usePathname();
  const identity = member?.name ?? userDisplayName(user);
  const psn = member?.psn?.replace(/^MCT-/, "");

  return (
    <div className={styles.shell}>
      <aside className={styles.sidebar}>
        {!compact && (
          <div className={styles.sidebarBrand}>
            <CooperativeBrand href="/dashboard" tone="inverse" />
          </div>
        )}
        <p className={styles.tagline}>Member portal</p>
        <nav className={styles.nav} aria-label="Dashboard sections">
          <ul className={styles.navList}>
            {SECTIONS.map((section) => {
              const active = isActivePath(pathname, section.href);
              return (
                <li key={section.href}>
                  <Link
                    href={section.href}
                    className={`${styles.navLink} ${active ? styles.navLinkActive : ""}`}
                    aria-current={active ? "page" : undefined}
                  >
                    <span className={styles.navIcon}>
                      <DashboardIcon name={section.icon} />
                    </span>
                    <span className={styles.navLabel} title={section.label}>
                      {section.label}
                    </span>
                  </Link>
                </li>
              );
            })}
          </ul>
        </nav>
      </aside>

      <div className={styles.main}>
        <header className={styles.topbar}>
          {compact ? (
            <div className={styles.topbarBrand}>
              <CooperativeBrand href="/dashboard" />
            </div>
          ) : (
            <p className={styles.topbarTagline}>Member dashboard</p>
          )}
          <div className={styles.account}>
            <NotificationBell />
            <MemberAvatar
              memberId={member?.id}
              hasPhoto={member?.has_photo}
              lastName={member?.last_name}
              name={member?.name ?? user?.username}
            />
            <span className={styles.accountText}>
              <span className={styles.accountName}>{identity ?? "Member"}</span>
              {psn ? <span className={styles.accountRole}>PSN {psn}</span> : null}
            </span>
            <LogoutControl onLogout={onLogout} />
          </div>
        </header>

        {children}

        <nav className={styles.bottomNav} aria-label="Dashboard shortcuts">
          {SECTIONS.map((section) => {
            const active = isActivePath(pathname, section.href);
            return (
              <Link
                key={section.href}
                href={section.href}
                className={`${styles.bottomLink} ${active ? styles.bottomLinkActive : ""}`}
                aria-current={active ? "page" : undefined}
              >
                <DashboardIcon name={section.icon} size={20} />
                {section.label}
              </Link>
            );
          })}
        </nav>
      </div>
    </div>
  );
}
