import StatusMessage from "@/components/ui/StatusMessage";
import PageSkeleton from "@/components/ui/PageSkeleton";
import type { RolesPageModel } from "../hooks/useRolesPage";
import CreateRoleForm from "../CreateRoleForm";
import RoleEditor from "../RoleEditor";
import introStyles from "@/components/ui/AdminPageIntro.module.css";

export default function RolesView({ model }: { model: RolesPageModel }) {
  if (model.loading) {
    return <PageSkeleton />;
  }

  return (
    <main className="page page--900">
      <div className="page-header">
        <h1>Roles &amp; Permissions</h1>
        <div className="toolbar">
          <a href="/admin/users">Users</a>
          <a href="/admin/offices">Offices</a>
          <a href="/admin/audit">Audit log</a>
        </div>
      </div>
      <p className={introStyles.description}>
        A Role is a reusable bundle of permissions. Assign roles to staff accounts on the Users page. The
        permission list itself comes from the approved Phase 1 catalogue; which roles hold which
        permissions is fully configurable here.
      </p>

      {model.feedback.error && (
        <StatusMessage tone="error">{model.feedback.error}</StatusMessage>
      )}

      <CreateRoleForm create={model.create} />

      {model.list.items.map((role) => (
        <RoleEditor
          key={role.id}
          role={role}
          permissions={model.list.permissions}
          categories={model.list.categories}
          edit={model.edit}
        />
      ))}
    </main>
  );
}
