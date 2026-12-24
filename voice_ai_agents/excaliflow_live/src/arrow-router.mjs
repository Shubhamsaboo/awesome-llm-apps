// Routes arrows around boxes. Pure geometry: no DOM, no ExcaliFlow globals.
//
// 1. Pick the best side of each box for every arrow (A* over the lines that run beside boxes).
// 2. Spread arrows that share a side so each has its own entry point.
// 3. Route again with those points fixed, then pull apart lines that still overlap.
// 4. Untangle: arrows that still cross swap entry points or look for another way.
// 5. Draw the route in the arrow's own style: curved, elbow or straight.

const BOX_TYPES = new Set(['rectangle', 'ellipse', 'diamond', 'sticky', 'text']);
const SIDES = ['top', 'right', 'bottom', 'left'];
const NORMAL = { top: [0, -1], right: [1, 0], bottom: [0, 1], left: [-1, 0] };
const OPPOSITE = { top: 'bottom', bottom: 'top', left: 'right', right: 'left' };
const DX = [0, 1, 0, -1]; // matches SIDES order
const DY = [-1, 0, 1, 0];

const PORT_GAP = 5; // space between a box edge and the arrow end
const CLEARANCE = 22; // preferred space between an arrow and any box
const TIGHT_CLEARANCES = [14, 8, 6]; // must stay above PORT_GAP
const MIN_DIRECT_GAP = 22; // closer than this, an arrow squeezed between two boxes is unreadable, so go around
const PORT_SPACING = 20;
const MIN_PORT_SPACING = 11;
const CORNER = 12; // keep ports off rounded corners
const MANUAL_BEND = 12; // curveOffset at or above this means the user bent the arrow

const BEND_COST = 32;
const OFF_FLOW_COST = 120; // more than the bend and the detour a side entry saves, so facing sides win
const CROSS_COST = 45;
const SHARE_COST = 30;
const MIXED_SIDE_COST = 60; // an arrow in and an arrow out on the same side
const BUSY_SIDE_COST = 14;
const PINNED_SIDE_COST = 300;
const BLOCKED_COST = 5000;
const ZONE_LANE = 16;
const AVOID_MARGIN = 28; // extra room around a box the user asked an arrow to avoid

export function isBox(el) {
  return Boolean(el && BOX_TYPES.has(el.type));
}

function toRect(el) {
  const w = Number(el.width) || 160;
  const h = Number(el.height) || 70;
  const x = Number(el.x) || 0;
  const y = Number(el.y) || 0;
  return { id: el.id, type: el.type, x, y, w, h, r: x + w, b: y + h, cx: x + w / 2, cy: y + h / 2 };
}

function overlaps(a, b) {
  return a.x < b.r && a.r > b.x && a.y < b.b && a.b > b.y;
}

function pointInRect(p, r, pad) {
  return p.x > r.x - pad && p.x < r.r + pad && p.y > r.y - pad && p.y < r.b + pad;
}

/** Like pointInRect, but follows the outline of ellipses and diamonds. */
function pointInShape(p, r, pad) {
  if (r.type !== 'ellipse' && r.type !== 'diamond') return pointInRect(p, r, pad);
  const u = Math.abs(p.x - r.cx) / Math.max(1, r.w / 2 + pad);
  const v = Math.abs(p.y - r.cy) / Math.max(1, r.h / 2 + pad);
  return (r.type === 'ellipse' ? u * u + v * v : u + v) < 1;
}

/** True when an axis-aligned segment enters the box grown by `pad`. */
function segmentHits(ax, ay, bx, by, r, pad) {
  const e = 0.01;
  return (
    Math.max(ax, bx) > r.x - pad + e &&
    Math.min(ax, bx) < r.r + pad - e &&
    Math.max(ay, by) > r.y - pad + e &&
    Math.min(ay, by) < r.b + pad - e
  );
}

/** Dense enough that no box can hide between two samples. */
function pathClear(samples, all, pad, inside = pointInRect) {
  let x = Infinity;
  let y = Infinity;
  let r0 = -Infinity;
  let b0 = -Infinity;
  for (const p of samples) {
    x = Math.min(x, p.x);
    r0 = Math.max(r0, p.x);
    y = Math.min(y, p.y);
    b0 = Math.max(b0, p.y);
  }
  const m = Math.max(0, pad) + 1;
  const rects = all.filter(r => r.x - m <= r0 && r.r + m >= x && r.y - m <= b0 && r.b + m >= y);
  if (rects.length === 0) return true;
  for (let i = 0; i < samples.length; i++) {
    const a = samples[i];
    const b = samples[i + 1] || a;
    const steps = Math.max(1, Math.ceil(Math.hypot(b.x - a.x, b.y - a.y) / 4));
    for (let k = 0; k < steps; k++) {
      const p = { x: a.x + ((b.x - a.x) * k) / steps, y: a.y + ((b.y - a.y) * k) / steps };
      for (const r of rects) if (inside(p, r, pad)) return false;
    }
  }
  return true;
}

/* ------------------------------------------------------------------ ports */

function isVerticalSide(side) {
  return side === 'top' || side === 'bottom';
}

/** Half the length of a side that arrows may use. */
function sideReach(r, side) {
  const half = (isVerticalSide(side) ? r.w : r.h) / 2;
  if (r.type === 'ellipse' || r.type === 'diamond') return half * 0.5;
  return Math.max(4, half - CORNER);
}

function sideCenter(r, side) {
  return isVerticalSide(side) ? r.cx : r.cy;
}

/** Point on the shape's real outline (not just its bounding box) at coordinate `at` along the side. */
function portPoint(r, side, at) {
  const vertical = isVerticalSide(side);
  const halfAlong = (vertical ? r.w : r.h) / 2;
  const halfOut = (vertical ? r.h : r.w) / 2;
  const u = Math.max(-1, Math.min(1, (at - sideCenter(r, side)) / halfAlong));
  let out = halfOut;
  if (r.type === 'ellipse') out = halfOut * Math.sqrt(1 - u * u);
  else if (r.type === 'diamond') out = halfOut * (1 - Math.abs(u));
  out += PORT_GAP;
  const [nx, ny] = NORMAL[side];
  return vertical ? { x: at, y: r.cy + ny * out } : { x: r.cx + nx * out, y: at };
}

/** Where the arrow is free to turn after leaving the box. */
function stubEnd(r, side, at, clearance) {
  if (side === 'top') return { x: at, y: r.y - clearance };
  if (side === 'bottom') return { x: at, y: r.b + clearance };
  if (side === 'left') return { x: r.x - clearance, y: at };
  return { x: r.r + clearance, y: at };
}

/** Sides that face each other. Diagonal arrows follow the reading direction; backward ones leave sideways, out of its way. */
function flowSides(from, to, vertical) {
  const dx = to.cx - from.cx;
  const dy = to.cy - from.cy;
  const gapX = Math.max(to.x - from.r, from.x - to.r);
  const gapY = Math.max(to.y - from.b, from.y - to.b);
  const forward = (vertical ? dy : dx) >= 0;
  const useVertical = gapY > 0 && gapX > 0 ? vertical === forward : gapY >= gapX;
  const out = useVertical ? (dy >= 0 ? 'bottom' : 'top') : dx >= 0 ? 'right' : 'left';
  return { out, in: OPPOSITE[out], gap: Math.max(gapX, gapY) };
}

/* ----------------------------------------------------------------- search */

class Heap {
  constructor() {
    this.k = [];
    this.v = [];
  }
  get size() {
    return this.k.length;
  }
  push(key, val) {
    const { k, v } = this;
    let i = k.length;
    k.push(key);
    v.push(val);
    while (i > 0) {
      const p = (i - 1) >> 1;
      if (k[p] <= key) break;
      k[i] = k[p];
      v[i] = v[p];
      i = p;
    }
    k[i] = key;
    v[i] = val;
  }
  pop() {
    const { k, v } = this;
    const top = v[0];
    const key = k.pop();
    const val = v.pop();
    const n = k.length;
    if (n > 0) {
      let i = 0;
      for (;;) {
        let c = 2 * i + 1;
        if (c >= n) break;
        if (c + 1 < n && k[c + 1] < k[c]) c++;
        if (k[c] >= key) break;
        k[i] = k[c];
        v[i] = v[c];
        i = c;
      }
      k[i] = key;
      v[i] = val;
    }
    return top;
  }
}

function buildLines(values) {
  const sorted = [...new Set(values)].sort((a, b) => a - b);
  const out = [];
  for (let i = 0; i < sorted.length; i++) {
    out.push(sorted[i]);
    if (i + 1 < sorted.length && sorted[i + 1] - sorted[i] > 14) out.push((sorted[i] + sorted[i + 1]) / 2);
  }
  return out;
}

/** Zone edges: arrows may cross them freely but should not run along them. `beside` is a lane just outside. */
function zoneBorders(elements) {
  return elements.filter(e => e?.type === 'zone' && e.width > 0 && e.height > 0).flatMap(z => {
    const [r, b] = [z.x + z.width, z.y + z.height];
    return [
      { h: true, at: z.y, lo: z.x, hi: r, beside: z.y - ZONE_LANE, border: true },
      { h: true, at: b, lo: z.x, hi: r, beside: b + ZONE_LANE, border: true },
      { h: false, at: z.x, lo: z.y, hi: b, beside: z.x - ZONE_LANE, border: true },
      { h: false, at: r, lo: z.y, hi: b, beside: r + ZONE_LANE, border: true }
    ];
  });
}

/** Cost of running next to, on top of, or across arrows that are already routed. */
function trafficCost(ax, ay, bx, by, used) {
  let cost = 0;
  const horizontal = ay === by;
  for (const s of used) {
    if (horizontal === s.h) {
      if (Math.abs((horizontal ? ay : ax) - s.at) >= 7) continue;
      const lo = Math.max(horizontal ? Math.min(ax, bx) : Math.min(ay, by), s.lo);
      const hi = Math.min(horizontal ? Math.max(ax, bx) : Math.max(ay, by), s.hi);
      if (hi - lo > 0.5) cost += SHARE_COST + (hi - lo);
    } else if (!s.border) {
      const mine = horizontal ? ay : ax;
      const lo = horizontal ? Math.min(ax, bx) : Math.min(ay, by);
      const hi = horizontal ? Math.max(ax, bx) : Math.max(ay, by);
      // Half-open so a crossing that lands on a grid line is only counted once.
      if (s.at >= lo && s.at < hi && mine > s.lo && mine < s.hi) cost += CROSS_COST;
    }
  }
  return cost;
}

/**
 * Cheapest right-angle path between any start and goal port.
 * Ports are { side, at, cost, point, stub }.
 */
function search(starts, goals, rects, clearance, used, allowBlocked, crossCost = CROSS_COST) {
  const xv = [];
  const yv = [];
  for (const r of rects) {
    xv.push(r.x - clearance, r.r + clearance);
    yv.push(r.y - clearance, r.b + clearance);
  }
  for (const p of [...starts, ...goals]) {
    xv.push(p.stub.x);
    yv.push(p.stub.y);
  }
  for (const s of used) if (s.border && s.beside !== undefined) (s.h ? yv : xv).push(s.beside);
  const xs = buildLines(xv);
  const ys = buildLines(yv);
  const nx = xs.length;
  const ny = ys.length;
  const xi = new Map(xs.map((x, i) => [x, i]));
  const yi = new Map(ys.map((y, i) => [y, i]));

  // Per grid edge (to the right of / below each node): does it enter a box, and what traffic does it meet?
  const blockedH = new Uint8Array(nx * ny);
  const blockedV = new Uint8Array(nx * ny);
  const e = 0.01;
  for (const r of rects) {
    const x0 = r.x - clearance + e;
    const x1 = r.r + clearance - e;
    const y0 = r.y - clearance + e;
    const y1 = r.b + clearance - e;
    for (let iy = 0; iy < ny && ys[iy] < y1; iy++) {
      const inY = ys[iy] > y0;
      const spansY = iy + 1 < ny && ys[iy + 1] > y0;
      if (!inY && !spansY) continue;
      for (let ix = 0; ix < nx && xs[ix] < x1; ix++) {
        if (inY && ix + 1 < nx && xs[ix + 1] > x0) blockedH[iy * nx + ix] = 1;
        if (spansY && xs[ix] > x0) blockedV[iy * nx + ix] = 1;
      }
    }
  }
  // Same rules as trafficCost, painted once per routed segment instead of once per edge.
  const trafficH = new Float64Array(nx * ny);
  const trafficV = new Float64Array(nx * ny);
  for (const s of used) {
    const [along, across, na, nc] = s.h ? [xs, ys, nx, ny] : [ys, xs, ny, nx];
    const [same, other] = s.h ? [trafficH, trafficV] : [trafficV, trafficH];
    const index = s.h ? (a, c) => c * nx + a : (a, c) => a * nx + c;
    let a0 = 0;
    while (a0 + 1 < na && along[a0 + 1] <= s.lo) a0++;
    for (let c = 0; c < nc && across[c] < s.at + 7; c++) {
      if (across[c] > s.at - 7) {
        for (let a = a0; a + 1 < na && along[a] < s.hi; a++) {
          const shared = Math.min(along[a + 1], s.hi) - Math.max(along[a], s.lo);
          if (shared > 0.5) same[index(a, c)] += SHARE_COST + shared;
        }
      }
      if (!s.border && c + 1 < nc && s.at >= across[c] && s.at < across[c + 1]) {
        for (let a = a0; a < na && along[a] < s.hi; a++) if (along[a] > s.lo) other[index(a, c)] += crossCost;
      }
    }
  }

  const best = new Float64Array(nx * ny * 4).fill(Infinity);
  const prev = new Int32Array(nx * ny * 4).fill(-1);
  const startOf = new Map();
  const goalAt = new Map();
  for (const g of goals) {
    const v = yi.get(g.stub.y) * nx + xi.get(g.stub.x);
    if (!goalAt.has(v)) goalAt.set(v, []);
    goalAt.get(v).push(g);
  }
  // Distance left, plus the bends that cannot be avoided from here. Never an overestimate.
  const goalInfo = goals.map(g => ({ x: g.stub.x, y: g.stub.y, cost: g.cost, dir: SIDES.indexOf(OPPOSITE[g.side]) }));
  const estimate = (x, y, d) => {
    let m = Infinity;
    for (const g of goalInfo) {
      const dx = g.x - x;
      const dy = g.y - y;
      const straight = d === g.dir && (DX[d] ? dy === 0 && dx * DX[d] >= 0 : dx === 0 && dy * DY[d] >= 0);
      const bends = straight ? 0 : (d & 1) === (g.dir & 1) ? 2 : 1;
      m = Math.min(m, Math.abs(dx) + Math.abs(dy) + g.cost + bends * BEND_COST);
    }
    return m;
  };

  const heap = new Heap();
  for (const s of starts) {
    const state = (yi.get(s.stub.y) * nx + xi.get(s.stub.x)) * 4 + SIDES.indexOf(s.side);
    if (s.cost < best[state]) {
      best[state] = s.cost;
      startOf.set(state, s);
      heap.push(s.cost + estimate(s.stub.x, s.stub.y, state & 3), state);
    }
  }

  let endCost = Infinity;
  let endState = -1;
  let endGoal = null;
  const closed = new Uint8Array(nx * ny * 4);

  while (heap.size > 0) {
    if (heap.k[0] >= endCost) break;
    const state = heap.pop();
    if (closed[state]) continue;
    closed[state] = 1;
    const dir = state & 3;
    const v = state >> 2;
    const ix = v % nx;
    const iy = (v - ix) / nx;
    const g = best[state];

    for (const goal of goalAt.get(v) || []) {
      const inDir = SIDES.indexOf(OPPOSITE[goal.side]);
      if (inDir === ((dir + 2) & 3)) continue;
      const total = g + goal.cost + (inDir === dir ? 0 : BEND_COST);
      if (total < endCost) {
        endCost = total;
        endState = state;
        endGoal = goal;
      }
    }

    for (let d = 0; d < 4; d++) {
      if (d === ((dir + 2) & 3)) continue;
      const jx = ix + DX[d];
      const jy = iy + DY[d];
      if (jx < 0 || jy < 0 || jx >= nx || jy >= ny) continue;
      const nextState = (jy * nx + jx) * 4 + d;
      if (closed[nextState]) continue;
      const ax = xs[ix];
      const ay = ys[iy];
      const bx = xs[jx];
      const by = ys[jy];
      let cost = Math.abs(bx - ax) + Math.abs(by - ay) + (d === dir ? 0 : BEND_COST);
      if (g + cost >= best[nextState]) continue;
      const edge = d === 1 || d === 2 ? v : jy * nx + jx;
      const horizontal = (d & 1) === 1;
      if ((horizontal ? blockedH : blockedV)[edge]) {
        if (!allowBlocked) continue;
        cost += BLOCKED_COST;
      }
      cost += (horizontal ? trafficH : trafficV)[edge];
      if (g + cost >= best[nextState]) continue;
      best[nextState] = g + cost;
      prev[nextState] = state;
      heap.push(g + cost + estimate(bx, by, d), nextState);
    }
  }

  if (!endGoal) return null;
  const pts = [endGoal.point];
  let s = endState;
  let first = s;
  while (s >= 0) {
    const v = s >> 2;
    pts.push({ x: xs[v % nx], y: ys[(v - (v % nx)) / nx] });
    first = s;
    s = prev[s];
  }
  const start = startOf.get(first);
  pts.push(start.point);
  return { start, goal: endGoal, points: simplify(pts.reverse()), blocked: endCost >= BLOCKED_COST };
}

function simplify(pts) {
  const out = [];
  for (const p of pts) {
    const a = out[out.length - 1];
    if (a && Math.abs(a.x - p.x) < 0.01 && Math.abs(a.y - p.y) < 0.01) continue;
    const z = out[out.length - 2];
    if (a && z && ((Math.abs(z.x - a.x) < 0.01 && Math.abs(a.x - p.x) < 0.01) || (Math.abs(z.y - a.y) < 0.01 && Math.abs(a.y - p.y) < 0.01))) {
      out[out.length - 1] = p;
    } else {
      out.push(p);
    }
  }
  return out;
}

function toSegments(points) {
  const segs = [];
  for (let i = 0; i + 1 < points.length; i++) {
    const a = points[i];
    const b = points[i + 1];
    const h = Math.abs(a.y - b.y) < 0.01;
    segs.push(
      h
        ? { h, at: a.y, lo: Math.min(a.x, b.x), hi: Math.max(a.x, b.x) }
        : { h, at: a.x, lo: Math.min(a.y, b.y), hi: Math.max(a.y, b.y) }
    );
  }
  return segs;
}

const NEARBY = 160;

/** Searches among nearby boxes first; the whole board only matters when that path runs into something. */
function findPath(job, portsFor, used) {
  const { from, to } = job;
  const area = {
    x: Math.min(from.x, to.x) - NEARBY,
    y: Math.min(from.y, to.y) - NEARBY,
    r: Math.max(from.r, to.r) + NEARBY,
    b: Math.max(from.b, to.b) + NEARBY
  };
  const near = job.rects.filter(r => overlaps(r, area));
  if (near.length < job.rects.length) {
    const inArea = used.filter(s => (s.h ? s.at > area.y && s.at < area.b && s.hi > area.x && s.lo < area.r : s.at > area.x && s.at < area.r && s.hi > area.y && s.lo < area.b));
    const res = findPathAmong({ ...job, rects: near }, portsFor, inArea);
    const far = job.rects.filter(r => !near.includes(r));
    const hits = toSegments(res.points).some(s => far.some(r => (s.h ? segmentHits(s.lo, s.at, s.hi, s.at, r, 5) : segmentHits(s.at, s.lo, s.at, s.hi, r, 5))));
    if (!res.blocked && !hits) return res;
  }
  return findPathAmong(job, portsFor, used);
}

/** Tries roomy clearances first, then tight ones. Crossing a box is the last resort. */
function findPathAmong(job, portsFor, used) {
  const preferred = job.flow.gap >= MIN_DIRECT_GAP ? Math.min(CLEARANCE, Math.floor(job.flow.gap / 2) - 1) : CLEARANCE;
  const clearances = [preferred, ...TIGHT_CLEARANCES.filter(c => c < preferred)];
  for (const c of clearances) {
    const { starts, goals } = portsFor(c);
    const open = (p, own) =>
      !job.rects.some(r => r.id !== own.id && segmentHits(p.point.x, p.point.y, p.stub.x, p.stub.y, r, Math.min(c, 3)));
    const s = starts.filter(p => open(p, job.from));
    const g = goals.filter(p => open(p, job.to));
    if (s.length === 0 || g.length === 0) continue;
    const res = search(s, g, job.rects, c, used, false, job.crossCost);
    if (res) return res;
  }
  const last = TIGHT_CLEARANCES[TIGHT_CLEARANCES.length - 1];
  const { starts, goals } = portsFor(last);
  return search(starts, goals, job.rects, last, used, true, job.crossCost);
}

/* ------------------------------------------------------------------ slots */

/** A straight run looks best through the narrower box's middle, if the boxes line up closely enough. */
function straightCoordinate(job) {
  const { from, to } = job;
  if (OPPOSITE[job.outSide] !== job.inSide) return null;
  const vertical = isVerticalSide(job.outSide);
  const [nx, ny] = NORMAL[job.outSide];
  const ahead = vertical ? (to.cy - from.cy) * ny : (to.cx - from.cx) * nx;
  if (ahead <= 0) return null;
  const a = sideCenter(from, job.outSide);
  const b = sideCenter(to, job.inSide);
  const sizeA = vertical ? from.w : from.h;
  const sizeB = vertical ? to.w : to.h;
  const at = sizeA <= sizeB ? a : b;
  const offA = Math.abs(at - a);
  const offB = Math.abs(at - b);
  if (offA > sideReach(from, job.outSide) || offB > sideReach(to, job.inSide)) return null;
  if (Math.abs(a - b) > Math.max(12, 0.3 * Math.min(sizeA, sizeB))) return null;
  const lineStart = portPoint(from, job.outSide, at);
  const lineEnd = portPoint(to, job.inSide, at);
  const others = job.rects.filter(r => r.id !== from.id && r.id !== to.id);
  return others.some(r => segmentHits(lineStart.x, lineStart.y, lineEnd.x, lineEnd.y, r, 6)) ? null : at;
}

/** Where along the side an arrow is going: where its own path turns to first, so neighbours don't cross on the way out. */
function headingOf(job, end, side, other) {
  const axis = isVerticalSide(side) ? 'x' : 'y';
  const turnAt = job.points?.[end === 'out' ? 2 : job.points.length - 3];
  const center = axis === 'x' ? other.cx : other.cy;
  return job.points?.length > 3 && turnAt ? turnAt[axis] + center / 1e4 : center;
}

function assignSlots(jobs) {
  const groups = new Map();
  const add = (job, end) => {
    const rect = end === 'out' ? job.from : job.to;
    const other = end === 'out' ? job.to : job.from;
    const side = end === 'out' ? job.outSide : job.inSide;
    const key = `${rect.id}|${side}`;
    if (!groups.has(key)) groups.set(key, { rect, side, ends: [] });
    groups.get(key).ends.push({ job, end, toward: headingOf(job, end, side, other) });
  };
  const straightPairs = new Map();
  for (const job of jobs) {
    job.straightAt = straightCoordinate(job);
    if (job.straightAt !== null) {
      const key = [job.from.id, job.to.id].sort().join('|');
      if (!straightPairs.has(key)) straightPairs.set(key, []);
      straightPairs.get(key).push(job);
    }
    add(job, 'out');
    add(job, 'in');
  }
  for (const pair of straightPairs.values()) {
    if (pair.length < 2) continue;
    const reach = Math.min(...pair.flatMap(j => [
      sideReach(j.from, j.outSide) - Math.abs(j.straightAt - sideCenter(j.from, j.outSide)),
      sideReach(j.to, j.inSide) - Math.abs(j.straightAt - sideCenter(j.to, j.inSide))
    ]));
    const step = Math.min(PORT_SPACING, (2 * Math.max(0, reach)) / (pair.length - 1));
    pair.forEach((j, i) => { j.straightAt += (i - (pair.length - 1) / 2) * step; });
  }

  for (const { rect, side, ends } of groups.values()) {
    const center = sideCenter(rect, side);
    const reach = sideReach(rect, side);
    const step = ends.length > 1 ? Math.min(PORT_SPACING, (2 * reach) / (ends.length - 1)) : 0;
    const fixed = ends.filter(e => e.job.straightAt !== null);
    const free = ends.filter(e => e.job.straightAt === null).sort((a, b) => a.toward - b.toward);
    const set = (e, at) => { e.job[e.end === 'out' ? 'outAt' : 'inAt'] = Math.max(center - reach, Math.min(center + reach, at)); };
    const taken = [];
    for (const e of fixed) {
      set(e, e.job.straightAt);
      taken.push(e.job.straightAt);
    }
    if (fixed.length === 0) {
      free.forEach((e, i) => set(e, center + (i - (free.length - 1) / 2) * step));
      continue;
    }
    const mid = taken.reduce((s, t) => s + t, 0) / taken.length;
    const place = (list, sign) => {
      // Fit them all on their own side of the straight arrow, closer together if need be: swapping sides makes arrows cross.
      const edge = sign > 0 ? Math.max(...taken) : Math.min(...taken);
      const own = Math.min(PORT_SPACING, (sign * (center + sign * reach - edge)) / (list.length || 1));
      if (own >= MIN_PORT_SPACING) {
        list.forEach((e, i) => {
          const at = edge + sign * own * (i + 1);
          set(e, at);
          taken.push(at);
        });
        return;
      }
      for (const e of list) {
        let at = null;
        for (const dir of [sign, -sign]) {
          for (let k = 1; k <= ends.length && at === null; k++) {
            const c = mid + dir * k * step;
            if (Math.abs(c - center) <= reach + 0.01 && taken.every(t => Math.abs(t - c) >= step * 0.9)) at = c;
          }
        }
        if (at === null) {
          // Crowded side: take the middle of the widest free stretch.
          const marks = [center - reach, ...taken, center + reach].sort((a, b) => a - b);
          let widest = -1;
          for (let i = 0; i + 1 < marks.length; i++) {
            if (marks[i + 1] - marks[i] > widest) {
              widest = marks[i + 1] - marks[i];
              at = i === 0 ? marks[0] : i + 2 === marks.length ? marks[i + 1] : (marks[i] + marks[i + 1]) / 2;
            }
          }
        }
        set(e, at);
        taken.push(at);
      }
    };
    place(free.filter(e => e.toward < mid).reverse(), -1);
    place(free.filter(e => e.toward >= mid), 1);
  }
}

/* ----------------------------------------------------- jogs and lane spreading */

/** Slides an arrow's end along its box when that removes a tiny step next to it. */
function straightenJogs(jobs) {
  const ports = new Map();
  const portsOn = (rect, side) => {
    const key = `${rect.id}|${side}`;
    if (!ports.has(key)) ports.set(key, new Map());
    return ports.get(key);
  };
  for (const job of jobs) {
    portsOn(job.from, job.outSide).set(`${job.id}|out`, job.outAt);
    portsOn(job.to, job.inSide).set(`${job.id}|in`, job.inAt);
  }
  for (const job of jobs) {
    for (const end of ['out', 'in']) {
      const pts = end === 'out' ? job.points : [...job.points].reverse();
      if (pts.length < 4) continue;
      const [p0, p1, p2, p3] = pts;
      const rect = end === 'out' ? job.from : job.to;
      const side = end === 'out' ? job.outSide : job.inSide;
      const axis = isVerticalSide(side) ? 'x' : 'y';
      const step = Math.abs(p2[axis] - p1[axis]);
      if (step >= 24 || Math.abs(p3[axis] - p2[axis]) > 0.01) continue;
      const at = p2[axis];
      if (Math.abs(at - sideCenter(rect, side)) > sideReach(rect, side)) continue;
      const mine = portsOn(rect, side);
      const key = `${job.id}|${end}`;
      // Stay clear of the other arrows on this side, and never swap order with them.
      if ([...mine].some(([k, v]) => k !== key && (Math.abs(v - at) < MIN_PORT_SPACING - 1 || (v - at) * (v - p0[axis]) < 0))) continue;
      const start = portPoint(rect, side, at);
      if (job.rects.some(r => segmentHits(start.x, start.y, p2.x, p2.y, r, r === rect ? 0 : 5))) continue;
      const next = simplify([start, ...pts.slice(2)]);
      job.points = end === 'out' ? next : next.reverse();
      job[end === 'out' ? 'outAt' : 'inAt'] = at;
      mine.set(key, at);
    }
  }
}


function spreadLanes(jobs, kept) {
  const placed = [...kept];
  for (const job of jobs) {
    const pts = job.points;
    for (let i = 1; i + 2 < pts.length; i++) {
      const a = pts[i];
      const b = pts[i + 1];
      const horizontal = Math.abs(a.y - b.y) < 0.01;
      const axis = horizontal ? 'y' : 'x';
      const at = a[axis];
      const lo = horizontal ? Math.min(a.x, b.x) : Math.min(a.y, b.y);
      const hi = horizontal ? Math.max(a.x, b.x) : Math.max(a.y, b.y);
      const before = pts[i - 1];
      const after = pts[i + 2];
      const clash = v => placed.some(s => s.h === horizontal && Math.abs(s.at - v) < 7 && Math.min(hi, s.hi) - Math.max(lo, s.lo) > 2);
      const crossings = v => trafficCost(...(horizontal ? [lo, v, hi, v] : [v, lo, v, hi]), placed) +
        trafficCost(before.x, before.y, horizontal ? before.x : v, horizontal ? v : before.y, placed) +
        trafficCost(horizontal ? after.x : v, horizontal ? v : after.y, after.x, after.y, placed);
      // A lane between two boxes looks best halfway; otherwise it only moves to get off another arrow.
      const between = pts.length === 4 && (before[axis] - at) * (after[axis] - at) < 0;
      const shifts = [9, -9, 18, -18, 27, -27, 36, -36].map(off => at + off);
      const candidates = between ? [(before[axis] + after[axis]) / 2, ...(clash(at) ? shifts : [])] : clash(at) ? shifts : [];
      const now = clash(at) ? Infinity : crossings(at);
      for (const v of candidates) {
        if (Math.abs(v - at) < 0.5) break;
        if (clash(v) || crossings(v) > now) continue;
        // Neighbours must keep their direction and enough length for a clean turn.
        const keeps = [before, after].every(n => Math.sign(n[axis] - at) === Math.sign(n[axis] - v) && Math.abs(n[axis] - v) >= 10);
        if (!keeps) continue;
        const na = { ...a, [axis]: v };
        const nb = { ...b, [axis]: v };
        const ok = !job.rects.some(r => {
          const own = r.id === job.from.id || r.id === job.to.id;
          return (
            segmentHits(na.x, na.y, nb.x, nb.y, r, 5) ||
            segmentHits(before.x, before.y, na.x, na.y, r, own ? 0 : 3) ||
            segmentHits(nb.x, nb.y, after.x, after.y, r, own ? 0 : 3)
          );
        });
        if (!ok) continue;
        pts[i] = na;
        pts[i + 1] = nb;
        break;
      }
    }
    placed.push(...toSegments(pts));
  }
}

/* --------------------------------------------------------------- untangling */

const UNTANGLE_CROSS_COST = 260; // how far an arrow may go around to avoid crossing another
const UNTANGLE_TRIES = 90;
const UNTANGLE_WORK = 45000; // each try costs more on a fuller board, so those get fewer

/** A drawn path reduced to the points where it turns, with its bounds. */
function toLine(path) {
  const samples = path.filter((p, i) => i === 0 || i === path.length - 1 || p.tx !== path[i + 1].tx || p.ty !== path[i + 1].ty || p.tx !== path[i - 1].tx || p.ty !== path[i - 1].ty);
  let x = Infinity;
  let y = Infinity;
  let r = -Infinity;
  let b = -Infinity;
  for (const p of samples) {
    if (p.x < x) x = p.x;
    if (p.x > r) r = p.x;
    if (p.y < y) y = p.y;
    if (p.y > b) b = p.y;
  }
  return { s: samples, x, y, r, b };
}

const turn = (a, b, p) => Math.sign((b.x - a.x) * (p.y - a.y) - (b.y - a.y) * (p.x - a.x));

function linesCross(A, B) {
  if (A.x > B.r || A.r < B.x || A.y > B.b || A.b < B.y) return false;
  const [a, b] = [A.s, B.s];
  for (let i = 1; i < a.length; i++) {
    const p = a[i - 1];
    const q = a[i];
    const x = Math.min(p.x, q.x);
    const r = Math.max(p.x, q.x);
    const y = Math.min(p.y, q.y);
    const bottom = Math.max(p.y, q.y);
    if (r < B.x || x > B.r || bottom < B.y || y > B.b) continue;
    for (let j = 1; j < b.length; j++) {
      const m = b[j - 1];
      const n = b[j];
      if ((m.x < x && n.x < x) || (m.x > r && n.x > r) || (m.y < y && n.y < y) || (m.y > bottom && n.y > bottom)) continue;
      if (turn(p, q, m) * turn(p, q, n) < 0 && turn(m, n, p) * turn(m, n, q) < 0) return true;
    }
  }
  return false;
}

/** Free places for an arrow's end on one side: next to, between and beyond the arrows already there. */
function freeSpots(rect, side, taken) {
  const center = sideCenter(rect, side);
  const reach = sideReach(rect, side);
  const marks = [...taken].sort((a, b) => a - b);
  const spots = marks.length === 0 ? [center] : [marks[0] - PORT_SPACING, marks[0] - MIN_PORT_SPACING, marks.at(-1) + MIN_PORT_SPACING, marks.at(-1) + PORT_SPACING];
  for (let i = 1; i < marks.length; i++) spots.push((marks[i - 1] + marks[i]) / 2);
  return spots.filter(at => Math.abs(at - center) <= reach + 0.01 && marks.every(m => Math.abs(m - at) >= MIN_PORT_SPACING - 1.5));
}

/** Takes crossings out one by one. A change stays only if fewer lines cross afterwards. */
function untangle(jobs, kept) {
  const lines = new Map(jobs.map(j => [j, toLine(drawRoute(j))]));
  const crossingsOf = (job, line = lines.get(job), skip = null) => jobs.reduce((n, o) => n + (o !== job && o !== skip && linesCross(line, lines.get(o)) ? 1 : 0), 0);
  const save = job => ({ points: job.points, outSide: job.outSide, inSide: job.inSide, outAt: job.outAt, inAt: job.inAt });
  const others = skip => [...kept, ...jobs.filter(j => !skip.includes(j)).flatMap(j => toSegments(j.points))];
  const endsOf = job => [['out', job.from, job.outSide, job.outAt], ['in', job.to, job.inSide, job.inAt]];
  const port = (rect, side, at, c, cost = 0) => ({ side, at, cost, point: portPoint(rect, side, at), stub: stubEnd(rect, side, at, c) });
  let tries = Math.min(UNTANGLE_TRIES, Math.floor(UNTANGLE_WORK / jobs.length ** 2));

  /** Routes again with the ends where they are now. */
  const reroute = (job, used) => {
    const res = findPath({ ...job, crossCost: UNTANGLE_CROSS_COST }, c => ({ starts: [port(job.from, job.outSide, job.outAt, c)], goals: [port(job.to, job.inSide, job.inAt, c)] }), used);
    job.points = res.points;
    return !res.blocked;
  };

  /** Two arrows on the same side of a box trade places there. */
  const swapEnds = (a, b) => {
    for (const [endA, rectA, sideA, atA] of endsOf(a)) {
      for (const [endB, rectB, sideB, atB] of endsOf(b)) {
        if (rectA !== rectB || sideA !== sideB || tries-- <= 0) continue;
        const old = [save(a), save(b)];
        const before = crossingsOf(a) + crossingsOf(b, lines.get(b), a);
        a[`${endA}At`] = atB;
        b[`${endB}At`] = atA;
        const used = others([a, b]);
        const fine = reroute(a, used) && reroute(b, [...used, ...toSegments(a.points)]);
        const [lineA, lineB] = [toLine(drawRoute(a)), toLine(drawRoute(b))];
        const after = crossingsOf(a, lineA, b) + crossingsOf(b, lineB, a) + (linesCross(lineA, lineB) ? 1 : 0);
        if (fine && after < before) {
          lines.set(a, lineA);
          lines.set(b, lineB);
          return true;
        }
        Object.assign(a, old[0]);
        Object.assign(b, old[1]);
      }
    }
    return false;
  };

  /** One arrow looks for another way, from any free place on any side. */
  const anotherWay = job => {
    if (tries-- <= 0) return false;
    const taken = new Map();
    for (const o of jobs) {
      if (o === job) continue;
      for (const [, rect, side, at] of endsOf(o)) {
        const key = `${rect.id}|${side}`;
        taken.set(key, [...(taken.get(key) || []), at]);
      }
    }
    const ports = (rect, end, now, flowSide, must, pin, c) => SIDES.filter(side => !must || side === must).flatMap(side => {
      const cost = (side === (pin || flowSide) ? 0 : OFF_FLOW_COST / 2) + (pin && pin !== side ? PINNED_SIDE_COST : 0);
      const spots = freeSpots(rect, side, taken.get(`${rect.id}|${side}`) || []);
      return (side === now[0] ? [...spots, now[1]] : spots).map(at => port(rect, side, at, c, cost));
    });
    const old = save(job);
    const before = crossingsOf(job);
    const res = findPath({ ...job, crossCost: UNTANGLE_CROSS_COST }, c => ({
      starts: ports(job.from, 'out', [old.outSide, old.outAt], job.flow.out, job.mustOut, job.pinOut, c),
      goals: ports(job.to, 'in', [old.inSide, old.inAt], job.flow.in, job.mustIn, job.pinIn, c)
    }), others([job]));
    Object.assign(job, { points: res.points, outSide: res.start.side, outAt: res.start.at, inSide: res.goal.side, inAt: res.goal.at });
    const line = toLine(drawRoute(job));
    if (!res.blocked && crossingsOf(job, line) < before) {
      lines.set(job, line);
      return true;
    }
    Object.assign(job, old);
    return false;
  };

  for (let round = 0, better = true; better && round < 4 && tries > 0; round++) {
    better = false;
    for (let i = 0; i < jobs.length; i++) {
      for (let j = i + 1; j < jobs.length && tries > 0; j++) {
        if (linesCross(lines.get(jobs[i]), lines.get(jobs[j]))) better = swapEnds(jobs[i], jobs[j]) || better;
      }
    }
    const tangled = jobs.map(j => [j, crossingsOf(j)]).filter(([, n]) => n > 0).sort((a, b) => b[1] - a[1]);
    for (const [job] of tangled) if (crossingsOf(job) > 0) better = anotherWay(job) || better;
  }
}

/* ---------------------------------------------------------------- drawing */

function lineSamples(out, a, b) {
  const len = Math.hypot(b.x - a.x, b.y - a.y);
  if (len < 0.01) return;
  const n = Math.max(1, Math.round(len / 8));
  const tx = (b.x - a.x) / len;
  const ty = (b.y - a.y) / len;
  for (let i = out.length ? 1 : 0; i <= n; i++) out.push({ x: a.x + ((b.x - a.x) * i) / n, y: a.y + ((b.y - a.y) * i) / n, tx, ty });
}

function roundedSamples(points, radius) {
  const out = [];
  let from = points[0];
  for (let i = 1; i + 1 < points.length; i++) {
    const p = points[i];
    const a = points[i - 1];
    const b = points[i + 1];
    const la = Math.hypot(p.x - a.x, p.y - a.y);
    const lb = Math.hypot(b.x - p.x, b.y - p.y);
    const r = Math.min(radius, i === 1 ? la * 0.7 : la / 2, i + 2 === points.length ? lb * 0.6 : lb / 2);
    const s = { x: p.x + ((a.x - p.x) / la) * r, y: p.y + ((a.y - p.y) / la) * r };
    const e = { x: p.x + ((b.x - p.x) / lb) * r, y: p.y + ((b.y - p.y) / lb) * r };
    lineSamples(out, from, s);
    const n = Math.max(4, Math.round(r / 3));
    for (let k = 1; k <= n; k++) {
      const t = k / n;
      const m = 1 - t;
      const dx = m * (p.x - s.x) + t * (e.x - p.x);
      const dy = m * (p.y - s.y) + t * (e.y - p.y);
      const d = Math.hypot(dx, dy) || 1;
      out.push({ x: m * m * s.x + 2 * m * t * p.x + t * t * e.x, y: m * m * s.y + 2 * m * t * p.y + t * t * e.y, tx: dx / d, ty: dy / d });
    }
    from = e;
  }
  lineSamples(out, from, points[points.length - 1]);
  return out;
}

/** The soft S-curve ExcaliFlow draws between two facing sides. */
function cubicSamples(p0, p1, outSide, inSide) {
  const len = Math.hypot(p1.x - p0.x, p1.y - p0.y);
  const h = Math.min(115, Math.max(30, len * 0.42));
  const c0 = { x: p0.x + NORMAL[outSide][0] * h, y: p0.y + NORMAL[outSide][1] * h };
  const c1 = { x: p1.x + NORMAL[inSide][0] * h, y: p1.y + NORMAL[inSide][1] * h };
  const n = Math.max(16, Math.round(len / 7));
  const out = [];
  for (let i = 0; i <= n; i++) {
    const t = i / n;
    const m = 1 - t;
    const dx = 3 * m * m * (c0.x - p0.x) + 6 * m * t * (c1.x - c0.x) + 3 * t * t * (p1.x - c1.x);
    const dy = 3 * m * m * (c0.y - p0.y) + 6 * m * t * (c1.y - c0.y) + 3 * t * t * (p1.y - c1.y);
    const d = Math.hypot(dx, dy) || 1;
    out.push({
      x: m * m * m * p0.x + 3 * m * m * t * c0.x + 3 * m * t * t * c1.x + t * t * t * p1.x,
      y: m * m * m * p0.y + 3 * m * m * t * c0.y + 3 * m * t * t * c1.y + t * t * t * p1.y,
      tx: dx / d,
      ty: dy / d
    });
  }
  return out;
}

function drawRoute(job) {
  const { points, style } = job;
  const p0 = points[0];
  const p1 = points[points.length - 1];
  const others = job.rects.filter(r => r.id !== job.from.id && r.id !== job.to.id);
  const own = job.rects.filter(r => r.id === job.from.id || r.id === job.to.id);
  const clear = s => pathClear(s, others, 5) && pathClear(s, own, 1, pointInShape);

  if (points.length === 2) return roundedSamples(points, 0);
  if (style === 'straight') {
    const direct = [];
    lineSamples(direct, p0, p1);
    if (clear(direct)) return direct;
  }
  if (style === 'curved') {
    if (points.length <= 4) {
      const soft = cubicSamples(p0, p1, job.outSide, job.inSide);
      if (clear(soft)) return soft;
    }
    for (const r of [34, 22, 12]) {
      const s = roundedSamples(points, r);
      if (clear(s)) return s;
    }
  }
  return roundedSamples(points, 8);
}

function toGeometry(job) {
  const samples = drawRoute(job);
  const cumLen = new Float64Array(samples.length);
  for (let i = 1; i < samples.length; i++) {
    cumLen[i] = cumLen[i - 1] + Math.hypot(samples[i].x - samples[i - 1].x, samples[i].y - samples[i - 1].y);
  }
  const totalLen = Math.max(1, cumLen[samples.length - 1]);
  let mid = 0;
  while (mid < samples.length - 1 && cumLen[mid] < totalLen / 2) mid++;
  const last = samples[samples.length - 1];
  return {
    routed: true,
    route: job.points,
    outSide: job.outSide,
    inSide: job.inSide,
    p0: samples[0],
    p1: last,
    cp: samples[mid],
    cubicCp1: null,
    cubicCp2: null,
    curveHandlePt: { x: samples[mid].x, y: samples[mid].y },
    waypoints: samples,
    tipAngle: Math.atan2(last.ty, last.tx),
    samples,
    cumLen,
    totalLen,
    labelPt: samples[mid],
    labelBox: null,
    gapStartDist: -1,
    gapEndDist: -1
  };
}

/* ------------------------------------------------------------------- main */

/**
 * A side the user chose by hand. Sides set by our own layout are marked `auto` and carry no preference.
 * Once the boxes have moved so that the side faces away, the choice no longer means anything.
 */
function pinnedSide(binding, rect, other) {
  if (!binding || binding.auto || binding.pin || binding.lockSide || binding.coreCenter) return null;
  const normal = NORMAL[binding.side];
  if (!normal) return null;
  const dx = other.cx - rect.cx;
  const dy = other.cy - rect.cy;
  const facing = (dx * normal[0] + dy * normal[1]) / (Math.hypot(dx, dy) || 1);
  return facing > -0.16 ? binding.side : null;
}

/**
 * Routes every arrow that connects two boxes. Returns Map(arrowId -> geometry).
 * Arrows missing from the map (loose ends, self loops, clear hand-made bends) keep ExcaliFlow's own geometry.
 *
 * movingIds: boxes being dragged. Arrows not attached to them ignore them until the drop, so
 *            dropping a box onto an arrow still splits it.
 * quick:     skips untangling, for frames of an animation and for comparing many options.
 * settled:   routes from earlier in the same drag. Arrows that share no box with a moving arrow keep them.
 */
export function routeScene(elements, { movingIds = null, nativeGeometry = null, settled = null, quick = false } = {}) {
  const result = new Map();
  const map = new Map(elements.filter(Boolean).map(e => [e.id, e]));
  const rects = elements.filter(isBox).map(toRect);
  const rectOf = new Map(rects.map(r => [r.id, r]));
  const moving = movingIds && movingIds.size > 0 ? movingIds : null;

  const active = new Set(moving || []);
  if (moving && settled) {
    for (const el of elements) {
      const ends = el?.type === 'arrow' ? [el.startBinding?.elementId, el.endBinding?.elementId] : [];
      if (ends.some(id => moving.has(id))) ends.forEach(id => active.add(id));
    }
  }

  const jobs = [];
  const kept = zoneBorders(elements);
  let spanX = 0;
  let spanY = 0;
  for (const el of elements) {
    if (!el || el.type !== 'arrow') continue;
    const from = rectOf.get(el.startBinding?.elementId);
    const to = rectOf.get(el.endBinding?.elementId);
    if (!from || !to || from === to || overlaps(from, to)) continue;
    spanX += Math.abs(to.cx - from.cx);
    spanY += Math.abs(to.cy - from.cy);
    const old = settled?.get(el.id);
    if (moving && old?.route && !active.has(from.id) && !active.has(to.id)) {
      result.set(el.id, old);
      kept.push(...toSegments(old.route));
      continue;
    }
    const attached = !moving || moving.has(from.id) || moving.has(to.id);
    // A box that overlaps an endpoint is a container or a stacked note: the arrow has to cross its edge.
    const around = rects.filter(
      r => r === from || r === to || (!overlaps(r, from) && !overlaps(r, to) && (attached || !moving.has(r.id)))
    );
    if (el.avoidIds?.length) {
      around.forEach((r, i) => {
        if (r !== from && r !== to && el.avoidIds.includes(r.id)) around[i] = widen(r, from, to);
      });
    }
    const style = el.curveType === 'elbow' || el.curveType === 'straight' ? el.curveType : 'curved';
    const bent = style !== 'straight' && !el.startBinding.lockSide && Math.abs(Number(el.curveOffset) || 0) >= MANUAL_BEND;
    jobs.push({ id: el.id, el, bent, from, to, rects: around, style, pinOut: pinnedSide(el.startBinding, from, to), pinIn: pinnedSide(el.endBinding, to, from), mustOut: NORMAL[el.startBinding.pin] ? el.startBinding.pin : null, mustIn: NORMAL[el.endBinding.pin] ? el.endBinding.pin : null });
  }
  if (jobs.length === 0) return result;

  const vertical = spanY > spanX;
  for (const job of jobs) {
    job.flow = flowSides(job.from, job.to, vertical);
    job.dist = Math.abs(job.to.cx - job.from.cx) + Math.abs(job.to.cy - job.from.cy);
  }
  // Short arrows have the fewest options, so they choose first.
  const ordered = [...jobs].sort((a, b) => a.dist - b.dist);

  const load = new Map();
  const bump = (id, side, end) => {
    const k = `${id}|${side}`;
    if (!load.has(k)) load.set(k, { out: 0, in: 0 });
    load.get(k)[end]++;
  };
  const sideCost = (rect, side, end, flowSide, pin) => {
    const l = load.get(`${rect.id}|${side}`) || { out: 0, in: 0 };
    const mixed = end === 'out' ? l.in : l.out;
    return (
      (side === (pin || flowSide) ? 0 : OFF_FLOW_COST) +
      (pin && pin !== side ? PINNED_SIDE_COST : 0) +
      (l.out + l.in) * BUSY_SIDE_COST +
      (mixed ? MIXED_SIDE_COST : 0)
    );
  };

  let used = [...kept];
  for (const job of ordered) {
    const portsFor = c => {
      const make = (rect, end, flowSide, pin, must) =>
        SIDES.filter(side => !must || side === must).map(side => {
          const at = sideCenter(rect, side);
          return { side, at, cost: sideCost(rect, side, end, flowSide, pin), point: portPoint(rect, side, at), stub: stubEnd(rect, side, at, c) };
        });
      return { starts: make(job.from, 'out', job.flow.out, job.pinOut, job.mustOut), goals: make(job.to, 'in', job.flow.in, job.pinIn, job.mustIn) };
    };
    const res = findPath(job, portsFor, used);
    job.outSide = res.start.side;
    job.inSide = res.goal.side;
    job.points = res.points;
    bump(job.from.id, job.outSide, 'out');
    bump(job.to.id, job.inSide, 'in');
    used.push(...toSegments(res.points));
  }

  assignSlots(ordered);

  used = [...kept];
  for (const job of ordered) {
    const portsFor = c => ({
      starts: [{ side: job.outSide, at: job.outAt, cost: 0, point: portPoint(job.from, job.outSide, job.outAt), stub: stubEnd(job.from, job.outSide, job.outAt, c) }],
      goals: [{ side: job.inSide, at: job.inAt, cost: 0, point: portPoint(job.to, job.inSide, job.inAt), stub: stubEnd(job.to, job.inSide, job.inAt, c) }]
    });
    const res = findPath(job, portsFor, used);
    job.points = res.points;
    used.push(...toSegments(res.points));
  }

  straightenJogs(ordered);
  spreadLanes(ordered, kept);
  // While boxes move every frame counts; once they rest, the arrows are untangled.
  if (!moving && !quick) untangle(ordered, kept);
  for (const job of ordered) result.set(job.id, (job.bent && nativeGeometry && bentGeometry(job, nativeGeometry, map)) || toGeometry(job));
  return result;
}

/** ExcaliFlow's own curve for an arrow the user bent by hand, or null if that would cross a box. */
function bentGeometry(job, nativeGeometry, map) {
  const { el, from, to } = job;
  const others = job.rects.filter(r => r !== from && r !== to);
  const aim = (binding, rect, side, at) => {
    if (!binding.auto) return binding;
    const p = portPoint(rect, side, at);
    return { ...binding, side, focusAngle: Math.atan2(p.y - rect.cy, p.x - rect.cx) };
  };
  const g = nativeGeometry(
    { ...el, startBinding: aim(el.startBinding, from, job.outSide, job.outAt), endBinding: aim(el.endBinding, to, job.inSide, job.inAt) },
    map
  );
  return g?.samples && pathClear(g.samples, others, 2) && pathClear(g.samples, [from, to], -3, pointInShape) ? g : null;
}

/** Grows a box as far as it can without swallowing the space the arrow needs at its own ends. */
function widen(r, from, to) {
  const gap = o => Math.max(o.x - r.r, r.x - o.r, o.y - r.b, r.y - o.b);
  const m = Math.max(0, Math.min(AVOID_MARGIN, gap(from) - 14, gap(to) - 14));
  return { ...r, x: r.x - m, y: r.y - m, w: r.w + 2 * m, h: r.h + 2 * m, r: r.r + m, b: r.b + m };
}

/** Arrows whose drawn path enters a box it isn't connected to (or cuts through one it is). */
export function findCollisions(elements, geometryOf) {
  const rects = elements.filter(isBox).map(toRect);
  const rectOf = new Map(rects.map(r => [r.id, r]));
  const hits = [];
  for (const el of elements) {
    if (!el || el.type !== 'arrow') continue;
    const from = rectOf.get(el.startBinding?.elementId);
    const to = rectOf.get(el.endBinding?.elementId);
    const samples = geometryOf(el)?.samples;
    if (!samples) continue;
    for (const r of rects) {
      const own = r === from || r === to;
      if (!own && ((from && overlaps(r, from)) || (to && overlaps(r, to)))) continue;
      if (!pathClear(samples, [r], own ? -3 : 0, own ? pointInShape : pointInRect)) hits.push({ arrowId: el.id, fromId: from?.id || null, toId: to?.id || null, boxId: r.id });
    }
  }
  return hits;
}

/** Pairs of arrows whose drawn lines cross: [[idA, idB], ...]. */
export function findArrowCrossings(elements, geometryOf) {
  const lines = [];
  for (const el of elements) {
    const s = el?.type === 'arrow' ? geometryOf(el)?.samples : null;
    if (!s || s.length < 2) continue;
    lines.push({ id: el.id, ...toLine(s) });
  }
  const out = [];
  for (let i = 0; i < lines.length; i++) {
    for (let j = i + 1; j < lines.length; j++) {
      if (linesCross(lines[i], lines[j])) out.push([lines[i].id, lines[j].id]);
    }
  }
  return out;
}

/** Everything a person would call messy: arrows through boxes, arrows crossing, boxes on top of each other. */
export function boardIssues(elements, geometryOf) {
  const rects = elements.filter(e => isBox(e) && e.type !== 'sticky' && e.type !== 'text').map(toRect);
  const contains = (a, b) => a.x <= b.x && a.y <= b.y && a.r >= b.r && a.b >= b.b;
  const boxOverlaps = [];
  for (let i = 0; i < rects.length; i++) {
    for (let j = i + 1; j < rects.length; j++) {
      const [a, b] = [rects[i], rects[j]];
      if (overlaps(a, b) && !contains(a, b) && !contains(b, a)) boxOverlaps.push([a.id, b.id]);
    }
  }
  return {
    through: findCollisions(elements, geometryOf).map(h => [h.arrowId, h.boxId]),
    crossings: findArrowCrossings(elements, geometryOf),
    overlaps: boxOverlaps
  };
}
