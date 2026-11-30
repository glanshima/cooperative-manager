import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { DashboardPageModel } from "../hooks/useDashboardPage";
import DashboardView from ".";

// The contribution card fetches its own data; this suite is about the header.
vi.mock("../ContributionCard", () => ({ default: () => null }));
// Same for the email preference card.
vi.mock("../NotificationPreferences", () => ({ default: () => null }));
// The bell polls its own endpoint and has its own suite.
vi.mock("@/components/notifications/NotificationBell", () => ({ default: () => null }));

// The shell asks the media query which chrome to show, so jsdom needs
// matchMedia. Desktop is the default.
function stubMatchMedia(matches: boolean) {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches,
    media: query,
    onchange: null,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    addListener: vi.fn(),
    removeListener: vi.fn(),
    dispatchEvent: vi.fn(),
  }));
}

function makeModel(overrides: Record<string, unknown> = {}): DashboardPageModel {
  return {
    auth: {
      user: {
        id: "user-1",
        username: "MCT-0001",
        role: "member",
        must_change_password: false,
        is_active: true,
        account_status: "active",
        is_super_admin: false,
        permissions: [],
        created_at: "2026-11-01T00:00:00Z",
      },
      logout: vi.fn(),
    },
    loading: false,
    member: {
      id: "member-1",
      psn: "MCT-0001",
      name: "Obi, Ada Ngozi",
      status: "financial",
      monthly_contribution_amount: "5000.00",
      loan_restricted: false,
    },
    settings: null,
    loansEnabled: false,
    deductionsEnabled: false,
    summary: {
      savings: null,
      deductions: null,
      loanBalance: null,
      notifications: null,
      activity: [],
    },
    feedback: { error: null, success: null },
    apply: { showForm: false, open: vi.fn(), close: vi.fn() },
    ...overrides,
  } as unknown as DashboardPageModel;
}

beforeEach(() => {
  stubMatchMedia(false);
  // The balance-visibility provider rehydrates from the session store.
  window.sessionStorage.clear();
});

describe("DashboardView header", () => {
  it("abbreviates other names in the greeting but prints the full name above log out", () => {
    render(<DashboardView model={makeModel()} />);

    expect(screen.getByRole("heading", { name: "Welcome, Obi, Ada N." })).toBeInTheDocument();
    expect(screen.getByText("Obi, Ada Ngozi")).toBeInTheDocument();
    expect(screen.getByText("PSN 0001")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Log out" })).toBeInTheDocument();
    expect(screen.getByText("MACT Cooperative")).toBeInTheDocument();
    expect(screen.getByText("Koperra")).toBeInTheDocument();
  });

  it("falls back to the plain heading until the member record loads", () => {
    render(<DashboardView model={makeModel({ member: null })} />);

    expect(screen.getByRole("heading", { name: "My Dashboard" })).toBeInTheDocument();
  });
});

describe("DashboardView loan application entry points", () => {
  it("uses the same explicit opener from Quick Actions and the Loans section", async () => {
    const user = userEvent.setup();
    const open = vi.fn();
    render(
      <DashboardView
        model={makeModel({
          loansEnabled: true,
          applications: { items: [] },
          loans: { items: [] },
          apply: { showForm: false, open, close: vi.fn() },
        })}
      />
    );

    await user.click(screen.getByRole("link", { name: "Apply for a loan" }));
    await user.click(screen.getByRole("button", { name: "Apply for a loan" }));

    expect(open).toHaveBeenCalledTimes(2);
  });
});

describe("DashboardView summary", () => {
  it("shows the server's savings, loan and deduction figures", () => {
    render(
      <DashboardView
        model={makeModel({
          loansEnabled: true,
          deductionsEnabled: true,
          applications: { items: [] },
          loans: { items: [] },
          apply: { showForm: false, open: vi.fn(), close: vi.fn() },
          summary: {
            savings: { member_id: "member-1", savings_balance: "16000.00", months_contributed: 3 },
            loanBalance: {
              member_id: "member-1",
              active_loan_count: 1,
              total_outstanding_balance: "2700.00",
              conflicted: false,
            },
            deductions: {
              month: "2026-11-01",
              status: "confirmed",
              contribution: "5000.00",
              loan_repayment: "0.00",
              other: "0.00",
              total: "5000.00",
            },
            notifications: null,
            activity: [],
          },
        })}
      />
    );

    // The savings figure appears in the stat card and again in the overview.
    expect(screen.getAllByText("₦16,000.00").length).toBeGreaterThan(0);
    expect(screen.getByText("Across 3 confirmed months")).toBeInTheDocument();
    expect(screen.getByText("1 active loan")).toBeInTheDocument();
    expect(screen.getByText("Confirmed")).toBeInTheDocument();
    expect(screen.getByText(/November 2026/)).toBeInTheDocument();
  });

  it("says a disabled module is disabled instead of showing zero", () => {
    render(<DashboardView model={makeModel()} />);

    expect(screen.getByText("Loans are disabled")).toBeInTheDocument();
    expect(screen.getByText("Deductions are disabled")).toBeInTheDocument();
  });
});

const richSummary = {
  savings: { member_id: "member-1", savings_balance: "16000.00", months_contributed: 3 },
  loanBalance: {
    member_id: "member-1",
    active_loan_count: 1,
    total_outstanding_balance: "2700.00",
    conflicted: false,
  },
  deductions: {
    month: "2026-11-01",
    status: "confirmed",
    contribution: "5000.00",
    loan_repayment: "0.00",
    other: "0.00",
    total: "5000.00",
  },
  notifications: null,
  activity: [],
};

describe("DashboardView balance visibility", () => {
  function renderRich() {
    return render(
      <DashboardView
        model={makeModel({
          loansEnabled: true,
          deductionsEnabled: true,
          applications: { items: [] },
          loans: { items: [] },
          apply: { showForm: false, open: vi.fn(), close: vi.fn() },
          summary: richSummary,
        })}
      />
    );
  }

  it("hides every savings figure and the derived comparison when savings are hidden", async () => {
    const user = userEvent.setup();
    renderRich();

    expect(screen.getAllByText("₦16,000.00").length).toBeGreaterThan(0);
    expect(screen.getByText("Savings cover your loan balance")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Savings balances" }));

    // No digit of the savings balance survives anywhere in the DOM.
    expect(screen.queryByText(/16,000/)).not.toBeInTheDocument();
    // The membership card row and the overview row both mask.
    const membershipRow = screen.getByText("Monthly savings").closest("div");
    expect(membershipRow?.querySelector("dd")).toHaveTextContent("••••••");
    const overview = screen
      .getByRole("heading", { name: "Account overview" })
      .closest("section");
    expect(overview?.textContent).toContain("••••••");
    expect(overview?.querySelector("[style*='width']")).toBeNull();
    expect(screen.queryByText("Savings cover your loan balance")).not.toBeInTheDocument();
    // The "to savings" breakdown on the deduction card disappears too.
    expect(screen.queryByText(/to savings/)).not.toBeInTheDocument();

    // Loans and deductions keep their figures.
    expect(screen.getAllByText("₦2,700.00").length).toBeGreaterThan(0);
    expect(screen.getAllByText("₦5,000.00").length).toBeGreaterThan(0);
  });

  it("restores every figure when the toggle is pressed again", async () => {
    const user = userEvent.setup();
    renderRich();
    const toggle = screen.getByRole("button", { name: "Savings balances" });

    await user.click(toggle);
    await user.click(toggle);

    expect(screen.getAllByText("₦16,000.00").length).toBeGreaterThan(0);
    expect(toggle).toHaveAttribute("aria-pressed", "true");
  });

  it("hides loan figures without touching savings or deductions", async () => {
    const user = userEvent.setup();
    renderRich();

    await user.click(screen.getByRole("button", { name: "Loans balances" }));

    expect(screen.queryByText(/2,700/)).not.toBeInTheDocument();
    expect(screen.getAllByText("₦16,000.00").length).toBeGreaterThan(0);
    expect(screen.getByText(/₦5,000.00 to savings/)).toBeInTheDocument();
    // The comparison bars need both sides, so they go when loans go.
    const overview = screen
      .getByRole("heading", { name: "Account overview" })
      .closest("section");
    expect(overview?.querySelector("[style*='width']")).toBeNull();
  });
});
