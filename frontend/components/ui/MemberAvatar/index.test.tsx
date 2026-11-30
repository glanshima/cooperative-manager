import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { fetchMemberPhotoUrl } from "@/lib/api/members";

import MemberAvatar, { avatarMonogram } from "./index";

vi.mock("@/lib/api/members", () => ({
  fetchMemberPhotoUrl: vi.fn(),
}));

const fetchMock = vi.mocked(fetchMemberPhotoUrl);

beforeEach(() => {
  fetchMock.mockReset();
  fetchMock.mockResolvedValue(null);
});

describe("avatarMonogram", () => {
  it("takes the family name's first letter, Unicode-safe", () => {
    expect(avatarMonogram("Okafor", "Okafor, Adaeze")).toBe("O");
    expect(avatarMonogram("Иванова")).toBe("И");
    // A surrogate-pair initial must not split into halves.
    expect(avatarMonogram("😀Family")).toBe("😀");
  });

  it("falls back to the printed name and then to a question mark", () => {
    expect(avatarMonogram(null, "Bala")).toBe("B");
    expect(avatarMonogram("", "  ")).toBe("?");
    expect(avatarMonogram(undefined, null)).toBe("?");
  });
});

describe("MemberAvatar", () => {
  it("never fetches bytes when the record says there is no photo", () => {
    render(<MemberAvatar memberId="m1" hasPhoto={false} lastName="Okafor" name="Okafor, Adaeze" />);
    expect(screen.getByText("O")).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("shows the fetched photo when the record has one", async () => {
    fetchMock.mockResolvedValue("blob:photo-url");
    render(<MemberAvatar memberId="m1" hasPhoto name="Okafor, Adaeze" alt="Ada's photo" />);
    const img = await waitFor(() => screen.getByRole("img", { name: "Ada's photo" }));
    expect(img).toHaveAttribute("src", "blob:photo-url");
    expect(fetchMock).toHaveBeenCalledWith("m1");
  });

  it("falls back to the monogram when the bytes cannot be delivered", async () => {
    fetchMock.mockResolvedValue(null);
    render(<MemberAvatar memberId="m1" hasPhoto lastName="Okafor" name="Okafor, Adaeze" />);
    expect(await screen.findByText("O")).toBeInTheDocument();
    expect(screen.queryByRole("img")).not.toBeInTheDocument();
  });

  it("shows no member id or photo url in the accessible tree", async () => {
    fetchMock.mockResolvedValue("blob:photo-url");
    const { container } = render(<MemberAvatar memberId="m1" hasPhoto name="Okafor, Adaeze" />);
    await waitFor(() => expect(container.querySelector("img")).toBeInTheDocument());
    // Decorative by default: the written name beside it carries the label.
    expect(container.querySelector("img")).toHaveAttribute("aria-hidden", "true");
  });
});
