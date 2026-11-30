"use client";

import { useEffect, useState } from "react";

import Modal from "@/components/ui/Modal";
import PasswordInput from "@/components/ui/PasswordInput";
import type { MemberCredentialDelivery } from "@/lib/api";

export default function MemberCredentialDeliveryModal({
  memberName,
  delivery,
  onClose,
}: {
  memberName: string;
  delivery: MemberCredentialDelivery;
  onClose: () => void;
}) {
  const [copied, setCopied] = useState(false);
  const [copyError, setCopyError] = useState<string | null>(null);
  const temporaryPassword = delivery.temporary_password;
  const failed = delivery.delivery_status === "failed";

  useEffect(() => {
    if (!copied) return;
    const timeout = window.setTimeout(() => setCopied(false), 3000);
    return () => window.clearTimeout(timeout);
  }, [copied]);

  async function copyPassword() {
    if (!temporaryPassword) return;
    setCopyError(null);
    try {
      await navigator.clipboard.writeText(temporaryPassword);
      setCopied(true);
    } catch {
      setCopyError("Could not copy automatically. Reveal and copy the password manually.");
    }
  }

  return (
    <Modal
      title={failed ? "Credential delivery failed" : temporaryPassword ? "Share this temporary password" : "Setup link sent"}
      onClose={onClose}
      closeLabel="Close credential delivery"
      testId="credential-delivery-backdrop"
      maxWidth={520}
      hint={`${memberName} · ${delivery.username}`}
    >
      <div style={{ display: "grid", gap: 16 }}>
        <p className={`notice notice--${failed ? "error" : "success"}`} role={failed ? "alert" : "status"}>
          {delivery.message}
        </p>

        {temporaryPassword && (
          <>
            <p style={{ margin: 0, fontSize: 14 }}>
              This password is shown only once. The account stays pending until the member uses it
              to choose a new password.
            </p>
            <PasswordInput
              label="Temporary password"
              value={temporaryPassword}
              readOnly
              data-initial-focus
            />
            <div className="toolbar toolbar--end">
              <button type="button" onClick={copyPassword}>
                {copied ? "Copied" : "Copy password"}
              </button>
              <button type="button" className="btn btn-primary" onClick={onClose}>
                Done
              </button>
            </div>
            {copied && <p role="status" style={{ margin: 0, color: "green" }}>Password copied.</p>}
            {copyError && <p role="alert" style={{ margin: 0, color: "crimson" }}>{copyError}</p>}
          </>
        )}

        {!temporaryPassword && (
          <div className="toolbar toolbar--end">
            <button type="button" className="btn btn-primary" data-initial-focus onClick={onClose}>
              Done
            </button>
          </div>
        )}

        <p style={{ margin: 0, fontSize: 12, color: "var(--text-muted)" }}>
          {failed
            ? "Correct the member's email address or issue a replacement credential."
            : `Expires ${new Date(delivery.expires_at).toLocaleString()}.`}
        </p>
      </div>
    </Modal>
  );
}
