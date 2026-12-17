"use client";

import { useEffect, useState } from "react";
import type { FormEvent, CSSProperties } from "react";
import { useRouter } from "next/navigation";

import { useSession } from "@/components/auth/SessionProvider";
import CooperativeBrand from "@/components/branding/CooperativeBrand";
import { useBranding } from "@/components/branding/BrandingProvider";
import PlatformAttribution from "@/components/branding/PlatformAttribution";
import PasswordInput from "@/components/ui/PasswordInput";
import { forgotPassword, login } from "@/lib/api";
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

interface LoginPortalProps {
  mode?: "login" | "recovery";
}

export default function LoginPortal({ mode = "login" }: LoginPortalProps) {
  const router = useRouter();
  const { user, loading: sessionLoading } = useSession();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [rememberMe, setRememberMe] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [recoveryIdentifier, setRecoveryIdentifier] = useState("");
  const [recoverySubmitting, setRecoverySubmitting] = useState(false);
  const [recoveryError, setRecoveryError] = useState<string | null>(null);
  const [recoveryMessage, setRecoveryMessage] = useState<string | null>(null);
  const { branding, loaded: brandingLoaded } = useBranding();

  useEffect(() => {
    if (!sessionLoading && user) {
      router.replace(postLoginPath(user.role, user.must_change_password, nextPathFromLocation()));
    }
  }, [router, sessionLoading, user]);

  const portalStyle: PortalStyle = {
    "--portal-primary": branding.portal_primary_color ?? "#0033a1",
    "--portal-primary-hover": branding.portal_primary_hover_color ?? "#00257a",
    "--portal-soft-bg": branding.portal_soft_bg_color ?? "#eef4ff",
    "--portal-soft-border": branding.portal_soft_border_color ?? "#c7d9ff",
  };
  const identifierLabel = branding.portal_identifier_label || "PSN";
  const portalSubtitle =
    branding.portal_subtitle || "Member & Administrative Management Portal";
  const showAnnouncement =
    brandingLoaded && Boolean(
      branding.portal_announcement_enabled &&
        branding.portal_announcement_title?.trim() &&
        branding.portal_announcement_body?.trim()
    );

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const result = await login(username.trim(), password, rememberMe);
      router.push(postLoginPath(result.role, result.must_change_password, nextPathFromLocation()));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not sign in. Please try again.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleRecoverySubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!recoveryIdentifier.trim()) return;
    setRecoveryError(null);
    setRecoverySubmitting(true);
    try {
      const result = await forgotPassword(recoveryIdentifier.trim());
      setRecoveryMessage(result.message);
    } catch (caught) {
      setRecoveryError(
        caught instanceof Error ? caught.message : "Could not submit your request. Please try again."
      );
    } finally {
      setRecoverySubmitting(false);
    }
  }

  const checkingSession = sessionLoading || Boolean(user);

  return (
    <main className={styles.portal} style={portalStyle}>
      <section className={styles.identityPanel} aria-labelledby="portal-title">
        <div className={styles.identityInner}>
          <div className={styles.desktopBrand}>
            <CooperativeBrand size="portal" />
            <p className={styles.subtitle}>{portalSubtitle}</p>
          </div>
          <p className={styles.gatewayBadge}>
            <span aria-hidden="true" className={styles.gatewayDot} />
            Official Self-Service &amp; Admin Gateway
          </p>
          <h1 id="portal-title">
            Manage your savings, loans, and cooperative records in one place.
          </h1>
          <p className={styles.description}>
            Sign in directly to inspect monthly contributions, track loan standing, update bio data,
            or administer member accounts.
          </p>

          {showAnnouncement ? (
            <aside className={styles.announcement} aria-label="Cooperative announcement">
              <svg className={styles.announcementIcon} viewBox="0 0 20 20" fill="none" aria-hidden="true">
                <circle cx="10" cy="10" r="7.25" stroke="currentColor" strokeWidth="1.5" />
                <path d="M10 9v4M10 6.5h.01" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
              </svg>
              <h2>{branding.portal_announcement_title}</h2>
              <p>{branding.portal_announcement_body}</p>
            </aside>
          ) : null}

          <div className={styles.support}>
            <div className={styles.supportLine}>
              <span>
                Need portal access?{" "}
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
                  <a href="mailto:secretariat@mactcoop.org">secretariat@mactcoop.org</a>
                )}
              </span>
              <span className={styles.secureNote}>
                <svg viewBox="0 0 16 16" fill="none" aria-hidden="true">
                  <rect x="3.25" y="7" width="9.5" height="7" rx="1.5" stroke="currentColor" strokeWidth="1.2" />
                  <path d="M5.25 7V5a2.75 2.75 0 0 1 5.5 0v2" stroke="currentColor" strokeWidth="1.2" />
                </svg>
                SSL Secured
              </span>
            </div>
            <div className={styles.copyright}>SIDGAKS Tech © 2026</div>
          </div>
        </div>
      </section>

      <section className={styles.loginPanel} aria-labelledby="login-title">
        <div className={styles.loginInner}>
          <div className={styles.mobileBrand}>
            <CooperativeBrand size="portal" />
            <p className={styles.subtitle}>{portalSubtitle}</p>
          </div>

          <div className={styles.loginHeading}>
            <span className={styles.eyebrow}>{mode === "recovery" ? "ACCOUNT RECOVERY" : "MEMBER & ADMIN ACCESS"}</span>
            <h2 id="login-title">{mode === "recovery" ? "Forgot password" : "Welcome back"}</h2>
            <p>
              {mode === "recovery"
                ? "Enter your PSN, username, or registered email address. If an account matches, we will send a password reset link."
                : "Sign in with your cooperative account to continue."}
            </p>
          </div>

          {mode === "login" && error ? (
            <p className="notice notice--error" role="alert">
              {error}
            </p>
          ) : null}

          {mode === "recovery" && recoveryError ? (
            <p className="notice notice--error" role="alert">{recoveryError}</p>
          ) : null}

          {checkingSession ? (
            <p className={styles.sessionStatus} role="status">
              {user ? "Opening your workspace…" : "Checking your sign-in…"}
            </p>
          ) : (
            mode === "recovery" ? (
              recoveryMessage ? (
                <div className={styles.form}>
                  <p className="notice notice--success" role="status">{recoveryMessage}</p>
                  <a className={styles.backToLogin} href="/">← Back to login</a>
                </div>
              ) : (
                <form className={styles.form} onSubmit={handleRecoverySubmit}>
                  <div
                    className={styles.inputField}
                    data-filled={recoveryIdentifier.length > 0 ? "true" : undefined}
                  >
                    <input
                      id="recovery-identifier"
                      name="identifier"
                      required
                      autoComplete="username"
                      placeholder="e.g. 32074 or admin@domain.com"
                      value={recoveryIdentifier}
                      disabled={recoverySubmitting}
                      onChange={(event) => setRecoveryIdentifier(event.target.value)}
                    />
                    <label className={styles.floatingLabel} htmlFor="recovery-identifier">
                      PSN, Username, or Email <span className={styles.asterisk}>*</span>
                    </label>
                  </div>
                  <button
                    type="submit"
                    className={`btn btn-primary ${styles.submit}`}
                    disabled={recoverySubmitting || !recoveryIdentifier.trim()}
                  >
                    {recoverySubmitting ? "Sending instructions…" : "Send Reset Link"}
                  </button>
                  <a className={styles.backToLogin} href="/">← Back to login</a>
                </form>
              )
            ) : (
            <form className={styles.form} onSubmit={handleSubmit}>
              <p className={styles.loginHint}>
                Members: use your {identifierLabel}. Admins: use your username.
              </p>

              <div
                className={styles.inputField}
                data-filled={username.length > 0 ? "true" : undefined}
              >
                <input
                  id="portal-identifier"
                  name="username"
                  required
                  autoComplete="username"
                  placeholder="e.g. 32074 or admin.username"
                  value={username}
                  disabled={submitting}
                  onChange={(event) => setUsername(event.target.value)}
                />
                <label className={styles.floatingLabel} htmlFor="portal-identifier">
                  {identifierLabel} or Admin Username <span className={styles.asterisk}>*</span>
                </label>
              </div>

              <PasswordInput
                required
                name="password"
                label="Password"
                placeholder="Password"
                autoComplete="current-password"
                floating
                value={password}
                disabled={submitting}
                onChange={(event) => setPassword(event.target.value)}
              />

              <div className={styles.loginOptions}>
                <label className={styles.rememberMe}>
                  <input
                    type="checkbox"
                    name="rememberMe"
                    checked={rememberMe}
                    onChange={(event) => setRememberMe(event.target.checked)}
                    disabled={submitting}
                  />
                  <span>Remember me</span>
                </label>
                <a href="/forgot-password">Forgot your password?</a>
              </div>

              <button
                type="submit"
                className={`btn btn-primary ${styles.submit}`}
                disabled={submitting}
              >
                {submitting ? "Signing in…" : "Log in"}
              </button>
            </form>
            )
          )}

          <footer className={styles.platformCredit}>
            <PlatformAttribution />
          </footer>
        </div>
      </section>
    </main>
  );
}
