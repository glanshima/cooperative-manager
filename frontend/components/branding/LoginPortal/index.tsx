"use client";

import { useEffect, useState } from "react";
import type { FormEvent, CSSProperties } from "react";
import { useRouter } from "next/navigation";

import { useSession } from "@/components/auth/SessionProvider";
import CooperativeBrand from "@/components/branding/CooperativeBrand";
import { useBranding } from "@/components/branding/BrandingProvider";
import PlatformAttribution from "@/components/branding/PlatformAttribution";
import PasswordInput from "@/components/ui/PasswordInput";
import { login } from "@/lib/api";
import { postLoginPath } from "@/lib/authRedirect";

import styles from "./LoginPortal.module.css";

type PortalStyle = CSSProperties & {
  "--portal-primary": string;
  "--portal-primary-hover": string;
  "--portal-soft-bg": string;
  "--portal-soft-border": string;
};

function nextPathFromLocation(): string | null {
  return new URLSearchParams(window.location.search).get("next");
}

export default function LoginPortal() {
  const router = useRouter();
  const { user, loading: sessionLoading } = useSession();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const { branding } = useBranding();

  useEffect(() => {
    if (!sessionLoading && user) {
      router.replace(postLoginPath(user.role, user.must_change_password, nextPathFromLocation()));
    }
  }, [router, sessionLoading, user]);

  const portalStyle: PortalStyle = {
    "--portal-primary": branding.portal_primary_color ?? "#0876c9",
    "--portal-primary-hover": branding.portal_primary_hover_color ?? "#0665ac",
    "--portal-soft-bg": branding.portal_soft_bg_color ?? "#e6f1fb",
    "--portal-soft-border": branding.portal_soft_border_color ?? "#c7d9ff",
  };
  const identifierLabel = branding.portal_identifier_label || "PSN";
  const portalSubtitle =
    branding.portal_subtitle || "Member & Administrative Management Portal";
  const showAnnouncement =
    Boolean(
      branding.portal_announcement_enabled &&
        branding.portal_announcement_title?.trim() &&
        branding.portal_announcement_body?.trim()
    );

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const result = await login(username.trim(), password);
      router.push(postLoginPath(result.role, result.must_change_password, nextPathFromLocation()));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not sign in. Please try again.");
    } finally {
      setSubmitting(false);
    }
  }

  const checkingSession = sessionLoading || Boolean(user);

  return (
    <main className={styles.portal} style={portalStyle}>
      <section className={styles.identityPanel} aria-labelledby="portal-title">
        <div className={styles.identityInner}>
          <div className={styles.desktopBrand}>
            <CooperativeBrand />
            <p className={styles.subtitle}>{portalSubtitle}</p>
          </div>
          <p className={styles.eyebrow}>COOPERATIVE SERVICES</p>
          <h1 id="portal-title">Your cooperative, connected.</h1>
          <p className={styles.description}>
            One secure place for members to follow their savings and loans, and for cooperative
            teams to manage records and day-to-day services.
          </p>

          {showAnnouncement ? (
            <aside className={styles.announcement} aria-label="Cooperative announcement">
              <span className={styles.announcementLabel}>NOTICE</span>
              <h2>{branding.portal_announcement_title}</h2>
              <p>{branding.portal_announcement_body}</p>
            </aside>
          ) : null}

          <div className={styles.support}>
            <strong>Need help signing in?</strong>
            {branding.support_contact ? (
              <a
                href={
                  branding.support_contact.includes("@")
                    ? `mailto:${branding.support_contact}`
                    : `tel:${branding.support_contact}`
                }
              >
                {branding.support_contact}
              </a>
            ) : (
              <span>Contact your cooperative office for account assistance.</span>
            )}
          </div>
        </div>
      </section>

      <section className={styles.loginPanel} aria-labelledby="login-title">
        <div className={styles.loginInner}>
          <div className={styles.mobileBrand}>
            <CooperativeBrand />
            <p className={styles.subtitle}>{portalSubtitle}</p>
          </div>

          <div className={styles.loginHeading}>
            <span className={styles.eyebrow}>MEMBER & ADMIN ACCESS</span>
            <h2 id="login-title">Welcome back</h2>
            <p>Sign in with your cooperative account to continue.</p>
          </div>

          {error ? (
            <p className="notice notice--error" role="alert">
              {error}
            </p>
          ) : null}

          {checkingSession ? (
            <p className={styles.sessionStatus} role="status">
              {user ? "Opening your workspace…" : "Checking your sign-in…"}
            </p>
          ) : (
            <form className={styles.form} onSubmit={handleSubmit}>
              <label className={styles.field} htmlFor="portal-identifier">
                <span>{identifierLabel} or admin username</span>
                <input
                  id="portal-identifier"
                  name="username"
                  required
                  autoComplete="username"
                  placeholder={`Enter your ${identifierLabel} or username`}
                  value={username}
                  disabled={submitting}
                  onChange={(event) => setUsername(event.target.value)}
                />
              </label>

              <PasswordInput
                required
                name="password"
                label="Password"
                placeholder="Enter your password"
                autoComplete="current-password"
                value={password}
                disabled={submitting}
                onChange={(event) => setPassword(event.target.value)}
              />

              <div className={styles.recoveryRow}>
                <span>Members: use your {identifierLabel}. Admins: use your username.</span>
                <a href="/forgot-password">Forgot password?</a>
              </div>

              <button
                type="submit"
                className={`btn btn-primary ${styles.submit}`}
                disabled={submitting}
              >
                {submitting ? "Signing in…" : "Log in"}
              </button>
            </form>
          )}

          <footer className={styles.platformCredit}>
            <PlatformAttribution />
          </footer>
        </div>
      </section>
    </main>
  );
}
