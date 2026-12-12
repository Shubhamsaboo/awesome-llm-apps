import assert from 'node:assert/strict';
import { beforeEach, test } from 'node:test';
import { hotelSearches, searchHotels } from '../src/hotels.ts';

beforeEach(() => hotelSearches.clear());
const search = (checkIn, checkOut) => searchHotels({city:'Paris', checkIn, checkOut, guests:2});

test('reversed and zero-length stays cannot create priced searches', () => {
  for (const dates of [['2027-03-02','2027-03-01'], ['2027-03-01','2027-03-01']]) {
    assert.throws(() => search(...dates), /after check-in/);
  }
  assert.equal(hotelSearches.size, 0);
});

test('invalid and normalized-away dates are rejected before storage', () => {
  for (const date of ['not-a-date','2027-02-29','2027-02-30','2027-13-01','2027-2-01','2027-02-01T12:00:00Z']) {
    assert.throws(() => search(date,'2027-04-01'));
    assert.throws(() => search('2027-01-01',date));
  }
  assert.equal(hotelSearches.size, 0);
});

test('valid leap days and daylight-saving boundaries use calendar nights', () => {
  for (const dates of [['2028-02-28','2028-03-01'], ['2027-03-13','2027-03-15'], ['2027-12-31','2028-01-02']]) {
    const result = search(...dates);
    assert.equal(result.searchParams.nights, 2);
    for (const hotel of result.hotels) {
      assert.equal(hotel.totalPrice, hotel.pricePerNight * 2);
    }
  }
});
