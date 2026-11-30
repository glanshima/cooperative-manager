import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AUTH_EXPIRED_EVENT, ApiError, TOKEN_KEY } from "@/lib/api/client";
import {
  continueSession,
  getMe,
  getSessionStatus,
  type CurrentUser,
  type SessionStatus,
} from "@/lib/api/auth";
import { SESSION_STATUS_KEY } from "@/lib/session";

import SessionProvider, { useSession } from ".";

vi.mock("@/lib/api/auth", () => ({
  getMe: vi.fn(),
  getSessionStatus: vi.fn(),
  continueSession: vi.fn(),
  logout: vi.fn(),
}));

const getMeMock = vi.mocked(getMe);
const getSessionStatusMock = vi.mocked(getSessionStatus);
const continueSessionMock = vi.mocked(continueSession);

const user: CurrentUser = {
  id: "user-1",
  username: "localadmin",
  role: "admin",
  member_id: null,
  must_change_password: false,
  is_active: true,
  account_status: "active",
  is_super_admin: true,
  permissions: [],
  last_login_at: null,
  created_at: "2026-11-01T00:00:00Z",
};

function status(overrides: Partial<SessionStatus> = {}): SessionStatus {
  return {
    expires_at: "2026-11-30T20:00:00Z",
    idle_expires_at: "2026-11-30T12:30:00Z",
    warning_at: "2026-11-30T12:28:00Z",
    last_activity_at: "2026-11-30T12:00:00Z",
    server_time: "2026-11-30T12:00:00Z",
    idle_timeout_seconds: 1800,
    can_continue: true,
    ...overrides,
  };
}

function Probe() {
  const session = useSession();
  return (
    <div>
      <span data-testid="user">{session.user?.username ?? "signed-out"}</span>
      <span data-testid="remaining">{session.remainingSeconds}</span>
      <span data-testid="auth-error">{session.error ?? ""}</span>
      <button type="button" onClick={session.logout}>
        Log out
      </button>
    </div>
  );
}

async function renderProvider() {
  render(
    <SessionProvider>
      <Probe />
    </SessionProvider>
  );
  await act(async () => {});
}

describe("SessionProvider", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-11-30T12:00:00Z"));
    localStorage.setItem(TOKEN_KEY, "token-1");
    getMeMock.mockResolvedValue(user);
    getSessionStatusMock.mockResolvedValue(status());
    continueSessionMock.mockResolvedValue(
      status({
        idle_expires_at: "2026-11-30T12:35:00Z",
        warning_at: "2026-11-30T12:33:00Z",
        last_activity_at: "2026-11-30T12:05:00Z",
        server_time: "2026-11-30T12:05:00Z",
      })
    );
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("uses server deadlines and never continues merely because time passes", async () => {
    await renderProvider();

    expect(screen.getByTestId("user")).toHaveTextContent("localadmin");
    expect(screen.getByTestId("remaining")).toHaveTextContent("1800");
    expect(screen.queryByTestId("session-expiry-warning")).not.toBeInTheDocument();

    act(() => vi.advanceTimersByTime(60_000));
    expect(screen.queryByTestId("session-expiry-warning")).not.toBeInTheDocument();
    expect(screen.getByTestId("remaining")).toHaveTextContent("1740");
    expect(continueSessionMock).not.toHaveBeenCalled();

    act(() => vi.advanceTimersByTime(27 * 60_000));
    expect(screen.getByTestId("session-expiry-warning")).toBeInTheDocument();
    expect(screen.getByRole("timer")).toHaveTextContent("2:00");
    expect(continueSessionMock).not.toHaveBeenCalled();
    expect(getSessionStatusMock).toHaveBeenCalledTimes(1);
  });

  it("continues only from the explicit action and preserves the absolute deadline", async () => {
    getSessionStatusMock.mockResolvedValue(status({ warning_at: "2026-11-30T11:59:00Z" }));
    await renderProvider();

    fireEvent.click(screen.getByRole("button", { name: "Continue Session" }));
    await act(async () => {});

    expect(continueSessionMock).toHaveBeenCalledTimes(1);
    expect(screen.queryByTestId("session-expiry-warning")).not.toBeInTheDocument();
    expect(screen.getByTestId("remaining")).toHaveTextContent("1800");
    expect(JSON.parse(localStorage.getItem(SESSION_STATUS_KEY) ?? "{}").expires_at).toBe(
      "2026-11-30T20:00:00Z"
    );
  });

  it("clears the token and cached deadlines when the server idle deadline passes", async () => {
    getSessionStatusMock.mockResolvedValue(
      status({
        idle_expires_at: "2026-11-30T12:00:03Z",
        warning_at: "2026-11-30T11:59:00Z",
      })
    );
    await renderProvider();

    act(() => vi.advanceTimersByTime(4_000));

    expect(localStorage.getItem(TOKEN_KEY)).toBeNull();
    expect(localStorage.getItem(SESSION_STATUS_KEY)).toBeNull();
    expect(screen.getByTestId("user")).toHaveTextContent("signed-out");
    expect(screen.queryByTestId("session-expiry-warning")).not.toBeInTheDocument();
  });

  it("applies a continued session from another tab without calling the API", async () => {
    getSessionStatusMock.mockResolvedValue(status({ warning_at: "2026-11-30T11:59:00Z" }));
    await renderProvider();
    expect(screen.getByTestId("session-expiry-warning")).toBeInTheDocument();

    const updated = status({
      idle_expires_at: "2026-11-30T12:35:00Z",
      warning_at: "2026-11-30T12:33:00Z",
      last_activity_at: "2026-11-30T12:05:00Z",
      server_time: "2026-11-30T12:05:00Z",
    });
    act(() => {
      localStorage.setItem(SESSION_STATUS_KEY, JSON.stringify(updated));
      window.dispatchEvent(new StorageEvent("storage", { key: SESSION_STATUS_KEY }));
    });

    expect(screen.queryByTestId("session-expiry-warning")).not.toBeInTheDocument();
    expect(screen.getByTestId("remaining")).toHaveTextContent("1800");
    expect(continueSessionMock).not.toHaveBeenCalled();
  });

  it("clears auth state when another tab logs out", async () => {
    await renderProvider();

    act(() => {
      localStorage.removeItem(TOKEN_KEY);
      localStorage.removeItem(SESSION_STATUS_KEY);
      window.dispatchEvent(new StorageEvent("storage", { key: TOKEN_KEY, newValue: null }));
    });

    expect(screen.getByTestId("user")).toHaveTextContent("signed-out");
    expect(screen.queryByTestId("session-expiry-warning")).not.toBeInTheDocument();
  });

  it("warns for a bounded legacy session but offers no continuation", async () => {
    getSessionStatusMock.mockResolvedValue(
      status({
        warning_at: "2026-11-30T11:59:00Z",
        last_activity_at: null,
        can_continue: false,
      })
    );
    await renderProvider();

    expect(screen.getByTestId("session-expiry-warning")).toBeInTheDocument();
    expect(screen.getByText(/cannot be extended/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Continue Session" })).not.toBeInTheDocument();
  });

  it("does not destroy a local session on a network error", async () => {
    getMeMock.mockRejectedValue(
      new ApiError("Could not reach the server.", undefined, true)
    );
    await renderProvider();

    expect(localStorage.getItem(TOKEN_KEY)).toBe("token-1");
    expect(screen.getByTestId("auth-error")).toHaveTextContent("Could not reach the server.");
  });

  it("ignores a delayed expiry caused by a superseded token", async () => {
    await renderProvider();

    localStorage.setItem(TOKEN_KEY, "token-2");
    act(() => {
      window.dispatchEvent(
        new CustomEvent(AUTH_EXPIRED_EVENT, { detail: { token: "token-1" } })
      );
    });

    expect(screen.getByTestId("user")).toHaveTextContent("localadmin");
    expect(localStorage.getItem(TOKEN_KEY)).toBe("token-2");
  });

  it("discards a continuation response that resolves after signing out", async () => {
    getSessionStatusMock.mockResolvedValue(status({ warning_at: "2026-11-30T11:59:00Z" }));
    let resolveContinue: ((value: SessionStatus) => void) | undefined;
    continueSessionMock.mockImplementation(
      () => new Promise<SessionStatus>((resolve) => (resolveContinue = resolve))
    );
    await renderProvider();

    fireEvent.click(screen.getByRole("button", { name: "Continue Session" }));
    fireEvent.click(screen.getByRole("button", { name: "Log out" }));
    await act(async () => {
      resolveContinue?.(
        status({
          idle_expires_at: "2026-11-30T12:35:00Z",
          warning_at: "2026-11-30T12:33:00Z",
          last_activity_at: "2026-11-30T12:05:00Z",
          server_time: "2026-11-30T12:05:00Z",
        })
      );
    });

    expect(screen.getByTestId("user")).toHaveTextContent("signed-out");
    expect(localStorage.getItem(TOKEN_KEY)).toBeNull();
    expect(localStorage.getItem(SESSION_STATUS_KEY)).toBeNull();
    expect(screen.queryByTestId("session-expiry-warning")).not.toBeInTheDocument();
  });

  it("retries an initial network failure while preserving the token", async () => {
    getMeMock.mockRejectedValueOnce(new ApiError("Could not reach the server.", undefined, true));
    await renderProvider();

    expect(localStorage.getItem(TOKEN_KEY)).toBe("token-1");
    expect(screen.getByTestId("auth-error")).toHaveTextContent("Could not reach the server.");

    await act(async () => {
      vi.advanceTimersByTime(5_000);
    });

    expect(getMeMock).toHaveBeenCalledTimes(2);
    expect(screen.getByTestId("user")).toHaveTextContent("localadmin");
    expect(screen.getByTestId("auth-error")).toHaveTextContent("");
  });

  it("keeps its calibrated clock when another tab reports activity after storage is throttled", async () => {
    await renderProvider();
    act(() => vi.advanceTimersByTime(60_000));
    expect(screen.getByTestId("remaining")).toHaveTextContent("1740");

    vi.setSystemTime(new Date("2026-11-30T12:10:00Z"));
    const updated = status({
      idle_expires_at: "2026-11-30T12:36:00Z",
      warning_at: "2026-11-30T12:34:00Z",
      last_activity_at: "2026-11-30T12:01:00Z",
      server_time: "2026-11-30T12:01:00Z",
    });
    act(() => {
      localStorage.setItem(SESSION_STATUS_KEY, JSON.stringify(updated));
      window.dispatchEvent(new StorageEvent("storage", { key: SESSION_STATUS_KEY }));
    });

    expect(screen.getByTestId("remaining")).toHaveTextContent("1560");
  });

  it("publishes an explicit continuation to other tabs", async () => {
    getSessionStatusMock.mockResolvedValue(status({ warning_at: "2026-11-30T11:59:00Z" }));
    await renderProvider();

    fireEvent.click(screen.getByRole("button", { name: "Continue Session" }));
    await act(async () => {});

    expect(JSON.parse(localStorage.getItem(SESSION_STATUS_KEY) ?? "{}").last_activity_at).toBe(
      "2026-11-30T12:05:00Z"
    );
  });
});
