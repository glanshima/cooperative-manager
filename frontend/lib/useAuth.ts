"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

import { useSession } from "@/components/auth/SessionProvider";
import { getToken } from "./api/client";

interface UseAuthOptions {
  /** Redirect to /login if there's no valid session at all. */
  requireAuth?: boolean;
  /** Redirect to /change-password if the user hasn't reset their temp password yet. */
  requirePasswordChanged?: boolean;
  /** Redirect to / if the logged-in user isn't this role. */
  requireRole?: "admin" | "member";
}

export function useAuth(options: UseAuthOptions = {}) {
  const router = useRouter();
  const { user, loading, logout } = useSession();
  const { requireAuth, requirePasswordChanged, requireRole } = options;

  useEffect(() => {
    if (loading) return;
    if (!user) {
      if (requireAuth && !getToken()) router.replace("/login");
      return;
    }
    if (requirePasswordChanged && user.must_change_password) {
      router.replace("/change-password");
      return;
    }
    if (requireRole && user.role !== requireRole) {
      router.replace("/");
    }
  }, [loading, user, requireAuth, requirePasswordChanged, requireRole, router]);

  return { user, loading, logout };
}
