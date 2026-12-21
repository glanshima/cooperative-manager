import StatusMessage from "@/components/ui/StatusMessage";
import type { AdminUsersPageModel } from "../hooks/useAdminUsersPage";
import CreateStaffForm from "../CreateStaffForm";
import StaffTable from "../StaffTable";
import styles from "./AdminUsersView.module.css";

export default function AdminUsersView({ model }: { model: AdminUsersPageModel }) {
  return (
    <main className="page page--1000">
      <div className="page-header">
        <div>
          <h1>Staff / Admin Users</h1>
          <p className={styles.subtitle}>Manage staff accounts, member links, and assigned roles.</p>
        </div>
        <div className="toolbar">
          <a href="/admin/offices">Offices</a>
          <a href="/admin/roles">Roles</a>
          <a href="/admin/audit">Audit log</a>
        </div>
      </div>

      {model.feedback.actionError && (
        <StatusMessage tone="error" onDismiss={model.feedback.dismissActionError} dismissLabel="Dismiss staff account error">
          {model.feedback.actionError}
        </StatusMessage>
      )}
      {model.feedback.success && <StatusMessage tone="success">{model.feedback.success}</StatusMessage>}
      {model.feedback.listError && (
        <StatusMessage tone="error">Unable to load staff accounts: {model.feedback.listError}</StatusMessage>
      )}

      <CreateStaffForm create={model.create} membersEnabled={model.membersEnabled} />
      <StaffTable table={model.table} membersEnabled={model.membersEnabled} />
    </main>
  );
}
