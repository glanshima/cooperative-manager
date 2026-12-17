import { useEffect, useRef, useState } from "react";

import type {
  LoanLineCategory,
  PayrollDeductionLineCategory,
  PayrollDeductionLineInput,
} from "@/lib/api";
import { listOtherDeductionTemplates, saveOtherDeductionTemplate } from "@/lib/api";
import { currentMonth } from "@/lib/month";
import Modal from "@/components/ui/Modal";
import styles from "./DeductionForm.module.css";

import type { DeductionsPageModel } from "../hooks/useDeductionsPage";
import { formatMoney, loanLineName } from "../labels";

interface OtherLine {
  label: string;
  amount: string;
  repeatMonthly: boolean;
  templateId?: string;
  savedLabel?: string;
  savedAmount?: string;
}

interface LoanRow {
  key: string;
  loanId: string;
  category: LoanLineCategory;
  loanName: string;
  label: string;
}

// One loan can owe two things in the same month -- this month's instalment
// and a catch-up of the instalments before it -- so a row is keyed by loan
// AND kind, never by loan alone.
function loanRowKey(loanId: string, category: LoanLineCategory): string {
  return `${loanId}:${category}`;
}

function isLoanLine(category: PayrollDeductionLineCategory): category is LoanLineCategory {
  return category === "loan_repayment" || category === "loan_arrears";
}

export default function DeductionForm({
  form,
  busy,
}: {
  form: DeductionsPageModel["form"];
  busy: boolean;
}) {
  const editing = form.editing;
  const prefill = form.prefill;
  // Entering from the queue means the server already said what this member
  // owes, including whether a catch-up is one of the lines.
  const fromQueue = Boolean(prefill) && !editing;

  const [memberId, setMemberId] = useState(editing?.member_id ?? prefill?.memberId ?? "");
  const [month, setMonth] = useState(
    editing ? editing.deduction_month.slice(0, 7) : prefill?.month ?? currentMonth()
  );
  const [reference, setReference] = useState(editing?.payroll_reference ?? "");
  const [note, setNote] = useState(editing?.note ?? "");

  const existingContribution = editing?.lines.find(
    (line) => line.category === "monthly_contribution"
  );
  const [contribution, setContribution] = useState(
    existingContribution?.amount ?? prefill?.contribution ?? ""
  );

  const [otherLines, setOtherLines] = useState<OtherLine[]>(
    (editing?.lines ?? [])
      .filter((line) => line.category === "other")
      .map((line) => ({ label: line.label ?? "", amount: line.amount, repeatMonthly: false }))
  );
  const [templateBusy, setTemplateBusy] = useState<string[]>([]);
  const [savingDefault, setSavingDefault] = useState(false);
  const [defaultWasSet, setDefaultWasSet] = useState(false);
  const initializedContributionMember = useRef<string | null>(null);

  const [loanAmounts, setLoanAmounts] = useState<Record<string, string>>(() => {
    if (editing) {
      const existing: Record<string, string> = {};
      for (const line of editing.lines) {
        if (line.loan_id && isLoanLine(line.category)) {
          existing[loanRowKey(line.loan_id, line.category)] = line.amount;
        }
      }
      return existing;
    }
    if (prefill) {
      return Object.fromEntries(prefill.loanLines.map((line) => [line.key, line.amount]));
    }
    return {};
  });

  // Whether to offer a catch-up at all is the officer's call when the figure
  // did not come from the queue, so a blank entry starts with none. An
  // existing draft's arrears line is not a choice any more, though: it has
  // to stay on the form or saving would silently drop it.
  const [catchUpLoans, setCatchUpLoans] = useState<string[]>(() =>
    editing
      ? Array.from(
          new Set(
            editing.lines.flatMap((line) =>
              line.category === "loan_arrears" && line.loan_id ? [line.loan_id] : []
            )
          )
        )
      : []
  );

  const [localError, setLocalError] = useState<string | null>(null);

  const activeLoans = memberId ? form.loansForMember(memberId) : [];
  const activeLoanIds = new Set(activeLoans.map((loan) => loan.id));
  // Existing loan lines stay visible even if that loan is no longer active,
  // so editing never silently drops an allocation.
  const staleLoanRows: LoanRow[] = (editing?.lines ?? []).flatMap((line) => {
    if (!line.loan_id || !isLoanLine(line.category) || activeLoanIds.has(line.loan_id)) {
      return [];
    }
    const loanName = line.loan_type_name ?? "Loan";
    return [
      {
        key: loanRowKey(line.loan_id, line.category),
        loanId: line.loan_id,
        category: line.category,
        loanName,
        label: `${loanLineName(line.category, loanName)} — no longer active`,
      },
    ];
  });

  // Queue entry renders the server's expected loan lines directly, so the
  // amounts are right even when the Loans module is disabled and the local
  // loan lookup is empty. Blank/edit entry uses the member's active loans.
  const loanRows: LoanRow[] =
    fromQueue && prefill
      ? prefill.loanLines.map((line) => ({
          key: line.key,
          loanId: line.loanId,
          category: line.category,
          loanName: line.loanName,
          label: line.label,
        }))
      : [
          ...activeLoans.flatMap((loan): LoanRow[] => {
            const rows: LoanRow[] = [
              {
                key: loanRowKey(loan.id, "loan_repayment"),
                loanId: loan.id,
                category: "loan_repayment",
                loanName: loan.loan_type_name,
                label: `${loan.loan_type_name} — balance ${formatMoney(loan.balance)}`,
              },
            ];
            if (catchUpLoans.includes(loan.id)) {
              rows.push({
                key: loanRowKey(loan.id, "loan_arrears"),
                loanId: loan.id,
                category: "loan_arrears",
                loanName: loan.loan_type_name,
                label: loanLineName("loan_arrears", loan.loan_type_name),
              });
            }
            return rows;
          }),
          ...staleLoanRows,
        ];

  // Only financial members owe the monthly contribution. The queue carries
  // the authoritative status; blank entry falls back to the member lookup.
  const selectedMember = form.members.find((member) => member.id === memberId);
  const isFinancial = prefill
    ? prefill.memberStatus === "financial"
    : selectedMember
      ? selectedMember.status === "financial"
      : true;
  // Narrowed conflict policy: a linked officer MAY record the expected
  // amounts, but cannot type a different amount or add a discretionary
  // 'other' line, and cannot confirm. Lock the inputs to the expectation.
  const isConflicted = Boolean(prefill?.conflicted || selectedMember?.conflicted);
  const hasContributionDefault = defaultWasSet || (prefill
    ? Boolean(prefill.contribution)
    : selectedMember?.monthly_contribution_amount != null);

  useEffect(() => {
    if (!selectedMember || initializedContributionMember.current === selectedMember.id) return;
    initializedContributionMember.current = selectedMember.id;
    if (!editing && !prefill) {
      setContribution(selectedMember.monthly_contribution_amount ?? "");
    }
  }, [editing, prefill, selectedMember]);

  useEffect(() => {
    if (!memberId || editing) return;
    let cancelled = false;
    listOtherDeductionTemplates(memberId)
      .then((templates) => {
        if (cancelled) return;
        setOtherLines((current) => {
          const merged = current.map((line) => ({ ...line }));
          for (const template of templates) {
            const key = template.label.toLowerCase();
            const existingIndex = merged.findIndex((line) => line.label.trim().toLowerCase() === key);
            if (existingIndex >= 0) {
              const existing = merged[existingIndex];
              existing.repeatMonthly = template.active;
              existing.templateId = template.id;
              existing.savedLabel = template.label;
              existing.savedAmount = template.amount;
              if (!existing.amount) existing.amount = template.amount;
            } else if (template.active) {
              merged.push({
                label: template.label,
                amount: template.amount,
                repeatMonthly: true,
                templateId: template.id,
                savedLabel: template.label,
                savedAmount: template.amount,
              });
            }
          }
          return merged;
        });
      })
      .catch(() => {
        // Keep deduction entry available if template lookup is temporarily unavailable.
      });
    return () => { cancelled = true; };
  }, [memberId, editing]);

  function changeMember(value: string) {
    setMemberId(value);
    initializedContributionMember.current = value;
    setContribution(form.members.find((member) => member.id === value)?.monthly_contribution_amount ?? "");
    setLoanAmounts({});
    setCatchUpLoans([]);
    setOtherLines([]);
    setLocalError(null);
  }

  function updateOtherLine(index: number, patch: Partial<OtherLine>) {
    setOtherLines((current) =>
      current.map((line, i) => (i === index ? { ...line, ...patch } : line))
    );
  }

  async function toggleOtherRepeat(index: number, enabled: boolean) {
    const line = otherLines[index];
    const label = line?.label.trim() || (!enabled ? line?.savedLabel : undefined);
    const amount = Number(line?.amount) > 0
      ? Number(line?.amount)
      : !enabled && line?.savedAmount
        ? Number(line.savedAmount)
        : 0;
    if (!line || !memberId || !label || amount <= 0) {
      setLocalError("Enter the deduction label and amount before turning on monthly repeat.");
      return;
    }
    setTemplateBusy((current) => [...current, String(index)]);
    setLocalError(null);
    try {
      const saved = await saveOtherDeductionTemplate(memberId, {
        template_id: line.templateId,
        label,
        amount,
        active: enabled,
      });
      updateOtherLine(index, {
        label: enabled ? saved.label : line.label,
        amount: enabled ? saved.amount : line.amount,
        repeatMonthly: saved.active,
        templateId: saved.id,
        savedLabel: saved.label,
        savedAmount: saved.amount,
      });
    } catch (error) {
      setLocalError(error instanceof Error ? error.message : "Could not save monthly repeat setting.");
    } finally {
      setTemplateBusy((current) => current.filter((key) => key !== String(index)));
    }
  }

  async function syncRepeatingLine(index: number) {
    const line = otherLines[index];
    if (!line?.repeatMonthly || !line.templateId || !memberId) return;
    const label = line.label.trim();
    const amount = Number(line.amount);
    if (!label || amount <= 0) return;
    try {
      const saved = await saveOtherDeductionTemplate(memberId, {
        template_id: line.templateId,
        label,
        amount,
        active: true,
      });
      updateOtherLine(index, {
        label: saved.label,
        amount: saved.amount,
        templateId: saved.id,
        savedLabel: saved.label,
        savedAmount: saved.amount,
      });
    } catch (error) {
      setLocalError(error instanceof Error ? error.message : "Could not update the recurring deduction.");
    }
  }

  async function setSavingsDefault() {
    const amount = Number(contribution);
    if (!memberId || !amount || hasContributionDefault) return;
    setSavingDefault(true);
    setLocalError(null);
    try {
      await form.setContributionDefault(memberId, amount, month);
      setDefaultWasSet(true);
    } catch (error) {
      setLocalError(error instanceof Error ? error.message : "Could not set monthly savings default.");
    } finally {
      setSavingDefault(false);
    }
  }

  function submit() {
    const lines: PayrollDeductionLineInput[] = [];

    if (isFinancial && Number(contribution) > 0) {
      lines.push({ category: "monthly_contribution", amount: Number(contribution) });
    }

    for (const row of loanRows) {
      const amount = Number(loanAmounts[row.key] || 0);
      if (amount > 0) {
        lines.push({ category: row.category, loan_id: row.loanId, amount });
      }
    }

    for (const [index, other] of otherLines.entries()) {
      const label = other.label.trim();
      const amount = Number(other.amount || 0);
      if (!label && amount === 0) continue;
      if (!label || amount <= 0) {
        setLocalError(`Other deduction ${index + 1} needs both a label and an amount.`);
        return;
      }
      lines.push({ category: "other", label, amount });
    }

    if (!editing && !memberId) {
      setLocalError("Choose a member.");
      return;
    }
    if (!lines.length) {
      setLocalError(
        isConflicted
          ? "No expected amounts to record. Use the Enter queue, which fills in what this member owes."
          : "Add at least one deduction line."
      );
      return;
    }

    setLocalError(null);
    if (editing) {
      form.save(
        {
          deduction_month: month,
          payroll_reference: reference.trim() || null,
          note: note.trim() || null,
          lines,
        },
        editing.id
      );
    } else {
      form.save({
        member_id: memberId,
        deduction_month: month,
        payroll_reference: reference.trim() || undefined,
        note: note.trim() || undefined,
        lines,
      });
    }
  }

  const heading = editing
    ? "Edit draft deduction"
    : prefill
      ? `Enter deduction — ${prefill.memberName}`
      : "New deduction";

  return (
    <Modal
      title={heading}
      onClose={form.close}
      busy={busy}
      testId="deduction-modal-backdrop"
      closeLabel="Close deduction form"
      maxWidth={820}
      hint="Closing this form discards anything you have not saved."
    >
      <div className="toolbar" style={{ marginBottom: 12 }}>
        <label>
          <span style={{ display: "block", fontSize: 12, color: "#555" }}>Member</span>
          <select
            aria-label="Member"
            data-initial-focus={!editing && !prefill ? "true" : undefined}
            value={memberId}
            disabled={Boolean(editing) || Boolean(prefill)}
            onChange={(e) => changeMember(e.target.value)}
          >
            <option value="">Select a member...</option>
            {form.members.map((member) => (
              <option key={member.id} value={member.id}>
                {member.psn} — {member.name}
              </option>
            ))}
            {prefill && !form.members.some((member) => member.id === prefill.memberId) && (
              <option value={prefill.memberId}>{prefill.memberName}</option>
            )}
          </select>
          {!form.members.length && !prefill && (
            <span style={{ display: "block", fontSize: 12, color: "#a33", marginTop: 4 }}>
              No members available — the Members module may be disabled.
            </span>
          )}
          {isConflicted && (
            <span style={{ display: "block", fontSize: 12, color: "#b45309", marginTop: 4 }}>
              ⚠ Conflict of interest — you can record the expected amounts, but another officer must
              approve any different amount and confirm the deduction.
            </span>
          )}
        </label>
        <label>
          <span style={{ display: "block", fontSize: 12, color: "#555" }}>Payroll month</span>
          <input
            type="month"
            aria-label="Deduction month"
            value={month}
            disabled={Boolean(prefill) && !editing}
            onChange={(e) => setMonth(e.target.value)}
          />
        </label>

        <label>
          <span style={{ display: "block", fontSize: 12, color: "#555" }}>Payroll reference</span>
          <input
            aria-label="Payroll reference"
            value={reference}
            onChange={(e) => setReference(e.target.value)}
            placeholder="e.g. PAY-2026-11"
          />
        </label>
      </div>

      <label style={{ display: "block", marginBottom: 12 }}>
        <span style={{ display: "block", fontSize: 12, color: "#555" }}>Note</span>
        <input
          aria-label="Note"
          value={note}
          onChange={(e) => setNote(e.target.value)}
          style={{ width: "100%" }}
        />
      </label>

      {isFinancial ? (
        <>
          <h3 style={{ marginBottom: 4 }}>Monthly savings</h3>
          <input
            aria-label="Monthly savings"
            data-initial-focus={editing || prefill ? "true" : undefined}
            type="number"
            min="0"
            step="0.01"
            value={contribution}
            disabled={isConflicted}
            onChange={(e) => setContribution(e.target.value)}
            placeholder="0.00"
          />
          {memberId && !isConflicted && (
            <button
              type="button"
              disabled={hasContributionDefault || savingDefault || Number(contribution) <= 0}
              onClick={() => void setSavingsDefault()}
              title={hasContributionDefault ? "This member's monthly savings default is already set" : undefined}
            >
              {savingDefault ? "Saving…" : hasContributionDefault ? "Default set" : "Set as default"}
            </button>
          )}
        </>
      ) : (
        <p style={{ color: "#666", fontSize: 14 }}>
          Non-financial member — no monthly savings. Anything they still
          owes goes under other deductions below.
        </p>
      )}

      <h3 style={{ marginBottom: 4, marginTop: 16 }}>Loan repayments</h3>
      {!memberId && <p style={{ color: "#666" }}>Select a member to see their active loans.</p>}
      {memberId && !loanRows.length && (
        <p style={{ color: "#666" }}>This member has no loan instalment due.</p>
      )}
      {loanRows.map((row) => (
        <div key={row.key} className="toolbar" style={{ marginBottom: 6 }}>
          <span style={{ flex: "1 1 220px", minWidth: 0 }}>{row.label}</span>
          <input
            aria-label={
              row.category === "loan_arrears"
                ? `Arrears catch-up for ${row.loanName}`
                : `Repayment for ${row.loanName}`
            }
            type="number"
            min="0"
            step="0.01"
            value={loanAmounts[row.key] ?? ""}
            disabled={isConflicted}
            onChange={(e) =>
              setLoanAmounts((current) => ({ ...current, [row.key]: e.target.value }))
            }
            placeholder="0.00"
          />
          {!fromQueue &&
            row.category === "loan_repayment" &&
            activeLoanIds.has(row.loanId) &&
            !catchUpLoans.includes(row.loanId) && (
              <button
                onClick={() => setCatchUpLoans((loans) => [...loans, row.loanId])}
              >
                Add arrears catch-up
              </button>
            )}
        </div>
      ))}

      {!isConflicted && (
        <>
          <h3 style={{ marginBottom: 4, marginTop: 16 }}>Other deductions</h3>
          {otherLines.map((line, index) => (
            <div key={index} className="toolbar" style={{ marginBottom: 6 }}>
              <input
                aria-label={`Other deduction ${index + 1} label`}
                value={line.label}
                onChange={(e) => updateOtherLine(index, { label: e.target.value })}
                onBlur={() => void syncRepeatingLine(index)}
                placeholder="Label, e.g. Welfare"
              />
              <input
                aria-label={`Other deduction ${index + 1} amount`}
                type="number"
                min="0"
                step="0.01"
                value={line.amount}
                onChange={(e) => updateOtherLine(index, { amount: e.target.value })}
                onBlur={() => void syncRepeatingLine(index)}
                placeholder="0.00"
              />
              <label style={{ display: "inline-flex", alignItems: "center", gap: 7 }}>
                <input
                  type="checkbox"
                  role="switch"
                  className={styles.repeatSwitchInput}
                  aria-label={`Repeat ${line.label || `other deduction ${index + 1}`} monthly`}
                  checked={line.repeatMonthly}
                  disabled={templateBusy.includes(String(index))}
                  onChange={(e) => void toggleOtherRepeat(index, e.target.checked)}
                />
                <span className={styles.repeatSwitchTrack} aria-hidden="true" />
                <span>Repeat monthly</span>
              </label>
              <button
                onClick={() => setOtherLines((current) => current.filter((_, i) => i !== index))}
              >
                Remove
              </button>
            </div>
          ))}
          <button onClick={() => setOtherLines((current) => [...current, { label: "", amount: "", repeatMonthly: false }])}>
            Add other deduction
          </button>
        </>
      )}

      {localError && <p style={{ color: "crimson", fontWeight: 600 }}>{localError}</p>}

      <div className="toolbar" style={{ marginTop: 16 }}>
        <button
          disabled={busy}
          onClick={submit}
          title={
            isConflicted
              ? "You can record the expected amounts; another officer must approve any different amount and confirm the deduction"
              : undefined
          }
        >
          {editing ? "Save draft" : "Create draft"}
        </button>
        <button disabled={busy} onClick={form.close}>
          Cancel
        </button>
      </div>
    </Modal>
  );
}
