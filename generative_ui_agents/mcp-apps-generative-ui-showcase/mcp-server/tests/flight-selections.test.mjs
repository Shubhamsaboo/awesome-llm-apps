import assert from 'node:assert/strict';
import { beforeEach, test } from 'node:test';
import {
  bookings, createBooking, flightSearches, generateSeatMap,
  searchFlights, selectFlight, selectSeats,
} from '../src/flights.ts';

beforeEach(() => { flightSearches.clear(); bookings.clear(); });

function setup() {
  const search = searchFlights({ origin: 'JFK', destination: 'LAX', departureDate: '2027-01-01', passengers: 2 });
  const flight = search.flights[0];
  selectFlight(search.id, flight.id);
  const seats = generateSeatMap(flight.id).flat().filter(s => s.status !== 'occupied').slice(0, 2);
  return { search, flight, seats };
}

test('duplicate seats cannot assign two passengers to one place', () => {
  const { search, flight, seats } = setup();
  assert.equal(selectSeats(search.id, flight.id, seats.map(s => s.id)).success, true);
  assert.equal(selectSeats(search.id, flight.id, [seats[0].id, seats[0].id]).success, false);
  assert.deepEqual(search.selectedSeats, seats.map(s => s.id));
});

test('selection requires one seat for each passenger', () => {
  const { search, flight, seats } = setup();
  assert.equal(selectSeats(search.id, flight.id, []).success, false);
  assert.equal(selectSeats(search.id, flight.id, [seats[0].id]).success, false);
  assert.equal(search.selectedSeats, undefined);
});

test('changing flights clears seats while reselecting the same flight preserves them', () => {
  const { search, flight, seats } = setup();
  selectSeats(search.id, flight.id, seats.map(s => s.id));
  selectFlight(search.id, flight.id);
  assert.equal(search.selectedSeats.length, 2);
  selectFlight(search.id, search.flights[1].id);
  assert.equal(search.selectedSeats, undefined);
  assert.equal(createBooking(search.id, [{name:'A',email:'a@example.com',phone:''}, {name:'B',email:'b@example.com',phone:''}]).success, false);
});

test('valid seat assignments remain stable after the caller edits its array', () => {
  const { search, flight, seats } = setup();
  const selected = seats.map(s => s.id);
  const result = selectSeats(search.id, flight.id, selected);
  assert.equal(result.success, true);
  selected[1] = selected[0];
  const booked = createBooking(search.id, [{name:'A',email:'a@example.com',phone:''}, {name:'B',email:'b@example.com',phone:''}]);
  assert.equal(booked.success, true);
  assert.deepEqual(booked.booking.seats, seats.map(s => s.id));
  assert.equal(booked.booking.totalPrice, flight.price * 2 + seats.reduce((sum, s) => sum + s.price, 0));
});
