import FilterNotice from "@/components/ui/FilterNotice";
import StatusMessage from "@/components/ui/StatusMessage";
import PageSkeleton from "@/components/ui/PageSkeleton";
import type { LoanApplicationsPageModel } from "../hooks/useLoanApplicationsPage";
import ApplicationsTable from "../ApplicationsTable";
import ApplicationReviewPanel from "../ApplicationReviewPanel";
import styles from "./LoanApplicationsView.module.css";

const FILTER_LABELS = {
  review: "Showing applications awaiting review.",
  payment: "Showing application fees awaiting verification.",
} as const;

const VIEWS = [
  { key: "pending", label: "Pending" },
  { key: "approved", label: "Approved / awaiting disbursement" },
  { key: "suspended", label: "Suspended" },
  { key: "expired", label: "Expired / fee forfeited" },
  { key: "rejected", label: "Rejected" },
  { key: "cancelled", label: "Cancelled" },
  { key: "all", label: "All" },
] as const;

export default function LoanApplicationsView({ model }: { model: LoanApplicationsPageModel }) {
  if (model.loading) {
    return <PageSkeleton />;
  }

  return (
    <main className="page page--1000">
      <div className={`page-header ${styles.pageHeader}`}>
        <div>
          <h1>Loan Applications</h1>
          <p>Review requests, track decisions, and see applications awaiting disbursement.</p>
        </div>
      </div>

      {(model.filter.current === "review" || model.filter.current === "payment") && (
        <FilterNotice onClear={model.filter.clear}>
          {FILTER_LABELS[model.filter.current]}
        </FilterNotice>
      )}

      <div className={styles.viewPicker} role="group" aria-label="Application views">
        {VIEWS.map((view) => (
          <button
            key={view.key}
            type="button"
            aria-pressed={model.filter.current === view.key}
            onClick={() => model.filter.set(view.key)}
            className={styles.viewButton}
          >
            {view.label}
          </button>
        ))}
      </div>

      {model.feedback.error && (
        <StatusMessage tone="error">{model.feedback.error}</StatusMessage>
      )}

      <ApplicationsTable table={model.table} />
      <ApplicationReviewPanel review={model.review} />
    </main>
  );
}
