// Places boxes so that complex diagrams stay readable. Pure geometry: sizes and links in, positions out.
//
// 1. Every zone is laid out on its own and then treated as one big box, so nothing else can end up in it.
// 2. Boxes go into layers along the reading direction. A link that skips layers gets a lane of its own there.
// 3. The order inside each layer is searched for the fewest crossings.
// 4. Boxes line up with what they are linked to, as far as the space between neighbours allows.
// 5. A flow too long to read on one screen continues on a new row, like text.

const LANE = 34; // room on each side of a passing arrow
const ORDER_ROUNDS = 10;
const ALIGN_ROUNDS = 10;
const ROW_MAX = 5; // unlinked boxes per row
const SCREEN = { width: 1600, height: 900 };
const READABLE = 0.68; // below this zoom a flow wraps
const ROW_GAP = 104;

/** Layers from links, ignoring the links that close a loop. Sources sit right before what they feed. */
export function layersOf(ids, links) {
  const out = new Map(ids.map(id => [id, []]));
  const inDegree = new Map(ids.map(id => [id, 0]));
  for (const [f, t] of links) {
    if (f === t || !out.has(f) || !out.has(t) || out.get(f).includes(t)) continue;
    out.get(f).push(t);
    inDegree.set(t, inDegree.get(t) + 1);
  }
  const forward = new Map(ids.map(id => [id, []]));
  const visit = new Map();
  const walk = u => {
    visit.set(u, 1);
    for (const v of out.get(u)) {
      if (visit.get(v) === 1) continue; // closes a loop
      forward.get(u).push(v);
      if (!visit.get(v)) walk(v);
    }
    visit.set(u, 2);
  };
  for (const id of ids) if (inDegree.get(id) === 0) walk(id);
  for (const id of ids) if (!visit.get(id)) walk(id);

  const layer = new Map(ids.map(id => [id, 0]));
  const settle = step => {
    for (let pass = 0, changed = true; changed && pass <= ids.length; pass++) {
      changed = false;
      for (const id of ids) changed = step(id) || changed;
    }
  };
  settle(id => {
    let changed = false;
    for (const v of forward.get(id)) {
      if (layer.get(v) > layer.get(id)) continue;
      layer.set(v, layer.get(id) + 1);
      changed = true;
    }
    return changed;
  });
  settle(id => {
    const next = forward.get(id).map(v => layer.get(v));
    if (next.length === 0 || Math.min(...next) - 1 <= layer.get(id)) return false;
    layer.set(id, Math.min(...next) - 1);
    return true;
  });
  const first = Math.min(...layer.values());
  for (const [id, l] of layer) layer.set(id, l - first);
  return layer;
}

/** Crossings between two neighbouring layers. Ports are where on a big box a link attaches, from -0.5 to 0.5. */
function crossingsBetween(links, index) {
  let n = 0;
  const ends = links.map(s => [index.get(s.a) + s.pa * 0.98, index.get(s.b) + s.pb * 0.98]);
  for (let i = 0; i < ends.length; i++) {
    for (let j = i + 1; j < ends.length; j++) {
      if ((ends[i][0] - ends[j][0]) * (ends[i][1] - ends[j][1]) < -1e-9) n++;
    }
  }
  return n;
}

/** The nearest positions to `wanted` that keep each neighbour `apart` (weighted isotonic regression). */
function spread(wanted, weights, apart) {
  const offsets = [0];
  for (let i = 0; i < apart.length; i++) offsets.push(offsets[i] + apart[i]);
  const blocks = [];
  wanted.forEach((w, i) => {
    let block = { sum: (w - offsets[i]) * weights[i], weight: weights[i], count: 1 };
    while (blocks.length > 0 && blocks.at(-1).sum / blocks.at(-1).weight > block.sum / block.weight) {
      const last = blocks.pop();
      block = { sum: last.sum + block.sum, weight: last.weight + block.weight, count: last.count + block.count };
    }
    blocks.push(block);
  });
  return blocks.flatMap(b => Array(b.count).fill(b.sum / b.weight)).map((v, i) => v + offsets[i]);
}

/**
 * One group of linked units. `along` is the reading direction, `across` the other one.
 * units: { id, along, across, hint }. links: { f, t, pf, pt, af, at }: where they attach, in pixels from the
 * unit's middle, across (pf, pt) and along (af, at).
 * Returns id -> { along, across } of each unit's middle.
 */
function placeLinked(units, links, gaps) {
  const byId = new Map(units.map(u => [u.id, u]));
  const layer = layersOf(units.map(u => u.id), links.map(l => [l.f, l.t]));
  const layers = Array.from({ length: Math.max(...layer.values()) + 1 }, () => []);
  for (const u of units) layers[layer.get(u.id)].push(u.id);
  const sizeOf = id => byId.get(id)?.across ?? 0;

  // Links as steps between neighbouring layers. Lanes stand in for the boxes a long link passes.
  const steps = layers.slice(1).map(() => []);
  const taken = new Set();
  links.forEach((l, n) => {
    const back = layer.get(l.f) > layer.get(l.t);
    const [from, to, pFrom, pTo] = back ? [l.t, l.f, l.pt, l.pf] : [l.f, l.t, l.pf, l.pt];
    const [start, end] = [layer.get(from), layer.get(to)];
    const key = `${from}|${to}|${pFrom}|${pTo}`;
    if (start === end || taken.has(key)) return;
    taken.add(key);
    let a = from;
    let pa = pFrom;
    for (let k = start + 1; k <= end; k++) {
      const b = k === end ? to : `lane:${n}:${k}`;
      const pb = k === end ? pTo : 0;
      if (k < end) layers[k].push(b);
      const ratio = (id, p) => (sizeOf(id) ? p / sizeOf(id) : 0);
      const lanes = !byId.has(a) + !byId.has(b);
      steps[k - 1].push({ a, b, oa: pa, ob: pb, pa: ratio(a, pa), pb: ratio(b, pb), weight: [1, 2, 5][lanes], back });
      a = b;
      pa = pb;
    }
  });

  const indexOf = order => new Map(order.map((id, i) => [id, i]));
  const hintOf = id => byId.get(id)?.hint;
  const cost = orders => {
    const index = orders.map(indexOf);
    let n = 0;
    steps.forEach((s, k) => { n += crossingsBetween(s, new Map([...index[k], ...index[k + 1]])); });
    // Links that leave this zone cross too when their boxes are the wrong way round.
    for (const order of orders) {
      const hinted = order.filter(id => hintOf(id) !== undefined);
      for (let i = 0; i < hinted.length; i++) for (let j = i + 1; j < hinted.length; j++) if (hintOf(hinted[i]) > hintOf(hinted[j]) + 1) n += 0.9;
    }
    return n;
  };
  const sortBy = (order, valueOf) => {
    const value = new Map(order.map((id, i) => [id, valueOf(id) ?? i]));
    return [...order].sort((x, y) => value.get(x) - value.get(y));
  };
  const barycenters = (k, neighbours, side) => {
    const index = indexOf(neighbours);
    const sums = new Map();
    for (const s of side === 'before' ? steps[k - 1] : steps[k]) {
      const [me, other, port] = side === 'before' ? [s.b, s.a, s.pa] : [s.a, s.b, s.pb];
      const sum = sums.get(me) || [0, 0];
      sums.set(me, [sum[0] + index.get(other) + port, sum[1] + 1]);
    }
    return id => (sums.has(id) ? sums.get(id)[0] / sums.get(id)[1] : undefined);
  };

  let best = null;
  const consider = orders => {
    const c = cost(orders);
    if (!best || c < best.cost - 1e-9) best = { cost: c, orders: orders.map(o => [...o]) };
  };
  const swapNeighbours = orders => {
    for (let round = 0, better = true; better && round < 4; round++) {
      better = false;
      orders.forEach((order, k) => {
        const local = o => {
          const idx = indexOf(o);
          let n = 0;
          if (k > 0) n += crossingsBetween(steps[k - 1], new Map([...indexOf(orders[k - 1]), ...idx]));
          if (k < steps.length) n += crossingsBetween(steps[k], new Map([...idx, ...indexOf(orders[k + 1])]));
          for (let i = 1; i < o.length; i++) if (hintOf(o[i - 1]) > hintOf(o[i]) + 1) n += 0.9;
          return n;
        };
        let now = local(order);
        for (let i = 1; i < order.length && now > 0; i++) {
          [order[i - 1], order[i]] = [order[i], order[i - 1]];
          const then = local(order);
          if (then < now - 1e-9) {
            now = then;
            better = true;
          } else [order[i - 1], order[i]] = [order[i], order[i - 1]];
        }
      });
    }
  };
  const starts = [layers, layers.map(o => sortBy(o, hintOf)), layers.map(o => [...o].reverse())];
  for (const start of starts) {
    if (best?.cost === 0) break;
    const orders = start.map(o => [...o]);
    consider(orders);
    for (let round = 0; round < ORDER_ROUNDS && best.cost > 0; round++) {
      for (let k = 1; k < orders.length; k++) orders[k] = sortBy(orders[k], barycenters(k, orders[k - 1], 'before'));
      for (let k = orders.length - 2; k >= 0; k--) orders[k] = sortBy(orders[k], barycenters(k, orders[k + 1], 'after'));
      if (round % 3 === 2 || round === 0) swapNeighbours(orders);
      consider(orders);
    }
  }
  const orders = best.orders;

  // Line boxes up with their neighbours.
  const across = new Map();
  const apart = orders.map(order => order.slice(1).map((id, i) => {
    const lanes = !byId.has(order[i]) + !byId.has(id);
    return (sizeOf(order[i]) + sizeOf(id)) / 2 + [gaps.across, LANE, LANE * 0.7][lanes];
  }));
  orders.forEach((order, k) => {
    const total = apart[k].reduce((s, v) => s + v, 0);
    spread(order.map(() => 0), order.map(() => 1), apart[k]).forEach((v, i) => across.set(order[i], v));
    if (order.length === 1) across.set(order[0], 0 * total);
  });
  const pull = (k, sides) => {
    const sums = new Map(orders[k].map(id => [id, [across.get(id) * 0.05, 0.05]]));
    const add = (id, at, weight) => {
      const s = sums.get(id);
      s[0] += at * weight;
      s[1] += weight;
    };
    if (sides !== 'after' && k > 0) for (const s of steps[k - 1]) add(s.b, across.get(s.a) + s.oa - s.ob, s.weight);
    if (sides !== 'before' && k < steps.length) for (const s of steps[k]) add(s.a, across.get(s.b) + s.ob - s.oa, s.weight);
    const list = orders[k].map(id => sums.get(id));
    spread(list.map(s => s[0] / s[1]), list.map(s => s[1]), apart[k]).forEach((v, i) => across.set(orders[k][i], v));
  };
  for (let round = 0; round < ALIGN_ROUNDS; round++) {
    const sides = round < ALIGN_ROUNDS - 3;
    for (let k = 1; k < orders.length; k++) pull(k, sides ? 'before' : 'both');
    for (let k = orders.length - 2; k >= 0; k--) pull(k, sides ? 'after' : 'both');
  }

  const spans = [];
  let at = 0;
  orders.forEach((order, k) => {
    const real = order.filter(id => byId.has(id));
    const deep = Math.max(0, ...real.map(id => byId.get(id).along));
    const edges = real.flatMap(id => [across.get(id) - sizeOf(id) / 2, across.get(id) + sizeOf(id) / 2]);
    // Arrows that change rows between two layers each need their own track there.
    const turning = (steps[k] || []).filter(s => Math.abs(across.get(s.a) + s.oa - across.get(s.b) - s.ob) > 8).length;
    spans.push({ ids: real, start: at, end: at + deep, low: Math.min(...edges), high: Math.max(...edges) });
    at += deep + gaps.along + Math.min(90, Math.max(0, turning - 3) * 11);
  });
  // Several arrows running from one row to the next would cross, so a row ends where one goes on. One may come back.
  const mayCut = k => steps[k].filter(s => !s.back).length <= 1 && steps[k].filter(s => s.back).length <= 1;
  return wrapRows(spans, mayCut, links, across, gaps.vertical);
}

/** Puts layers on as many rows as make the flow readable, usually one. Returns id -> { along, across }. */
function wrapRows(spans, mayCut, links, across, vertical) {
  const [long, wide] = vertical ? [SCREEN.height, SCREEN.width] : [SCREEN.width, SCREEN.height];
  const lengthOf = row => row.at(-1).end - row[0].start;
  const depthOf = row => Math.max(...row.map(s => s.high)) - Math.min(...row.map(s => s.low));
  const zoomOf = rows => Math.min(1, long / Math.max(...rows.map(lengthOf)), wide / (rows.reduce((sum, r) => sum + depthOf(r) + ROW_GAP, 0) - ROW_GAP));
  /** Fills rows up to a length; null if a row can't end where it has to. */
  const fill = limit => {
    const rows = [[]];
    spans.forEach((span, k) => {
      const row = rows.at(-1);
      if (row.length > 0 && span.end - row[0].start > limit) {
        let cut = row.length;
        while (cut > 0 && !mayCut(k - 1 - (row.length - cut))) cut--;
        if (cut > 0) rows.push(row.splice(cut));
      }
      rows.at(-1).push(span);
    });
    return rows;
  };
  let rows = [spans];
  if (zoomOf(rows) < READABLE) {
    // Every stretch of layers is a possible row length. Longest first: the fewest rows that do the job.
    const limits = new Set(spans.flatMap((a, i) => spans.slice(i).map(b => b.end - a.start)));
    for (const limit of [...limits].sort((a, b) => b - a)) {
      const next = fill(limit);
      if (zoomOf(next) > zoomOf(rows) * 1.12) rows = next;
    }
  }

  const place = new Map();
  const longest = Math.max(...rows.map(lengthOf));
  const rowOf = new Map(rows.flatMap((row, r) => row.flatMap(s => s.ids.map(id => [id, r]))));
  const shift = rows.map(() => 0);
  const alongOf = new Map(spans.flatMap(s => s.ids.map(id => [id, (s.start + s.end) / 2 - rows[rowOf.get(id)][0].start])));
  // Rows slide sideways so that arrows between them stay short.
  for (let pass = 0; pass < 2 && rows.length > 1; pass++) {
    rows.forEach((row, r) => {
      const room = longest - lengthOf(row);
      const wanted = [];
      for (const l of links) {
        const [a, b] = [rowOf.get(l.f), rowOf.get(l.t)];
        if (a === b || (a !== r && b !== r)) continue;
        const [f, t] = [alongOf.get(l.f) + l.af + shift[a], alongOf.get(l.t) + l.at + shift[b]];
        wanted.push(shift[r] + (a === r ? t - f : f - t));
      }
      const off = v => wanted.reduce((sum, w) => sum + Math.abs(w - v), 0);
      shift[r] = [0, ...wanted.map(w => Math.max(0, Math.min(room, w)))].reduce((best, v) => (off(v) < off(best) - 1 ? v : best));
    });
  }
  let down = 0;
  rows.forEach((row, r) => {
    const low = Math.min(...row.map(s => s.low));
    for (const s of row) for (const id of s.ids) place.set(id, { along: alongOf.get(id) + shift[r], across: across.get(id) - (rows.length > 1 ? low - down : 0) });
    down += depthOf(row) + ROW_GAP;
  });
  return place;
}

/** Splits units into groups that are linked to each other, in their given order. */
function groupsOf(units, links) {
  const parent = new Map(units.map(u => [u.id, u.id]));
  const root = id => (parent.get(id) === id ? id : root(parent.get(id)));
  for (const l of links) parent.set(root(l.f), root(l.t));
  const groups = new Map();
  for (const u of units) groups.set(root(u.id), [...(groups.get(root(u.id)) || []), u]);
  return [...groups.values()];
}

/**
 * nodes: { id, width, height }. links: [fromId, toId]. zones: arrays of ids.
 * pad: what a zone adds around its boxes, { x, top, bottom }. gaps: { along, across }.
 * Returns id -> { x, y } (top left corners, starting at 0, 0).
 */
export function arrangeGraph({ nodes, links, zones = [], vertical = false, pad, gaps: space }) {
  const gaps = { ...space, vertical };
  const size = new Map(nodes.map(n => [n.id, n]));
  const outer = links.filter(([f, t]) => f !== t && size.has(f) && size.has(t));

  /** hints: id -> where across the diagram its links outside this group lead. Returns { width, height, at }. */
  function layOut(ids, zoneList, hints, isZone) {
    const inside = new Set(ids);
    const claimed = new Map();
    const blocks = [];
    for (const zone of [...zoneList].sort((a, b) => b.length - a.length)) {
      const members = zone.filter(id => inside.has(id) && !claimed.has(id));
      if (members.length === 0 || (isZone && members.length === ids.length)) continue;
      const block = { id: `zone:${blocks.length}`, members, inner: zoneList.filter(z => z !== zone && z.length < zone.length && z.every(id => zone.includes(id))) };
      for (const id of members) claimed.set(id, block);
      blocks.push(block);
    }
    const arrange = block => {
      block.box = layOut(block.members, block.inner, block.hints || new Map(), true);
      block.width = block.box.width + pad.x * 2;
      block.height = block.box.height + pad.top + pad.bottom;
    };
    // First guess for each zone: the order of the boxes its own boxes are linked to.
    const order = new Map(ids.map((id, i) => [id, i]));
    for (const block of blocks) {
      const mine = new Set(block.members);
      block.hints = new Map();
      for (const id of block.members) {
        const far = outer.flatMap(([f, t]) => (f === id ? [t] : t === id ? [f] : [])).filter(o => !mine.has(o) && order.has(o)).map(o => order.get(o));
        if (far.length > 0) block.hints.set(id, far.reduce((sum, i) => sum + i, 0) / far.length);
      }
      arrange(block);
    }

    const unitOf = id => claimed.get(id)?.id ?? id;
    const local = outer.filter(([f, t]) => inside.has(f) && inside.has(t) && unitOf(f) !== unitOf(t));
    const middle = id => {
      const n = size.get(id);
      const block = claimed.get(id);
      if (!block) return 0;
      const at = block.box.at.get(id);
      return vertical ? pad.x + at.x + n.width / 2 - block.width / 2 : pad.top + at.y + n.height / 2 - block.height / 2;
    };

    const middleAlong = id => {
      const n = size.get(id);
      const block = claimed.get(id);
      if (!block) return 0;
      const at = block.box.at.get(id);
      return vertical ? pad.top + at.y + n.height / 2 - block.height / 2 : pad.x + at.x + n.width / 2 - block.width / 2;
    };

    let result = null;
    let best = null;
    for (let round = 0; round < (blocks.length > 0 ? 2 + Math.min(6, blocks.length * 2) : 1); round++) {
      const units = [];
      for (const id of ids) {
        const u = claimed.get(id) || { ...size.get(id) };
        if (units.some(x => x.id === u.id)) continue;
        const own = (u.members || [id]).map(m => hints.get(m)).filter(h => h !== undefined);
        units.push({
          id: u.id, width: u.width, height: u.height, along: vertical ? u.height : u.width, across: vertical ? u.width : u.height,
          hint: own.length > 0 ? own.reduce((s, h) => s + h, 0) / own.length : undefined
        });
      }
      result = placeUnits(units, local.map(([f, t]) => ({ f: unitOf(f), t: unitOf(t), pf: middle(f), pt: middle(t), af: middleAlong(f), at: middleAlong(t) })), isZone);
      if (blocks.length === 0) break;
      // Now that the surroundings are known, let each zone put its boxes in a matching order.
      const acrossOf = id => {
        const u = result.at.get(unitOf(id));
        const n = claimed.get(id) || size.get(id);
        return (vertical ? u.x + n.width / 2 : u.y + n.height / 2) + middle(id);
      };
      // Zones answer each other's order, at first all at once and then in turn. The round with the shortest detours wins.
      const ends = local.map(([f, t]) => [acrossOf(f), acrossOf(t), unitOf(f), unitOf(t)]);
      let detours = ends.reduce((sum, [f, t]) => sum + Math.abs(f - t), 0);
      ends.forEach((l, i) => {
        for (const o of ends.slice(i + 1)) if (l[2] === o[2] && l[3] === o[3] && (l[0] - o[0]) * (l[1] - o[1]) < 0) detours += 300;
      });
      if (!best || detours < best.detours - 1) best = { detours, result, boxes: blocks.map(b => ({ box: b.box, width: b.width, height: b.height })) };
      const turn = round < 2 ? blocks : [blocks.at(-1 - ((round - 2) % blocks.length))];
      for (const block of turn) {
        const sums = new Map();
        for (const [f, t] of local) {
          for (const [me, other] of [[f, t], [t, f]]) {
            if (claimed.get(me) !== block) continue;
            const s = sums.get(me) || [0, 0];
            sums.set(me, [s[0] + acrossOf(other), s[1] + 1]);
          }
        }
        block.hints = new Map([...sums].map(([id, [sum, n]]) => [id, sum / n]));
      }
      for (const block of turn) arrange(block);
    }
    if (best) {
      result = best.result;
      blocks.forEach((block, i) => Object.assign(block, best.boxes[i]));
    }

    const at = new Map();
    for (const id of ids) {
      const block = claimed.get(id);
      const u = result.at.get(unitOf(id));
      if (!block) at.set(id, u);
      else {
        const inner = block.box.at.get(id);
        at.set(id, { x: u.x + pad.x + inner.x, y: u.y + pad.top + inner.y });
      }
    }
    return { width: result.width, height: result.height, at };
  }

  function placeUnits(units, unitLinks, isZone) {
    const groups = groupsOf(units, unitLinks);
    const parts = [];
    const single = groups.filter(g => g.length === 1).map(g => g[0]);
    const linked = groups.filter(g => g.length > 1);
    const boxesOf = (list, place) => list.map(u => {
      const p = place.get(u.id);
      const [cx, cy] = vertical ? [p.across, p.along] : [p.along, p.across];
      return { id: u.id, x: cx - u.width / 2, y: cy - u.height / 2, width: u.width, height: u.height };
    });
    for (const g of linked) {
      const mine = new Set(g.map(u => u.id));
      parts.push(boxesOf(g, placeLinked(g, unitLinks.filter(l => mine.has(l.f)), gaps)));
    }
    // Unlinked boxes read along the diagram, or stack up when their links lead out of this zone.
    const outward = isZone && single.some(u => u.hint !== undefined);
    if (outward) single.sort((a, b) => (a.hint ?? 0) - (b.hint ?? 0));
    const rowLength = outward ? 1 : ROW_MAX;
    const rows = [];
    for (let i = 0; i < single.length; i += rowLength) {
      let at = 0;
      const row = single.slice(i, i + rowLength);
      const horizontal = !vertical || (!isZone && linked.length > 0);
      const place = new Map(row.map(u => {
        const length = horizontal ? u.width : u.height;
        const p = at + length / 2;
        at += length + (outward ? gaps.across : 48);
        return [u.id, horizontal === !vertical ? { along: p, across: 0 } : { along: 0, across: p }];
      }));
      rows.push(boxesOf(row, place));
    }

    // Stack the parts across the reading direction, one after the other.
    const at = new Map();
    let edge = 0;
    const all = [];
    const add = (boxes, below, gap) => {
      const [minX, minY] = [Math.min(...boxes.map(b => b.x)), Math.min(...boxes.map(b => b.y))];
      const [maxX, maxY] = [Math.max(...boxes.map(b => b.x + b.width)), Math.max(...boxes.map(b => b.y + b.height))];
      const start = all.length === 0 ? 0 : edge + gap;
      const [dx, dy] = below ? [-minX, start - minY] : [start - minX, -minY];
      for (const b of boxes) all.push({ ...b, x: b.x + dx, y: b.y + dy });
      edge = start + (below ? maxY - minY : maxX - minX);
    };
    for (const p of parts) add(p, !vertical, isZone ? gaps.across : 96);
    if (parts.length > 0 && vertical && rows.length > 0 && !isZone) edge = Math.max(...all.map(b => b.y + b.height));
    const mainWidth = all.length > 0 ? Math.max(...all.map(b => b.x + b.width)) : 0;
    for (const r of rows) {
      const strip = !isZone && parts.length > 0;
      const from = all.length;
      add(r, strip || !vertical, strip ? 72 : gaps.across);
      if (!strip) continue;
      // Notes and other loose boxes sit centered under the diagram.
      const shift = (mainWidth - Math.max(...all.slice(from).map(b => b.x + b.width))) / 2;
      for (const b of all.slice(from)) b.x += shift;
    }
    const left = Math.min(...all.map(b => b.x));
    for (const b of all) at.set(b.id, { x: b.x - left, y: b.y });
    return { at, width: Math.max(...all.map(b => b.x + b.width)) - left, height: Math.max(...all.map(b => b.y + b.height)) };
  }

  if (nodes.length === 0) return new Map();
  return layOut(nodes.map(n => n.id), zones, new Map(), false).at;
}
