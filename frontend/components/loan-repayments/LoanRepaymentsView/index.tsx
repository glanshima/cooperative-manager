import FilterNotice from "@/components/ui/FilterNotice";
import StatusMessage from "@/components/ui/StatusMessage";
import PageSkeleton from "@/components/ui/PageSkeleton";
import type { LoanRepaymentsPageModel } from "../hooks/useLoanRepaymentsPage";
import RepaymentReviewPanel from "../RepaymentReviewPanel";
import RepaymentsTable from "../RepaymentsTable";
import introStyles from "@/components/ui/AdminPageIntro.module.css";

export default function LoanRepaymentsView({ model }: { model: LoanRepaymentsPageModel }) {
  if (model.loading) {
    return <PageSkeleton />;
  }

  return (
    <main className="page page--1000">
      <div className="page-header">
        <div>
          <h1>Loan Repayments</h1>
          <p className={introStyles.description}>Review repayment evidence, verify payments, and inspect repayment history where your role allows.</p>
        </div>
      </div>

      {model.filter.awaitingOnly && model.filter.canViewHistory && (
        <FilterNotice onClear={model.filter.clear}>
          Showing repayments awaiting verification.
        </FilterNotice>
      )}
      {model.filter.awaitingOnly && !model.filter.canViewHistory && (
        <p>Your role can review repayments awaiting verification, but not repayment history.</p>
      )}

      {model.feedback.error && (
        <StatusMessage tone="error">{model.feedback.error}</StatusMessage>
      )}

      <RepaymentsTable table={model.table} />
      <RepaymentReviewPanel review={model.review} />
    </main>
  );
}
