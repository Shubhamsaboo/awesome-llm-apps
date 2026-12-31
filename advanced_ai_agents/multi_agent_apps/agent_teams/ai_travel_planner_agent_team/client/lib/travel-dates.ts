// A picker selection is a calendar day. Converting local midnight to UTC
// would send the previous day to the planner in time zones east of UTC.
export function serializeTravelDate(date: Date): string {
  const year = String(date.getFullYear()).padStart(4, "0");
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

export function parseTravelDate(value: string): Date {
  // JavaScript treats a bare ISO date as UTC. Use local midnight for calendar
  // days and keep interpreting timestamps from older plans as instants.
  return new Date(/^\d{4}-\d{2}-\d{2}$/.test(value) ? `${value}T00:00:00` : value);
}

// The picker stores both days as YYYY-MM-DD. Either field can be empty.
export function isEndBeforeStart(start: string, end: string): boolean {
  return Boolean(start && end && end < start);
}
