"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";

import AuthShell from "@/components/branding/AuthShell";
import PageSkeleton from "@/components/ui/PageSkeleton";

import { useAuth } from "../../../lib/useAuth";
import { verifySetupToken } from "../../../lib/api";

import PasswordChangeForm from "./PasswordChangeForm";

function SetupPasswordFlow({ token }: { token: string }) {
  const [verifying, setVerifying] = useState(true);
  const [valid, setValid] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [complete, setComplete] = useState(false);

  useEffect(() => {
    let cancelled = false;
    verifySetupToken(token)
      .then(() => {
        if (cancelled) return;
        setValid(true);
        setError(null);
      })
      .catch((error: any) => {
        if (cancelled) return;
        setValid(false);
        setError(error.message || "This account setup link is invalid or has expired.");
      })
      .finally(() => {
        if (!cancelled) setVerifying(false);
      });
    return () => {
      cancelled = true;
    };
  }, [token]);

  return (
    <AuthShell>
      <h1>Set up your login</h1>
      {verifying ? (
        <p style={{ color: "var(--text-muted)" }}>Checking your setup link…</p>
      ) : complete ? (
        <>
          <div className="notice notice--success" role="status">
            <strong>Your login is active</strong>
            <p style={{ margin: 0 }}>Your password has been set. You can now log in.</p>
          </div>
          <Link href="/login" className="btn btn-primary" style={{ marginTop: 20 }}>
            Go to login
          </Link>
        </>
      ) : !valid ? (
        <>
          <p className="notice notice--error" role="alert">
            {error}
          </p>
          <p style={{ color: "var(--text-muted)", fontSize: 14 }}>
            Ask a cooperative officer to issue a replacement setup link.
          </p>
          <Link href="/login">Return to login</Link>
        </>
      ) : (
        <>
          <p style={{ color: "var(--text-muted)", marginBottom: 20 }}>
            Choose a password to activate your account. This single-use link expires shortly.
          </p>
          <PasswordChangeForm setupToken={token} onSuccess={() => setComplete(true)} />
        </>
      )}
    </AuthShell>
  );
}

function AuthenticatedPasswordFlow() {
  const router = useRouter();
  const { user, loading } = useAuth({ requireAuth: true });

  if (loading) return <PageSkeleton />;
  if (!user) return null;

  return (
    <AuthShell>
      <h1>Change your password</h1>
      <p style={{ color: "var(--text-muted)", marginBottom: 20 }}>
        {user.must_change_password
          ? "You're using a temporary password. Set a new one to continue."
          : "Set a new password for your account."}
      </p>
      <PasswordChangeForm
        mustChangePassword={user.must_change_password}
        onSuccess={() => router.push(user.role === "admin" ? "/admin/dashboard" : "/dashboard")}
      />
    </AuthShell>
  );
}

export default function ChangePasswordContent() {
  const token = useSearchParams().get("token")?.trim() || "";
  return token ? <SetupPasswordFlow token={token} /> : <AuthenticatedPasswordFlow />;
}
