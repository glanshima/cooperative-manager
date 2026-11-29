import Modal from "@/components/ui/Modal";
import type { DashboardPageModel } from "../hooks/useDashboardPage";

export default function ApplicationScheduleDialog({
  dialog,
}: {
  dialog: DashboardPageModel["applications"];
}) {
  const action = dialog.scheduleAction;
  if (!action) return null;

  const isCancellation = action.kind === "cancel";
  const title = isCancellation
    ? "Cancel loan application?"
    : action.kind === "reschedule"
      ? "Change disbursement date"
      : "Suspend loan application";
  const confirmLabel = isCancellation
    ? "Cancel application"
    : action.kind === "reschedule"
      ? "Update date"
      : "Suspend application";

  return (
    <Modal
      title={title}
      onClose={dialog.closeScheduleAction}
      busy={dialog.scheduleSubmitting}
      closeLabel="Close application action"
      maxWidth={560}
    >
      {isCancellation ? (
        <div className="notice notice--error" role="note" style={{ marginBottom: 16 }}>
          <strong>
            {action.application.payment_status === "verified"
              ? "Your verified loan fee will be forfeited."
              : "Cancelling ends this application and its review."}
          </strong>
          <p>
            {action.application.payment_status === "verified"
              ? "It will not be refunded and cannot be reused for another application. If you only need a different disbursement date, choose Reschedule instead."
              : "If your fee has not yet been verified, there may be no verified fee to forfeit. If you only need a different disbursement date, choose Reschedule instead."}
          </p>
        </div>
      ) : (
        <>
          <p>
            {action.kind === "reschedule"
              ? "Keep this application active and choose a new preferred disbursement date. Its payment, review stage and fee deadline stay unchanged."
              : "Pause this same application until your chosen date. It resumes automatically without another fee payment."}
          </p>
          <label style={{ display: "grid", gap: 6 }}>
            <span>
              {action.kind === "reschedule"
                ? "New preferred disbursement date"
                : "Resume application on"}
            </span>
            <input
              type="date"
              data-initial-focus
              required
              value={dialog.scheduleDate}
              min={action.kind === "suspend" ? tomorrow() : undefined}
              max={
                action.kind === "suspend"
                  ? action.application.fee_expires_on || undefined
                  : undefined
              }
              disabled={dialog.scheduleSubmitting}
              onChange={(event) => dialog.setScheduleDate(event.target.value)}
            />
          </label>
          {action.kind === "suspend" && (
            <p style={{ color: "var(--text-muted)", fontSize: 14 }}>
              The resume date must be on or before{" "}
              {action.application.fee_expires_on || "the fee deadline"}. After that date the
              unused fee is forfeited and a new application is required.
            </p>
          )}
        </>
      )}
      {dialog.scheduleError && (
        <p className="notice notice--error" role="alert" style={{ marginTop: 12 }}>
          {dialog.scheduleError}
        </p>
      )}
      <div className="toolbar toolbar--end" style={{ marginTop: 16 }}>
        <button
          type="button"
          data-initial-focus={isCancellation}
          disabled={dialog.scheduleSubmitting}
          onClick={dialog.closeScheduleAction}
        >
          Keep application
        </button>
        <button
          type="button"
          className={isCancellation ? "btn btn-danger" : "btn btn-primary"}
          disabled={dialog.scheduleSubmitting}
          onClick={dialog.submitScheduleAction}
        >
          {dialog.scheduleSubmitting ? "Working…" : confirmLabel}
        </button>
      </div>
    </Modal>
  );
}

function tomorrow() {
  const date = new Date();
  date.setDate(date.getDate() + 1);
  return date.toLocaleDateString("en-CA");
}
