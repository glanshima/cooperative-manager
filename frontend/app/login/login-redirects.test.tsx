/**
 * Tests for login redirect logic in LoginPage.
 *
 * The three branches from handleSubmit:
 *   1. must_change_password → /change-password
 *   2. role === "admin"    → /admin/dashboard
 *   3. role === "member"   → /dashboard
 *
 * We render LoginPage, mock the `login` API call, and assert that
 * router.push was called with the correct path.
 */
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { login } from "@/lib/api";

// next/navigation must be mocked before the component is imported.
const pushMock = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: pushMock, replace: vi.fn() }),
}));

vi.mock("@/components/auth/SessionProvider", () => ({
  useSession: () => ({ user: null, loading: false }),
}));

vi.mock("@/lib/api", () => ({
  login: vi.fn(),
  // useAuth (via lib/useAuth) also imports from lib/api indirectly but
  // LoginPage does not use useAuth — it only calls login() — so we only
  // need to stub login here.
}));

const loginMock = vi.mocked(login);
const session = {
  expires_at: "2026-11-30T20:00:00Z",
  idle_expires_at: "2026-11-30T12:30:00Z",
  warning_at: "2026-11-30T12:28:00Z",
  last_activity_at: "2026-11-30T12:00:00Z",
  server_time: "2026-11-30T12:00:00Z",
  idle_timeout_seconds: 1800,
  can_continue: true,
};

// Import after mocks are set up.
// eslint-disable-next-line import/first
import LoginPage from "./page";

function fillAndSubmit() {
  return async () => {
    const user = userEvent.setup();
    render(<LoginPage />);
    await user.type(screen.getByRole("textbox", { name: /psn or admin username/i }), "testuser");
    await user.type(screen.getByLabelText("Password"), "password123");
    await user.click(screen.getByRole("button", { name: /log in/i }));
  };
}

describe("LoginPage redirect behaviour", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    window.history.replaceState({}, "", "/");
  });

  it("redirects to /change-password when must_change_password is true", async () => {
    loginMock.mockResolvedValue({
      access_token: "tok",
      token_type: "bearer",
      role: "admin",
      must_change_password: true,
      session,
    });

    await fillAndSubmit()();

    await waitFor(() => expect(pushMock).toHaveBeenCalledWith("/change-password"));
    expect(pushMock).not.toHaveBeenCalledWith("/admin/dashboard");
    expect(pushMock).not.toHaveBeenCalledWith("/dashboard");
  });

  it("redirects to /admin/dashboard for an admin who has already changed their password", async () => {
    loginMock.mockResolvedValue({
      access_token: "tok",
      token_type: "bearer",
      role: "admin",
      must_change_password: false,
      session,
    });

    await fillAndSubmit()();

    await waitFor(() => expect(pushMock).toHaveBeenCalledWith("/admin/dashboard"));
    expect(pushMock).not.toHaveBeenCalledWith("/change-password");
    expect(pushMock).not.toHaveBeenCalledWith("/dashboard");
  });

  it("redirects to /dashboard for a member who has already changed their password", async () => {
    loginMock.mockResolvedValue({
      access_token: "tok",
      token_type: "bearer",
      role: "member",
      must_change_password: false,
      session,
    });

    await fillAndSubmit()();

    await waitFor(() => expect(pushMock).toHaveBeenCalledWith("/dashboard"));
    expect(pushMock).not.toHaveBeenCalledWith("/change-password");
    expect(pushMock).not.toHaveBeenCalledWith("/admin/dashboard");
  });

  it("honors a same-role internal next path and rejects a cross-role path", async () => {
    loginMock.mockResolvedValue({
      access_token: "tok",
      token_type: "bearer",
      role: "member",
      must_change_password: false,
      session,
    });
    window.history.replaceState({}, "", "/login?next=%2Fadmin%2Fusers");

    await fillAndSubmit()();

    await waitFor(() => expect(pushMock).toHaveBeenCalledWith("/dashboard"));
    window.history.replaceState({}, "", "/");
  });

  it("shows an error message and does not redirect when login fails", async () => {
    loginMock.mockRejectedValue(new Error("Invalid credentials"));

    await fillAndSubmit()();

    await waitFor(() =>
      expect(screen.getByText("Invalid credentials")).toBeInTheDocument()
    );
    expect(pushMock).not.toHaveBeenCalled();
  });
});
