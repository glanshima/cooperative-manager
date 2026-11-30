"use client";

import { useState } from "react";
import type { FormEvent } from "react";

import PasswordInput from "@/components/ui/PasswordInput";

import { changePassword } from "../../../lib/api";

export default function PasswordChangeForm({
  setupToken,
  mustChangePassword = false,
  onSuccess,
}: {
  setupToken?: string;
  mustChangePassword?: boolean;
  onSuccess: () => void;
}) {
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);

    if (newPassword.length < 8) {
      setError("New password must be at least 8 characters.");
      return;
    }
    if (!/[a-zA-Z]/.test(newPassword)) {
      setError("New password must contain at least one letter.");
      return;
    }
    if (!/\d/.test(newPassword)) {
      setError("New password must contain at least one number.");
      return;
    }
    if (newPassword !== confirmPassword) {
      setError("Passwords don't match.");
      return;
    }

    setSubmitting(true);
    try {
      await changePassword(setupToken ? null : currentPassword, newPassword, setupToken);
      onSuccess();
    } catch (error: any) {
      setError(error.message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} style={{ display: "grid", gap: 14 }}>
      {error && (
        <p className="notice notice--error" role="alert">
          {error}
        </p>
      )}

      {!setupToken && (
        <PasswordInput
          required
          name="currentPassword"
          label={mustChangePassword ? "Current (temporary) password" : "Current password"}
          autoComplete="current-password"
          value={currentPassword}
          onChange={(event) => setCurrentPassword(event.target.value)}
          disabled={submitting}
        />
      )}
      <PasswordInput
        required
        name="newPassword"
        label="New password (min. 8 characters)"
        autoComplete="new-password"
        value={newPassword}
        onChange={(event) => setNewPassword(event.target.value)}
        disabled={submitting}
      />
      <PasswordInput
        required
        name="confirmPassword"
        label="Confirm new password"
        autoComplete="new-password"
        value={confirmPassword}
        onChange={(event) => setConfirmPassword(event.target.value)}
        disabled={submitting}
      />

      <p style={{ fontSize: 12, color: "var(--text-muted)", margin: 0 }}>
        Use at least 8 characters with one letter and one number.
      </p>
      <button type="submit" className="btn btn-primary" disabled={submitting}>
        {submitting ? "Saving…" : setupToken ? "Set password and activate login" : "Change password"}
      </button>
    </form>
  );
}
