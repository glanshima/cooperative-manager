import { apiFetch, setToken, clearToken } from "./client";
import { clearStoredSessionStatus, storeSessionStatus } from "../session";

export type UserRole = "admin" | "member";

export interface SessionStatus {
  expires_at: string;
  idle_expires_at: string;
  warning_at: string;
  last_activity_at?: string | null;
  server_time: string;
  idle_timeout_seconds: number;
  can_continue: boolean;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  role: UserRole;
  must_change_password: boolean;
  session: SessionStatus;
}

export type AccountStatus = "pending" | "active" | "suspended" | "deactivated";

export interface CurrentUser {
  id: string;
  username: string;
  role: UserRole;
  member_id?: string | null;
  // Present on GET /api/auth/me when the account is linked to a member record.
  member_name?: string | null;
  member_psn?: string | null;
  member_last_name?: string | null;
  member_has_photo?: boolean;
  admin_profile_name?: string | null;
  admin_profile_last_name?: string | null;
  admin_profile_email?: string | null;
  admin_profile_phone?: string | null;
  admin_profile_address?: string | null;
  admin_profile_has_photo?: boolean;
  admin_contact_type?: string | null;
  admin_contact_name?: string | null;
  admin_contact_email?: string | null;
  admin_contact_phone?: string | null;
  admin_contact_is_member?: boolean | null;
  admin_contact_member_id?: string | null;
  admin_contact_consent_status?: string | null;
  admin_contact_consent_delivery_status?: string | null;
  must_change_password: boolean;
  is_active: boolean;
  account_status: AccountStatus;
  is_super_admin: boolean;
  // Permission codes the account effectively holds, resolved server-side
  // (super admins get the whole catalogue, members none).
  permissions: string[];
  last_login_at?: string | null;
  created_at: string;
}

export async function login(
  username: string,
  password: string,
  rememberMe = true
): Promise<LoginResponse> {
  const result = await apiFetch<LoginResponse>("/api/auth/login", {
    method: "POST",
    body: { username, password },
  });
  setToken(result.access_token, rememberMe);
  storeSessionStatus(result.session);
  return result;
}

export function logout() {
  // Best-effort server-side session revocation -- fire and forget so the
  // UI doesn't hang on network issues during logout. Local token is
  // cleared either way.
  apiFetch("/api/auth/logout", { method: "POST" }).catch(() => {});
  clearToken();
  clearStoredSessionStatus();
}

export async function getMe(): Promise<CurrentUser> {
  return apiFetch<CurrentUser>("/api/auth/me");
}

export async function getSessionStatus(): Promise<SessionStatus> {
  return apiFetch<SessionStatus>("/api/auth/session");
}

export async function continueSession(): Promise<SessionStatus> {
  return apiFetch<SessionStatus>("/api/auth/continue-session", { method: "POST" });
}

export type CredentialDeliveryMethod = "email" | "temporary_password";
export type CredentialDeliveryStatus = "pending" | "sent" | "failed" | "displayed" | "expired";

export interface MemberCredentialDelivery {
  user_id: string;
  member_id: string;
  username: string;
  account_status: AccountStatus;
  delivery_method: CredentialDeliveryMethod;
  delivery_status: CredentialDeliveryStatus;
  expires_at: string;
  temporary_password?: string | null;
  message: string;
}

export async function changePassword(
  currentPassword: string | null,
  newPassword: string,
  setupToken?: string
): Promise<CurrentUser> {
  return apiFetch<CurrentUser>("/api/auth/change-password", {
    method: "POST",
    body: {
      new_password: newPassword,
      ...(setupToken ? { setup_token: setupToken } : { current_password: currentPassword }),
    },
  });
}

export async function createMemberLogin(memberId: string): Promise<MemberCredentialDelivery> {
  return apiFetch<MemberCredentialDelivery>("/api/auth/create-member-login", {
    method: "POST",
    body: { member_id: memberId },
  });
}

export async function resetMemberPassword(memberId: string): Promise<MemberCredentialDelivery> {
  return apiFetch<MemberCredentialDelivery>("/api/auth/reset-member-password", {
    method: "POST",
    body: { member_id: memberId },
  });
}

export async function forgotPassword(identifier: string): Promise<{ message: string }> {
  return apiFetch<{ message: string }>("/api/auth/forgot-password", {
    method: "POST",
    body: { identifier },
  });
}

export async function verifyResetToken(token: string): Promise<{ valid: boolean }> {
  return apiFetch<{ valid: boolean }>("/api/auth/verify-reset-token", {
    method: "POST",
    body: { token },
  });
}

export async function verifySetupToken(
  token: string
): Promise<{ valid: boolean; expires_at?: string }> {
  return apiFetch<{ valid: boolean; expires_at?: string }>("/api/auth/verify-setup-token", {
    method: "POST",
    body: { token },
  });
}

export async function resetPassword(token: string, newPassword: string): Promise<{ message: string }> {
  return apiFetch<{ message: string }>("/api/auth/reset-password", {
    method: "POST",
    body: { token, new_password: newPassword },
  });
}
