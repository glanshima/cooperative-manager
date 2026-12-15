import type { UserRole } from "@/lib/api/auth";

export function safeNextPath(value: string | null, role: UserRole): string | null {
  if (!value || !value.startsWith("/") || value.startsWith("//") || value.includes("\\")) {
    return null;
  }

  try {
    const target = new URL(value, "https://portal.invalid");
    if (target.origin !== "https://portal.invalid") return null;

    const path = target.pathname;
    const allowed =
      role === "admin"
        ? path === "/admin" || path.startsWith("/admin/") || ["/members", "/loans"].includes(path)
        : path === "/dashboard" || path.startsWith("/dashboard/");

    return allowed ? `${path}${target.search}${target.hash}` : null;
  } catch {
    return null;
  }
}

export function postLoginPath(
  role: UserRole,
  mustChangePassword: boolean,
  next: string | null
): string {
  if (mustChangePassword) return "/change-password";
  return safeNextPath(next, role) ?? (role === "admin" ? "/admin/dashboard" : "/dashboard");
}
