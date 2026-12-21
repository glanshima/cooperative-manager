import StatusMessage from "@/components/ui/StatusMessage";
import type { LoansPageModel } from "../hooks/useLoansPage";
import DisburseLoanForm from "../DisburseLoanForm";
import LoansTable from "../LoansTable";
import LoanTypesManager from "../LoanTypesManager";
import introStyles from "@/components/ui/AdminPageIntro.module.css";

export default function LoansView({ model }: { model: LoansPageModel }) {
  return (
    <main className="page page--1100">
      <div className="page-header">
        <div>
          <h1>Loans</h1>
          <p className={introStyles.description}>Manage loan types, disburse approved loans, and review existing loan accounts.</p>
        </div>
      </div>

      {model.feedback.error && (
        <StatusMessage tone="error">Error: {model.feedback.error}</StatusMessage>
      )}

      <section style={{ marginBottom: 16 }}>
        <button onClick={model.types.toggleManager}>
          {model.types.showManager ? "Hide" : "Manage"} loan types
        </button>
      </section>

      {model.types.showManager && <LoanTypesManager types={model.types} />}

      <DisburseLoanForm disburse={model.disburse} />
      <LoansTable table={model.table} />
    </main>
  );
}
