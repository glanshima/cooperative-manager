import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { DashboardPageModel } from "../hooks/useDashboardPage";
import { BALANCE_MASK } from "../BalanceVisibility";
import DashboardView from ".";

// The contribution card fetches its own data; this suite is about the header.
vi.mock("../ContributionCard", () => ({ default: () => null }));
// Same for the email preference card.
vi.mock("../NotificationPreferences", () => ({ default: () => null }));
// The bell polls its own endpoint and has its own suite.
vi.mock("@/components/notifications/NotificationBell", () => ({ default: () => null }));

// The shell marks the nav item for the current route; jsdom mounts no router.
const { pathnameMock } = vi.hoisted(() => ({ pathnameMock: vi.fn(() => "/dashboard") }));
vi.mock("next/navigation", () => ({
  usePathname: pathnameMock,
  useRouter: () => ({ push: vi.fn() }),
}));
vi.mock("next/link", () => ({
  default: ({ href, children }: { href: string; children: ReactNode }) => (
    <a href={href}>{children}</a>
  ),
}));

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

describe("DashboardView quick actions", () => {
  it("links the loan actions to the loans page", () => {
    render(<DashboardView model={makeModel({ loansEnabled: true })} />);

    expect(screen.getByRole("link", { name: /Apply for a loan/ })).toHaveAttribute(
      "href",
      "/dashboard/loans"
    );
    expect(screen.getByRole("link", { name: /Make a repayment/ })).toHaveAttribute(
      "href",
      "/dashboard/loans"
    );
    expect(screen.getByRole("link", { name: /Savings request/ })).toHaveAttribute(
      "href",
      "/dashboard/savings"
    );
  });

  it("hides the loan actions when the loans module is off", () => {
    render(<DashboardView model={makeModel()} />);

    expect(screen.queryByRole("link", { name: /Apply for a loan/ })).not.toBeInTheDocument();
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

  const hide = (label: string) =>
    screen.getAllByRole("button", { name: `Hide ${label} balance` })[0];
  const show = (label: string) =>
    screen.getAllByRole("button", { name: `Show ${label} balance` })[0];

  it("hides every savings figure when savings are hidden", async () => {
    const user = userEvent.setup();
    renderRich();

    expect(screen.getAllByText("₦16,000.00").length).toBeGreaterThan(0);

    await user.click(hide("savings"));

    // No digit of the savings balance survives anywhere in the DOM.
    expect(screen.queryByText(/16,000/)).not.toBeInTheDocument();
    // The stat card and the My finances row both mask.
    expect(screen.getAllByText(BALANCE_MASK).length).toBeGreaterThanOrEqual(2);

    // Loans and deductions keep their figures.
    expect(screen.getAllByText("₦2,700.00").length).toBeGreaterThan(0);
    expect(screen.getAllByText("₦5,000.00").length).toBeGreaterThan(0);
  });

  it("restores every figure when the eye is pressed again", async () => {
    const user = userEvent.setup();
    renderRich();

    await user.click(hide("savings"));
    await user.click(show("savings"));

    expect(screen.getAllByText("₦16,000.00").length).toBeGreaterThan(0);
    expect(hide("savings")).toHaveAttribute("aria-pressed", "true");
  });

  it("hides loan figures without touching savings or deductions", async () => {
    const user = userEvent.setup();
    renderRich();

    await user.click(hide("loans"));

    expect(screen.queryByText(/2,700/)).not.toBeInTheDocument();
    expect(screen.getAllByText("₦16,000.00").length).toBeGreaterThan(0);
    expect(screen.getAllByText("₦5,000.00").length).toBeGreaterThan(0);
  });
});
