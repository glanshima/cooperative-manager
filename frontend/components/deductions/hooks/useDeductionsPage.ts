import { useEffect, useState } from "react";

import {
  ApiError,
  BULK_CHUNK_SIZE,
  LEDGER_PAGE_SIZE,
  QUEUE_PAGE_SIZE,
  bulkDeductions,
  bootstrapMemberContribution,
  confirmDeduction,
  createDeduction,
  getDeductionSchedule,
  getDeductionWorklist,
  getSubmittableDeductionIds,
  listDeductions,
  listLoans,
  listMembers,
  markDeductionNotDeducted,
  returnDeductionToDraft,
  submitDeduction,
  updateDeduction,
  voidDeduction,
} from "@/lib/api";
import type {
  DeductionWorklistEntryState,
  DeductionWorklistItem,
  DeductionWorklistOut,
  Loan,
  LoanLineCategory,
  Member,
  MemberStatus,
  PayrollDeduction,
  PayrollDeductionBulkAction,
  PayrollDeductionCreateInput,
  PayrollDeductionSchedule,
  PayrollDeductionStatus,
  PayrollDeductionUpdateInput,
} from "@/lib/api";

import { currentMonth } from "@/lib/month";
import { readStoredPageSize, storePageSize } from "@/lib/pageSize";

import { loanLineName, monthsBehind } from "../labels";

export type DeductionActionKind = "submit" | "return_to_draft" | "confirm" | "not_deducted" | "void";

export type DeductionsTab = "enter" | "ledger";

// What the Enter queue hands the form when an officer clicks a due member:
// the server's expected amounts, so the form opens filled rather than blank.
export interface DeductionPrefill {
  memberId: string;
  memberName: string;
  memberStatus: MemberStatus;
  month: string; // YYYY-MM
  contribution: string;
  // One entry per expected LOAN line, so a loan that owes this month's
  // instalment and a catch-up arrives as two rows the officer can each edit.
  loanLines: {
    key: string;
    loanId: string;
    category: LoanLineCategory;
    // What the row is about ("SME Loan") and how to show it ("Arrears on
    // SME Loan — 2 months behind"), kept apart so the input can be labelled
    // for a screen reader without reading out the arithmetic.
    loanName: string;
    label: string;
    amount: string;
  }[];
  conflicted: boolean;
}

const ACTION_LABELS: Record<DeductionActionKind, string> = {
  submit: "Submit",
  return_to_draft: "Return to draft",
  confirm: "Confirm deduction",
  not_deducted: "Mark not deducted",
  void: "Void",
};

const BULK_ACTION_NAMES: Partial<Record<DeductionActionKind, PayrollDeductionBulkAction>> = {
  submit: "submit",
  confirm: "confirm",
  not_deducted: "not-deducted",
  void: "void",
};

const REASON_ACTIONS = new Set<DeductionActionKind>(["return_to_draft", "not_deducted", "void"]);

// Mirrors the backend transition guards. Bulk actions skip rows that are not
// in a state the action applies to instead of sending them to be refused one
// by one, which is how "5 of 13 updated" plus a raw server error happens.
const ACTION_STATUSES: Record<DeductionActionKind, PayrollDeductionStatus[]> = {
  submit: ["draft"],
  return_to_draft: ["submitted"],
  confirm: ["submitted"],
  not_deducted: ["draft", "submitted"],
  void: ["draft", "submitted", "confirmed", "not_deducted"],
};

const SKIP_NOTES: Record<DeductionActionKind, string> = {
  submit: "only drafts can be submitted",
  return_to_draft: "only submitted deductions can be returned to draft",
  confirm: "only submitted deductions can be confirmed",
  not_deducted: "only drafts and submitted deductions can be marked not deducted",
  void: "voided records cannot be voided again",
};

const ACTION_VERBS: Record<DeductionActionKind, string> = {
  submit: "submit",
  return_to_draft: "return to draft",
  confirm: "confirm",
  not_deducted: "mark not deducted",
  void: "void",
};

// Feedback is transient: a stale banner outlives its moment and reads as a
// current problem, so both tones clear themselves as well as being dismissible.
const FEEDBACK_TIMEOUT_MS = 10_000;

export function useDeductionsPage(logout: () => void) {
  const [month, setMonth] = useState(currentMonth());
  const [status, setStatus] = useState<PayrollDeductionStatus | "all">("all");
  // Search is server-side so it reaches records that are not on the loaded
  // page. The ledger matches member, payroll reference and note; the queue
  // matches the member only (a member is the unit of entry), so the two
  // lists carry separate terms rather than one box that means two things.
  const [search, setSearchState] = useState("");
  const [queueSearch, setQueueSearchState] = useState("");

  // How many rows a page holds. One choice serves both tabs, because the same
  // officer works the queue and reads the ledger and does not want to fit each
  // one separately. Until they choose, each tab starts at the size that suits
  // it: a ledger row is a table line, a queue entry is a card with its
  // expected amounts underneath.
  const [chosenPageSize, setChosenPageSize] = useState<number | null>(null);
  const ledgerLimit = chosenPageSize ?? LEDGER_PAGE_SIZE;
  const queueLimit = chosenPageSize ?? QUEUE_PAGE_SIZE;

  const [items, setItems] = useState<PayrollDeduction[]>([]);
  const [total, setTotal] = useState(0);
  const [skip, setSkip] = useState(0);
  const [schedule, setSchedule] = useState<PayrollDeductionSchedule | null>(null);
  const [members, setMembers] = useState<Member[]>([]);
  const [loans, setLoans] = useState<Loan[]>([]);

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const [selected, setSelected] = useState<string[]>([]);
  const [editing, setEditing] = useState<PayrollDeduction | null>(null);
  const [formOpen, setFormOpen] = useState(false);

  const [pending, setPending] = useState<{
    action: DeductionActionKind;
    ids: string[];
    skipped: number;
  } | null>(null);
  const [reason, setReason] = useState("");
  const [submitAll, setSubmitAll] = useState<{
    month: string;
    ids: string[];
    emptyCount: number;
  } | null>(null);

  const [printMode, setPrintMode] = useState(false);

  const [tab, setTab] = useState<DeductionsTab>("enter");
  const [worklist, setWorklist] = useState<DeductionWorklistOut | null>(null);
  const [worklistLoading, setWorklistLoading] = useState(true);
  const [worklistError, setWorklistError] = useState<string | null>(null);
  const [entryState, setEntryState] = useState<DeductionWorklistEntryState>("pending");
  const [queueSkip, setQueueSkip] = useState(0);
  const [prefill, setPrefill] = useState<DeductionPrefill | null>(null);
  const [lastEntered, setLastEntered] = useState<{ id: string; memberName: string } | null>(null);

  useEffect(() => {
    if (!error) return;
    const timer = setTimeout(() => setError(null), FEEDBACK_TIMEOUT_MS);
    return () => clearTimeout(timer);
  }, [error]);

  useEffect(() => {
    if (!message) return;
    const timer = setTimeout(() => setMessage(null), FEEDBACK_TIMEOUT_MS);
    return () => clearTimeout(timer);
  }, [message]);

  async function refresh(overrides: { skip?: number } = {}) {
    const effectiveSkip = overrides.skip !== undefined ? overrides.skip : skip;
    setLoading(true);
    setError(null);
    try {
      const [page, monthSchedule] = await Promise.all([
        listDeductions({
          month,
          status: status === "all" ? undefined : status,
          search: search.trim() || undefined,
          skip: effectiveSkip,
          limit: ledgerLimit,
        }),
        getDeductionSchedule(month),
      ]);
      setItems(page.items);
      setTotal(page.total);
      setSkip(page.skip);
      setSchedule(monthSchedule);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }

  function goToPage(newSkip: number) {
    if (newSkip < 0 || newSkip >= total) return;
    // Selection is page-scoped: carrying ids from a page that is no longer
    // on screen would invite acting on records the officer cannot see.
    setSelected([]);
    refresh({ skip: newSkip });
  }

  function changePageSize(newLimit: number) {
    setChosenPageSize(newLimit);
    storePageSize(newLimit);
    // Both lists reload through the size dependency below, but clear the page
    // state now so the control never shows the old page under the new size.
    setSkip(0);
    setQueueSkip(0);
  }

  useEffect(() => {
    // The stored preference is read after mount, not during the first render:
    // this page is server-rendered too, and a render that only the browser
    // can answer would disagree with the HTML it replaces.
    setChosenPageSize(readStoredPageSize());
  }, []);

  useEffect(() => {
    // Every filter change starts back at page 1.
    refresh({ skip: 0 });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [month, status, ledgerLimit, search]);

  function setSearch(value: string) {
    setSearchState(value);
    // A new term is a new result set, not a different page of the old one.
    setSkip(0);
    setSelected([]);
  }

  // Member and active-loan lookups make the entry form usable, but the
  // deductions list itself must still work when the Members or Loans
  // module is disabled (and those routes 403).
  useEffect(() => {
    let cancelled = false;
    Promise.allSettled([listMembers({ limit: 1000 }), listLoans()]).then(([memberResult, loanResult]) => {
      if (cancelled) return;
      if (memberResult.status === "fulfilled") setMembers(memberResult.value.items);
      if (loanResult.status === "fulfilled") setLoans(loanResult.value);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  async function refreshWorklist(overrides: { skip?: number } = {}) {
    const effectiveSkip = overrides.skip !== undefined ? overrides.skip : queueSkip;
    setWorklistLoading(true);
    setWorklistError(null);
    try {
      const page = await getDeductionWorklist(month, {
        entry_state: entryState,
        search: queueSearch.trim() || undefined,
        skip: effectiveSkip,
        limit: queueLimit,
      });
      setWorklist(page);
      setQueueSkip(page.skip);
      // Entering a member shrinks the queue behind the officer, so the page
      // they were reading can stop existing mid-work. Land them on the last
      // page that has rows rather than an empty one with a dead heading.
      if (page.items.length === 0 && page.total > 0 && page.skip > 0) {
        const lastPage = Math.floor((page.total - 1) / page.limit) * page.limit;
        if (lastPage !== page.skip) await refreshWorklist({ skip: lastPage });
      }
    } catch (e: any) {
      setWorklistError(e.message);
    } finally {
      setWorklistLoading(false);
    }
  }

  function goToQueuePage(newSkip: number) {
    if (newSkip < 0 || newSkip >= (worklist?.total ?? 0)) return;
    refreshWorklist({ skip: newSkip });
  }

  function changeEntryState(next: DeductionWorklistEntryState) {
    setEntryState(next);
    // A different segment is a different list, not a different page of it.
    setQueueSkip(0);
  }

  useEffect(() => {
    refreshWorklist({ skip: 0 });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [month, entryState, queueLimit, queueSearch]);

  function setQueueSearch(value: string) {
    setQueueSearchState(value);
    setQueueSkip(0);
  }

  // Each bulk call commits every record it accepts as it goes, so a call
  // that outlives the server's function timeout would leave a batch half
  // applied with no report at all. Chunks keep each request short and make
  // sure every id comes back with a verdict.
  async function runBulkChunked(
    actionName: PayrollDeductionBulkAction,
    ids: string[],
    reasonText?: string
  ): Promise<{ succeeded: number; failures: string[] }> {
    const reasons = new Map<string, number>();
    let succeeded = 0;

    for (let index = 0; index < ids.length; index += BULK_CHUNK_SIZE) {
      const chunk = ids.slice(index, index + BULK_CHUNK_SIZE);
      const response = await bulkDeductions(actionName, chunk, reasonText);
      const failed = response.results.filter((result) => !result.ok);
      succeeded += response.results.length - failed.length;
      for (const result of failed) {
        const detail = result.detail || "No reason given";
        reasons.set(detail, (reasons.get(detail) ?? 0) + 1);
      }
    }

    const failures = [...reasons.entries()].map(
      ([detail, count]) => (count > 1 ? `${detail} (×${count})` : detail)
    );
    return { succeeded, failures };
  }

  async function requestSubmitAll() {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      // Scope comes from the server: the ledger only holds one page, so the
      // rows on screen cannot answer "which drafts exist this month".
      const scope = await getSubmittableDeductionIds(month);

      if (!scope.ids.length) {
        setMessage(
          scope.empty_draft_ids.length
            ? `Nothing to submit for ${month}: ${scope.empty_draft_ids.length} draft(s) have no lines yet.`
            : `No draft deductions to submit for ${month}.`
        );
        return;
      }
      // Held back for confirmation so the officer sees the real count and
      // the exclusions before anything moves.
      setSubmitAll({ month, ids: scope.ids, emptyCount: scope.empty_draft_ids.length });
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function confirmSubmitAll() {
    if (!submitAll) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const { succeeded, failures } = await runBulkChunked("submit", submitAll.ids);
      const parts = [`${succeeded} of ${submitAll.ids.length} drafts submitted`];
      if (submitAll.emptyCount) {
        parts.push(`${submitAll.emptyCount} left as drafts (no lines)`);
      }
      if (failures.length) parts.push(`${submitAll.ids.length - succeeded} refused`);
      setMessage(parts.join(" · "));

      setSubmitAll(null);
      setSelected([]);
      await refresh();
      await refreshWorklist();
      if (failures.length) setError(failures.join("; "));
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  function cancelSubmitAll() {
    setSubmitAll(null);
  }

  function eligibleFor(action: DeductionActionKind, ids: string[]): string[] {
    const allowed = ACTION_STATUSES[action];
    return ids.filter((id) => {
      const record = items.find((item) => item.id === id);
      // Selection is page-scoped, so every id normally resolves. If one does
      // not, leave the verdict to the server rather than guessing.
      return record ? allowed.includes(record.status) : true;
    });
  }

  async function runAction(
    action: DeductionActionKind,
    ids: string[],
    reasonText?: string,
    skipped = 0
  ) {
    if (!ids.length) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      let successText: string;
      let failureText: string | null = null;

      if (ids.length === 1) {
        const id = ids[0];
        if (action === "submit") await submitDeduction(id);
        else if (action === "confirm") await confirmDeduction(id);
        else if (action === "return_to_draft") await returnDeductionToDraft(id, reasonText || "");
        else if (action === "not_deducted") await markDeductionNotDeducted(id, reasonText || "");
        else await voidDeduction(id, reasonText || "");
        successText = `${ACTION_LABELS[action]} completed.`;
      } else if (action === "return_to_draft") {
        for (const id of ids) await returnDeductionToDraft(id, reasonText || "");
        successText = `Returned ${ids.length} deductions to draft.`;
      } else {
        const { succeeded, failures } = await runBulkChunked(
          BULK_ACTION_NAMES[action]!,
          ids,
          reasonText
        );
        successText = `${succeeded} of ${ids.length} deductions updated.`;
        if (failures.length) failureText = failures.join("; ");
      }

      if (skipped) successText += ` ${skipped} skipped — ${SKIP_NOTES[action]}.`;

      setPending(null);
      setSelected([]);
      await refresh();
      await refreshWorklist();
      // Refresh clears the error banner, so surface partial failures only
      // after it has finished.
      setMessage(successText);
      setError(failureText);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  function requestAction(action: DeductionActionKind, ids: string[]) {
    if (!ids.length) return;
    // Row actions already offer only the transitions their status allows, so
    // a single id goes to the server as chosen. A bulk selection is what can
    // be mixed, and that is where the rows need filtering.
    const eligible = ids.length > 1 ? eligibleFor(action, ids) : ids;
    const skipped = ids.length - eligible.length;

    // Acting on a selection where nothing qualifies would only come back as
    // a refusal; say why up front instead.
    if (!eligible.length) {
      setMessage(null);
      setError(
        `Nothing to ${ACTION_VERBS[action]} in this selection — ${SKIP_NOTES[action]}.`
      );
      return;
    }

    if (REASON_ACTIONS.has(action)) {
      setPending({ action, ids: eligible, skipped });
      setReason("");
      return;
    }
    return runAction(action, eligible, undefined, skipped);
  }
  function confirmPendingAction() {
    if (!pending) return;
    const trimmed = reason.trim();
    if (!trimmed) {
      setError("A reason is required for this action.");
      return;
    }
    runAction(pending.action, pending.ids, trimmed, pending.skipped);
  }

  function cancelPendingAction() {
    setPending(null);
    setReason("");
  }

  function toggleSelected(id: string) {
    setSelected((current) =>
      current.includes(id) ? current.filter((value) => value !== id) : [...current, id]
    );
  }

  function toggleAll(ids: string[]) {
    setSelected((current) => (ids.every((id) => current.includes(id)) ? [] : ids));
  }

  function clearSelection() {
    setSelected([]);
  }

  function openCreate() {
    setEditing(null);
    setPrefill(null);
    setFormOpen(true);
    setError(null);
    setMessage(null);
  }

  function openEdit(deduction: PayrollDeduction) {
    setEditing(deduction);
    setPrefill(null);
    setFormOpen(true);
    setError(null);
    setMessage(null);
  }

  // Clicking a due member in the Enter queue opens the form filled with the
  // server's expected amounts instead of a blank entry the officer has to
  // compute by hand.
  function openFromWorklist(item: DeductionWorklistItem) {
    const contributionLine = item.lines.find((line) => line.category === "monthly_contribution");
    setEditing(null);
    setPrefill({
      memberId: item.member_id,
      memberName: item.member_name,
      memberStatus: item.member_status,
      month,
      contribution: contributionLine?.amount ?? "",
      loanLines: item.lines.flatMap((line) => {
        if (!line.loan_id) return [];
        if (line.category !== "loan_repayment" && line.category !== "loan_arrears") return [];
        const name = loanLineName(line.category, line.loan_type_name);
        const behind =
          line.category === "loan_arrears" && line.months_behind > 0
            ? ` — ${monthsBehind(line.months_behind)}`
            : "";
        return [
          {
            key: `${line.loan_id}:${line.category}`,
            loanId: line.loan_id,
            category: line.category,
            loanName: line.loan_type_name ?? "Loan",
            label: `${name}${behind}`,
            amount: line.amount,
          },
        ];
      }),
      conflicted: item.conflicted,
    });
    setFormOpen(true);
    setError(null);
    setMessage(null);
  }

  function closeForm() {
    setEditing(null);
    setPrefill(null);
    setFormOpen(false);
  }

  // A save whose response never arrived may still have committed. Ask the
  // ledger before reporting failure, so the officer does not create a
  // duplicate by retrying a draft that already exists.
  async function findLiveDeductionId(memberId: string, deductionMonth: string) {
    try {
      const page = await listDeductions({ month: deductionMonth, member_id: memberId, limit: 1 });
      return page.items[0]?.id ?? null;
    } catch {
      return null;
    }
  }

  async function saveDraft(
    input: PayrollDeductionCreateInput | PayrollDeductionUpdateInput,
    id?: string
  ) {
    setBusy(true);
    setError(null);
    setMessage(null);
    // Capture before closeForm clears it: a draft created from the queue
    // offers a one-click undo (void) while it is still unconfirmed.
    const enteredFromQueue = prefill;
    try {
      if (id) {
        await updateDeduction(id, input as PayrollDeductionUpdateInput);
        closeForm();
        setMessage("Draft updated.");
      } else {
        const created = await createDeduction(input as PayrollDeductionCreateInput);
        closeForm();
        setMessage("Draft created.");
        if (enteredFromQueue) {
          setLastEntered({ id: created.id, memberName: enteredFromQueue.memberName });
        }
      }
    } catch (e: any) {
      if (!id && e instanceof ApiError && e.transport) {
        const create = input as PayrollDeductionCreateInput;
        const savedId = await findLiveDeductionId(create.member_id, create.deduction_month);
        if (savedId) {
          closeForm();
          setMessage(
            "Draft saved. The reply did not arrive, so the ledger was checked — the entry is in Entered, ready to submit."
          );
          if (enteredFromQueue) {
            setLastEntered({ id: savedId, memberName: enteredFromQueue.memberName });
          }
          await refresh();
          await refreshWorklist();
          setBusy(false);
          return;
        }
      }
      setError(e.message);
      setBusy(false);
      return;
    }
    // The save is done; a failed reload must not read as a failed save.
    await refresh();
    await refreshWorklist();
    setBusy(false);
  }

  async function setContributionDefault(memberId: string, amount: number, effectiveMonth: string) {
    const updated = await bootstrapMemberContribution(memberId, amount, effectiveMonth);
    setMembers((current) => current.map((member) => member.id === updated.id ? updated : member));
    return updated;
  }

  async function undoLastEntered() {
    if (!lastEntered) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await voidDeduction(lastEntered.id, "Entered in error");
      setMessage(`Entry for ${lastEntered.memberName} undone.`);
      setLastEntered(null);
      await refresh();
      await refreshWorklist();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  function loansForMember(memberId: string): Loan[] {
    return loans.filter((loan) => loan.member_id === memberId && loan.status === "active");
  }

  // How many of the selected rows each bulk action can actually reach, so the
  // bar can label the button honestly instead of letting a mixed selection
  // fail record by record at the server.
  const eligibleCounts = (Object.keys(ACTION_STATUSES) as DeductionActionKind[]).reduce(
    (counts, action) => {
      counts[action] = eligibleFor(action, selected).length;
      return counts;
    },
    {} as Record<DeductionActionKind, number>
  );

  return {
    auth: { logout },
    feedback: {
      error,
      message,
      busy,
      dismissError: () => setError(null),
      dismissMessage: () => setMessage(null),
    },
    filters: { month, setMonth, status, setStatus, search, setSearch },
    pageSize: { chosen: chosenPageSize, change: changePageSize },
    tab,
    setTab,
    worklist: {
      data: worklist,
      loading: worklistLoading,
      error: worklistError,
      entryState,
      setEntryState: changeEntryState,
      search: queueSearch,
      setSearch: setQueueSearch,
      refresh: refreshWorklist,
      openItem: openFromWorklist,
      lastEntered,
      undo: undoLastEntered,
      pagination: {
        skip: queueSkip,
        limit: queueLimit,
        total: worklist?.total ?? 0,
        goToPage: goToQueuePage,
      },
    },
    table: {
      items,
      loading,
      selected,
      eligible: eligibleCounts,
      toggleSelected,
      toggleAll,
      clearSelection,
      pagination: { skip, limit: ledgerLimit, total, goToPage },
    },
    totals: schedule?.totals ?? null,
    schedule,
    actions: {
      request: requestAction,
      submitAll: {
        preview: submitAll,
        request: requestSubmitAll,
        confirm: confirmSubmitAll,
        cancel: cancelSubmitAll,
      },
      pending,
      reason,
      setReason,
      confirmPending: confirmPendingAction,
      cancelPending: cancelPendingAction,
    },
    form: {
      open: formOpen,
      editing,
      prefill,
      members,
      loansForMember,
      openCreate,
      openEdit,
      close: closeForm,
      save: saveDraft,
      setContributionDefault,
    },
    print: {
      mode: printMode,
      open: () => setPrintMode(true),
      close: () => setPrintMode(false),
    },
  };
}

export type DeductionsPageModel = ReturnType<typeof useDeductionsPage>;
