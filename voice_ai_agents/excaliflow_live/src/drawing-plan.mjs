// Decides what Gemini's pen draws, in which order and how fast. No canvas here: client/canvas-feel.mjs
// paints it, and the tests read it.

const TEXTLIKE = new Set(['text']);
const BOXES = new Set(['rectangle', 'ellipse', 'diamond', 'sticky', 'text']);
const TRAVEL = { box: 0.35, arrow: 0.15 };
const DRAW = { box: 1, arrow: 0.6 };
const SLOWEST_UNIT_MS = 230;

/** One stroke for a box, by length fraction: the same start and direction as ExcaliFlow's own outline. */
export function outlinePoint(el, t) {
  const { x, y, width: w, height: h } = el;
  const k = Math.min(1, Math.max(0, t));
  if (TEXTLIKE.has(el.type)) return { x: x + w * k, y: y + h * 0.75 };
  if (el.type === 'ellipse') {
    const a = k * Math.PI * 2;
    return { x: x + w / 2 + (w / 2) * Math.cos(a), y: y + h / 2 + (h / 2) * Math.sin(a) };
  }
  if (el.type === 'diamond') {
    const c = [[x + w / 2, y], [x + w, y + h / 2], [x + w / 2, y + h], [x, y + h / 2], [x + w / 2, y]];
    const i = Math.min(3, Math.floor(k * 4));
    const f = k * 4 - i;
    return { x: c[i][0] + (c[i + 1][0] - c[i][0]) * f, y: c[i][1] + (c[i + 1][1] - c[i][1]) * f };
  }
  const r = cornerRadius(el);
  const corner = r * CORNER;
  const parts = [w - 2 * r, corner, h - 2 * r, corner, w - 2 * r, corner, h - 2 * r, corner];
  let left = k * outlineLength(el);
  let i = 0;
  while (i < 7 && left > parts[i]) left -= parts[i++];
  const f = parts[i] > 0 ? Math.min(1, left / parts[i]) : 0;
  const curve = (a, b, c) => {
    const m = 1 - f;
    return { x: m * m * a[0] + 2 * m * f * b[0] + f * f * c[0], y: m * m * a[1] + 2 * m * f * b[1] + f * f * c[1] };
  };
  const R = x + w;
  const B = y + h;
  switch (i) {
    case 0: return { x: x + r + parts[0] * f, y };
    case 1: return curve([R - r, y], [R, y], [R, y + r]);
    case 2: return { x: R, y: y + r + parts[2] * f };
    case 3: return curve([R, B - r], [R, B], [R - r, B]);
    case 4: return { x: R - r - parts[4] * f, y: B };
    case 5: return curve([x + r, B], [x, B], [x, B - r]);
    case 6: return { x, y: B - r - parts[6] * f };
    default: return curve([x, y + r], [x, y], [x + r, y]);
  }
}

const CORNER = 1.6232; // length of the rounded corner, in radii
const cornerRadius = el => (el.type === 'sticky' ? Math.min(6, el.width / 2, el.height / 2) : Math.min(16, el.width / 4, el.height / 4));

export function outlineLength(el) {
  const { width: w, height: h } = el;
  if (TEXTLIKE.has(el.type)) return w;
  if (el.type === 'ellipse') {
    const a = w / 2;
    const b = h / 2;
    return Math.PI * (3 * (a + b) - Math.sqrt((3 * a + b) * (a + 3 * b)));
  }
  if (el.type === 'diamond') return 4 * Math.hypot(w / 2, h / 2);
  const r = cornerRadius(el);
  return 2 * (w + h) - 8 * r + 4 * CORNER * r;
}

/** Where the pen rests on something it is not outlining: its lower right corner, clear of the label. */
export const holdPoint = el => ({ x: el.x + el.width - 12, y: el.y + el.height - 8 });

/**
 * drawn: ids that appear (or arrows that are drawn again). traced: ids that only changed looks.
 * held: a box the pen pushes along while it glides for glideMs.
 * Returns { entries, pen, penEndMs, endMs }, or null when there is nothing to show. `entries` has the
 * shape ExcaliFlow's own draw-in uses.
 */
export function planDrawing(elements, { drawn = [], traced = [], held = null, glideMs = 0, depthOf = () => 0 } = {}) {
  const want = new Set([...drawn, ...traced]);
  const isNew = new Set(drawn);
  const boxes = elements
    .filter(e => e && BOXES.has(e.type) && want.has(e.id))
    .sort((a, b) => depthOf(a.id) - depthOf(b.id) || (Math.abs(a.y - b.y) > 16 ? a.y - b.y : a.x - b.x));
  const arrows = elements.filter(e => e?.type === 'arrow' && want.has(e.id));
  const zones = elements.filter(e => e?.type === 'zone' && isNew.has(e.id));

  // A box, then every arrow that now has both its ends.
  const waiting = new Set(boxes.map(b => b.id));
  const left = new Set(arrows);
  const steps = [];
  const drawReadyArrows = () => {
    for (const a of left) {
      if (waiting.has(a.startBinding?.elementId) || waiting.has(a.endBinding?.elementId)) continue;
      left.delete(a);
      steps.push({ id: a.id, kind: 'arrow' });
    }
  };
  drawReadyArrows();
  for (const b of boxes) {
    steps.push({ id: b.id, kind: 'box' });
    waiting.delete(b.id);
    drawReadyArrows();
  }

  const entries = new Map();
  const pen = [];
  let clock = 0;
  if (steps.length === 0 && held) {
    pen.push({ id: held, kind: 'hold', start: Math.min(130, glideMs / 2), draw: glideMs - Math.min(130, glideMs / 2) });
    clock = glideMs;
  }
  // Big diagrams get a little more time, but the pen moves faster rather than making anyone wait.
  const budget = Math.min(2300, 1400 + 25 * steps.length);
  const units = steps.reduce((sum, s) => sum + TRAVEL[s.kind] + DRAW[s.kind], 0);
  const unit = Math.min(SLOWEST_UNIT_MS, budget / Math.max(1, units));
  let endMs = clock;
  for (const s of steps) {
    const start = clock + TRAVEL[s.kind] * unit;
    const draw = DRAW[s.kind] * unit;
    pen.push({ ...s, start, draw });
    clock = start + draw;
    if (!isNew.has(s.id)) continue;
    // Ink may finish a moment after a fast pen has left.
    const durationMs = s.kind === 'arrow' ? Math.max(draw, 160) : Math.max(draw, 120) + 200;
    entries.set(s.id, { delayMs: start, durationMs, traceMs: Math.max(draw, 120), kind: s.kind === 'arrow' ? 'arrow' : 'node' });
    endMs = Math.max(endMs, start + durationMs);
  }
  for (const z of zones) {
    const inside = boxes
      .filter(b => b.x + b.width / 2 >= z.x && b.x + b.width / 2 <= z.x + z.width && b.y + b.height / 2 >= z.y && b.y + b.height / 2 <= z.y + z.height)
      .map(b => entries.get(b.id)?.delayMs ?? 0);
    const delayMs = inside.length > 0 ? Math.max(0, Math.min(...inside) - 60) : 0;
    entries.set(z.id, { delayMs, durationMs: 360, kind: 'zone' });
    endMs = Math.max(endMs, delayMs + 360);
  }
  if (entries.size === 0 && pen.length === 0) return null;
  return { entries, pen, penEndMs: clock, endMs: Math.max(endMs, clock) };
}

/** What the pen does at this moment: travelling to step `index`, drawing it, or done. t runs 0 to 1. */
export function penStepAt(plan, ms) {
  let from = 0;
  for (let index = 0; index < plan.pen.length; index++) {
    const s = plan.pen[index];
    if (ms < s.start) return { index, phase: 'travel', t: Math.min(1, Math.max(0, (ms - from) / Math.max(1, s.start - from))) };
    if (ms < s.start + s.draw) return { index, phase: 'draw', t: (ms - s.start) / s.draw };
    from = s.start + s.draw;
  }
  return { index: plan.pen.length - 1, phase: 'done', t: 1 };
}
