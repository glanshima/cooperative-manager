import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { LoanApplication } from "@/lib/api";
import type { DashboardPageModel } from "../hooks/useDashboardPage";

import ApplicationsSection from ".";

const base = {
  id: "app-1",
  member_id: "member-1",
  loan_type_id: "type-1",
  loan_type_name: "Capital Loan",
  requested_amount: "100000.00",
  requested_tenure_months: 12,
  status: "pending",
  payment_status: "verified",
  preferred_disbursement_date: "2026-12-15",
  fee_expires_on: "2026-12-31",
  can_reapply: false,
  was_restricted_at_submission: false,
} as unknown as LoanApplication;

function renderSection(items: LoanApplication[]) {
  const applications = {
    items,
    scheduleAction: null,
    scheduleDate: "",
    setScheduleDate: vi.fn(),
    scheduleError: null,
    scheduleSubmitting: false,
    startScheduleAction: vi.fn(),
    closeScheduleAction: vi.fn(),
    submitScheduleAction: vi.fn(),
    onResume: vi.fn(),
    onStartReapply: vi.fn(),
  } as unknown as DashboardPageModel["applications"];
  const rendered = render(<ApplicationsSection applications={applications} />);
  return { ...rendered, applications };
}

describe("ApplicationsSection", () => {
  it("offers date change, suspension and cancellation for an active verified application", async () => {
    const user = userEvent.setup();
    const { applications } = renderSection([base]);

    await user.click(screen.getByRole("button", { name: "Reschedule" }));
    expect(applications.startScheduleAction).toHaveBeenCalledWith({
      kind: "reschedule",
      application: base,
    });
    await user.click(screen.getByRole("button", { name: "Suspend" }));
    expect(applications.startScheduleAction).toHaveBeenCalledWith({
      kind: "suspend",
      application: base,
    });
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(applications.startScheduleAction).toHaveBeenCalledWith({
      kind: "cancel",
      application: base,
    });
    expect(screen.getByText("Fee valid through 2026-12-31.")).toBeInTheDocument();
  });

  it("does not offer suspension before the fee is verified", () => {
    renderSection([{ ...base, payment_status: "awaiting_verification", fee_expires_on: null }]);

    expect(screen.queryByRole("button", { name: "Suspend" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reschedule" })).toBeInTheDocument();
  });

  it("shows suspension details and allows a member to resume", async () => {
    const user = userEvent.setup();
    const suspended = {
      ...base,
      status: "suspended" as const,
      suspended_until: "2026-12-20",
      resume_status: "pending" as const,
    };
    const { applications } = renderSection([suspended]);

    expect(screen.getByText("Resumes on 2026-12-20.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Reschedule" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Resume now" }));
    expect(applications.onResume).toHaveBeenCalledWith("app-1");
  });

  it("allows reapplication after fee expiry and explains the forfeiture", async () => {
    const user = userEvent.setup();
    const expired = {
      ...base,
      status: "expired" as const,
      fee_expires_on: "2026-11-30",
      fee_forfeited_at: "2026-12-01T00:00:00Z",
      can_reapply: true,
    };
    const { applications } = renderSection([expired]);
    const row = screen.getByText("expired").closest("tr")!;
    expect(within(row).getByRole("button", { name: "Reapply" })).toBeInTheDocument();
    expect(screen.getByText("Fee forfeited; a new fee is required.")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Reapply" }));
    expect(applications.onStartReapply).toHaveBeenCalledWith(expired);
  });
});
