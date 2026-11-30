import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";

import {
  listLoanApplications,
  submitLoanApplication,
  listLoanTypes,
  listLoans,
  listRepaymentsForLoan,
  getMemberLoanBalance,
  getMyMemberRecord,
  getMySavings,
  getMyDeductions,
  getNotifications,
  getSettings,
  fileToBase64,
  submitRepayment,
  submitFeePayment,
  cancelApplication,
  rescheduleApplication,
  suspendLoanApplication,
  resumeLoanApplication,
  reapplyLoanApplication,
  LoanApplication,
  LoanType,
  Loan,
  LoanRepayment,
  Member,
  MemberDeductions,
  MemberLoanBalance,
  MemberSavings,
  NotificationPage,
  Settings,
  CurrentUser,
} from "@/lib/api";
import { currentMonth, monthLabel } from "@/lib/month";
import { computeLoanPreview, resolveTypeInterestTerms } from "@/lib/loanMath";

export type LoanApplicationStep = 1 | 2 | 3 | 4;

export type LoanApplicationFormValues = {
  loan_type_id: string;
  requested_amount: number;
  requested_tenure_months: number | "";
  preferred_disbursement_date: string;
  use_default_account: boolean;
  alternate_bank_name: string;
  alternate_account_name: string;
  alternate_account_number: string;
  member_notes: string;
  payment_reference: string;
};

/** One row of the dashboard's recent-activity list, built only from
 *  authoritative records: a loan's own disbursement, an application's own
 *  request, a repayment's own claim. Never a running balance -- the member
 *  side has no ledger series to derive one from. */
export type DashboardActivityItem = {
  id: string;
  date: string;
  title: string;
  detail: string | null;
  amount: string;
  direction: "received" | "paid" | "requested";
  status: string | null;
};

export type ApplicationScheduleAction =
  | { kind: "reschedule"; application: LoanApplication }
  | { kind: "suspend"; application: LoanApplication }
  | { kind: "cancel"; application: LoanApplication };

export const EMPTY_APPLICATION_FORM: LoanApplicationFormValues = {
  loan_type_id: "",
  requested_amount: 0,
  requested_tenure_months: "",
  preferred_disbursement_date: "",
  use_default_account: true,
  alternate_bank_name: "",
  alternate_account_name: "",
  alternate_account_number: "",
  member_notes: "",
  payment_reference: "",
};

export function useDashboardPage(authLoading: boolean, user: CurrentUser | null, logout: () => void) {
  const [member, setMember] = useState<Member | null>(null);
  const [applications, setApplications] = useState<LoanApplication[]>([]);
  const [loans, setLoans] = useState<Loan[]>([]);
  const [loanTypes, setLoanTypes] = useState<LoanType[]>([]);
  const [repayments, setRepayments] = useState<LoanRepayment[]>([]);
  const [settings, setSettings] = useState<Settings | null>(null);

  const [savings, setSavings] = useState<MemberSavings | null>(null);
  const [deductions, setDeductions] = useState<MemberDeductions | null>(null);
  const [loanBalance, setLoanBalance] = useState<MemberLoanBalance | null>(null);
  const [notifications, setNotifications] = useState<NotificationPage | null>(null);

  const [form, setForm] = useState<LoanApplicationFormValues>(EMPTY_APPLICATION_FORM);
  const [receiptFile, setReceiptFileState] = useState<File | null>(null);
  const [showApplyForm, setShowApplyForm] = useState(false);
  const [applicationStep, setApplicationStep] = useState<LoanApplicationStep>(1);
  const [applicationError, setApplicationError] = useState<string | null>(null);
  const [applicationSubmitting, setApplicationSubmitting] = useState(false);
  const [scheduleAction, setScheduleAction] = useState<ApplicationScheduleAction | null>(null);
  const [scheduleDate, setScheduleDate] = useState("");
  const [scheduleError, setScheduleError] = useState<string | null>(null);
  const [scheduleSubmitting, setScheduleSubmitting] = useState(false);
  const scheduleInFlight = useRef(false);

  const [servicingLoanId, setServicingLoanId] = useState<string | null>(null);
  const [reapplyFromId, setReapplyFromId] = useState<string | null>(null);
  const [repayAmount, setRepayAmountState] = useState(0);
  const [repayMonth, setRepayMonthState] = useState(currentMonth());
  const [repayReference, setRepayReferenceState] = useState("");
  const [repayReceiptFile, setRepayReceiptFileState] = useState<File | null>(null);
  const [repaymentIdempotencyKey, setRepaymentIdempotencyKey] = useState("");
  const [repaymentSubmitting, setRepaymentSubmitting] = useState(false);
  const repaymentInFlight = useRef(false);

  const [feePayingLoanId, setFeePayingLoanId] = useState<string | null>(null);
  const [feeReference, setFeeReference] = useState("");
  const [feeReceiptFile, setFeeReceiptFile] = useState<File | null>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  async function refresh() {
    setLoading(true);
    setError(null);
    try {
      const [memberData, settingsData] = await Promise.all([
        getMyMemberRecord(),
        getSettings(),
      ]);
      setMember(memberData);
      setSettings(settingsData);

      const loansEnabledNow = Boolean(settingsData.loans_module_enabled);
      const deductionsEnabledNow = Boolean(settingsData.deductions_module_enabled);

      // Each dashboard figure is its own read: a failed savings lookup must
      // not blank the loan card, and vice versa. Null renders as an
      // unavailable state, never as zero.
      setSavings(await getMySavings().catch(() => null));
      setNotifications(await getNotifications({ limit: 3 }).catch(() => null));
      setDeductions(
        deductionsEnabledNow ? await getMyDeductions(currentMonth()).catch(() => null) : null
      );
      setLoanBalance(
        loansEnabledNow ? await getMemberLoanBalance(memberData.id).catch(() => null) : null
      );

      if (loansEnabledNow) {
        const [appsData, loansData, typesData] = await Promise.all([
          listLoanApplications(),
          listLoans(),
          listLoanTypes(),
        ]);
        setApplications(appsData);
        setLoans(loansData);
        setLoanTypes(typesData);
        const repaymentLists = await Promise.all(
          loansData.map((loan) => listRepaymentsForLoan(loan.id).catch(() => []))
        );
        setRepayments(repaymentLists.flat());
      } else {
        setApplications([]);
        setLoans([]);
        setLoanTypes([]);
        setRepayments([]);
      }
    } catch (e: any) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (!authLoading && user) refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [authLoading, user]);

  function setFormField<K extends keyof LoanApplicationFormValues>(
    key: K,
    value: LoanApplicationFormValues[K]
  ) {
    setForm((current) => ({ ...current, [key]: value }));
    setApplicationError(null);
  }

  function setReceiptFile(file: File | null) {
    setReceiptFileState(file);
    setApplicationError(null);
  }

  function resetApplicationDraft() {
    setForm(EMPTY_APPLICATION_FORM);
    setReceiptFileState(null);
    setApplicationStep(1);
    setApplicationError(null);
    setReapplyFromId(null);
  }

  function openApplyForm() {
    if (showApplyForm) return;
    resetApplicationDraft();
    setShowApplyForm(true);
  }

  function closeApplyForm() {
    resetApplicationDraft();
    setShowApplyForm(false);
  }

  function validateApplicationStep(step: LoanApplicationStep): string | null {
    if (step === 1) {
      if (!form.loan_type_id) return "Choose a loan type.";
      if (!form.requested_amount || form.requested_amount <= 0) {
        return "Enter the amount you want to request.";
      }
      if (form.requested_tenure_months !== "") {
        const defaultTenure = selectedType?.tenure_months ?? 0;
        if (
          form.requested_tenure_months <= 0 ||
          form.requested_tenure_months > defaultTenure
        ) {
          return `Choose a tenure between 1 and ${defaultTenure} months.`;
        }
      }
    }
    if (
      step === 2 &&
      !form.use_default_account &&
      (!form.alternate_bank_name.trim() ||
        !form.alternate_account_name.trim() ||
        !form.alternate_account_number.trim())
    ) {
      return "Enter the bank name, account name and account number, or use your account on file.";
    }
    if (step === 3) {
      if (!form.payment_reference.trim()) return "Enter your bank transfer reference.";
      if (!receiptFile) return "Attach your payment receipt.";
    }
    return null;
  }

  function goToApplicationStep(nextStep: LoanApplicationStep) {
    if (nextStep > applicationStep) {
      for (let step = applicationStep; step < nextStep; step += 1) {
        const message = validateApplicationStep(step as LoanApplicationStep);
        if (message) {
          setApplicationError(message);
          return;
        }
      }
    }
    setApplicationError(null);
    setApplicationStep(nextStep);
  }

  async function handleSubmitApplication(e: FormEvent) {
    e.preventDefault();
    if (applicationStep !== 4) {
      goToApplicationStep((applicationStep + 1) as 2 | 3 | 4);
      return;
    }
    setError(null);
    setSuccess(null);

    for (const step of [1, 2, 3] as const) {
      const message = validateApplicationStep(step);
      if (message) {
        setApplicationStep(step);
        setApplicationError(message);
        return;
      }
    }
    if (!receiptFile) return;

    setApplicationSubmitting(true);
    setApplicationError(null);
    try {
      const base64 = await fileToBase64(receiptFile);
      const commonFields = {
        requested_amount: form.requested_amount,
        requested_tenure_months: form.requested_tenure_months || undefined,
        preferred_disbursement_date: form.preferred_disbursement_date || undefined,
        use_default_account: form.use_default_account,
        alternate_bank_name: form.use_default_account ? undefined : form.alternate_bank_name,
        alternate_account_name: form.use_default_account ? undefined : form.alternate_account_name,
        alternate_account_number: form.use_default_account
          ? undefined
          : form.alternate_account_number,
        member_notes: form.member_notes,
        payment_reference: form.payment_reference,
        receipt_image_base64: base64,
        receipt_content_type: receiptFile.type,
      };

      if (reapplyFromId) {
        await reapplyLoanApplication(reapplyFromId, commonFields);
        setSuccess("Reapplication submitted. It will be reviewed once your payment is verified.");
      } else {
        await submitLoanApplication({ loan_type_id: form.loan_type_id, ...commonFields });
        setSuccess("Application submitted. It will be reviewed once your payment is verified.");
      }
      setForm(EMPTY_APPLICATION_FORM);
      setReceiptFileState(null);
      setShowApplyForm(false);
      setApplicationStep(1);
      setReapplyFromId(null);
      await refresh();
    } catch (e: any) {
      setApplicationError(e.message);
    } finally {
      setApplicationSubmitting(false);
    }
  }

  function handleStartReapply(app: LoanApplication) {
    setReapplyFromId(app.id);
    setReceiptFileState(null);
    setApplicationStep(1);
    setApplicationError(null);
    setForm({
      ...EMPTY_APPLICATION_FORM,
      loan_type_id: app.loan_type_id,
      requested_amount: parseFloat(app.requested_amount),
      requested_tenure_months: app.requested_tenure_months || "",
    });
    setShowApplyForm(true);
  }

  function startScheduleAction(action: ApplicationScheduleAction) {
    setScheduleAction(action);
    setScheduleDate(
      action.kind === "suspend"
        ? action.application.fee_expires_on || ""
        : action.application.preferred_disbursement_date || ""
    );
    setScheduleError(null);
  }

  function closeScheduleAction() {
    if (scheduleInFlight.current) return;
    setScheduleAction(null);
    setScheduleDate("");
    setScheduleError(null);
  }

  async function submitScheduleAction() {
    if (!scheduleAction || scheduleInFlight.current) return;
    if (scheduleAction.kind !== "cancel" && !scheduleDate) {
      setScheduleError("Choose a date.");
      return;
    }

    scheduleInFlight.current = true;
    setScheduleSubmitting(true);
    setScheduleError(null);
    setError(null);
    setSuccess(null);
    try {
      const { kind, application } = scheduleAction;
      if (kind === "cancel") {
        await cancelApplication(application.id);
        setSuccess("Application cancelled. Any verified fee has been forfeited.");
      } else if (kind === "reschedule") {
        await rescheduleApplication(application.id, scheduleDate);
        setSuccess("Preferred disbursement date updated.");
      } else {
        await suspendLoanApplication(application.id, scheduleDate);
        setSuccess(`Application suspended until ${scheduleDate}.`);
      }
      setScheduleAction(null);
      setScheduleDate("");
      setScheduleError(null);
      await refresh();
    } catch (e: any) {
      setScheduleError(e.message);
    } finally {
      scheduleInFlight.current = false;
      setScheduleSubmitting(false);
    }
  }

  async function handleResume(id: string) {
    setError(null);
    setSuccess(null);
    try {
      await resumeLoanApplication(id);
      setSuccess("Application resumed.");
      await refresh();
    } catch (e: any) {
      setError(e.message);
    }
  }

  function setRepayAmount(amount: number) {
    setRepayAmountState(amount);
    setRepaymentIdempotencyKey(crypto.randomUUID());
  }

  function setRepayMonth(month: string) {
    setRepayMonthState(month);
    setRepaymentIdempotencyKey(crypto.randomUUID());
  }

  function setRepayReference(reference: string) {
    setRepayReferenceState(reference);
    setRepaymentIdempotencyKey(crypto.randomUUID());
  }

  function setRepayReceiptFile(file: File | null) {
    setRepayReceiptFileState(file);
    setRepaymentIdempotencyKey(crypto.randomUUID());
  }

  function handleStartRepayment(loan: Loan) {
    setServicingLoanId(loan.id);
    setRepayAmountState(parseFloat(loan.monthly_installment));
    setRepayMonthState(currentMonth());
    setRepayReferenceState("");
    setRepayReceiptFileState(null);
    setRepaymentIdempotencyKey(crypto.randomUUID());
  }

  async function handleSubmitRepayment(e: FormEvent) {
    e.preventDefault();
    if (!servicingLoanId || repaymentInFlight.current) return;
    setError(null);
    setSuccess(null);

    if (!repayReceiptFile) {
      setError("Please attach your payment receipt.");
      return;
    }
    if (!repayMonth) {
      setError("Choose the month this payment covers.");
      return;
    }

    repaymentInFlight.current = true;
    setRepaymentSubmitting(true);
    try {
      const base64 = await fileToBase64(repayReceiptFile);
      await submitRepayment(
        servicingLoanId,
        {
          amount_claimed: repayAmount,
          payment_month: repayMonth,
          payment_reference: repayReference,
          receipt_image_base64: base64,
          receipt_content_type: repayReceiptFile.type,
        },
        repaymentIdempotencyKey
      );
      setSuccess("Repayment submitted for verification.");
      setServicingLoanId(null);
      setRepayAmountState(0);
      setRepayMonthState(currentMonth());
      setRepayReferenceState("");
      setRepayReceiptFileState(null);
      setRepaymentIdempotencyKey("");
      await refresh();
    } catch (e: any) {
      setError(e.message);
    } finally {
      repaymentInFlight.current = false;
      setRepaymentSubmitting(false);
    }
  }

  function handleStartFeePayment(loan: Loan) {
    setFeePayingLoanId(loan.id);
    setFeeReference("");
    setFeeReceiptFile(null);
  }

  async function handleSubmitFeePayment(e: FormEvent) {
    e.preventDefault();
    if (!feePayingLoanId) return;
    setError(null);
    setSuccess(null);
    if (!feeReceiptFile) {
      setError("Please attach your payment receipt.");
      return;
    }
    try {
      const base64 = await fileToBase64(feeReceiptFile);
      await submitFeePayment(feePayingLoanId, {
        payment_reference: feeReference,
        receipt_image_base64: base64,
        receipt_content_type: feeReceiptFile.type,
      });
      setSuccess("Fee payment submitted for verification.");
      setFeePayingLoanId(null);
      setFeeReference("");
      setFeeReceiptFile(null);
      await refresh();
    } catch (e: any) {
      setError(e.message);
    }
  }

  const applyableTypes = loanTypes.filter((t) => t.is_active && t.open_for_application);
  const selectedType = applyableTypes.find((t) => t.id === form.loan_type_id);

  const previewTenure = form.requested_tenure_months || selectedType?.tenure_months || 0;
  const typeTerms = resolveTypeInterestTerms(
    selectedType,
    settings?.loan_interest_mode,
    settings?.loan_interest_spread_months
  );
  const preview = computeLoanPreview(
    form.requested_amount,
    selectedType ? parseFloat(selectedType.interest_rate) : 0,
    previewTenure,
    typeTerms.mode,
    typeTerms.spreadMonths,
    parseFloat(settings?.loan_form_fee ?? "0")
  );

  const activity: DashboardActivityItem[] = [
    ...applications.map((app) => ({
      id: `application-${app.id}`,
      date: app.created_at,
      title: "Loan application",
      detail: app.requested_tenure_months ? `${app.requested_tenure_months} months` : null,
      amount: app.requested_amount,
      direction: "requested" as const,
      status: app.status,
    })),
    ...loans.map((loan) => ({
      id: `loan-${loan.id}`,
      date: loan.disbursement_date,
      title: "Loan disbursed",
      detail: loan.loan_type_name ?? null,
      amount: loan.net_disbursed,
      direction: "received" as const,
      status: null,
    })),
    ...repayments.map((repayment) => ({
      id: `repayment-${repayment.id}`,
      date: repayment.created_at,
      title: "Loan repayment",
      detail: repayment.payment_month ? monthLabel(repayment.payment_month) : null,
      amount: repayment.amount_claimed,
      direction: "paid" as const,
      status: repayment.status,
    })),
  ]
    .sort((a, b) => new Date(b.date).getTime() - new Date(a.date).getTime())
    .slice(0, 6);

  return {
    auth: { user, logout },
    loading,
    member,
    // Profile-photo mutations return the updated record; this patches it
    // straight into state so the shell avatar and card react without a
    // full re-read.
    setMember,
    settings,
    deductionsEnabled: settings ? settings.deductions_module_enabled : false,
    summary: { savings, deductions, loanBalance, notifications, activity },
    loansEnabled: settings ? settings.loans_module_enabled : true,
    feedback: { error, success },
    apply: {
      showForm: showApplyForm,
      open: openApplyForm,
      close: closeApplyForm,
      step: applicationStep,
      goToStep: goToApplicationStep,
      error: applicationError,
      submitting: applicationSubmitting,
      form,
      setField: setFormField,
      receiptFile,
      setReceiptFile,
      submit: handleSubmitApplication,
      applyableTypes,
      selectedType,
      preview: {
        tenure: previewTenure,
        mode: typeTerms.mode,
        spreadMonths: typeTerms.spreadMonths,
        interest: preview.interest,
        fee: preview.fee,
        netDisbursed: preview.netDisbursed,
        totalRepayable: preview.totalRepayable,
        installment: preview.installment,
        interestInstallment: preview.interestInstallment,
      },
    },
    applications: {
      items: applications,
      scheduleAction,
      scheduleDate,
      setScheduleDate,
      scheduleError,
      scheduleSubmitting,
      startScheduleAction,
      closeScheduleAction,
      submitScheduleAction,
      onResume: handleResume,
      onStartReapply: handleStartReapply,
    },
    loans: {
      items: loans,
      servicingLoanId,
      repayAmount,
      setRepayAmount,
      repayMonth,
      setRepayMonth,
      repayReference,
      setRepayReference,
      repayReceiptFile,
      setRepayReceiptFile,
      submitting: repaymentSubmitting,
      startRepayment: handleStartRepayment,
      submitRepayment: handleSubmitRepayment,
      cancelRepayment: () => {
        if (repaymentInFlight.current) return;
        setServicingLoanId(null);
        setRepaymentIdempotencyKey("");
      },
      feePayingLoanId,
      feeReference,
      setFeeReference,
      feeReceiptFile,
      setFeeReceiptFile,
      startFeePayment: handleStartFeePayment,
      submitFeePayment: handleSubmitFeePayment,
      cancelFeePayment: () => setFeePayingLoanId(null),
    },
  };
}

export type DashboardPageModel = ReturnType<typeof useDashboardPage>;
