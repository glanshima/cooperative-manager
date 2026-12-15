import { describe, expect, it } from "vitest";

import { postLoginPath, safeNextPath } from "./authRedirect";

describe("login return paths", () => {
  it("allows internal paths in the signed-in user's role area", () => {
    expect(safeNextPath("/admin/users?status=active#list", "admin")).toBe(
      "/admin/users?status=active#list"
    );
    expect(safeNextPath("/dashboard/loans", "member")).toBe("/dashboard/loans");
  });

  it("rejects external, malformed and other-role paths", () => {
    expect(safeNextPath("https://evil.example/", "admin")).toBeNull();
    expect(safeNextPath("//evil.example/", "admin")).toBeNull();
    expect(safeNextPath("/dashboard", "admin")).toBeNull();
    expect(safeNextPath("/admin/dashboard", "member")).toBeNull();
    expect(safeNextPath("/\\\\evil.example", "member")).toBeNull();
  });

  it("prioritizes required password setup before any return path", () => {
    expect(postLoginPath("admin", true, "/admin/users")).toBe("/change-password");
    expect(postLoginPath("admin", false, "/admin/users")).toBe("/admin/users");
    expect(postLoginPath("member", false, "/admin/users")).toBe("/dashboard");
  });
});
