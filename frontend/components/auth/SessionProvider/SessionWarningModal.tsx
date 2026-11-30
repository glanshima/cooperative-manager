"use client";

import Modal from "@/components/ui/Modal";

import type { SessionStatus } from "@/lib/api";

function formatRemaining(seconds: number) {
  const minutes = Math.floor(seconds / 60);
  const remainder = seconds % 60;
  return `${minutes}:${remainder.toString().padStart(2, "0")}`;
}

export default function SessionWarningModal({
  status,
  remainingSeconds,
  continuing,
  error,
  onContinue,
  onDismiss,
  onDismissError,
}: {
  status: SessionStatus;
  remainingSeconds: number;
  continuing: boolean;
  error: string | null;
  onContinue: () => void;
  onDismiss: () => void;
  onDismissError: () => void;
}) {
  return (
    <Modal
      title="Session expiring"
      onClose={onDismiss}
      closeLabel="Close session warning"
      hint="Your session is about to end for security."
      testId="session-expiry-warning"
      maxWidth={440}
      busy={continuing}
    >
      <p role="timer" aria-live="off">
        Time remaining:{" "}
        <strong style={{ fontVariantNumeric: "tabular-nums" }}>
          {formatRemaining(remainingSeconds)}
        </strong>
      </p>
      <p style={{ color: "var(--text-muted)" }}>
        {status.can_continue
          ? "Continue Session to renew the inactivity timer. Your eight-hour maximum session length will not change."
          : "This session cannot be extended. Save your work and log in again when it ends."}
      </p>
      {error ? (
        <div className="notice notice--error" role="alert">
          <span>{error}</span>{" "}
          <button type="button" className="link-button" onClick={onDismissError}>
            Dismiss
          </button>
        </div>
      ) : null}
      <div className="toolbar toolbar--end">
        <button type="button" onClick={onDismiss} disabled={continuing}>
          Not now
        </button>
        {status.can_continue ? (
          <button
            type="button"
            className="btn btn-primary"
            onClick={onContinue}
            disabled={continuing}
          >
            {continuing ? "Continuing…" : "Continue Session"}
          </button>
        ) : null}
      </div>
    </Modal>
  );
}
