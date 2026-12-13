/**
 * Crisp zero-dependency geometric sans-serif vector font renderer.
 * Covers all printable ASCII (0x20-0x7E) plus macOS/UI symbols:
 *   ⌘ ⇧ ⌥ ⌃ ⏎ ⌫ ⇥ ↑ ↓ ← → » • — – … × ✓ ␣
 *
 * Each glyph is defined in normalized design units (cap top = 2, x-height = 4.8,
 * baseline = 11, descender = 13.4) using lines, polylines, quadratic/cubic Beziers,
 * elliptical arcs, and filled dots. Glyphs are rasterized via exact capsule SDF with
 * smooth anti-aliasing and cached per (char, fontSize, weight).
 */

const UNIT_EM = 10.5;
const BASELINE_U = 11.0;
const ASCENT_U = 11.0;
const DESCENT_U = 3.0;

// Helper constructors for compact, readable glyph definitions
const L = (x0, y0, x1, y1) => ['L', x0, y0, x1, y1];
const P = (...pts) => ['P', ...pts];
const Q = (x0, y0, cx, cy, x1, y1) => ['Q', x0, y0, cx, cy, x1, y1];
const C = (x0, y0, c1x, c1y, c2x, c2y, x1, y1) => ['C', x0, y0, c1x, c1y, c2x, c2y, x1, y1];
const A = (cx, cy, rx, ry, a0, a1) => ['A', cx, cy, rx, ry, a0, a1];
const D = (cx, cy, r = 0.65) => ['D', cx, cy, r];

const GLYPHS = {
  // Whitespace
  ' ': { w: 3.4, s: [] },

  // Uppercase A-Z (y: 2..11)
  A: { w: 7.4, s: [P(0.7, 11, 3.7, 2, 6.7, 11), L(1.8, 8.1, 5.6, 8.1)] },
  B: {
    w: 7.0,
    s: [
      P(1.1, 11, 1.1, 2, 4.1, 2),
      A(4.1, 4.15, 2.0, 2.15, -90, 90),
      L(1.1, 6.3, 4.3, 6.3),
      A(4.3, 8.65, 2.15, 2.35, -90, 90),
      L(4.3, 11, 1.1, 11),
    ],
  },
  C: { w: 7.2, s: [A(3.9, 6.5, 3.0, 4.5, 42, 318)] },
  D: {
    w: 7.4,
    s: [P(1.1, 11, 1.1, 2, 3.4, 2), A(3.4, 6.5, 3.2, 4.5, -90, 90), L(3.4, 11, 1.1, 11)],
  },
  E: { w: 6.4, s: [P(5.6, 2, 1.1, 2, 1.1, 11, 5.7, 11), L(1.1, 6.3, 5.0, 6.3)] },
  F: { w: 6.1, s: [P(5.4, 2, 1.1, 2, 1.1, 11), L(1.1, 6.4, 4.8, 6.4)] },
  G: {
    w: 7.6,
    s: [A(4.0, 6.5, 3.1, 4.5, 30, 325), P(4.2, 6.7, 6.8, 6.7, 6.8, 11)],
  },
  H: { w: 7.4, s: [L(1.1, 2, 1.1, 11), L(6.3, 2, 6.3, 11), L(1.1, 6.4, 6.3, 6.4)] },
  I: { w: 3.4, s: [L(1.7, 2, 1.7, 11), L(0.8, 2, 2.6, 2), L(0.8, 11, 2.6, 11)] },
  J: { w: 5.8, s: [L(4.5, 2, 4.5, 8.4), A(2.6, 8.4, 1.9, 2.6, 0, 165)] },
  K: { w: 7.0, s: [L(1.1, 2, 1.1, 11), L(6.2, 2, 1.1, 7.1), L(2.9, 5.4, 6.4, 11)] },
  L: { w: 6.0, s: [P(1.1, 2, 1.1, 11, 5.5, 11)] },
  M: { w: 8.6, s: [P(1.0, 11, 1.0, 2, 4.3, 8.2, 7.6, 2, 7.6, 11)] },
  N: { w: 7.4, s: [P(1.1, 11, 1.1, 2, 6.3, 11, 6.3, 2)] },
  O: { w: 7.8, s: [A(3.9, 6.5, 3.1, 4.5, 0, 360)] },
  P: {
    w: 6.8,
    s: [P(1.1, 11, 1.1, 2, 4.1, 2), A(4.1, 4.4, 2.1, 2.4, -90, 90), L(4.1, 6.8, 1.1, 6.8)],
  },
  Q: { w: 7.8, s: [A(3.9, 6.5, 3.1, 4.5, 0, 360), L(4.6, 8.6, 7.1, 11.4)] },
  R: {
    w: 7.0,
    s: [
      P(1.1, 11, 1.1, 2, 4.1, 2),
      A(4.1, 4.35, 2.1, 2.35, -90, 90),
      L(4.1, 6.7, 1.1, 6.7),
      L(4.0, 6.7, 6.3, 11),
    ],
  },
  S: {
    w: 6.8,
    s: [
      A(3.4, 4.15, 2.4, 2.15, 115, 345),
      C(1.4, 4.9, 1.8, 6.4, 5.7, 6.3, 5.9, 8.5),
      A(3.4, 8.65, 2.5, 2.35, -8, 172),
    ],
  },
  T: { w: 6.6, s: [L(0.6, 2, 6.0, 2), L(3.3, 2, 3.3, 11)] },
  U: { w: 7.4, s: [L(1.1, 2, 1.1, 8.0), A(3.7, 8.0, 2.6, 3.0, 0, 180), L(6.3, 8.0, 6.3, 2)] },
  V: { w: 7.2, s: [P(0.8, 2, 3.6, 11, 6.4, 2)] },
  W: { w: 9.4, s: [P(0.7, 2, 2.5, 11, 4.7, 4.4, 6.9, 11, 8.7, 2)] },
  X: { w: 7.0, s: [L(1.0, 2, 6.0, 11), L(6.0, 2, 1.0, 11)] },
  Y: { w: 6.8, s: [P(0.8, 2, 3.4, 6.6, 6.0, 2), L(3.4, 6.6, 3.4, 11)] },
  Z: { w: 6.6, s: [P(1.0, 2, 5.7, 2, 0.9, 11, 5.8, 11)] },

  // Lowercase a-z (x-height 4.8..11, ascender 1.7, descender 13.4)
  a: {
    w: 6.2,
    s: [
      A(3.1, 6.3, 2.1, 1.5, 200, 355),
      L(5.2, 6.2, 5.2, 11),
      A(3.1, 9.25, 2.1, 1.75, 0, 360),
    ],
  },
  b: { w: 6.4, s: [L(1.1, 1.7, 1.1, 11), A(3.4, 7.9, 2.3, 3.1, 0, 360)] },
  c: { w: 5.8, s: [A(3.2, 7.9, 2.3, 3.1, 44, 316)] },
  d: { w: 6.4, s: [L(5.3, 1.7, 5.3, 11), A(3.0, 7.9, 2.3, 3.1, 0, 360)] },
  e: { w: 6.2, s: [L(0.9, 7.7, 5.4, 7.7), A(3.15, 7.9, 2.25, 3.1, 38, 360)] },
  f: { w: 4.2, s: [A(3.2, 3.1, 1.3, 1.4, 180, 285), L(1.9, 3.1, 1.9, 11), L(0.7, 5.1, 3.6, 5.1)] },
  g: {
    w: 6.4,
    s: [
      A(3.0, 7.8, 2.25, 3.0, 0, 360),
      L(5.25, 4.9, 5.25, 11.4),
      A(3.0, 11.4, 2.25, 2.1, 0, 158),
    ],
  },
  h: {
    w: 6.2,
    s: [L(1.1, 1.7, 1.1, 11), A(3.2, 7.2, 2.1, 2.4, 180, 360), L(5.3, 7.2, 5.3, 11)],
  },
  i: { w: 2.8, s: [L(1.4, 4.9, 1.4, 11), D(1.4, 2.4, 0.55)] },
  j: { w: 3.1, s: [L(1.8, 4.9, 1.8, 11.8), A(0.8, 11.8, 1.0, 1.6, 0, 125), D(1.8, 2.4, 0.55)] },
  k: { w: 5.8, s: [L(1.1, 1.7, 1.1, 11), L(5.1, 4.9, 1.1, 8.2), L(2.4, 7.2, 5.3, 11)] },
  l: { w: 2.8, s: [L(1.4, 1.7, 1.4, 11)] },
  m: {
    w: 8.8,
    s: [
      L(1.0, 4.9, 1.0, 11),
      A(2.7, 7.0, 1.7, 2.1, 180, 360),
      L(4.4, 7.0, 4.4, 11),
      A(6.1, 7.0, 1.7, 2.1, 180, 360),
      L(7.8, 7.0, 7.8, 11),
    ],
  },
  n: {
    w: 6.2,
    s: [L(1.1, 4.9, 1.1, 11), A(3.2, 7.2, 2.1, 2.3, 180, 360), L(5.3, 7.2, 5.3, 11)],
  },
  o: { w: 6.4, s: [A(3.2, 7.9, 2.3, 3.1, 0, 360)] },
  p: { w: 6.4, s: [L(1.1, 4.9, 1.1, 13.5), A(3.4, 7.9, 2.3, 3.1, 0, 360)] },
  q: { w: 6.4, s: [L(5.3, 4.9, 5.3, 13.5), A(3.0, 7.9, 2.3, 3.1, 0, 360)] },
  r: { w: 4.3, s: [L(1.2, 4.9, 1.2, 11), A(3.0, 6.9, 1.8, 2.0, 180, 290)] },
  s: {
    w: 5.6,
    s: [
      A(2.8, 6.3, 1.9, 1.5, 125, 345),
      C(1.1, 6.9, 1.5, 7.9, 4.6, 7.9, 4.7, 9.4),
      A(2.8, 9.45, 1.95, 1.55, -8, 175),
    ],
  },
  t: { w: 4.2, s: [L(1.9, 2.5, 1.9, 9.7), A(3.1, 9.7, 1.2, 1.3, 90, 180), L(0.7, 4.9, 3.6, 4.9)] },
  u: {
    w: 6.2,
    s: [L(1.1, 4.9, 1.1, 8.7), A(3.2, 8.7, 2.1, 2.3, 0, 180), L(5.3, 4.9, 5.3, 11)],
  },
  v: { w: 5.8, s: [P(0.8, 4.9, 2.9, 11, 5.0, 4.9)] },
  w: { w: 8.2, s: [P(0.7, 4.9, 2.3, 11, 4.1, 6.1, 5.9, 11, 7.5, 4.9)] },
  x: { w: 5.8, s: [L(0.9, 4.9, 4.9, 11), L(4.9, 4.9, 0.9, 11)] },
  y: { w: 5.8, s: [L(0.8, 4.9, 2.9, 10.6), L(5.0, 4.9, 2.1, 13.5)] },
  z: { w: 5.6, s: [P(0.9, 4.9, 4.8, 4.9, 0.8, 11, 4.9, 11)] },

  // Digits 0-9 (y: 2..11)
  '0': { w: 6.6, s: [A(3.3, 6.5, 2.45, 4.5, 0, 360), L(1.8, 9.2, 4.8, 3.8)] },
  '1': { w: 5.4, s: [P(1.4, 3.6, 3.0, 2, 3.0, 11), L(1.3, 11, 4.5, 11)] },
  '2': {
    w: 6.4,
    s: [
      A(3.2, 4.3, 2.25, 2.3, 195, 395),
      Q(5.2, 5.6, 3.6, 7.9, 0.9, 11),
      L(0.9, 11, 5.6, 11),
    ],
  },
  '3': {
    w: 6.4,
    s: [A(3.1, 4.15, 2.2, 2.15, 210, 450), A(3.1, 8.65, 2.35, 2.35, -90, 160)],
  },
  '4': { w: 6.6, s: [P(4.6, 11, 4.6, 2, 0.8, 8.3, 5.9, 8.3)] },
  '5': {
    w: 6.4,
    s: [P(5.2, 2, 1.4, 2, 1.1, 6.1), A(3.2, 8.4, 2.35, 2.6, -125, 165)],
  },
  '6': {
    w: 6.6,
    s: [A(3.5, 6.5, 2.5, 4.5, 120, 325), A(3.3, 8.4, 2.35, 2.6, 0, 360)],
  },
  '7': { w: 6.2, s: [P(0.9, 2, 5.5, 2, 2.3, 11)] },
  '8': {
    w: 6.6,
    s: [A(3.3, 4.15, 2.1, 2.15, 0, 360), A(3.3, 8.65, 2.4, 2.35, 0, 360)],
  },
  '9': {
    w: 6.6,
    s: [A(3.3, 4.6, 2.35, 2.6, 0, 360), A(3.1, 6.5, 2.5, 4.5, -55, 145)],
  },

  // Punctuation & symbols
  '.': { w: 2.8, s: [D(1.4, 10.6, 0.6)] },
  ',': { w: 3.0, s: [D(1.5, 10.5, 0.55), Q(1.7, 10.8, 1.6, 12.0, 0.9, 12.8)] },
  ':': { w: 2.8, s: [D(1.4, 5.8, 0.58), D(1.4, 10.5, 0.58)] },
  ';': { w: 3.0, s: [D(1.5, 5.8, 0.58), D(1.5, 10.5, 0.55), Q(1.7, 10.8, 1.6, 12.0, 0.9, 12.8)] },
  '!': { w: 3.0, s: [L(1.5, 2, 1.5, 8.4), D(1.5, 10.6, 0.6)] },
  '?': {
    w: 5.8,
    s: [A(2.9, 4.1, 2.0, 2.1, 195, 405), Q(4.3, 5.8, 2.9, 6.8, 2.9, 8.4), D(2.9, 10.6, 0.6)],
  },
  '-': { w: 4.4, s: [L(0.9, 7.3, 3.5, 7.3)] },
  '_': { w: 5.6, s: [L(0.5, 11.8, 5.1, 11.8)] },
  '+': { w: 6.2, s: [L(0.9, 7.2, 5.3, 7.2), L(3.1, 5.0, 3.1, 9.4)] },
  '=': { w: 6.2, s: [L(0.9, 5.9, 5.3, 5.9), L(0.9, 8.5, 5.3, 8.5)] },
  '/': { w: 4.6, s: [L(3.8, 1.8, 0.8, 11.6)] },
  '\\': { w: 4.6, s: [L(0.8, 1.8, 3.8, 11.6)] },
  '|': { w: 3.0, s: [L(1.5, 1.4, 1.5, 12.4)] },
  '(': { w: 3.8, s: [Q(2.9, 1.6, 0.8, 6.8, 2.9, 12.2)] },
  ')': { w: 3.8, s: [Q(0.9, 1.6, 3.0, 6.8, 0.9, 12.2)] },
  '[': { w: 3.8, s: [P(3.0, 1.6, 1.2, 1.6, 1.2, 12.2, 3.0, 12.2)] },
  ']': { w: 3.8, s: [P(0.8, 1.6, 2.6, 1.6, 2.6, 12.2, 0.8, 12.2)] },
  '{': {
    w: 4.6,
    s: [
      Q(3.6, 1.6, 2.2, 1.8, 2.2, 4.3),
      Q(2.2, 6.3, 1.0, 6.9, 2.2, 7.5),
      Q(2.2, 9.5, 2.2, 12.0, 3.6, 12.2),
    ],
  },
  '}': {
    w: 4.6,
    s: [
      Q(1.0, 1.6, 2.4, 1.8, 2.4, 4.3),
      Q(2.4, 6.3, 3.6, 6.9, 2.4, 7.5),
      Q(2.4, 9.5, 2.4, 12.0, 1.0, 12.2),
    ],
  },
  '<': { w: 6.0, s: [P(5.0, 4.0, 1.1, 7.1, 5.0, 10.2)] },
  '>': { w: 6.0, s: [P(1.0, 4.0, 4.9, 7.1, 1.0, 10.2)] },
  '\'': { w: 2.6, s: [L(1.3, 1.8, 1.3, 4.3)] },
  '"': { w: 4.4, s: [L(1.4, 1.8, 1.4, 4.3), L(3.0, 1.8, 3.0, 4.3)] },
  '`': { w: 3.4, s: [L(1.1, 1.8, 2.3, 3.6)] },
  '~': { w: 6.4, s: [C(0.7, 7.4, 2.0, 5.2, 4.2, 9.2, 5.7, 7.0)] },
  '^': { w: 5.8, s: [P(1.0, 6.4, 2.9, 2.4, 4.8, 6.4)] },
  '*': {
    w: 5.4,
    s: [L(2.7, 2.3, 2.7, 6.5), L(0.9, 3.3, 4.5, 5.5), L(4.5, 3.3, 0.9, 5.5)],
  },
  '#': {
    w: 6.8,
    s: [L(2.4, 2.0, 1.6, 11.0), L(5.1, 2.0, 4.3, 11.0), L(0.8, 4.9, 6.1, 4.9), L(0.5, 8.1, 5.8, 8.1)],
  },
  '$': {
    w: 6.8,
    s: [
      L(3.4, 1.2, 3.4, 12.0),
      A(3.4, 4.3, 2.2, 1.9, 120, 345),
      C(1.5, 5.0, 1.9, 6.4, 5.4, 6.4, 5.6, 8.3),
      A(3.4, 8.5, 2.3, 2.1, -8, 172),
    ],
  },
  '%': {
    w: 8.2,
    s: [
      L(6.9, 2.0, 1.3, 11.0),
      A(2.2, 3.7, 1.3, 1.5, 0, 360),
      A(6.0, 9.3, 1.3, 1.5, 0, 360),
    ],
  },
  '&': {
    w: 7.2,
    s: [
      A(3.1, 3.7, 1.5, 1.6, 130, 420),
      C(2.2, 5.2, 0.8, 6.6, 0.8, 8.4, 2.8, 10.6),
      A(3.0, 8.7, 2.0, 2.2, 30, 175),
      L(2.1, 5.0, 6.2, 11.0),
      L(5.7, 6.6, 4.2, 10.1),
    ],
  },
  '@': {
    w: 9.0,
    s: [
      A(4.5, 6.8, 3.7, 4.4, 45, 365),
      A(4.4, 6.8, 1.6, 2.1, 0, 360),
      L(6.0, 4.8, 6.0, 8.6),
      Q(6.0, 9.6, 7.6, 9.4, 8.2, 6.8),
    ],
  },

  // macOS & UI special symbols
  // ⌘ Command (looped square)
  '⌘': {
    w: 9.2,
    s: [
      L(3.0, 3.7, 3.0, 9.5),
      L(6.2, 3.7, 6.2, 9.5),
      L(1.7, 5.0, 7.5, 5.0),
      L(1.7, 8.2, 7.5, 8.2),
      A(1.7, 3.7, 1.3, 1.3, 90, 360),
      A(7.5, 3.7, 1.3, 1.3, 180, 450),
      A(7.5, 9.5, 1.3, 1.3, -90, 180),
      A(1.7, 9.5, 1.3, 1.3, 0, 270),
    ],
  },
  // ⇧ Shift (upward hollow arrow)
  '⇧': {
    w: 8.6,
    s: [P(4.3, 2.2, 7.6, 6.2, 5.7, 6.2, 5.7, 10.8, 2.9, 10.8, 2.9, 6.2, 1.0, 6.2, 4.3, 2.2)],
  },
  // ⌥ Option (macOS alt switch)
  '⌥': {
    w: 8.8,
    s: [P(0.9, 3.4, 3.1, 3.4, 5.7, 10.0, 7.9, 10.0), L(4.9, 3.4, 7.9, 3.4)],
  },
  // ⌃ Control (up chevron)
  '⌃': {
    w: 7.4,
    s: [P(1.1, 7.8, 3.7, 3.0, 6.3, 7.8)],
  },
  // ⏎ Return
  '⏎': {
    w: 8.6,
    s: [P(7.5, 3.4, 7.5, 8.0, 1.4, 8.0), P(3.4, 5.9, 1.4, 8.0, 3.4, 10.1)],
  },
  // ⌫ Backspace / Delete
  '⌫': {
    w: 9.4,
    s: [
      P(3.0, 3.2, 8.4, 3.2, 8.4, 10.0, 3.0, 10.0, 0.9, 6.6, 3.0, 3.2),
      L(4.4, 5.2, 6.8, 8.0),
      L(6.8, 5.2, 4.4, 8.0),
    ],
  },
  // ⇥ Tab
  '⇥': {
    w: 8.6,
    s: [L(1.0, 6.6, 6.5, 6.6), P(4.4, 4.3, 6.5, 6.6, 4.4, 8.9), L(7.7, 3.2, 7.7, 10.0)],
  },
  // Arrows
  '↑': { w: 7.0, s: [L(3.5, 10.8, 3.5, 2.4), P(1.2, 4.9, 3.5, 2.4, 5.8, 4.9)] },
  '↓': { w: 7.0, s: [L(3.5, 2.4, 3.5, 10.8), P(1.2, 8.3, 3.5, 10.8, 5.8, 8.3)] },
  '←': { w: 8.2, s: [L(7.3, 6.6, 1.1, 6.6), P(3.4, 4.2, 1.1, 6.6, 3.4, 9.0)] },
  '→': { w: 8.2, s: [L(0.9, 6.6, 7.1, 6.6), P(4.8, 4.2, 7.1, 6.6, 4.8, 9.0)] },
  // Double chevron » (fast forward)
  '»': {
    w: 8.2,
    s: [P(1.0, 3.9, 3.9, 6.8, 1.0, 9.7), P(4.2, 3.9, 7.1, 6.8, 4.2, 9.7)],
  },
  // Extra punctuation / icons
  '•': { w: 4.4, s: [D(2.2, 6.8, 1.1)] },
  '·': { w: 3.4, s: [D(1.7, 6.8, 0.7)] },
  '—': { w: 8.4, s: [L(0.7, 7.1, 7.7, 7.1)] },
  '–': { w: 6.0, s: [L(0.8, 7.1, 5.2, 7.1)] },
  '…': { w: 7.2, s: [D(1.3, 10.5, 0.55), D(3.6, 10.5, 0.55), D(5.9, 10.5, 0.55)] },
  '×': { w: 6.2, s: [L(1.2, 4.7, 5.0, 9.3), L(5.0, 4.7, 1.2, 9.3)] },
  '✓': { w: 7.4, s: [P(1.0, 7.1, 2.9, 10.2, 6.5, 3.0)] },
  '␣': { w: 7.4, s: [P(1.0, 8.2, 1.0, 10.4, 6.4, 10.4, 6.4, 8.2)] },
  // Fallback tofu box
  '□': { w: 6.6, s: [P(1.0, 2.4, 5.6, 2.4, 5.6, 10.8, 1.0, 10.8, 1.0, 2.4)] },
};

// Flatten glyph strokes into segments [x0, y0, x1, y1] and dots [cx, cy, r] in design units
const FLATTENED_CACHE = new Map();

function getFlattenedGlyph(ch) {
  const keyChar = Object.hasOwn(GLYPHS, ch) ? ch : '□';
  let entry = FLATTENED_CACHE.get(keyChar);
  if (entry) return entry;

  const def = GLYPHS[keyChar];
  const segs = [];
  const dots = [];

  for (const cmd of def.s) {
    const kind = cmd[0];
    if (kind === 'L') {
      segs.push([cmd[1], cmd[2], cmd[3], cmd[4]]);
    } else if (kind === 'P') {
      for (let i = 1; i + 3 < cmd.length; i += 2) {
        segs.push([cmd[i], cmd[i + 1], cmd[i + 2], cmd[i + 3]]);
      }
    } else if (kind === 'Q') {
      const [, x0, y0, cx, cy, x1, y1] = cmd;
      const steps = 8;
      let px = x0;
      let py = y0;
      for (let i = 1; i <= steps; i++) {
        const t = i / steps;
        const mt = 1 - t;
        const nx = mt * mt * x0 + 2 * mt * t * cx + t * t * x1;
        const ny = mt * mt * y0 + 2 * mt * t * cy + t * t * y1;
        segs.push([px, py, nx, ny]);
        px = nx;
        py = ny;
      }
    } else if (kind === 'C') {
      const [, x0, y0, c1x, c1y, c2x, c2y, x1, y1] = cmd;
      const steps = 10;
      let px = x0;
      let py = y0;
      for (let i = 1; i <= steps; i++) {
        const t = i / steps;
        const mt = 1 - t;
        const mt2 = mt * mt;
        const t2 = t * t;
        const nx = mt2 * mt * x0 + 3 * mt2 * t * c1x + 3 * mt * t2 * c2x + t2 * t * x1;
        const ny = mt2 * mt * y0 + 3 * mt2 * t * c1y + 3 * mt * t2 * c2y + t2 * t * y1;
        segs.push([px, py, nx, ny]);
        px = nx;
        py = ny;
      }
    } else if (kind === 'A') {
      const [, cx, cy, rx, ry, a0, a1] = cmd;
      const span = Math.abs(a1 - a0);
      const steps = Math.max(4, Math.ceil(span / 18));
      const rad0 = (a0 * Math.PI) / 180;
      const rad1 = (a1 * Math.PI) / 180;
      let px = cx + Math.cos(rad0) * rx;
      let py = cy + Math.sin(rad0) * ry;
      for (let i = 1; i <= steps; i++) {
        const t = i / steps;
        const ang = rad0 + (rad1 - rad0) * t;
        const nx = cx + Math.cos(ang) * rx;
        const ny = cy + Math.sin(ang) * ry;
        segs.push([px, py, nx, ny]);
        px = nx;
        py = ny;
      }
    } else if (kind === 'D') {
      dots.push([cmd[1], cmd[2], cmd[3]]);
    }
  }

  entry = { w: def.w, segs, dots };
  FLATTENED_CACHE.set(keyChar, entry);
  return entry;
}

function distToSegmentSq(px, py, x0, y0, x1, y1) {
  const dx = x1 - x0;
  const dy = y1 - y0;
  const lenSq = dx * dx + dy * dy;
  if (lenSq <= 1e-8) {
    const ex = px - x0;
    const ey = py - y0;
    return ex * ex + ey * ey;
  }
  let t = ((px - x0) * dx + (py - y0) * dy) / lenSq;
  if (t < 0) t = 0;
  else if (t > 1) t = 1;
  const projX = x0 + t * dx;
  const projY = y0 + t * dy;
  const ex = px - projX;
  const ey = py - projY;
  return ex * ex + ey * ey;
}

const RASTER_CACHE = new Map();
const MAX_RASTER_CACHE = 4096;

function strokeHalfWidthPx(fontSize, weight) {
  const factor = weight === 'bold' ? 0.084 : weight === 'medium' ? 0.068 : 0.056;
  return Math.max(0.55, fontSize * factor);
}

/**
 * Rasterize (and cache) a single glyph into an anti-aliased alpha mask.
 *
 * @param {string} ch
 * @param {number} fontSize
 * @param {'normal' | 'medium' | 'bold'} [weight='normal']
 * @returns {{ width: number, height: number, advance: number, offsetX: number, offsetY: number, alpha: Uint8Array }}
 */
export function getGlyphMask(ch, fontSize, weight = 'normal') {
  const keyChar = Object.hasOwn(GLYPHS, ch) ? ch : '□';
  const sizeKey = Math.round(fontSize * 4) / 4;
  const key = `${keyChar}|${sizeKey}|${weight}`;
  const cached = RASTER_CACHE.get(key);
  if (cached) return cached;

  const flat = getFlattenedGlyph(keyChar);
  const scale = sizeKey / UNIT_EM;
  const advance = flat.w * scale;

  if (flat.segs.length === 0 && flat.dots.length === 0) {
    const empty = {
      width: 0,
      height: 0,
      advance,
      offsetX: 0,
      offsetY: 0,
      alpha: new Uint8Array(0),
    };
    if (RASTER_CACHE.size >= MAX_RASTER_CACHE) RASTER_CACHE.clear();
    RASTER_CACHE.set(key, empty);
    return empty;
  }

  const hw = strokeHalfWidthPx(sizeKey, weight);
  const aaWidth = 1.15;
  const pad = Math.ceil(hw + aaWidth + 1);

  // Scale segments & dots into pixel coordinates (origin at top-left of em box)
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;

  const pSegs = new Float32Array(flat.segs.length * 4);
  for (let i = 0; i < flat.segs.length; i++) {
    const s = flat.segs[i];
    const x0 = s[0] * scale;
    const y0 = s[1] * scale;
    const x1 = s[2] * scale;
    const y1 = s[3] * scale;
    pSegs[i * 4] = x0;
    pSegs[i * 4 + 1] = y0;
    pSegs[i * 4 + 2] = x1;
    pSegs[i * 4 + 3] = y1;
    if (x0 < minX) minX = x0;
    if (x1 < minX) minX = x1;
    if (x0 > maxX) maxX = x0;
    if (x1 > maxX) maxX = x1;
    if (y0 < minY) minY = y0;
    if (y1 < minY) minY = y1;
    if (y0 > maxY) maxY = y0;
    if (y1 > maxY) maxY = y1;
  }

  const pDots = new Float32Array(flat.dots.length * 3);
  for (let i = 0; i < flat.dots.length; i++) {
    const d = flat.dots[i];
    const cx = d[0] * scale;
    const cy = d[1] * scale;
    const r = Math.max(hw * 1.15, d[2] * scale);
    pDots[i * 3] = cx;
    pDots[i * 3 + 1] = cy;
    pDots[i * 3 + 2] = r;
    if (cx - r < minX) minX = cx - r;
    if (cx + r > maxX) maxX = cx + r;
    if (cy - r < minY) minY = cy - r;
    if (cy + r > maxY) maxY = cy + r;
  }

  const offsetX = Math.floor(minX) - pad;
  const offsetY = Math.floor(minY) - pad;
  const width = Math.max(1, Math.ceil(maxX) + pad - offsetX);
  const height = Math.max(1, Math.ceil(maxY) + pad - offsetY);
  const alpha = new Uint8Array(width * height);

  const numSegs = flat.segs.length;
  const numDots = flat.dots.length;
  const outerEdge = hw + aaWidth * 0.5;
  const invAa = 1 / aaWidth;

  for (let py = 0; py < height; py++) {
    const gy = offsetY + py + 0.5;
    const rowIdx = py * width;
    for (let px = 0; px < width; px++) {
      const gx = offsetX + px + 0.5;
      let signedDist = Infinity;

      if (numSegs > 0) {
        let bestSq = Infinity;
        for (let i = 0; i < numSegs; i++) {
          const base = i * 4;
          const dSq = distToSegmentSq(
            gx,
            gy,
            pSegs[base],
            pSegs[base + 1],
            pSegs[base + 2],
            pSegs[base + 3]
          );
          if (dSq < bestSq) bestSq = dSq;
        }
        signedDist = Math.sqrt(bestSq) - hw;
      }

      for (let i = 0; i < numDots; i++) {
        const base = i * 3;
        const dx = gx - pDots[base];
        const dy = gy - pDots[base + 1];
        const sd = Math.sqrt(dx * dx + dy * dy) - pDots[base + 2];
        if (sd < signedDist) signedDist = sd;
      }

      if (signedDist <= outerEdge - hw) {
        const cov = Math.max(0, Math.min(1, (aaWidth * 0.5 - signedDist) * invAa));
        if (cov > 0) {
          alpha[rowIdx + px] = Math.round(cov * 255);
        }
      }
    }
  }

  const mask = { width, height, advance, offsetX, offsetY, alpha };
  if (RASTER_CACHE.size >= MAX_RASTER_CACHE) RASTER_CACHE.clear();
  RASTER_CACHE.set(key, mask);
  return mask;
}

/**
 * Measure a single line of text in pixels.
 *
 * @param {string} text
 * @param {number} fontSize
 * @param {{ weight?: 'normal' | 'medium' | 'bold', letterSpacing?: number }} [options]
 * @returns {{ width: number, height: number, ascent: number, descent: number, lineHeight: number }}
 */
export function measureText(text, fontSize, options = {}) {
  const weight = options.weight ?? 'normal';
  const letterSpacing = options.letterSpacing ?? fontSize * 0.03;
  const scale = fontSize / UNIT_EM;
  const chars = Array.from(String(text ?? ''));

  let width = 0;
  for (let i = 0; i < chars.length; i++) {
    const flat = getFlattenedGlyph(chars[i]);
    width += flat.w * scale;
    if (i < chars.length - 1) width += letterSpacing;
  }

  // Slight advance compensation for bold strokes
  if (weight === 'bold' && chars.length > 0) {
    width += fontSize * 0.04;
  }

  const ascent = ASCENT_U * scale;
  const descent = DESCENT_U * scale;
  const height = ascent + descent;
  const lineHeight = Math.round(fontSize * 1.38);

  return { width, height, ascent, descent, lineHeight };
}

/**
 * Truncate a single line of text to fit within `maxWidth` pixels using binary search.
 * Caps input length to `maxChars` characters (leaving room for `ellipsis`) before measuring.
 *
 * @param {string} text
 * @param {number} fontSize
 * @param {number} maxWidth
 * @param {{ weight?: 'regular' | 'normal' | 'medium' | 'bold', ellipsis?: string, maxChars?: number }} [options]
 * @returns {string}
 */
export function truncateText(
  text,
  fontSize,
  maxWidth,
  { weight = 'regular', ellipsis = '…', maxChars = 256 } = {}
) {
  const raw = String(text ?? '');
  if (!raw || !(maxWidth > 0)) return '';

  const measureOpts = { weight };
  const ellipsisStr = String(ellipsis ?? '…');
  const chars = Array.from(raw);
  const capped = Number.isFinite(maxChars) && maxChars >= 0 && chars.length > maxChars;

  let searchChars = chars;
  if (capped) {
    const ellipsisLen = Array.from(ellipsisStr).length;
    const prefixLimit = Math.max(0, Math.floor(maxChars) - ellipsisLen);
    searchChars = chars.slice(0, prefixLimit);
    const cappedCandidate = searchChars.join('').trimEnd() + ellipsisStr;
    if (measureText(cappedCandidate, fontSize, measureOpts).width <= maxWidth) {
      return cappedCandidate;
    }
  } else if (measureText(raw, fontSize, measureOpts).width <= maxWidth) {
    return raw;
  }

  let lo = 0;
  let hi = searchChars.length;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    const candidate = searchChars.slice(0, mid).join('').trimEnd() + ellipsisStr;
    if (measureText(candidate, fontSize, measureOpts).width <= maxWidth) {
      lo = mid;
    } else {
      hi = mid - 1;
    }
  }

  if (lo > 0) {
    return searchChars.slice(0, lo).join('').trimEnd() + ellipsisStr;
  }
  if (ellipsisStr && measureText(ellipsisStr, fontSize, measureOpts).width <= maxWidth) {
    return ellipsisStr;
  }
  return '';
}

/**
 * Wrap text into lines fitting within maxWidth pixels.
 *
 * @param {string} text
 * @param {number} fontSize
 * @param {number} maxWidth
 * @param {{ weight?: 'normal' | 'medium' | 'bold', letterSpacing?: number }} [options]
 * @returns {string[]}
 */
export function wrapText(text, fontSize, maxWidth, options = {}) {
  const raw = String(text ?? '');
  if (!raw) return [];
  const paragraphs = raw.split(/\r?\n/);
  const lines = [];

  for (const para of paragraphs) {
    const words = para.trim().split(/\s+/).filter(Boolean);
    if (words.length === 0) {
      lines.push('');
      continue;
    }

    let current = '';
    for (const word of words) {
      const candidate = current ? `${current} ${word}` : word;
      if (measureText(candidate, fontSize, options).width <= maxWidth) {
        current = candidate;
      } else if (!current) {
        // Word itself exceeds maxWidth -> break by character
        let chunk = '';
        for (const ch of Array.from(word)) {
          const next = chunk + ch;
          if (chunk && measureText(next, fontSize, options).width > maxWidth) {
            lines.push(chunk);
            chunk = ch;
          } else {
            chunk = next;
          }
        }
        current = chunk;
      } else {
        lines.push(current);
        if (measureText(word, fontSize, options).width <= maxWidth) {
          current = word;
        } else {
          let chunk = '';
          for (const ch of Array.from(word)) {
            const next = chunk + ch;
            if (chunk && measureText(next, fontSize, options).width > maxWidth) {
              lines.push(chunk);
              chunk = ch;
            } else {
              chunk = next;
            }
          }
          current = chunk;
        }
      }
    }
    if (current) lines.push(current);
  }

  return lines;
}

function blendGlyphMask(rgba, imgW, imgH, mask, penX, penY, r, g, b, alphaNorm) {
  if (mask.width === 0 || mask.height === 0 || alphaNorm <= 0) return;
  const startX = Math.round(penX) + mask.offsetX;
  const startY = Math.round(penY) + mask.offsetY;

  const x0 = Math.max(0, startX);
  const y0 = Math.max(0, startY);
  const x1 = Math.min(imgW, startX + mask.width);
  const y1 = Math.min(imgH, startY + mask.height);
  if (x0 >= x1 || y0 >= y1) return;

  const mAlpha = mask.alpha;
  const mW = mask.width;

  for (let y = y0; y < y1; y++) {
    const my = y - startY;
    const mRow = my * mW;
    const dRow = y * imgW;
    for (let x = x0; x < x1; x++) {
      const ma = mAlpha[mRow + (x - startX)];
      if (ma === 0) continue;
      const sa = (ma / 255) * alphaNorm;
      const idx = (dRow + x) * 4;
      const da = rgba[idx + 3] / 255;
      const outA = sa + da * (1 - sa);
      if (outA <= 0) continue;
      const invOutA = 1 / outA;
      const daTerm = da * (1 - sa);
      rgba[idx] = Math.round((r * sa + rgba[idx] * daTerm) * invOutA);
      rgba[idx + 1] = Math.round((g * sa + rgba[idx + 1] * daTerm) * invOutA);
      rgba[idx + 2] = Math.round((b * sa + rgba[idx + 2] * daTerm) * invOutA);
      rgba[idx + 3] = Math.round(outA * 255);
    }
  }
}

/**
 * Draw crisp anti-aliased text onto an RGBA pixel buffer.
 *
 * @param {Uint8Array} rgba
 * @param {number} imgW
 * @param {number} imgH
 * @param {string} text
 * @param {number} x
 * @param {number} y
 * @param {number} fontSize
 * @param {[number, number, number, number]} color - [r, g, b, a] with 0..255
 * @param {{ align?: 'left' | 'center' | 'right', baseline?: 'top' | 'middle' | 'alphabetic', weight?: 'normal' | 'medium' | 'bold', letterSpacing?: number, shadow?: { dx?: number, dy?: number, color?: [number, number, number, number] } }} [options]
 * @returns {{ width: number, height: number }}
 */
export function drawText(rgba, imgW, imgH, text, x, y, fontSize, color, options = {}) {
  const str = String(text ?? '');
  if (!str) return { width: 0, height: 0 };

  const weight = options.weight ?? 'normal';
  const align = options.align ?? 'left';
  const baseline = options.baseline ?? 'top';
  const letterSpacing = options.letterSpacing ?? fontSize * 0.03;

  const metrics = measureText(str, fontSize, { weight, letterSpacing });
  let startX = x;
  if (align === 'center') startX = x - metrics.width / 2;
  else if (align === 'right') startX = x - metrics.width;

  const scale = fontSize / UNIT_EM;
  let originY = y;
  if (baseline === 'alphabetic') {
    originY = y - BASELINE_U * scale;
  } else if (baseline === 'middle') {
    // Center visually on cap height (y = 2..11 -> mid = 6.5)
    originY = y - 6.5 * scale;
  }

  const chars = Array.from(str);
  const masks = chars.map((ch) => getGlyphMask(ch, fontSize, weight));

  if (options.shadow) {
    const sdx = options.shadow.dx ?? 0;
    const sdy = options.shadow.dy ?? 1;
    const sc = options.shadow.color ?? [0, 0, 0, Math.round((color[3] ?? 255) * 0.45)];
    const sAlpha = (sc[3] ?? 255) / 255;
    let cx = startX + sdx;
    for (let i = 0; i < masks.length; i++) {
      blendGlyphMask(rgba, imgW, imgH, masks[i], cx, originY + sdy, sc[0], sc[1], sc[2], sAlpha);
      cx += masks[i].advance + letterSpacing;
    }
  }

  const alphaNorm = (color[3] ?? 255) / 255;
  let cx = startX;
  for (let i = 0; i < masks.length; i++) {
    blendGlyphMask(rgba, imgW, imgH, masks[i], cx, originY, color[0], color[1], color[2], alphaNorm);
    cx += masks[i].advance + letterSpacing;
  }

  return { width: metrics.width, height: metrics.height };
}
