import { describe, expect, it } from "vitest";

import { isChristmasBrandingActive } from "./seasonalBranding";

describe("isChristmasBrandingActive", () => {
  it("starts and ends on Lagos calendar dates across UTC midnight boundaries", () => {
    expect(isChristmasBrandingActive(new Date("2026-12-09T22:59:59.999Z"))).toBe(false);
    expect(isChristmasBrandingActive(new Date("2026-12-09T23:00:00.000Z"))).toBe(true);
    expect(isChristmasBrandingActive(new Date("2027-01-05T22:59:59.999Z"))).toBe(true);
    expect(isChristmasBrandingActive(new Date("2027-01-05T23:00:00.000Z"))).toBe(false);
  });

  it("stays active through the year transition and the final January day", () => {
    expect(isChristmasBrandingActive(new Date("2026-12-31T12:00:00.000Z"))).toBe(true);
    expect(isChristmasBrandingActive(new Date("2027-01-01T12:00:00.000Z"))).toBe(true);
    expect(isChristmasBrandingActive(new Date("2027-01-05T12:00:00.000Z"))).toBe(true);
  });

  it("uses the regular mark outside the Christmas window", () => {
    expect(isChristmasBrandingActive(new Date("2027-02-15T12:00:00.000Z"))).toBe(false);
    expect(isChristmasBrandingActive(new Date("2027-07-15T12:00:00.000Z"))).toBe(false);
  });
});
