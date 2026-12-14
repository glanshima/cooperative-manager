const TIME_ZONE = "Africa/Lagos";

const lagosCalendar = new Intl.DateTimeFormat("en", {
  timeZone: TIME_ZONE,
  month: "numeric",
  day: "numeric",
});

/** Whether the annual Koperra Christmas mark is active on a Lagos calendar date. */
export function isChristmasBrandingActive(date: Date = new Date()): boolean {
  const parts = lagosCalendar.formatToParts(date);
  const month = Number(parts.find((part) => part.type === "month")?.value);
  const day = Number(parts.find((part) => part.type === "day")?.value);

  return (month === 12 && day >= 10) || (month === 1 && day <= 5);
}
