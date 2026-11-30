import type { SessionStatus } from "./api/auth";

export const SESSION_STATUS_KEY = "mact_session_status";
export const SESSION_STATUS_CHANGED_EVENT = "mact:session-status-changed";

function isSessionStatus(value: unknown): value is SessionStatus {
  if (!value || typeof value !== "object") return false;
  const status = value as Record<string, unknown>;
  return (
    typeof status.expires_at === "string" &&
    typeof status.idle_expires_at === "string" &&
    typeof status.warning_at === "string" &&
    typeof status.server_time === "string" &&
    typeof status.idle_timeout_seconds === "number" &&
    typeof status.can_continue === "boolean"
  );
}

export function readStoredSessionStatus(): SessionStatus | null {
  const raw = localStorage.getItem(SESSION_STATUS_KEY);
  if (!raw) return null;
  try {
    const parsed: unknown = JSON.parse(raw);
    return isSessionStatus(parsed) ? parsed : null;
  } catch {
    return null;
  }
}

export function storeSessionStatus(status: SessionStatus) {
  localStorage.setItem(SESSION_STATUS_KEY, JSON.stringify(status));
  window.dispatchEvent(new CustomEvent(SESSION_STATUS_CHANGED_EVENT, { detail: status }));
}

export function clearStoredSessionStatus() {
  localStorage.removeItem(SESSION_STATUS_KEY);
  window.dispatchEvent(new Event(SESSION_STATUS_CHANGED_EVENT));
}
