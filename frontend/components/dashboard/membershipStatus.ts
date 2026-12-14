import type { Member } from "@/lib/api";

export function monthYear(value: string | null | undefined) {
  if (!value) return null;
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? null
    : date.toLocaleDateString(undefined, { month: "long", year: "numeric" });
}

export function membershipStatus(member: Member) {
  const exited = Boolean(member.membership_exit_date);
  const financial = member.status === "financial";
  return {
    exited,
    financial,
    label: exited
      ? "Membership ended"
      : financial
      ? "Financial member"
      : "Non-financial member",
    since: exited
      ? `Exited ${monthYear(member.membership_exit_date) ?? ""}`.trim()
      : `Member since ${monthYear(member.created_at) ?? "—"}`,
  };
}
