import { Fragment } from "react";
import Table from "@/components/ui/Table";
import type { DashboardPageModel } from "../hooks/useDashboardPage";
import ApplicationScheduleDialog from "./ApplicationScheduleDialog";

export default function ApplicationsSection({
  applications,
}: {
  applications: DashboardPageModel["applications"];
}) {
  const { items, startScheduleAction, onResume, onStartReapply } = applications;

  return (
    <section style={{ marginBottom: 24 }}>
      <h2>My applications</h2>
      {items.length === 0 ? (
        <p>No applications yet.</p>
      ) : (
        <Table>
          <thead>
            <tr style={{ textAlign: "left", borderBottom: "2px solid #333" }}>
              <th>Loan type</th>
              <th>Requested</th>
              <th>Tenure req.</th>
              <th>Approved</th>
              <th>Payment</th>
              <th>Status</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {items.map((a) => {
              const rejectionNote =
                a.payment_status === "rejected"
                  ? a.payment_rejection_reason
                  : a.status === "rejected"
                  ? a.admin_notes
                  : null;
              const active =
                a.status === "pending" || (a.status === "approved" && !a.resulting_loan_id);
              const canSuspend =
                active && a.payment_status === "verified" && Boolean(a.fee_expires_on);
              const canReapply =
                (a.status === "rejected" || a.status === "expired") && a.can_reapply;
              return (
                <Fragment key={a.id}>
                  <tr
                    style={{
                      borderBottom:
                        rejectionNote || a.suspended_until || a.fee_expires_on || a.fee_forfeited_at
                          ? "none"
                          : "1px solid #eee",
                    }}
                  >
                    <td>{a.loan_type_name}</td>
                    <td>{a.requested_amount}</td>
                    <td>{a.requested_tenure_months ? `${a.requested_tenure_months}mo` : "default"}</td>
                    <td>{a.approved_amount || "—"}</td>
                    <td>{a.payment_status}</td>
                    <td>{a.status}</td>
                    <td>
                      {active && (
                        <>
                          <button
                            onClick={() =>
                              startScheduleAction({ kind: "reschedule", application: a })
                            }
                          >
                            Reschedule
                          </button>{" "}
                          {canSuspend && (
                            <button
                              onClick={() =>
                                startScheduleAction({ kind: "suspend", application: a })
                              }
                            >
                              Suspend
                            </button>
                          )}{" "}
                          <button
                            onClick={() =>
                              startScheduleAction({ kind: "cancel", application: a })
                            }
                          >
                            Cancel
                          </button>
                        </>
                      )}
                      {a.status === "suspended" && (
                        <button onClick={() => onResume(a.id)}>Resume now</button>
                      )}
                      {canReapply && <button onClick={() => onStartReapply(a)}>Reapply</button>}
                    </td>
                  </tr>
                  {(rejectionNote || a.suspended_until || a.fee_expires_on || a.fee_forfeited_at) && (
                    <tr style={{ borderBottom: "1px solid #eee" }}>
                      <td colSpan={7} style={{ color: "#b91c1c", fontSize: 13, paddingBottom: 8 }}>
                        {rejectionNote && <div>Reason: {rejectionNote}</div>}
                        {a.suspended_until && <div>Resumes on {a.suspended_until}.</div>}
                        {a.fee_expires_on && <div>Fee valid through {a.fee_expires_on}.</div>}
                        {a.fee_forfeited_at && <div>Fee forfeited; a new fee is required.</div>}
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </Table>
      )}
      <ApplicationScheduleDialog dialog={applications} />
    </section>
  );
}
