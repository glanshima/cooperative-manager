import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it } from "vitest";

import {
  BALANCE_MASK,
  BalanceVisibilityProvider,
  moneyText,
  useBalanceVisibility,
  VisibilityEye,
} from "./index";

const STORAGE_KEY = "mact_balance_visibility";

function Probe() {
  const { visible } = useBalanceVisibility();
  return (
    <div>
      <span data-testid="savings">{moneyText(visible.savings, "16000.00")}</span>
      <span data-testid="loans">{moneyText(visible.loans, "2700.00")}</span>
      <span data-testid="deductions">{moneyText(visible.deductions, "5000.00")}</span>
      <VisibilityEye category="savings" label="savings" />
      <VisibilityEye category="loans" label="loans" />
      <VisibilityEye category="deductions" label="deductions" />
    </div>
  );
}

afterEach(() => {
  window.sessionStorage.clear();
});

describe("BalanceVisibility controls", () => {
  it("defaults every category to visible with pressed toggle state", () => {
    render(
      <BalanceVisibilityProvider>
        <Probe />
      </BalanceVisibilityProvider>
    );

    expect(screen.getByRole("button", { name: "Hide savings balance" })).toHaveAttribute(
      "aria-pressed",
      "true"
    );
    expect(screen.getByRole("button", { name: "Hide loans balance" })).toHaveAttribute(
      "aria-pressed",
      "true"
    );
    expect(screen.getByTestId("savings")).toHaveTextContent("₦16,000.00");
  });

  it("hides one category without touching the others", async () => {
    const user = userEvent.setup();
    render(
      <BalanceVisibilityProvider>
        <Probe />
      </BalanceVisibilityProvider>
    );

    await user.click(screen.getByRole("button", { name: "Hide savings balance" }));

    expect(screen.getByTestId("savings")).toHaveTextContent(BALANCE_MASK);
    expect(screen.getByTestId("loans")).toHaveTextContent("₦2,700.00");
    expect(screen.getByTestId("deductions")).toHaveTextContent("₦5,000.00");
    expect(screen.getByRole("button", { name: "Show savings balance" })).toHaveAttribute(
      "aria-pressed",
      "false"
    );
    expect(screen.getByRole("button", { name: "Hide loans balance" })).toHaveAttribute(
      "aria-pressed",
      "true"
    );
  });

  it("stores only booleans in the session store and rehydrates a remount", async () => {
    const user = userEvent.setup();
    const view = render(
      <BalanceVisibilityProvider>
        <Probe />
      </BalanceVisibilityProvider>
    );

    await user.click(screen.getByRole("button", { name: "Hide deductions balance" }));
    const stored = window.sessionStorage.getItem(STORAGE_KEY);
    expect(JSON.parse(stored!)).toStrictEqual({
      savings: true,
      loans: true,
      deductions: false,
    });
    expect(stored).not.toMatch(/\d{3,}/);

    view.unmount();
    render(
      <BalanceVisibilityProvider>
        <Probe />
      </BalanceVisibilityProvider>
    );

    expect(screen.getByTestId("deductions")).toHaveTextContent(BALANCE_MASK);
    expect(screen.getByTestId("savings")).toHaveTextContent("₦16,000.00");
  });

  it("operates from the keyboard", async () => {
    const user = userEvent.setup();
    render(
      <BalanceVisibilityProvider>
        <Probe />
      </BalanceVisibilityProvider>
    );

    screen.getByRole("button", { name: "Hide loans balance" }).focus();
    await user.keyboard("{Enter}");

    expect(screen.getByTestId("loans")).toHaveTextContent(BALANCE_MASK);
  });
});
