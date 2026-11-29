import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { LoanApplication } from "@/lib/api";
import type { DashboardPageModel } from "../hooks/useDashboardPage";

import ApplicationScheduleDialog from "./ApplicationScheduleDialog";

const application = {
  id: "app-1",
  status: "pending",
  payment_status: "verified",
  preferred_disbursement_date: "2026-12-15",
  fee_expires_on: "2026-12-31",
} as unknown as LoanApplication;

function renderDialog(
  kind: "reschedule" | "suspend" | "cancel",
  overrides: Partial<DashboardPageModel["applications"]> = {}
) {
  const dialog = {
    scheduleAction: { kind, application },
    scheduleDate: kind === "reschedule" ? "2027-01-10" : "2026-12-20",
    setScheduleDate: vi.fn(),
    scheduleError: null,
    scheduleSubmitting: false,
    closeScheduleAction: vi.fn(),
    submitScheduleAction: vi.fn(),
    ...overrides,
  } as unknown as DashboardPageModel["applications"];
  const rendered = render(<ApplicationScheduleDialog dialog={dialog} />);
  return { ...rendered, dialog };
}

describe("ApplicationScheduleDialog", () => {
  it("warns that cancellation forfeits, does not refund and cannot reuse a verified fee", async () => {
    const user = userEvent.setup();
    const { dialog } = renderDialog("cancel");

    expect(screen.getByRole("dialog", { name: "Cancel loan application?" })).toBeInTheDocument();
    expect(screen.getByText("Your verified loan fee will be forfeited.")).toBeInTheDocument();
    expect(screen.getByText(/will not be refunded and cannot be reused/)).toBeInTheDocument();
    expect(screen.getByText(/choose Reschedule instead/)).toBeInTheDocument();
    expect(dialog.submitScheduleAction).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "Keep application" }));
    expect(dialog.closeScheduleAction).toHaveBeenCalled();
    expect(dialog.submitScheduleAction).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "Cancel application" }));
    expect(dialog.submitScheduleAction).toHaveBeenCalledOnce();
  });

  it("limits suspension to a future date within the fee year", async () => {
    const user = userEvent.setup();
    const { dialog } = renderDialog("suspend");
    const input = screen.getByLabelText("Resume application on");

    expect(input).toHaveAttribute("type", "date");
    expect(input).toHaveAttribute("max", "2026-12-31");
    expect(input).toHaveValue("2026-12-20");
    expect(screen.getByText(/After that date the unused fee is forfeited/)).toBeInTheDocument();

    await user.clear(input);
    await user.type(input, "2026-12-25");
    expect(dialog.setScheduleDate).toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Suspend application" }));
    expect(dialog.submitScheduleAction).toHaveBeenCalledOnce();
  });

  it("keeps date changes outside the suspension deadline policy", () => {
    renderDialog("reschedule");

    expect(screen.getByLabelText("New preferred disbursement date")).not.toHaveAttribute("max");
    expect(screen.getByText(/fee deadline stay unchanged/)).toBeInTheDocument();
  });

  it("shows server errors inside the dialog", () => {
    renderDialog("suspend", { scheduleError: "The resume date is outside the fee year." });

    expect(screen.getByRole("alert")).toHaveTextContent("The resume date is outside the fee year.");
  });
});
