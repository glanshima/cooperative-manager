import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import LoginPage from "../../app/login/page";

// Mock the useRouter hook
vi.mock("next/navigation", () => ({
  useRouter: () => ({
    push: vi.fn(),
    replace: vi.fn(),
  }),
}));

vi.mock("@/components/auth/SessionProvider", () => ({
  useSession: () => ({ user: null, loading: false }),
}));

// Mock the login API
vi.mock("../../lib/api", () => ({
  login: vi.fn(),
}));

describe("LoginPage", () => {
  it("renders login form", () => {
    render(<LoginPage />);

    expect(screen.getByRole("heading", { name: "Welcome back" })).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: /psn or admin username/i })).toBeInTheDocument();
    expect(screen.getByLabelText("Password")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Log in" })).toBeInTheDocument();
  });

  it("shows password recovery when not signed in", () => {
    render(<LoginPage />);

    expect(screen.getByRole("link", { name: "Forgot password?" })).toBeInTheDocument();
  });

  it("carries the cooperative identity and platform credit", () => {
    render(<LoginPage />);

    expect(screen.getAllByText("MACT Cooperative")).toHaveLength(2);
    expect(screen.getByText("Koperra")).toBeInTheDocument();
  });
});
