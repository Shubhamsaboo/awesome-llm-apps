import assert from "node:assert/strict";
import { test } from "node:test";
import { isEndBeforeStart, parseTravelDate, serializeTravelDate } from "../lib/travel-dates.ts";

function useTimeZone(t, zone) {
  const previous = process.env.TZ;
  process.env.TZ = zone;
  t.after(() => {
    if (previous === undefined) delete process.env.TZ;
    else process.env.TZ = previous;
  });
}

test("picker dates east of UTC keep the selected day in the planning request", (t) => {
  useTimeZone(t, "Asia/Tokyo");
  assert.equal(serializeTravelDate(new Date(2027, 0, 1)), "2027-01-01");
  assert.equal(serializeTravelDate(new Date(2027, 0, 6)), "2027-01-06");
});

test("saved dates and itinerary days west of UTC use local calendar days", (t) => {
  useTimeZone(t, "America/Los_Angeles");
  assert.deepEqual(parseTravelDate("2027-01-01"), new Date(2027, 0, 1));
  // A picker range across the spring clock change still starts each day at local midnight.
  assert.deepEqual(parseTravelDate("2027-03-14"), new Date(2027, 2, 14));
  assert.deepEqual(parseTravelDate("2027-03-15"), new Date(2027, 2, 15));
});

test("timestamps on existing plans keep their original instant", () => {
  const timestamp = "2026-12-31T15:00:00.000Z";
  assert.equal(parseTravelDate(timestamp).toISOString(), timestamp);
});

test("moving the start past the selected end invalidates only earlier end dates", () => {
  const end = "2027-01-12";
  assert.equal(isEndBeforeStart("2027-01-10", end), false);
  assert.equal(isEndBeforeStart("2027-01-15", end), true);
  assert.equal(isEndBeforeStart(end, end), false);
  assert.equal(isEndBeforeStart("2027-01-15", ""), false);
  assert.equal(isEndBeforeStart("", end), false);
});
