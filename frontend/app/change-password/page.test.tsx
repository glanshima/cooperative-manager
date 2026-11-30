import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { changePassword, verifySetupToken } from "@/lib/api";
import type { CurrentUser } from "@/lib/api";

const navigation = vi.hoisted(() => ({ token: "setup-token", push: vi.fn() }));
const authState = vi.hoisted(() => ({
  user: null as CurrentUser | null,
  loading: false,
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: navigation.push, replace: vi.fn() }),
  useSearchParams: () => new URLSearchParams(navigation.token ? `token=${navigation.token}` : ""),
}));

vi.mock("@/lib/useAuth", () => ({
  useAuth: () => authState,
}));

vi.mock("@/lib/api", () => ({
  verifySetupToken: vi.fn(),
  changePassword: vi.fn(),
}));

import ChangePasswordPage from "./page";

const verifyTokenMock = vi.mocked(verifySetupToken);
const changePasswordMock = vi.mocked(changePassword);

beforeEach(() => {
  vi.clearAllMocks();
  navigation.token = "setup-token";
  authState.user = null;
  authState.loading = false;
  verifyTokenMock.mockResolvedValue({ valid: true });
  changePasswordMock.mockResolvedValue({} as CurrentUser);
});

describe("ChangePasswordPage", () => {
  it("activates an account from a setup link without requiring a current password", async () => {
    render(<ChangePasswordPage />);

    const newPassword = await screen.findByLabelText("New password (min. 8 characters)");
    expect(screen.queryByLabelText(/current/i)).not.toBeInTheDocument();
    expect(verifyTokenMock).toHaveBeenCalledWith("setup-token");

    await userEvent.type(newPassword, "ChosenPassword123!");
    await userEvent.type(screen.getByLabelText("Confirm new password"), "ChosenPassword123!");
    await userEvent.click(screen.getByRole("button", { name: "Set password and activate login" }));

    expect(changePasswordMock).toHaveBeenCalledWith(null, "ChosenPassword123!", "setup-token");
    expect(await screen.findByText("Your login is active")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Go to login" })).toHaveAttribute("href", "/login");
  });

  it("does not show a password form for an invalid setup link", async () => {
    verifyTokenMock.mockRejectedValue(new Error("This account setup link has expired."));
    render(<ChangePasswordPage />);

    expect(await screen.findByRole("alert")).toHaveTextContent("has expired");
    expect(screen.queryByLabelText("New password (min. 8 characters)")).not.toBeInTheDocument();
    expect(screen.getByText(/ask a cooperative officer/i)).toBeInTheDocument();
  });

  it("keeps the current-password requirement for a signed-in forced change", async () => {
    navigation.token = "";
    authState.user = {
      id: "user-1",
      username: "MCT-0001",
      role: "member",
      must_change_password: true,
      is_active: false,
      account_status: "pending",
      is_super_admin: false,
      permissions: [],
      created_at: "2026-11-30T00:00:00Z",
    };
    render(<ChangePasswordPage />);

    await userEvent.type(screen.getByLabelText("Current (temporary) password"), "TempPassword123!");
    await userEvent.type(screen.getByLabelText("New password (min. 8 characters)"), "ChosenPassword123!");
    await userEvent.type(screen.getByLabelText("Confirm new password"), "ChosenPassword123!");
    await userEvent.click(screen.getByRole("button", { name: "Change password" }));

    expect(changePasswordMock).toHaveBeenCalledWith("TempPassword123!", "ChosenPassword123!", undefined);
    expect(navigation.push).toHaveBeenCalledWith("/dashboard");
  });
});
