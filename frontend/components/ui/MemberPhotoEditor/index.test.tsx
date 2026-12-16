import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  deleteMemberPhoto,
  fetchMemberPhotoUrl,
  uploadMemberPhoto,
  uploadMyPhoto,
} from "@/lib/api/members";
import type { Member } from "@/lib/api/members";

import MemberPhotoEditor from "./index";

vi.mock("@/lib/api/members", () => ({
  fetchMemberPhotoUrl: vi.fn(),
  uploadMyPhoto: vi.fn(),
  uploadMemberPhoto: vi.fn(),
  deleteMemberPhoto: vi.fn(),
}));

const baseMember = {
  id: "m1",
  name: "Okafor, Adaeze",
  last_name: "Okafor",
  has_photo: false,
} as unknown as Member;

function pickFile(file: File) {
  fireEvent.change(screen.getByLabelText("Choose a profile photo"), {
    target: { files: [file] },
  });
}

beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(fetchMemberPhotoUrl).mockResolvedValue(null);
});

describe("MemberPhotoEditor", () => {
  it("saves a chosen image on the self scope and reports the updated record", async () => {
    const updated = { ...baseMember, has_photo: true };
    vi.mocked(uploadMyPhoto).mockResolvedValue(updated);
    const onUpdated = vi.fn();
    render(<MemberPhotoEditor member={baseMember} scope="self" onUpdated={onUpdated} />);

    expect(screen.getByText("No profile photo")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Upload photo" })).toBeDisabled();

    pickFile(new File([new Uint8Array([1, 2, 3])], "me.png", { type: "image/png" }));
    const save = await screen.findByRole("button", { name: "Upload photo" });
    expect(save).toBeEnabled();
    fireEvent.click(save);

    await waitFor(() => expect(uploadMyPhoto).toHaveBeenCalledTimes(1));
    const [contentType, base64] = vi.mocked(uploadMyPhoto).mock.calls[0];
    expect(contentType).toBe("image/png");
    expect(typeof base64).toBe("string");
    expect(onUpdated).toHaveBeenCalledWith(updated);
    expect(await screen.findByText("Profile photo updated.")).toBeInTheDocument();
  });

  it("refuses a file type the backend would reject and uploads nothing", async () => {
    render(<MemberPhotoEditor member={baseMember} scope="self" />);
    pickFile(new File([new TextEncoder().encode("not an image")], "note.txt", { type: "text/plain" }));
    expect(await screen.findByText("Choose a PNG, JPEG or WebP image.")).toBeInTheDocument();
    expect(uploadMyPhoto).not.toHaveBeenCalled();
  });

  it("confirms photo removal for the admin scope", async () => {
    vi.mocked(deleteMemberPhoto).mockResolvedValue({ ...baseMember, has_photo: false });
    const onUpdated = vi.fn();
    render(
      <MemberPhotoEditor member={{ ...baseMember, has_photo: true }} scope="admin" onUpdated={onUpdated} />
    );
    fireEvent.click(screen.getByRole("button", { name: "Remove photo" }));
    expect(deleteMemberPhoto).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Confirm removal" }));
    await waitFor(() => expect(deleteMemberPhoto).toHaveBeenCalledTimes(1));
    expect(onUpdated).toHaveBeenCalledWith(expect.objectContaining({ has_photo: false }));
    expect(await screen.findByText(/Profile photo removed/)).toBeInTheDocument();
  });

  it("shows the one-time notice and hides self-service controls after upload is used", () => {
    render(
      <MemberPhotoEditor
        member={{ ...baseMember, has_photo: true, self_photo_upload_used: true }}
        scope="self"
      />
    );

    expect(screen.getByText(/one-time photo upload has been used/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Choose file…" })).not.toBeInTheDocument();
  });

  it("targets the member on the admin scope", async () => {
    vi.mocked(uploadMemberPhoto).mockResolvedValue({ ...baseMember, has_photo: true });
    render(<MemberPhotoEditor member={baseMember} scope="admin" />);
    pickFile(new File([new Uint8Array([4, 5, 6])], "kin.jpg", { type: "image/jpeg" }));
    fireEvent.click(await screen.findByRole("button", { name: "Upload photo" }));
    await waitFor(() => expect(uploadMemberPhoto).toHaveBeenCalledTimes(1));
    expect(vi.mocked(uploadMemberPhoto).mock.calls[0][0]).toBe("m1");
  });

  it("surfaces the server's refusal (e.g. a conflict-of-interest 409)", async () => {
    vi.mocked(uploadMemberPhoto).mockRejectedValue(
      Object.assign(new Error("This record conflicts with you."), { name: "ApiError" })
    );
    render(<MemberPhotoEditor member={baseMember} scope="admin" />);
    pickFile(new File([new Uint8Array([7])], "x.png", { type: "image/png" }));
    fireEvent.click(await screen.findByRole("button", { name: "Upload photo" }));
    expect(await screen.findByText("This record conflicts with you.")).toBeInTheDocument();
  });
});
