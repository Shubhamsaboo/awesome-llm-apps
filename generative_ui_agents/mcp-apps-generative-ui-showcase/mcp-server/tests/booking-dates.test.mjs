import assert from 'node:assert/strict';
import { after, test } from 'node:test';
import { addDays, formatBookingDate, localToday } from '../apps/booking-dates.js';

const originalTZ = process.env.TZ;
after(() => {
  if (originalTZ === undefined) delete process.env.TZ;
  else process.env.TZ = originalTZ;
});

test('the default trip starts tomorrow in the local calendar', () => {
  const now = new Date('2027-01-01T04:30:00Z');
  process.env.TZ = 'America/Los_Angeles';
  assert.equal(addDays(localToday(now), 1), '2027-01-01');
  process.env.TZ = 'Asia/Tokyo';
  assert.equal(addDays(localToday(new Date('2026-12-31T16:30:00Z')), 1), '2027-01-02');
});

test('checkout advances a full calendar day across DST and leap day', () => {
  process.env.TZ = 'America/Los_Angeles';
  assert.equal(addDays('2027-03-14', 1), '2027-03-15');
  assert.equal(addDays('2027-11-07', 1), '2027-11-08');
  assert.equal(addDays('2028-02-28', 1), '2028-02-29');
});

test('room dates and confirmations show the date sent to the server', () => {
  for (const zone of ['America/Los_Angeles', 'UTC', 'Asia/Tokyo']) {
    process.env.TZ = zone;
    assert.equal(formatBookingDate('2027-03-14', false), 'Mar 14');
    assert.equal(formatBookingDate('2027-03-14'), 'Sun, Mar 14');
  }
});
