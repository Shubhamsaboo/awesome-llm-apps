// Only "today" depends on the viewer's time zone. A booking is a calendar
// date (YYYY-MM-DD), so keep date arithmetic and display in the same zone.
export function localToday(now = new Date()) {
  const localDay = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
  return new Date(localDay).toISOString().slice(0, 10);
}

export function addDays(value, days) {
  const date = new Date(value);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}

export function formatBookingDate(value, withWeekday = true) {
  return new Date(value).toLocaleDateString("en-US", {
    timeZone: "UTC",
    weekday: withWeekday ? "short" : undefined,
    month: "short",
    day: "numeric",
  });
}
