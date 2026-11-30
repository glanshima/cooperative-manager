import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  createMember,
  createMemberLogin,
  deleteMember,
  getMemberFilterOptions,
  getSettings,
  listMembers,
  resetMemberPassword,
  updateMember,
  updateMemberLoginStatus,
  withdrawMember,
} from "@/lib/api";
import type { Member, MemberCredentialDelivery, MemberListResult, MemberWithdrawal } from "@/lib/api";
import {
  approveContributionChangeRequest,
  listContributionChangeRequests,
  rejectContributionChangeRequest,
} from "@/lib/api/contributions";
import type { ContributionChangeRequest } from "@/lib/api/contributions";

import { useMembersPage } from "./useMembersPage";

vi.mock("@/lib/api", () => ({
  // members/utils.ts's describeError() tests `e instanceof ApiError`, so
  // the module mock has to expose the class even though nothing here
  // throws one.
  ApiError: class ApiError extends Error {},
  listMembers: vi.fn(),
  getMemberFilterOptions: vi.fn(),
  createMember: vi.fn(),
  updateMember: vi.fn(),
  deleteMember: vi.fn(),
  createMemberLogin: vi.fn(),
  resetMemberPassword: vi.fn(),
  updateMemberLoginStatus: vi.fn(),
  withdrawMember: vi.fn(),
  getSettings: vi.fn(),
}));

vi.mock("@/lib/api/contributions", () => ({
  listContributionChangeRequests: vi.fn(),
  approveContributionChangeRequest: vi.fn(),
  rejectContributionChangeRequest: vi.fn(),
}));

const listMock = vi.mocked(listMembers);
const filterMock = vi.mocked(getMemberFilterOptions);
const withdrawMock = vi.mocked(withdrawMember);
const updateMock = vi.mocked(updateMember);
const createMock = vi.mocked(createMember);
const deleteMock = vi.mocked(deleteMember);
const createLoginMock = vi.mocked(createMemberLogin);
const resetPasswordMock = vi.mocked(resetMemberPassword);
const loginStatusMock = vi.mocked(updateMemberLoginStatus);
const contribListMock = vi.mocked(listContributionChangeRequests);
const contribApproveMock = vi.mocked(approveContributionChangeRequest);
const contribRejectMock = vi.mocked(rejectContributionChangeRequest);
const settingsMock = vi.mocked(getSettings);

const logout = vi.fn();

// The cooperative's policy row; the nested beforeEach blocks below clear
// call history, not this implementation, so every test starts with it.
beforeEach(() => {
  settingsMock.mockResolvedValue({
    minimum_monthly_contribution: "5000.00",
    default_monthly_contribution: "5000.00",
  } as Awaited<ReturnType<typeof getSettings>>);
});

const activeMember = {
  id: "member-1",
  psn: "MCT-0001",
  name: "Ada Obi",
  status: "financial",
  loan_restricted: false,
  membership_exit_date: null,
  login_account_status: "active",
} as unknown as Member;

const temporaryDelivery: MemberCredentialDelivery = {
  user_id: "user-1",
  member_id: "member-1",
  username: "MCT-0001",
  account_status: "pending",
  delivery_method: "temporary_password",
  delivery_status: "displayed",
  expires_at: "2026-12-01T12:00:00Z",
  temporary_password: "M1!GeneratedPassword",
  message: "Temporary password generated. Copy it now.",
};

const exitedMember = {
  ...activeMember,
  id: "member-2",
  psn: "MCT-0002",
  name: "Bee Kule",
  status: "non_financial",
  membership_exit_date: "2026-09-30",
} as unknown as Member;

const legacyNameMember = {
  ...activeMember,
  id: "member-4",
  psn: "MCT-0004",
  name: "Ada Ngozi Obiora",
} as unknown as Member;

const partedNameMember = {
  ...activeMember,
  id: "member-5",
  psn: "MCT-0005",
  name: "Okafor, Adaeze Ngozi Chika",
  first_name: "Adaeze",
  last_name: "Okafor",
  other_names: "Ngozi Chika",
} as unknown as Member;

const withdrawal = {
  member: { ...activeMember, status: "non_financial" },
  savings_balance: "6000.00",
  active_loan_count: 1,
  active_loan_outstanding: "7000.00",
  payroll_recovery_still_due: "1000.00",
} as unknown as MemberWithdrawal;

async function renderLoadedHook() {
  const rendered = renderHook(() => useMembersPage(false, logout));
  await waitFor(() => expect(rendered.result.current.table.loading).toBe(false));
  return rendered;
}

describe("useMembersPage membership exit", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    listMock.mockResolvedValue({
      items: [activeMember, exitedMember],
      total: 2,
      skip: 0,
      limit: 25,
    } as MemberListResult);
    filterMock.mockResolvedValue({ banks: [], departments: [] });
    contribListMock.mockResolvedValue([]);
  });

  it("records the exit and reports what payroll still has to recover", async () => {
    withdrawMock.mockResolvedValue(withdrawal);
    const promptMock = vi.spyOn(window, "prompt").mockReturnValue("Member applied to withdraw");
    const rendered = await renderLoadedHook();

    await act(async () => {
      await rendered.result.current.table.onWithdraw(activeMember);
    });

    expect(withdrawMock).toHaveBeenCalledWith("member-1", "Member applied to withdraw");
    expect(rendered.result.current.feedback.error).toBeNull();
    expect(rendered.result.current.feedback.success).toContain("1000.00");
    expect(rendered.result.current.feedback.success).toContain("exited");
    promptMock.mockRestore();
  });

  it("sends nothing when the officer dismisses the prompt", async () => {
    vi.spyOn(window, "prompt").mockReturnValue(null);
    const rendered = await renderLoadedHook();

    await act(async () => {
      await rendered.result.current.table.onWithdraw(activeMember);
    });

    expect(withdrawMock).not.toHaveBeenCalled();
    expect(rendered.result.current.feedback.success).toBeNull();
  });

  it("surfaces a refusal from the backend", async () => {
    withdrawMock.mockRejectedValue(new Error("You cannot record this member's exit"));
    vi.spyOn(window, "prompt").mockReturnValue("Reason");
    const rendered = await renderLoadedHook();

    await act(async () => {
      await rendered.result.current.table.onWithdraw(activeMember);
    });

    expect(rendered.result.current.feedback.error).toContain("cannot record");
    expect(rendered.result.current.feedback.success).toBeNull();
  });
});

const pendingRequest = {
  id: "req-1",
  member_id: "member-1",
  member_name: "Ada Obi",
  member_psn: "MCT-0001",
  current_amount: "5000.00",
  requested_amount: "8000.00",
  reason: "Salary increase",
  status: "pending",
  effective_from: null,
  requested_by_user_id: "user-9",
  reviewed_by_user_id: null,
  reviewed_at: null,
  review_reason: null,
  created_at: "2026-11-01T00:00:00Z",
  updated_at: "2026-11-01T00:00:00Z",
  conflicted: false,
} as ContributionChangeRequest;

const contributingMember = {
  ...activeMember,
  id: "member-3",
  monthly_contribution_amount: "5000.00",
} as unknown as Member;

describe("useMembersPage contributions", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    listMock.mockResolvedValue({
      items: [activeMember, exitedMember],
      total: 2,
      skip: 0,
      limit: 25,
    } as MemberListResult);
    filterMock.mockResolvedValue({ banks: [], departments: [] });
    contribListMock.mockResolvedValue([]);
    updateMock.mockResolvedValue(activeMember);
  });

  it("loads the officer review queue on mount", async () => {
    contribListMock.mockResolvedValue([pendingRequest]);
    const rendered = await renderLoadedHook();

    await waitFor(() => expect(rendered.result.current.contributions.available).toBe(true));
    expect(contribListMock).toHaveBeenCalled();
    expect(rendered.result.current.contributions.requests).toHaveLength(1);
  });

  it("hides the panel when the queue is refused (officer lacks savings.view)", async () => {
    contribListMock.mockRejectedValue(new Error("Request failed with status 403"));
    const rendered = await renderLoadedHook();

    await waitFor(() => expect(rendered.result.current.table.loading).toBe(false));
    expect(rendered.result.current.contributions.available).toBe(false);
  });

  it("approves a pending request and reports success", async () => {
    contribListMock.mockResolvedValue([pendingRequest]);
    contribApproveMock.mockResolvedValue({ ...pendingRequest, status: "approved" });
    const rendered = await renderLoadedHook();
    await waitFor(() => expect(rendered.result.current.contributions.available).toBe(true));

    await act(async () => {
      await rendered.result.current.contributions.approve("req-1", "Looks reasonable");
    });

    expect(contribApproveMock).toHaveBeenCalledWith("req-1", { reason: "Looks reasonable" });
    expect(rendered.result.current.feedback.success).toContain("approved");
    expect(rendered.result.current.feedback.error).toBeNull();
  });

  it("rejects a pending request with the reason supplied", async () => {
    contribListMock.mockResolvedValue([pendingRequest]);
    contribRejectMock.mockResolvedValue({ ...pendingRequest, status: "rejected" });
    const rendered = await renderLoadedHook();
    await waitFor(() => expect(rendered.result.current.contributions.available).toBe(true));

    await act(async () => {
      await rendered.result.current.contributions.reject("req-1", "Above the agreed cap");
    });

    expect(contribRejectMock).toHaveBeenCalledWith("req-1", { reason: "Above the agreed cap" });
    expect(rendered.result.current.feedback.success).toContain("rejected");
  });

  it("omits the contribution on edits once it is already on file", async () => {
    const rendered = await renderLoadedHook();

    act(() => rendered.result.current.form.startEdit(contributingMember));
    expect(rendered.result.current.form.contributionLocked).toBe(true);

    await act(async () => {
      await rendered.result.current.form.submit({ preventDefault: () => {} } as any);
    });

    expect(updateMock).toHaveBeenCalledTimes(1);
    expect(updateMock.mock.calls[0][0]).toBe("member-3");
    expect(updateMock.mock.calls[0][1]).not.toHaveProperty("monthly_contribution_amount");
  });

  it("bootstraps a contribution for a member who has none yet", async () => {
    const rendered = await renderLoadedHook();

    act(() => rendered.result.current.form.startEdit(activeMember));
    expect(rendered.result.current.form.contributionLocked).toBe(false);
    act(() => rendered.result.current.form.setField("monthly_contribution_amount", 6000));

    await act(async () => {
      await rendered.result.current.form.submit({ preventDefault: () => {} } as any);
    });

    expect(updateMock).toHaveBeenCalledTimes(1);
    expect(updateMock.mock.calls[0][1]).toHaveProperty("monthly_contribution_amount", 6000);
  });
});

describe("useMembersPage details dialog", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    listMock.mockResolvedValue({
      items: [activeMember, exitedMember],
      total: 2,
      skip: 0,
      limit: 25,
    } as MemberListResult);
    filterMock.mockResolvedValue({ banks: [], departments: [] });
    contribListMock.mockResolvedValue([]);
  });

  it("opens on a member and closes on request", async () => {
    const rendered = await renderLoadedHook();

    act(() => rendered.result.current.details.open(activeMember));
    expect(rendered.result.current.details.member?.name).toBe("Ada Obi");

    act(() => rendered.result.current.details.close());
    expect(rendered.result.current.details.member).toBeNull();
  });

  it("drops the dialog once the member is no longer in the refreshed list", async () => {
    const rendered = await renderLoadedHook();
    act(() => rendered.result.current.details.open(activeMember));

    listMock.mockResolvedValue({
      items: [exitedMember],
      total: 1,
      skip: 0,
      limit: 25,
    } as MemberListResult);
    await act(async () => {
      await rendered.result.current.table.onPageChange(0);
    });

    expect(rendered.result.current.details.member).toBeNull();
  });
});

describe("useMembersPage confirmations", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    listMock.mockResolvedValue({
      items: [activeMember, exitedMember],
      total: 2,
      skip: 0,
      limit: 25,
    } as MemberListResult);
    filterMock.mockResolvedValue({ banks: [], departments: [] });
    contribListMock.mockResolvedValue([]);
  });

  it("asks before deleting and only sends the request on confirm", async () => {
    deleteMock.mockResolvedValue(undefined);
    const rendered = await renderLoadedHook();

    act(() => rendered.result.current.table.onDelete("member-1"));
    expect(rendered.result.current.confirmation.current?.title).toBe("Delete member?");
    expect(deleteMock).not.toHaveBeenCalled();

    await act(async () => {
      await rendered.result.current.confirmation.confirm();
    });

    expect(deleteMock).toHaveBeenCalledWith("member-1");
    expect(rendered.result.current.confirmation.current).toBeNull();
  });

  it("sends nothing when the confirmation is cancelled", async () => {
    const rendered = await renderLoadedHook();

    act(() => rendered.result.current.table.onDelete("member-1"));
    act(() => rendered.result.current.confirmation.cancel());

    expect(deleteMock).not.toHaveBeenCalled();
    expect(rendered.result.current.confirmation.current).toBeNull();
  });

  it("keeps the confirmation open with the refusal when the action fails", async () => {
    deleteMock.mockRejectedValue(new Error("This member still has an active loan"));
    const rendered = await renderLoadedHook();

    act(() => rendered.result.current.table.onDelete("member-1"));
    await act(async () => {
      await rendered.result.current.confirmation.confirm();
    });

    expect(rendered.result.current.confirmation.current).not.toBeNull();
    expect(rendered.result.current.confirmation.error).toContain("active loan");
  });

  it("confirms before deactivating a login", async () => {
    loginStatusMock.mockResolvedValue(activeMember);
    const rendered = await renderLoadedHook();

    act(() => rendered.result.current.table.onDeactivateLogin(activeMember));
    expect(loginStatusMock).not.toHaveBeenCalled();

    await act(async () => {
      await rendered.result.current.confirmation.confirm();
    });

    expect(loginStatusMock).toHaveBeenCalledWith("member-1", "deactivated");
  });
});

describe("useMembersPage credential delivery", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    listMock.mockResolvedValue({
      items: [activeMember],
      total: 1,
      skip: 0,
      limit: 25,
    } as MemberListResult);
    filterMock.mockResolvedValue({ banks: [], departments: [] });
    contribListMock.mockResolvedValue([]);
  });

  it("creates a login without asking the officer to invent a password", async () => {
    const member = { ...activeMember, login_account_status: null } as Member;
    createLoginMock.mockResolvedValue(temporaryDelivery);
    const rendered = await renderLoadedHook();

    await act(async () => {
      await rendered.result.current.table.onCreateLogin(member);
    });

    expect(createLoginMock).toHaveBeenCalledWith("member-1");
    expect(rendered.result.current.credentials.current).toEqual({
      member,
      delivery: temporaryDelivery,
    });
    expect(rendered.result.current.feedback.error).toBeNull();
  });

  it("confirms replacement before issuing a new credential", async () => {
    resetPasswordMock.mockResolvedValue(temporaryDelivery);
    const rendered = await renderLoadedHook();

    act(() => rendered.result.current.table.onResetPassword(activeMember));
    expect(resetPasswordMock).not.toHaveBeenCalled();
    expect(rendered.result.current.confirmation.current?.title).toBe("Reset member password?");

    await act(async () => {
      await rendered.result.current.confirmation.confirm();
    });

    expect(resetPasswordMock).toHaveBeenCalledWith("member-1");
    expect(rendered.result.current.confirmation.current).toBeNull();
    expect(rendered.result.current.credentials.current?.delivery).toEqual(temporaryDelivery);
  });
});

describe("useMembersPage name fields", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    listMock.mockResolvedValue({
      items: [activeMember],
      total: 1,
      skip: 0,
      limit: 25,
    } as MemberListResult);
    filterMock.mockResolvedValue({ banks: [], departments: [] });
    contribListMock.mockResolvedValue([]);
  });

  it("prefills the three name fields from a legacy stored name", async () => {
    const rendered = await renderLoadedHook();

    act(() => rendered.result.current.form.startEdit(legacyNameMember));

    expect(rendered.result.current.form.values).toMatchObject({
      last_name: "Obiora",
      first_name: "Ada",
      other_names: "Ngozi",
    });
  });

  it("prefers the stored parts over re-parsing the printed name", async () => {
    const rendered = await renderLoadedHook();

    act(() => rendered.result.current.form.startEdit(partedNameMember));

    expect(rendered.result.current.form.values).toMatchObject({
      last_name: "Okafor",
      first_name: "Adaeze",
      other_names: "Ngozi Chika",
    });
  });

  it("creates a member by sending the name in parts, never a composed name", async () => {
    const rendered = await renderLoadedHook();

    act(() => rendered.result.current.form.nok.chooseIsMember(false));
    act(() => rendered.result.current.form.setField("psn", "MCT-0042"));
    act(() => rendered.result.current.form.setField("last_name", "Okafor"));
    act(() => rendered.result.current.form.setField("first_name", "Adaeze"));
    act(() => rendered.result.current.form.setField("other_names", "Ngozi"));

    await act(async () => {
      await rendered.result.current.form.submit({ preventDefault: () => {} } as any);
    });

    expect(createMock).toHaveBeenCalledTimes(1);
    const payload = createMock.mock.calls[0][0];
    expect(payload).toMatchObject({
      psn: "MCT-0042",
      last_name: "Okafor",
      first_name: "Adaeze",
      other_names: "Ngozi",
      next_of_kin_is_member: false,
    });
    expect(payload).not.toHaveProperty("name");
    expect(payload).not.toHaveProperty("gender");
  });
});

describe("useMembersPage contribution policy", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    listMock.mockResolvedValue({
      items: [activeMember],
      total: 1,
      skip: 0,
      limit: 25,
    } as MemberListResult);
    filterMock.mockResolvedValue({ banks: [], departments: [] });
    contribListMock.mockResolvedValue([]);
  });

  it("starts a new member at the cooperative's default contribution", async () => {
    const rendered = await renderLoadedHook();
    await waitFor(() => expect(rendered.result.current.form.policy.minimumContribution).toBe(5000));

    act(() => rendered.result.current.form.openCreate());

    expect(rendered.result.current.form.values.monthly_contribution_amount).toBe(5000);
  });
});

describe("useMembersPage settlement preset", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    listMock.mockResolvedValue({
      items: [activeMember],
      total: 1,
      skip: 0,
      limit: 25,
    } as MemberListResult);
    filterMock.mockResolvedValue({ banks: [], departments: [] });
    contribListMock.mockResolvedValue([]);
    window.history.replaceState(null, "", "/");
  });

  afterEach(() => {
    window.history.replaceState(null, "", "/");
  });

  it("loads only pending exit settlements when the dashboard links here", async () => {
    window.history.replaceState(null, "", "/members?settlement=pending");
    const { result } = await renderLoadedHook();

    expect(listMock).toHaveBeenCalledWith(
      expect.objectContaining({ settlement: "pending" })
    );
    expect(result.current.filters.hasActive).toBe(true);
    expect(result.current.filters.descriptions).toContain(
      "Exit settlement: awaiting payout"
    );
  });

  it("drops the preset when filters are cleared", async () => {
    window.history.replaceState(null, "", "/members?settlement=pending");
    const { result } = await renderLoadedHook();

    act(() => result.current.filters.onClear());

    await waitFor(() =>
      expect(listMock).toHaveBeenLastCalledWith(
        expect.objectContaining({ settlement: undefined })
      )
    );
    expect(result.current.filters.hasActive).toBe(false);
  });
});
