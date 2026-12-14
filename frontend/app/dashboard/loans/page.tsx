"use client";

import LoansView from "@/components/dashboard/LoansView";
import { useDashboardPage } from "@/components/dashboard/hooks/useDashboardPage";
import { useAuth } from "@/lib/useAuth";

export default function MemberLoansPage() {
  const { user, loading: authLoading, logout } = useAuth({
    requireAuth: true,
    requirePasswordChanged: true,
    requireRole: "member",
  });
  const model = useDashboardPage(authLoading, user, logout);

  if (authLoading || model.loading) return <main className="page">Loading...</main>;

  return <LoansView model={model} />;
}
