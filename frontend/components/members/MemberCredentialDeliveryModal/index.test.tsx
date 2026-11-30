import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { MemberCredentialDelivery } from "@/lib/api";

import MemberCredentialDeliveryModal from ".";

const temporaryDelivery: MemberCredentialDelivery = {
  user_id: "user-1",
  member_id: "member-1",
  username: "MCT-0001",
  account_status: "pending",
  delivery_method: "temporary_password",
  delivery_status: "displayed",
  expires_at: "2026-12-01T12:00:00Z",
  temporary_password: "M1!GeneratedPassword",
  message: "Temporary password generated. Copy it now; it will not be shown again.",
};

describe("MemberCredentialDeliveryModal", () => {
  it("shows the generated password once and copies it", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText },
    });
    render(
      <MemberCredentialDeliveryModal
        memberName="Ada Obi"
        delivery={temporaryDelivery}
        onClose={vi.fn()}
      />
    );

    expect(screen.getByRole("dialog", { name: "Share this temporary password" })).toBeInTheDocument();
    expect(screen.getByText(/Ada Obi · MCT-0001/)).toBeInTheDocument();
    expect(screen.getByLabelText("Temporary password")).toHaveValue(temporaryDelivery.temporary_password);
    expect(screen.getByText(/shown only once/i)).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Copy password" }));

    expect(writeText).toHaveBeenCalledWith(temporaryDelivery.temporary_password);
    expect(screen.getByText("Password copied.")).toBeInTheDocument();
  });

  it("makes an email delivery failure explicit without a password fallback", () => {
    const delivery: MemberCredentialDelivery = {
      ...temporaryDelivery,
      delivery_method: "email",
      delivery_status: "failed",
      temporary_password: null,
      message: "The login remains pending because the setup email could not be delivered.",
    };
    render(
      <MemberCredentialDeliveryModal memberName="Ada Obi" delivery={delivery} onClose={vi.fn()} />
    );

    expect(screen.getByRole("alert")).toHaveTextContent("remains pending");
    expect(screen.queryByLabelText("Temporary password")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Copy password" })).not.toBeInTheDocument();
    expect(screen.getByText(/issue a replacement credential/i)).toBeInTheDocument();
  });
});
