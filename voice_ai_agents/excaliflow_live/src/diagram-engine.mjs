// Complete diagram engine matching ExcaliFlow's native format:
// - Sugiyama layered topological layout (LR/TB) with backward source-pull & barycenter crossing minimization
// - Arrow bindings only: the path itself is routed around boxes by src/arrow-router.mjs inside the canvas
// - Full box & arrow styling, relative moves, align/distribute, duplicate, z-layering, zone CRUD
// - Smart target resolution (ID, label, "all", "selected"/"this", "unlabeled", "last", ordinals, word-boundary match)

import { arrangeGraph, layersOf } from './graph-layout.mjs';
import { boardIssues, routeScene } from './arrow-router.mjs';

const VALID_NODE_TYPES = new Set(['rectangle', 'ellipse', 'diamond', 'sticky', 'text']);
const VALID_FONTS = new Set(['hand', 'sans', 'code']);
const VALID_FILLS = new Set(['solid', 'hachure', 'cross-hatch', 'none']);
const VALID_STROKE_STYLES = new Set(['solid', 'dashed', 'dotted']);
const VALID_CURVES = new Set(['curved', 'elbow', 'straight']);
const PALETTE = ['#0070f3', '#7928ca', '#10b981', '#06b6d4', '#f59e0b', '#ef4444', '#171717'];

const PALETTE_RGB = PALETTE.map(hex => ({
  hex,
  r: parseInt(hex.slice(1, 3), 16),
  g: parseInt(hex.slice(3, 5), 16),
  b: parseInt(hex.slice(5, 7), 16)
}));

const COLOR_ALIASES = {
  blue: '#0070f3',
  purple: '#7928ca',
  violet: '#7928ca',
  green: '#10b981',
  emerald: '#10b981',
  cyan: '#06b6d4',
  teal: '#06b6d4',
  amber: '#f59e0b',
  orange: '#f59e0b',
  yellow: '#f59e0b',
  red: '#ef4444',
  crimson: '#ef4444',
  black: '#171717',
  dark: '#171717',
  gray: '#171717',
  grey: '#171717'
};

const FONT_SIZE_MAP = { s: 13, small: 13, m: 15, medium: 15, l: 19, large: 19, xl: 24, huge: 24 };
const STROKE_WIDTH_MAP = { thin: 1.5, light: 1.5, medium: 2.2, bold: 2.2, normal: 2.2, heavy: 3.6, thick: 3.6 };
const ROUGHNESS_MAP = { clean: 0, architectural: 0, crisp: 0, sketch: 0.85, artist: 0.85, normal: 0.85, rough: 1.75, cartoon: 1.75, sloppy: 1.75 };
const ZONE_PAD = { x: 28, top: 32, bottom: 20 };
const BOARD_TEXT_MAX_CHARS = 7500;

function makeSeed(str) {
  let h = 2166136261;
  const s = String(str || 'el');
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return Math.abs(h % 2147483647) || 1337;
}

export function isBoxElement(el) {
  return Boolean(el && VALID_NODE_TYPES.has(el.type));
}

function toIdSet(raw) {
  return raw instanceof Set ? raw : new Set(raw || []);
}

function firstLine(el) {
  return String(el?.text || el?.id || '').split('\n')[0];
}

function escapeRegExp(str) {
  return str.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function findArrowsBetween(elements, fromId, toId) {
  return elements.filter(
    e => e && e.type === 'arrow' && e.startBinding?.elementId === fromId && e.endBinding?.elementId === toId
  );
}

function normalizeNodeType(raw, fallback = 'rectangle') {
  const t = String(raw || '').trim().toLowerCase();
  if (VALID_NODE_TYPES.has(t)) return t;
  if (t === 'circle' || t === 'oval' || t === 'db' || t === 'database') return 'ellipse';
  if (t === 'decision' || t === 'rhombus' || t === 'gateway') return 'diamond';
  if (t === 'note' || t === 'callout') return 'sticky';
  if (t === 'label') return 'text';
  return fallback;
}

function nearestSemanticColor(hex) {
  if (PALETTE.includes(hex)) return hex;
  const r = parseInt(hex.slice(1, 3), 16);
  const g = parseInt(hex.slice(3, 5), 16);
  const b = parseInt(hex.slice(5, 7), 16);
  let best = PALETTE[0];
  let bestDist = Infinity;
  for (const p of PALETTE_RGB) {
    const d = (r - p.r) ** 2 + (g - p.g) ** 2 + (b - p.b) ** 2;
    if (d < bestDist) {
      bestDist = d;
      best = p.hex;
    }
  }
  return best;
}

export function normalizeColor(raw, fallback = '#0070f3') {
  if (!raw) return fallback;
  const s = String(raw).trim().toLowerCase();
  if (/^#[0-9a-f]{6}$/.test(s)) return nearestSemanticColor(s);
  if (COLOR_ALIASES[s]) return COLOR_ALIASES[s];
  return fallback;
}

function normalizeFontFamily(raw, fallback = null) {
  const s = String(raw || '').trim().toLowerCase();
  if (VALID_FONTS.has(s)) return s;
  if (s === 'normal') return 'sans';
  return fallback;
}

function normalizeFillStyle(raw, fallback = null) {
  const s = String(raw || '').trim().toLowerCase();
  return VALID_FILLS.has(s) ? s : fallback;
}

function normalizeFontSize(raw) {
  if (typeof raw === 'number' && Number.isFinite(raw)) {
    return Math.max(10, Math.min(48, Math.round(raw)));
  }
  const s = String(raw ?? '').trim().toLowerCase();
  if (!s) return null;
  if (FONT_SIZE_MAP[s] !== undefined) return FONT_SIZE_MAP[s];
  const n = Number(s.replace(/px$/i, ''));
  return Number.isFinite(n) && n >= 10 ? Math.min(48, Math.round(n)) : null;
}

function normalizeStrokeWidth(raw) {
  if (typeof raw === 'number' && Number.isFinite(raw)) {
    return Math.max(1, Math.min(6, Number(raw)));
  }
  const s = String(raw ?? '').trim().toLowerCase();
  if (!s) return null;
  if (STROKE_WIDTH_MAP[s] !== undefined) return STROKE_WIDTH_MAP[s];
  const n = Number(s);
  return Number.isFinite(n) && n > 0 ? Math.max(1, Math.min(6, n)) : null;
}

export function normalizeRoughness(raw) {
  if (raw === null || raw === undefined) return null;
  if (typeof raw === 'number' && Number.isFinite(raw)) {
    return Math.max(0, Math.min(3, Number(raw)));
  }
  const s = String(raw).trim().toLowerCase();
  if (!s) return null;
  if (ROUGHNESS_MAP[s] !== undefined) return ROUGHNESS_MAP[s];
  const n = Number(s);
  return Number.isFinite(n) && n >= 0 ? Math.max(0, Math.min(3, n)) : null;
}

export function normalizeCurveType(raw, fallback = 'curved') {
  const s = String(raw || '').trim().toLowerCase();
  if (VALID_CURVES.has(s)) return s;
  if (s === 'orthogonal' || s === 'step' || s === 'right-angle') return 'elbow';
  if (s === 'line' || s === 'direct') return 'straight';
  return fallback;
}

function normalizeStrokeStyle(raw, fallback = 'solid') {
  const s = String(raw || '').trim().toLowerCase();
  if (VALID_STROKE_STYLES.has(s)) return s;
  if (s === 'stream') return 'dashed';
  return fallback;
}

function angleToSide(angle) {
  const deg = (angle * 180) / Math.PI;
  if (deg >= -45 && deg <= 45) return 'right';
  if (deg > 45 && deg < 135) return 'bottom';
  if (deg < -45 && deg > -135) return 'top';
  return 'left';
}

function estimateNodeSize(type, text, fontSize = 16) {
  const scale = Math.max(0.8, (Number(fontSize) || 16) / 16);
  const lines = String(text || 'Node').split('\n').map(l => l.trim()).filter(Boolean);
  const longest = lines.reduce((m, l) => Math.max(m, l.length), 6);
  const lineCount = Math.max(1, lines.length);
  if (type === 'diamond') {
    return {
      width: Math.max(150, Math.min(320, Math.round((longest * 10 + 56) * scale))),
      height: Math.max(92, Math.round((lineCount * 24 + 48) * scale))
    };
  }
  if (type === 'ellipse') {
    return {
      width: Math.max(156, Math.min(320, Math.round((longest * 9.5 + 52) * scale))),
      height: Math.max(76, Math.round((lineCount * 22 + 38) * scale))
    };
  }
  return {
    width: Math.max(148, Math.min(340, Math.round((longest * 9.2 + 42) * scale))),
    height: Math.max(66, Math.round((lineCount * 22 + 32) * scale))
  };
}

function slugId(label, fallback = 'node') {
  const clean = String(label || '')
    .toLowerCase()
    .replace(/\n.*/s, '')
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '')
    .slice(0, 28);
  return clean || fallback;
}

function ensureUniqueId(desired, used) {
  let candidate = desired;
  let n = 2;
  while (used.has(candidate)) {
    candidate = `${desired}_${n}`;
    n++;
  }
  used.add(candidate);
  return candidate;
}

function parseOrdinalPrefix(text) {
  const m = text.match(/^(first|1st|second|2nd|third|3rd|fourth|4th|last)\s+(.+)$/i);
  if (!m) return null;
  const key = m[1].toLowerCase();
  const rest = m[2].trim();
  const map = { first: 0, '1st': 0, second: 1, '2nd': 1, third: 2, '3rd': 2, fourth: 3, '4th': 3, last: -1 };
  return { index: map[key], query: rest };
}

function createBoxElement({
  id,
  type = 'rectangle',
  x = 0,
  y = 0,
  width,
  height,
  text = '',
  color,
  fallbackColor = '#0070f3',
  fill,
  font,
  fontSize,
  roughness,
  defaultRoughness = 0.42,
  strokeWidth,
  strokeStyle
}) {
  const normType = normalizeNodeType(type, 'rectangle');
  const normFontSize = normalizeFontSize(fontSize) || 16;
  const size = estimateNodeSize(normType, text, normFontSize);
  return {
    id,
    type: normType,
    x: Math.round(x),
    y: Math.round(y),
    width: Math.round(width || size.width),
    height: Math.round(height || size.height),
    text: String(text || '').trim().slice(0, 80),
    strokeColor: normalizeColor(color, fallbackColor),
    fillStyle: normalizeFillStyle(fill, 'solid'),
    fontFamily: normalizeFontFamily(font, 'hand'),
    fontSize: normFontSize,
    roughness: normalizeRoughness(roughness) ?? defaultRoughness,
    strokeWidth: normalizeStrokeWidth(strokeWidth) || 2.0,
    strokeStyle: normalizeStrokeStyle(strokeStyle, 'solid'),
    seed: makeSeed(id),
    versionNonce: 1,
    flowEnabled: true
  };
}

/** An id is made from the first label and never changes. False once the element has been renamed. */
function idFitsLabel(el) {
  const slug = slugId(el.text, 'node');
  return el.id === slug || (el.id.startsWith(`${slug}_`) && /^\d+$/.test(el.id.slice(slug.length + 1)));
}

function boardLabel(el) {
  return String(el.text || '').replace(/\n/g, ' / ').trim();
}

/** The board prints bracketed ids only for missing or repeated labels. */
export function shownBoxIds(elements = []) {
  const first = new Map();
  const shown = new Set();
  for (const el of elements) {
    if (!isBoxElement(el)) continue;
    const key = boardLabel(el).toLowerCase();
    if (!key) shown.add(el.id);
    else if (first.has(key)) {
      shown.add(first.get(key));
      shown.add(el.id);
    } else first.set(key, el.id);
  }
  return shown;
}

/** What the user means without naming it: whatever is clicked, else whatever is under the pointer. */
const POINTED_WORDS = new Set(['this', 'that', 'it', 'these', 'those', 'this one', 'that one', 'this box', 'that box', 'these boxes', 'those boxes', 'pointed', 'pointer']);

/**
 * Resolves a node reference to one or more box elements.
 */
export function resolveNodes(ref, elements, opts = {}) {
  return findNodes(ref, elements, opts).nodes;
}

/**
 * `exact` is true when the reference plainly means one box: an id, or a label only that box shows.
 * Words such as "last" or "selected", part of a label, or a label two boxes share are not exact.
 */
function findNodes(ref, elements, opts = {}) {
  const loose = list => ({ nodes: list, exact: false });
  if (!ref) return loose([]);
  const target = String(ref).trim();
  if (!target) return loose([]);
  const lower = target.toLowerCase();
  const nodes = elements.filter(isBoxElement);
  if (nodes.length === 0) return loose([]);

  if (lower === 'selected' || lower === 'selection') {
    const sel = toIdSet(opts.selectedIds);
    return loose(nodes.filter(n => sel.has(n.id)));
  }

  if (
    lower === 'unlabeled' ||
    lower === 'empty' ||
    lower === 'blank' ||
    lower === 'empty box' ||
    lower === 'blank box' ||
    lower === 'unlabeled box'
  ) {
    const blanks = nodes.filter(n => !String(n.text || '').trim());
    return loose(blanks.length > 0 ? [blanks[blanks.length - 1]] : []);
  }

  if (lower === 'all' || lower === 'everything' || lower === 'all boxes') {
    return loose(nodes);
  }

  if (POINTED_WORDS.has(lower) && !nodes.some(n => (n.text || '').toLowerCase() === lower)) {
    const sel = toIdSet(opts.selectedIds);
    const picked = nodes.filter(n => sel.has(n.id));
    return loose(picked.length > 0 ? picked : nodes.filter(n => n.id === opts.pointerId));
  }

  let named = nodes.filter(n => (n.text || '').toLowerCase() === lower);
  if (named.length === 0) named = nodes.filter(n => (n.text || '').split('\n')[0].trim().toLowerCase() === lower);
  const byId = nodes.find(n => n.id === target) || nodes.find(n => n.id.toLowerCase() === lower);
  // Use the ids visible before this update, even if a rename has since made a label unique.
  const idShown = Boolean(byId) && (opts.shownIds || shownBoxIds(elements)).has(byId.id);

  // The id and the label agree.
  if (byId && named.includes(byId)) return { nodes: [byId], exact: named.length === 1 || (idShown && byId.id === target) };
  // A printed id, written the way it is printed, unless a label is written exactly that way.
  if (idShown && byId.id === target && !named.some(n => n.text === target)) return { nodes: [byId], exact: true };
  // A label on the board, in any capitals, beats an id nobody can see: a renamed box keeps the id made from its old name.
  if (named.length > 0) return { nodes: [named[0]], exact: named.length === 1 };
  const renamedNow = nodes.find(n => n.id === opts.renamed?.get(lower));
  if (renamedNow) return loose([renamedNow]);
  if (byId && (idShown || idFitsLabel(byId))) return { nodes: [byId], exact: true };

  if (lower === 'last' || lower === 'latest' || lower === 'last box' || lower === 'last added') {
    return loose([nodes[nodes.length - 1]]);
  }
  if (lower === 'leftmost' || lower === 'leftmost box') {
    return loose([[...nodes].sort((a, b) => a.x - b.x)[0]]);
  }
  if (lower === 'rightmost' || lower === 'rightmost box') {
    return loose([[...nodes].sort((a, b) => (b.x + (b.width || 160)) - (a.x + (a.width || 160)))[0]]);
  }
  if (lower === 'top' || lower === 'topmost' || lower === 'top box') {
    return loose([[...nodes].sort((a, b) => a.y - b.y)[0]]);
  }
  if (lower === 'bottom' || lower === 'bottommost' || lower === 'bottom box') {
    return loose([[...nodes].sort((a, b) => (b.y + (b.height || 70)) - (a.y + (a.height || 70)))[0]]);
  }

  const ord = parseOrdinalPrefix(lower);
  if (ord) {
    const matches = nodes.filter(n => {
      const txt = String(n.text || '').toLowerCase();
      return txt === ord.query || txt.split('\n')[0].trim() === ord.query || txt.includes(ord.query);
    });
    if (matches.length > 0) {
      const idx = ord.index < 0 ? matches.length - 1 : Math.min(ord.index, matches.length - 1);
      return loose([matches[idx]]);
    }
  }

  const bySubstr = nodes.find(n => (n.text || '').toLowerCase().includes(lower));
  if (bySubstr) return loose([bySubstr]);
  if (byId) return loose([byId]);

  const reverseCandidates = nodes
    .map(n => ({ node: n, fl: (n.text || '').split('\n')[0].trim().toLowerCase() }))
    .filter(({ fl }) => fl.length >= 2 && new RegExp(`\\b${escapeRegExp(fl)}\\b`, 'i').test(lower))
    .sort((a, b) => b.fl.length - a.fl.length);
  return loose(reverseCandidates.length > 0 ? [reverseCandidates[0].node] : []);
}

function resolveNode(ref, elements, opts = {}) {
  const list = resolveNodes(ref, elements, opts);
  return list.length > 0 ? list[0] : null;
}

function resolveUniqueNodes(refs, elements, opts = {}) {
  const seen = new Set();
  const out = [];
  for (const ref of Array.isArray(refs) ? refs : []) {
    for (const node of resolveNodes(ref, elements, opts)) {
      if (!seen.has(node.id)) {
        seen.add(node.id);
        out.push(node);
      }
    }
  }
  return out;
}

function resolveZone(ref, elements) {
  return findZone(ref, elements).zone;
}

/** `exact` is true when the reference is one zone's whole label, or an id that still fits its label. */
function findZone(ref, elements) {
  const none = { zone: null, exact: false };
  if (!ref) return none;
  const target = String(ref).trim().toLowerCase();
  if (!target) return none;
  const zones = elements.filter(e => e && e.type === 'zone');
  const byId = zones.find(z => z.id.toLowerCase() === target);
  const named = zones.filter(z => (z.text || '').toLowerCase() === target);
  if (named.length > 0) return { zone: named[0], exact: named.length === 1 };
  if (byId && idFitsLabel(byId)) return { zone: byId, exact: true };
  const zone = zones.find(z => (z.text || '').toLowerCase().includes(target)) || byId || null;
  return { zone, exact: false };
}

/* -------------------------------------------------------------------------
 * Layout
 * ------------------------------------------------------------------------- */

function inferDirection(nodes, arrows = []) {
  if (nodes.length < 2) return 'LR';
  if (arrows.length > 0) {
    const nodeMap = new Map(nodes.map(n => [n.id, n]));
    let sumDx = 0;
    let sumDy = 0;
    let right = 0;
    let down = 0;
    let count = 0;
    // Long arrows count no more than one step, so the way back to the start of the next row can't outweigh the row.
    const step = d => Math.max(-200, Math.min(200, d));
    for (const a of arrows) {
      const f = nodeMap.get(a.startBinding?.elementId);
      const t = nodeMap.get(a.endBinding?.elementId);
      if (!f || !t || f.id === t.id) continue;
      const dx = t.x + (t.width || 160) / 2 - (f.x + (f.width || 160) / 2);
      const dy = t.y + (t.height || 70) / 2 - (f.y + (f.height || 70) / 2);
      right += step(dx);
      down += step(dy);
      sumDx += Math.abs(dx);
      sumDy += Math.abs(dy);
      count++;
    }
    // Flows advance right or down. Side trips and backward arrows cancel out, so one dragged box can't flip a diagram.
    if (Math.max(right, down) > 40) return down > right ? 'TB' : 'LR';
    if (count > 0 && (sumDx > 10 || sumDy > 10)) {
      return sumDy > sumDx ? 'TB' : 'LR';
    }
  }
  let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
  for (const n of nodes) {
    minX = Math.min(minX, n.x);
    maxX = Math.max(maxX, n.x + (n.width || 160));
    minY = Math.min(minY, n.y);
    maxY = Math.max(maxY, n.y + (n.height || 70));
  }
  return maxY - minY > (maxX - minX) * 1.15 ? 'TB' : 'LR';
}

/** Everything linked to these boxes, by arrows or by sharing a zone. */
function collectConnectedComponentIds(seedIds, arrows, zones = []) {
  const adj = new Map();
  for (const a of arrows) {
    const f = a.startBinding?.elementId;
    const t = a.endBinding?.elementId;
    if (!f || !t || f === t) continue;
    if (!adj.has(f)) adj.set(f, new Set());
    if (!adj.has(t)) adj.set(t, new Set());
    adj.get(f).add(t);
    adj.get(t).add(f);
  }
  for (const z of zones) {
    const [first, ...rest] = z.memberIds || [];
    for (const id of rest) {
      if (!adj.has(first)) adj.set(first, new Set());
      if (!adj.has(id)) adj.set(id, new Set());
      adj.get(first).add(id);
      adj.get(id).add(first);
    }
  }
  const visited = new Set();
  const queue = [...seedIds];
  while (queue.length > 0) {
    const u = queue.shift();
    if (!u || visited.has(u)) continue;
    visited.add(u);
    for (const v of adj.get(u) || []) {
      if (!visited.has(v)) queue.push(v);
    }
  }
  return visited;
}

/**
 * Lays out boxes along the flow; see graph-layout.mjs. With `opts.targetNodeIds` only those boxes move,
 * and they stay around where they were. Returns each box's layer.
 */
export function layoutDiagramTopology(elements, opts = {}) {
  const scope = opts.targetNodeIds ? toIdSet(opts.targetNodeIds) : null;
  const nodes = elements.filter(e => isBoxElement(e) && (!scope || scope.has(e.id)));
  if (nodes.length === 0) return new Map();
  const arrows = elements.filter(e => e && e.type === 'arrow');
  const zones = elements.filter(e => e && e.type === 'zone' && Array.isArray(e.memberIds)).map(z => z.memberIds);
  const vertical = (opts.direction === 'TB' || opts.direction === 'LR' ? opts.direction : inferDirection(nodes, arrows)) === 'TB';
  const links = arrows.map(a => [a.startBinding?.elementId, a.endBinding?.elementId]).filter(([f, t]) => f && t);
  const roomy = zones.length > 0;
  const at = arrangeGraph({
    nodes: nodes.map(n => ({ id: n.id, width: n.width || 160, height: n.height || 70 })),
    links,
    zones,
    vertical,
    pad: ZONE_PAD,
    gaps: vertical ? { along: roomy ? 108 : 92, across: roomy ? 92 : 72 } : { along: roomy ? 128 : 110, across: roomy ? 78 : 64 }
  });

  const middle = (list, axis, size, fallback) => list.reduce((sum, n) => sum + n[axis] + (n[size] || fallback) / 2, 0) / list.length;
  const placed = scope ? nodes.filter(n => n.x !== 0 || n.y !== 0) : [];
  const spots = nodes.map(n => ({ ...at.get(n.id), width: n.width || 160, height: n.height || 70 }));
  const extent = (axis, size) => (Math.min(...spots.map(p => p[axis])) + Math.max(...spots.map(p => p[axis] + p[size]))) / 2;
  const start = (axis, usual) => (placed.length > 0 ? Math.min(...placed.map(n => n[axis])) : usual) - Math.min(...spots.map(p => p[axis]));
  const dx = vertical ? (placed.length > 0 ? middle(placed, 'x', 'width', 160) : 480) - extent('x', 'width') : start('x', 80);
  const dy = vertical ? start('y', 72) : (placed.length > 0 ? middle(placed, 'y', 'height', 70) : 280) - extent('y', 'height');
  nodes.forEach((n, i) => {
    n.x = Math.round(spots[i].x + dx);
    n.y = Math.round(spots[i].y + dy);
  });
  return layersOf(nodes.map(n => n.id), links);
}

/**
 * Points every bound arrow at its boxes and clears old bends. The drawn path comes from
 * src/arrow-router.mjs, which picks sides itself; `auto` tells it these sides are not a user choice.
 *
 * movedIds: when given, arrows between boxes that did not move keep the bend and sides the user gave them.
 * clearPins: also forget sides asked for by voice (a fresh layout makes them meaningless).
 */
export function routeAllArrows(elements, { movedIds = null, clearPins = false } = {}) {
  const nodeMap = new Map(elements.filter(isBoxElement).map(n => [n.id, n]));
  for (const el of elements) {
    if (!el || el.type !== 'arrow') continue;
    const fromEl = nodeMap.get(el.startBinding?.elementId);
    const toEl = nodeMap.get(el.endBinding?.elementId);
    if (!fromEl || !toEl || fromEl.id === toEl.id) continue;
    const savedByOldRouter = el.startBinding.lockSide || el.endBinding.lockSide;
    if (movedIds && !movedIds.has(fromEl.id) && !movedIds.has(toEl.id) && !savedByOldRouter) continue;
    const pins = clearPins ? [] : [el.startBinding.pin, el.endBinding.pin];
    Object.assign(el, arrowEnds(fromEl, toEl), { curveType: normalizeCurveType(el.curveType, 'curved'), curveOffset: 0 });
    if (pins[0]) el.startBinding.pin = pins[0];
    if (pins[1]) el.endBinding.pin = pins[1];
    el.versionNonce = (el.versionNonce || 1) + 1;
  }
}

function arrowEnds(fromEl, toEl) {
  const fc = { x: fromEl.x + (fromEl.width || 160) / 2, y: fromEl.y + (fromEl.height || 70) / 2 };
  const tc = { x: toEl.x + (toEl.width || 160) / 2, y: toEl.y + (toEl.height || 70) / 2 };
  const aOut = Math.atan2(tc.y - fc.y, tc.x - fc.x);
  const aIn = Math.atan2(fc.y - tc.y, fc.x - tc.x);
  return {
    x: Math.round(fc.x),
    y: Math.round(fc.y),
    x2: Math.round(tc.x),
    y2: Math.round(tc.y),
    startBinding: { elementId: fromEl.id, focusAngle: aOut, side: angleToSide(aOut), gap: 5, auto: true },
    endBinding: { elementId: toEl.id, focusAngle: aIn, side: angleToSide(aIn), gap: 5, auto: true }
  };
}

const MIN_BOX_GAP = 40;

/**
 * Pushes boxes apart until arrows can pass between them. `keepIds` (what the user just placed) stay
 * put when possible. Notes and text labels are left alone: people overlap those on purpose.
 */
export function makeRoom(elements, keepIds = new Set()) {
  const boxes = elements.filter(e => isBoxElement(e) && e.type !== 'sticky' && e.type !== 'text');
  const contains = (a, b) =>
    a.x <= b.x && a.y <= b.y && a.x + a.width >= b.x + b.width && a.y + a.height >= b.y + b.height;
  for (let pass = 0; pass < 200; pass++) {
    let moved = false;
    for (let i = 0; i < boxes.length; i++) {
      for (let j = i + 1; j < boxes.length; j++) {
        const a = boxes[i];
        const b = boxes[j];
        if (contains(a, b) || contains(b, a)) continue;
        const dx = b.x + b.width / 2 - (a.x + a.width / 2);
        const dy = b.y + b.height / 2 - (a.y + a.height / 2);
        const needX = (a.width + b.width) / 2 + MIN_BOX_GAP - Math.abs(dx);
        const needY = (a.height + b.height) / 2 + MIN_BOX_GAP - Math.abs(dy);
        if (needX <= 0.5 || needY <= 0.5) continue;
        const axis = needX < needY ? 'x' : 'y';
        const need = Math.min(needX, needY);
        const sign = (axis === 'x' ? dx : dy) >= 0 ? 1 : -1;
        // A box caught between two kept ones would bounce forever, so eventually everything gives a little.
        const keepA = pass < 30 && keepIds.has(a.id);
        const keepB = pass < 30 && keepIds.has(b.id);
        const shareA = keepA === keepB ? 0.5 : keepA ? 0 : 1;
        a[axis] = Math.round(a[axis] - sign * need * shareA);
        b[axis] = Math.round(b[axis] + sign * need * (1 - shareA));
        moved = true;
      }
    }
    if (!moved) return;
  }
}

function makeArrowElement({
  id,
  fromEl,
  toEl,
  color,
  strokeStyle = 'solid',
  curveType = 'curved',
  roughness = 0.42,
  flowEnabled = true
}) {
  return {
    id,
    type: 'arrow',
    ...arrowEnds(fromEl, toEl),
    text: '',
    strokeColor: normalizeColor(color, fromEl.strokeColor || '#0070f3'),
    strokeWidth: 2.0,
    strokeStyle: normalizeStrokeStyle(strokeStyle, 'solid'),
    roughness: normalizeRoughness(roughness) ?? 0.42,
    curveType: normalizeCurveType(curveType, 'curved'),
    curveOffset: 0,
    flowEnabled: flowEnabled !== false,
    seed: makeSeed(id),
    versionNonce: 1
  };
}

function computeZoneBounds(memberNodes) {
  let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
  for (const m of memberNodes) {
    minX = Math.min(minX, m.x);
    minY = Math.min(minY, m.y);
    maxX = Math.max(maxX, m.x + (m.width || 160));
    maxY = Math.max(maxY, m.y + (m.height || 70));
  }
  return {
    x: Math.round(minX - ZONE_PAD.x),
    y: Math.round(minY - ZONE_PAD.top),
    width: Math.round(maxX - minX + ZONE_PAD.x * 2),
    height: Math.round(maxY - minY + ZONE_PAD.top + ZONE_PAD.bottom)
  };
}

function makeZoneElement({ id, label, memberNodes, color }) {
  const bounds = computeZoneBounds(memberNodes);
  return {
    id,
    type: 'zone',
    memberIds: memberNodes.map(m => m.id),
    ...bounds,
    text: String(label || 'Layer').trim().slice(0, 48),
    strokeColor: normalizeColor(color, memberNodes[0]?.strokeColor || '#0070f3'),
    fillStyle: 'solid',
    strokeWidth: 1.5,
    strokeStyle: 'dashed',
    roughness: 0,
    seed: makeSeed(id),
    versionNonce: 1,
    flowEnabled: false
  };
}

/**
 * Refits all grouping zones around their members.
 * Preserves imported zones that lack `memberIds` by inferring geometric containment (matching ExcaliFlow).
 */
export function refitZones(elements = []) {
  const boxes = elements.filter(isBoxElement);
  const nodeMap = new Map(boxes.map(n => [n.id, n]));
  for (let i = elements.length - 1; i >= 0; i--) {
    const el = elements[i];
    if (!el || el.type !== 'zone') continue;

    let members = [];
    if (Array.isArray(el.memberIds)) {
      members = el.memberIds.map(id => nodeMap.get(id)).filter(Boolean);
      if (members.length === 0) {
        elements.splice(i, 1);
        continue;
      }
    } else {
      // Imported geometric zone without memberIds — infer members by box center containment
      const zx = el.x || 0;
      const zy = el.y || 0;
      const zw = el.width || 0;
      const zh = el.height || 0;
      members = boxes.filter(n => {
        const cx = n.x + (n.width || 160) / 2;
        const cy = n.y + (n.height || 70) / 2;
        return cx >= zx && cx <= zx + zw && cy >= zy && cy <= zy + zh;
      });
      if (members.length === 0) continue; // Keep empty geometric zone untouched instead of deleting user data
    }

    el.memberIds = members.map(m => m.id);
    Object.assign(el, computeZoneBounds(members));
    el.versionNonce = (el.versionNonce || 1) + 1;
  }
}

function boxesOverlap(a, b, pad = 24) {
  return (
    a.x - pad < b.x + (b.width || 160) &&
    a.x + (a.width || 160) + pad > b.x &&
    a.y - pad < b.y + (b.height || 70) &&
    a.y + (a.height || 70) + pad > b.y
  );
}

/**
 * Compact, bounded board text summary for tool results (guaranteed well under WebRTC 64 KiB SCTP limit).
 */
export function formatBoardText(elements = [], selectedIds = null, { geometriesOf = null } = {}) {
  const s = summarizeElements(elements);
  if (s.nodeCount === 0) return 'Empty board';
  const sel = toIdSet(selectedIds);
  const byId = new Map(elements.filter(Boolean).map(e => [e.id, e]));

  const showsId = shownBoxIds(elements);
  // Labels are whatever people typed: keep each on one line so it cannot pose as part of the note.
  const label = (raw, max) => String(raw || '').replace(/[\s\x00-\x1f\x7f]+/g, ' ').trim().slice(0, max);

  const maxBoxes = 60;
  const maxEdges = 80;
  const maxZones = 20;

  const boxParts = s.nodes.slice(0, maxBoxes).map(n => {
    const el = byId.get(n.id);
    const suffix = showsId.has(n.id) ? ` [${n.id}]` : '';
    const at = ` (${Math.round(el.x + (el.width || 160) / 2)},${Math.round(el.y + (el.height || 70) / 2)})`;
    return `${label(n.text, 48) || '(unlabeled box)'}${suffix}${at}${sel.has(n.id) ? ' *selected*' : ''}`;
  });
  if (s.nodes.length > maxBoxes) boxParts.push(`(+${s.nodes.length - maxBoxes} more)`);

  const routes = geometriesOf ? geometriesOf(elements) : null;
  const parts = [`Boxes (center x right, y down): ${boxParts.join(', ')}`];
  if (s.edges.length > 0) {
    const edgeParts = s.edges.slice(0, maxEdges).map(e => {
      const g = routes?.get(e.id);
      const sides = g?.outSide ? ` (${g.outSide} to ${g.inSide})` : '';
      return `${label(e.fromLabel, 32)}->${label(e.toLabel, 32)}${sides}`;
    });
    if (s.edges.length > maxEdges) edgeParts.push(`(+${s.edges.length - maxEdges} more)`);
    parts.push(`Arrows (side it leaves to side it enters): ${edgeParts.join(', ')}`);
  }
  if (s.zones.length > 0) {
    const zoneParts = s.zones.slice(0, maxZones).map(z => label(z.text, 32));
    if (s.zones.length > maxZones) zoneParts.push(`(+${s.zones.length - maxZones} more)`);
    parts.push(`Zones: ${zoneParts.join(', ')}`);
  }
  const problems = routes ? `Problems: ${describeProblems(elements, routes)}` : '';
  const out = parts.join(' | ');
  const room = BOARD_TEXT_MAX_CHARS - problems.length - 3;
  return [out.length > room ? `${out.slice(0, room - 16)} ... (truncated)` : out, problems].filter(Boolean).join(' | ');
}

/** "none", or a short list a person could act on. */
export function describeProblems(elements, routes) {
  const byId = new Map(elements.filter(Boolean).map(e => [e.id, e]));
  const box = id => firstLine(byId.get(id)).replace(/\s+/g, ' ').slice(0, 32) || 'unlabeled box';
  const arrow = id => `${box(byId.get(id).startBinding?.elementId)}->${box(byId.get(id).endBinding?.elementId)}`;
  const issues = boardIssues(elements, el => routes.get(el.id));
  const list = [
    ...issues.through.map(([a, b]) => `${arrow(a)} goes through ${box(b)}`),
    ...issues.crossings.map(([a, b]) => `${arrow(a)} crosses ${arrow(b)}`),
    ...issues.overlaps.map(([a, b]) => `${box(a)} overlaps ${box(b)}`)
  ];
  if (list.length === 0) return 'none';
  return list.slice(0, 8).join('; ') + (list.length > 8 ? `; +${list.length - 8} more` : '');
}

function getDominantCurveType(elements, fallback = 'curved') {
  const arrows = elements.filter(e => e && e.type === 'arrow' && e.curveType);
  if (arrows.length === 0) return fallback;
  const counts = new Map();
  for (const a of arrows) {
    const c = normalizeCurveType(a.curveType, fallback);
    counts.set(c, (counts.get(c) || 0) + 1);
  }
  let best = fallback;
  let max = -1;
  for (const [k, v] of counts.entries()) {
    if (v > max) {
      max = v;
      best = k;
    }
  }
  return best;
}

/**
 * Builds ExcaliFlow-compatible elements with clean layered layout & collision-free arrow routing.
 */
export function buildDiagramElements(spec = {}, opts = {}) {
  const rawNodes = Array.isArray(spec.boxes) ? spec.boxes : [];
  const rawEdges = Array.isArray(spec.arrows) ? spec.arrows : [];
  const rawZones = Array.isArray(spec.zones) ? spec.zones : [];
  if (rawNodes.length === 0) return [];

  const studio = opts.studioDefaults && typeof opts.studioDefaults === 'object' ? opts.studioDefaults : {};
  const defaultRoughness = normalizeRoughness(studio.roughness) ?? 0.42;
  const defaultCurve = normalizeCurveType(spec.arrow_curve || studio.arrow_curve, 'curved');
  const direction = String(spec.direction || 'LR').trim().toUpperCase() === 'TB' ? 'TB' : 'LR';
  const existing = Array.isArray(opts.existingElements) ? opts.existingElements : [];
  const appendMode = opts.replace === false && existing.length > 0;
  const usedIds = new Set(appendMode ? existing.map(e => e.id).filter(Boolean) : []);

  const nodes = [];
  for (let i = 0; i < rawNodes.length; i++) {
    const rn = rawNodes[i];
    const label = String(rn.text || rn.label || rn.id || `Node ${i + 1}`).trim();
    const id = ensureUniqueId(String(rn.id || slugId(label, `n_${i + 1}`)), usedIds);
    nodes.push(
      createBoxElement({
        id,
        type: rn.type,
        text: label,
        color: rn.color,
        fallbackColor: PALETTE[i % PALETTE.length],
        fill: rn.fill,
        font: rn.font,
        fontSize: rn.font_size || rn.fontSize,
        roughness: rn.roughness,
        defaultRoughness,
        strokeWidth: rn.stroke_width || rn.strokeWidth,
        strokeStyle: rn.stroke_style || rn.strokeStyle
      })
    );
  }

  const arrows = [];
  for (const re of rawEdges) {
    const fromEl = resolveNode(re.from, nodes);
    const toEl = resolveNode(re.to, nodes);
    if (!fromEl || !toEl || fromEl.id === toEl.id) continue;
    const id = ensureUniqueId(String(re.id || `edge_${fromEl.id}_${toEl.id}`), usedIds);
    arrows.push(
      makeArrowElement({
        id,
        fromEl,
        toEl,
        color: re.color,
        strokeStyle: re.style || re.strokeStyle || 'solid',
        curveType: re.curve || defaultCurve,
        roughness: defaultRoughness,
        flowEnabled: re.flowEnabled !== false
      })
    );
  }

  const zones = [];
  for (let i = 0; i < rawZones.length; i++) {
    const rz = rawZones[i];
    if (!rz) continue;
    const members = resolveUniqueNodes(rz.boxes, nodes);
    if (members.length === 0) continue;
    const zid = ensureUniqueId(slugId(rz.label, `zone_${i + 1}`), usedIds);
    zones.push(makeZoneElement({ id: zid, label: rz.label, memberNodes: members, color: rz.color }));
  }

  const elements = [...zones, ...nodes, ...arrows];
  layoutDiagramTopology(elements, { direction });

  if (appendMode) {
    const existingNodes = existing.filter(isBoxElement);
    if (existingNodes.length > 0) {
      const existingMinX = Math.min(...existingNodes.map(n => n.x));
      const existingMaxY = Math.max(...existingNodes.map(n => n.y + (n.height || 70)));
      const newMinX = Math.min(...nodes.map(n => n.x));
      const newMinY = Math.min(...nodes.map(n => n.y));
      const shiftX = Math.round(existingMinX - newMinX);
      const shiftY = Math.round(existingMaxY + 96 - newMinY);
      for (const n of nodes) {
        n.x += shiftX;
        n.y += shiftY;
      }
    }
  }

  refitZones(elements);
  routeAllArrows(elements);
  return elements;
}

function findNonOverlappingSlot(baseX, baseY, width, height, existingNodes, offsets) {
  for (const [ox, oy] of offsets) {
    const cand = { x: Math.round(baseX + ox), y: Math.round(baseY + oy), width, height };
    if (!existingNodes.some(n => boxesOverlap(cand, n, 24))) {
      return { x: cand.x, y: cand.y };
    }
  }
  return { x: Math.round(baseX), y: Math.round(baseY) };
}

function positionRelativeTo(anchor, size, direction, gap = 86) {
  const dir = String(direction || 'right').toLowerCase();
  const aw = anchor.width || 160;
  const ah = anchor.height || 70;
  if (dir === 'above' || dir === 'top' || dir === 'up') {
    return { x: Math.round(anchor.x + (aw - size.width) / 2), y: Math.round(anchor.y - size.height - gap) };
  }
  if (dir === 'below' || dir === 'bottom' || dir === 'down') {
    return { x: Math.round(anchor.x + (aw - size.width) / 2), y: Math.round(anchor.y + ah + gap) };
  }
  if (dir === 'left') {
    return { x: Math.round(anchor.x - size.width - gap), y: Math.round(anchor.y + (ah - size.height) / 2) };
  }
  return { x: Math.round(anchor.x + aw + gap), y: Math.round(anchor.y + (ah - size.height) / 2) };
}

/* -------------------------------------------------------------------------
 * Incremental Update Helpers (used by applySimpleUpdate)
 * ------------------------------------------------------------------------- */

function applyRemovalsAndRenames(ctx, removeItems, renameItems) {
  const { elements, opts, actions } = ctx;
  if (removeItems.length > 0) {
    const removedIds = new Set();
    const selSet = toIdSet(opts.selectedIds);
    for (const ref of removeItems) {
      const refLower = String(ref || '').trim().toLowerCase();
      if (refLower === 'selected' || refLower === 'this' || refLower === 'selection') {
        const picked = elements.filter(el => selSet.has(el.id));
        // "this" is whatever is clicked, else whatever is under the pointer.
        const usePointer = refLower === 'this' && picked.length === 0;
        for (const el of usePointer ? elements.filter(el => el.id === opts.pointerId) : picked) {
          if (!removedIds.has(el.id)) {
            removedIds.add(el.id);
            actions.push(`Removed ${isBoxElement(el) ? firstLine(el) : el.type}`);
          }
        }
        continue;
      }
      for (const target of resolveNodes(ref, elements, opts)) {
        if (!removedIds.has(target.id)) {
          removedIds.add(target.id);
          actions.push(`Removed ${firstLine(target)}`);
        }
      }
    }
    if (removedIds.size > 0) {
      for (let i = elements.length - 1; i >= 0; i--) {
        const el = elements[i];
        const attached =
          el.type === 'arrow' &&
          (removedIds.has(el.startBinding?.elementId) || removedIds.has(el.endBinding?.elementId));
        if (removedIds.has(el.id) || attached) {
          if (el.type === 'arrow') ctx.arrowsChanged = true;
          else if (isBoxElement(el)) ctx.geometryChanged = true;
          elements.splice(i, 1);
        }
      }
    }
  }

  // A name that plainly means one box is looked up before any rename, so two boxes can swap names.
  // Anything looser waits its turn, so "Queue to Jobs, then Jobs to Tasks" follows the one box.
  const fixed = renameItems.map(rn => {
    const hit = findNodes(rn?.target, elements, opts);
    return hit.exact ? hit.nodes : null;
  });
  for (const [i, rn] of renameItems.entries()) {
    if (!rn || !rn.target || rn.label === undefined) continue;
    for (const target of fixed[i] || resolveNodes(rn.target, elements, opts)) {
      opts.renamed.set(firstLine(target).trim().toLowerCase(), target.id);
      target.text = String(rn.label).trim().slice(0, 80);
      const size = estimateNodeSize(target.type, target.text, target.fontSize);
      const prevW = target.width || 0;
      const prevH = target.height || 0;
      target.width = Math.max(prevW, size.width);
      target.height = size.height;
      if (target.width !== prevW || target.height !== prevH) ctx.geometryChanged = true;
      target.versionNonce = (target.versionNonce || 1) + 1;
      actions.push(`Renamed to ${firstLine(target)}`);
    }
  }
}

function applyNodeAdditionsAndDuplicates(ctx, addItems, duplicateItems, connectItems, disconnectItems) {
  const { elements, opts, usedIds, addedIds, actions, defaultRoughness, knownEnds } = ctx;
  // Only this call can supply resolved endpoints. Never trust id fields from the caller.
  const link = (edge, fromId, toId) => {
    knownEnds.set(edge, { fromId, toId });
    return edge;
  };
  const pendingAddEdges = [...connectItems];
  const pendingRemoveEdges = [...disconnectItems];
  const connectedUnpositionedIds = [];
  const addedByLabel = new Map();

  for (let i = 0; i < addItems.length; i++) {
    const item = addItems[i];
    if (!item || !item.label) continue;
    const label = String(item.label).trim().slice(0, 80);
    // The same label again with other links ("X from A", "X from B") means one box with both links.
    // The same label with the same links means several boxes ("three workers under the supervisor").
    const links = `${item.from || ''}|${item.to || ''}`.toLowerCase();
    const known = addedByLabel.get(label.toLowerCase());
    const sameBox = Boolean(known && (item.from || item.to) && !item.near && !known.links.has(links));
    const id = sameBox ? known.id : ensureUniqueId(slugId(label, `node_${i + 1}`), usedIds);
    if (sameBox) known.links.add(links);
    else if (!known) addedByLabel.set(label.toLowerCase(), { id, links: new Set([links]) });
    const type = normalizeNodeType(item.type, 'rectangle');
    const size = estimateNodeSize(type, label);
    const existingNodes = elements.filter(isBoxElement);

    const hasOwnExplicitPos = Boolean(item.near || item.position);
    const fromNode = item.from ? resolveNode(item.from, existingNodes, opts) : null;
    const toNode = item.to ? resolveNode(item.to, existingNodes, opts) : null;
    const resolvedFromRef = fromNode ? fromNode.id : item.from;
    const resolvedToRef = toNode ? toNode.id : item.to;

    let inheritedEdgeStyle = null;
    if (item.from && item.to) {
      if (fromNode && toNode) {
        const replaced = findArrowsBetween(elements, fromNode.id, toNode.id)[0];
        if (replaced) {
          inheritedEdgeStyle = {
            curve: replaced.curveType,
            style: replaced.strokeStyle,
            flowEnabled: replaced.flowEnabled
          };
        }
      }
      // Also prune any chained pending add-edge for (resolvedFromRef -> resolvedToRef) from earlier in the same batch
      for (let p = pendingAddEdges.length - 1; p >= 0; p--) {
        const pe = pendingAddEdges[p];
        if (pe && pe.from === resolvedFromRef && pe.to === resolvedToRef) {
          if (!inheritedEdgeStyle && (pe.curve || pe.style)) {
            inheritedEdgeStyle = { curve: pe.curve, style: pe.style, flowEnabled: pe.flowEnabled };
          }
          pendingAddEdges.splice(p, 1);
        }
      }
      pendingRemoveEdges.push(link({ from: resolvedFromRef, to: resolvedToRef }, fromNode?.id, toNode?.id));
    }
    if (item.from) pendingAddEdges.push(link({ from: resolvedFromRef, to: id, ...(inheritedEdgeStyle || {}) }, fromNode?.id, id));
    if (item.to) pendingAddEdges.push(link({ from: id, to: resolvedToRef, ...(inheritedEdgeStyle || {}) }, id, toNode?.id));

    if (sameBox) continue;

    let baseX = 120;
    let baseY = 240;
    const offsets = [
      [0, 0],
      [0, size.height + 52],
      [0, -(size.height + 52)],
      [size.width + 84, 0],
      [-(size.width + 84), 0],
      [0, (size.height + 52) * 2]
    ];

    const nearAnchor = item.near ? resolveNode(item.near, existingNodes, opts) : null;
    if (nearAnchor) {
      ctx.besideOf.set(id, nearAnchor.id);
      const pos = positionRelativeTo(nearAnchor, size, item.position || 'right', 86);
      baseX = pos.x;
      baseY = pos.y;
    } else if (existingNodes.length > 0) {
      if (fromNode && toNode) {
        const midCx = (fromNode.x + (fromNode.width || 160) / 2 + toNode.x + (toNode.width || 160) / 2) / 2;
        const midCy = (fromNode.y + (fromNode.height || 70) / 2 + toNode.y + (toNode.height || 70) / 2) / 2;
        baseX = Math.round(midCx - size.width / 2);
        baseY = Math.round(midCy - size.height / 2);
      } else if (fromNode) {
        const pos = positionRelativeTo(fromNode, size, item.position || 'right', 90);
        baseX = pos.x;
        baseY = pos.y;
      } else if (toNode) {
        const pos = positionRelativeTo(toNode, size, item.position || 'left', 90);
        baseX = pos.x;
        baseY = pos.y;
      } else {
        const maxX = Math.max(...existingNodes.map(n => n.x + (n.width || 160)));
        const minY = Math.min(...existingNodes.map(n => n.y));
        baseX = Math.round(maxX + 90);
        baseY = Math.round(minY);
      }
    }

    const placed = findNonOverlappingSlot(baseX, baseY, size.width, size.height, existingNodes, offsets);
    elements.push(
      createBoxElement({
        id,
        type,
        x: placed.x,
        y: placed.y,
        width: size.width,
        height: size.height,
        text: label,
        color: item.color,
        fallbackColor: PALETTE[(elements.length + i) % PALETTE.length],
        defaultRoughness
      })
    );
    addedIds.push(id);
    if (!hasOwnExplicitPos && (item.from || item.to || connectItems.length > 0)) {
      connectedUnpositionedIds.push(id);
    }
    actions.push(`Added ${label.split('\n')[0]}`);
    ctx.geometryChanged = true;
  }

  for (const dup of duplicateItems) {
    if (!dup || !dup.target) continue;
    const sources = resolveNodes(dup.target, elements, opts);
    for (let sIdx = 0; sIdx < sources.length; sIdx++) {
      const source = sources[sIdx];
      const baseLabel = firstLine(source);
      const label = String(
        dup.label && sources.length === 1 ? dup.label : dup.label ? `${dup.label} ${sIdx + 1}` : `${baseLabel} Copy`
      )
        .trim()
        .slice(0, 80);
      const id = ensureUniqueId(slugId(label, `${source.id}_copy`), usedIds);
      const size = estimateNodeSize(source.type, label, source.fontSize);
      const existingNodes = elements.filter(isBoxElement);
      const pos = positionRelativeTo(source, size, dup.position || 'below', 64);
      const placed = findNonOverlappingSlot(pos.x, pos.y, size.width, size.height, existingNodes, [
        [0, 0],
        [0, size.height + 48],
        [size.width + 64, 0],
        [0, -(size.height + 48)]
      ]);
      elements.push({
        ...source,
        id,
        x: placed.x,
        y: placed.y,
        width: Math.max(source.width || 0, size.width),
        height: size.height,
        text: label,
        seed: makeSeed(id),
        versionNonce: 1
      });
      addedIds.push(id);
      ctx.besideOf.set(id, source.id);
      actions.push(`Duplicated ${label.split('\n')[0]}`);
      ctx.geometryChanged = true;
    }
  }

  return { pendingAddEdges, pendingRemoveEdges, connectedUnpositionedIds };
}

function applyEdgeMutations(ctx, pendingRemoveEdges, pendingAddEdges, flipItems) {
  const { elements, opts, usedIds, addedIds, actions, boardCurveDefault, defaultRoughness, knownEnds } = ctx;
  // Links queued by applyNodeAdditionsAndDuplicates already know their boxes; every other name is looked up here.
  // An arrow only ever ends on a box.
  const boxFor = (id, ref) => (id && elements.find(e => e.id === id && isBoxElement(e))) || resolveNode(ref, elements, opts);
  for (const re of pendingRemoveEdges) {
    if (!re || !re.from || !re.to) continue;
    const ids = knownEnds.get(re);
    const fromEl = boxFor(ids?.fromId, re.from);
    const toEl = boxFor(ids?.toId, re.to);
    if (!fromEl || !toEl) continue;
    for (const arrow of findArrowsBetween(elements, fromEl.id, toEl.id)) {
      const idx = elements.indexOf(arrow);
      if (idx >= 0) {
        elements.splice(idx, 1);
        actions.push(`Unlinked ${firstLine(fromEl)} → ${firstLine(toEl)}`);
        ctx.arrowsChanged = true;
      }
    }
  }

  for (const ae of pendingAddEdges) {
    if (!ae || !ae.from || !ae.to) continue;
    const ids = knownEnds.get(ae);
    const fromEl = boxFor(ids?.fromId, ae.from);
    const toEl = boxFor(ids?.toId, ae.to);
    if (!fromEl || !toEl || fromEl.id === toEl.id) continue;
    if (findArrowsBetween(elements, fromEl.id, toEl.id).length > 0) continue;
    const id = ensureUniqueId(`edge_${fromEl.id}_${toEl.id}`, usedIds);
    elements.push(
      makeArrowElement({
        id,
        fromEl,
        toEl,
        color: ae.color || fromEl.strokeColor,
        strokeStyle: ae.style || ae.strokeStyle || 'solid',
        curveType: ae.curve || boardCurveDefault,
        roughness: defaultRoughness,
        flowEnabled: ae.flowEnabled !== false
      })
    );
    addedIds.push(id);
    actions.push(`Linked ${firstLine(fromEl)} → ${firstLine(toEl)}`);
    ctx.arrowsChanged = true;
  }

  for (const fl of flipItems) {
    if (!fl || !fl.from || !fl.to) continue;
    const fromEl = resolveNode(fl.from, elements, opts);
    const toEl = resolveNode(fl.to, elements, opts);
    if (!fromEl || !toEl) continue;
    for (const el of findArrowsBetween(elements, fromEl.id, toEl.id)) {
      const tmpBind = el.startBinding;
      el.startBinding = el.endBinding;
      el.endBinding = tmpBind;
      if (el.curveOffset) el.curveOffset = -el.curveOffset; // keep the bend on the same side
      el.versionNonce = (el.versionNonce || 1) + 1;
      actions.push(`Flipped ${firstLine(fromEl)} ↔ ${firstLine(toEl)}`);
      ctx.arrowsChanged = true;
    }
  }
}

/** Arrows named by { from, to }, by either end, or by target "all" / "selected" / "this". */
function resolveArrows(spec, elements, opts) {
  const arrows = elements.filter(e => e && e.type === 'arrow');
  const key = String(spec.target || '').trim().toLowerCase();
  if (key === 'all') return arrows;
  if (key === 'selected' || POINTED_WORDS.has(key) || key === 'this arrow' || key === 'that arrow') {
    const sel = toIdSet(opts.selectedIds);
    const picked = arrows.filter(e => sel.has(e.id));
    if (picked.length > 0 || key === 'selected') return picked;
    const pointed = arrows.filter(e => e.id === opts.pointerId);
    if (pointed.length > 0) return pointed;
    // Pointing at a box while talking about arrows means that box's arrows.
    const boxes = new Set(resolveNodes('this', elements, opts).map(n => n.id));
    return arrows.filter(e => boxes.has(e.startBinding?.elementId) || boxes.has(e.endBinding?.elementId));
  }
  const fromEl = spec.from ? resolveNode(spec.from, elements, opts) : null;
  const toEl = spec.to ? resolveNode(spec.to, elements, opts) : null;
  if ((spec.from && !fromEl) || (spec.to && !toEl)) return [];
  if (fromEl && toEl) return findArrowsBetween(elements, fromEl.id, toEl.id);
  if (fromEl) return arrows.filter(e => e.startBinding?.elementId === fromEl.id);
  if (toEl) return arrows.filter(e => e.endBinding?.elementId === toEl.id);
  return [];
}

function applyBoxAndArrowStyles(ctx, styleItems, styleArrows) {
  const { elements, opts, actions } = ctx;
  for (const st of styleItems) {
    if (!st || !st.target) continue;
    const targets = resolveNodes(st.target, elements, opts);
    let styledAny = false;
    for (const node of targets) {
      let nodeChanged = false;
      if (st.color) {
        const nextCol = normalizeColor(st.color, null);
        if (nextCol) { node.strokeColor = nextCol; nodeChanged = true; }
      }
      const ff = st.font ? normalizeFontFamily(st.font) : null;
      if (ff) { node.fontFamily = ff; nodeChanged = true; }
      const fs = st.font_size !== undefined ? normalizeFontSize(st.font_size) : null;
      if (fs !== null) { node.fontSize = fs; nodeChanged = true; }
      let typeChanged = false;
      if (st.type) {
        const nextType = normalizeNodeType(st.type, null);
        if (nextType) { node.type = nextType; nodeChanged = true; typeChanged = true; }
      }
      if (typeChanged || fs !== null) {
        const size = estimateNodeSize(node.type, node.text, node.fontSize);
        const prevW = node.width || 0;
        const prevH = node.height || 0;
        node.width = Math.max(prevW, size.width);
        node.height = size.height;
        if (node.width !== prevW || node.height !== prevH) ctx.geometryChanged = true;
      }
      const fl = st.fill ? normalizeFillStyle(st.fill) : null;
      if (fl) { node.fillStyle = fl; nodeChanged = true; }
      const sw = st.stroke_width !== undefined ? normalizeStrokeWidth(st.stroke_width) : null;
      if (sw !== null) { node.strokeWidth = sw; nodeChanged = true; }
      if (st.stroke_style) {
        const nextSs = normalizeStrokeStyle(st.stroke_style, null);
        if (nextSs) { node.strokeStyle = nextSs; nodeChanged = true; }
      }
      const rg = st.roughness !== undefined ? normalizeRoughness(st.roughness) : null;
      if (rg !== null) { node.roughness = rg; nodeChanged = true; }
      if (nodeChanged) {
        node.versionNonce = (node.versionNonce || 1) + 1;
        styledAny = true;
      }
    }
    if (styledAny) {
      const targetLower = String(st.target).trim().toLowerCase();
      if (targetLower === 'all' || targetLower === 'everything' || targetLower === 'all boxes') {
        actions.push('Restyled all boxes');
      } else if (targets.length > 1) {
        actions.push(`Restyled ${targets.length} boxes`);
      } else {
        actions.push(`Restyled ${firstLine(targets[0]) || 'box'}`);
      }
    }
  }

  for (const sa of styleArrows) {
    if (!sa) continue;
    const arrowsToStyle = resolveArrows(sa, elements, opts);
    let styledArrows = 0;
    for (const arrow of arrowsToStyle) {
      let changed = false;
      if (sa.color) {
        const nextCol = normalizeColor(sa.color, null);
        if (nextCol) { arrow.strokeColor = nextCol; changed = true; }
      }
      if (sa.style) {
        const nextStyle = normalizeStrokeStyle(sa.style, null);
        if (nextStyle) { arrow.strokeStyle = nextStyle; changed = true; }
      }
      if (sa.curve) {
        const nextCurve = normalizeCurveType(sa.curve, null);
        if (nextCurve) {
          arrow.curveType = nextCurve;
          arrow.curveOffset = 0;
          ctx.arrowsChanged = true;
          changed = true;
        }
      }
      const sw = sa.stroke_width !== undefined ? normalizeStrokeWidth(sa.stroke_width) : null;
      if (sw !== null) { arrow.strokeWidth = sw; changed = true; }
      if (typeof sa.flow_enabled === 'boolean') { arrow.flowEnabled = sa.flow_enabled; changed = true; }
      if (changed) {
        arrow.versionNonce = (arrow.versionNonce || 1) + 1;
        styledArrows++;
      }
    }
    if (styledArrows > 0) {
      actions.push(styledArrows === 1 ? 'Updated arrow' : `Updated ${styledArrows} arrows`);
    }
  }
}

const SMALL_NUDGE = 60;

/** "A bit to the left" should not shove the neighbour: stop where the usual gap begins, if there is any room. */
function stopShort(node, others, ux, uy, dist) {
  let free = dist;
  for (const o of others) {
    if (o.type === 'sticky' || o.type === 'text') continue;
    const across = ux
      ? Math.max(o.y - (node.y + node.height), node.y - (o.y + o.height))
      : Math.max(o.x - (node.x + node.width), node.x - (o.x + o.width));
    if (across >= MIN_BOX_GAP) continue;
    const gap = ux
      ? ux > 0 ? o.x - (node.x + node.width) : node.x - (o.x + o.width)
      : uy > 0 ? o.y - (node.y + node.height) : node.y - (o.y + o.height);
    if (gap >= 0) free = Math.min(free, gap - MIN_BOX_GAP);
  }
  return free >= 10 ? free : dist;
}

function applySpatialMutations(ctx, moveItems, alignSpec, layerItems) {
  const { elements, opts, actions, reasons } = ctx;
  for (const mv of moveItems) {
    if (!mv || !mv.target) continue;
    const targets = resolveNodes(mv.target, elements, opts);
    const dir = String(mv.direction || 'right').toLowerCase();
    const hasDist =
      mv.distance !== null && mv.distance !== undefined && mv.distance !== '' && Number.isFinite(Number(mv.distance));
    const nudgeDist = hasDist ? Math.max(20, Math.min(800, Number(mv.distance))) : 140;
    const relGap = hasDist ? Math.max(24, Math.min(600, Number(mv.distance))) : 86;

    for (const node of targets) {
      ctx.placedIds.add(node.id);
      const others = elements.filter(e => isBoxElement(e) && e.id !== node.id);
      const nw = node.width || 160;
      const nh = node.height || 70;

      if (mv.relative_to) {
        const anchor = resolveNode(mv.relative_to, elements, opts);
        if (!anchor || anchor.id === node.id) {
          reasons.push(`Anchor "${mv.relative_to}" not found`);
          continue;
        }
        const pos = positionRelativeTo(anchor, { width: nw, height: nh }, dir, relGap);
        const placed = findNonOverlappingSlot(pos.x, pos.y, nw, nh, others, [
          [0, 0],
          [0, -(nh + 44)],
          [0, nh + 44],
          [nw + 64, 0],
          [-(nw + 64), 0]
        ]);
        node.x = placed.x;
        node.y = placed.y;
        node.versionNonce = (node.versionNonce || 1) + 1;
        actions.push(`Moved ${firstLine(node)} ${dir} ${firstLine(anchor)}`);
        ctx.geometryChanged = true;
        continue;
      }

      const [ux, uy] =
        dir === 'above' || dir === 'up' || dir === 'top' ? [0, -1]
          : dir === 'below' || dir === 'down' || dir === 'bottom' ? [0, 1]
            : dir === 'left' ? [-1, 0] : [1, 0];
      const dist = nudgeDist <= SMALL_NUDGE ? stopShort(node, others, ux, uy, nudgeDist) : nudgeDist;
      node.x = Math.round(node.x + ux * dist);
      node.y = Math.round(node.y + uy * dist);
      node.versionNonce = (node.versionNonce || 1) + 1;
      actions.push(`Moved ${firstLine(node)} ${dir}${dist < nudgeDist ? ' as far as the next box allows' : ''}`);
      ctx.geometryChanged = true;
    }
  }

  if (alignSpec && alignSpec.mode) {
    const mode = String(alignSpec.mode).trim().toLowerCase();
    let targets = [];
    if (Array.isArray(alignSpec.targets) && alignSpec.targets.length > 0) {
      targets = resolveUniqueNodes(alignSpec.targets, elements, opts);
    } else {
      const sel = resolveNodes('selected', elements, opts);
      targets = sel.length >= 2 ? sel : elements.filter(isBoxElement);
    }

    let didAlign = false;
    if (mode === 'distribute_horizontal' || mode === 'distribute_vertical') {
      if (targets.length < 3) {
        reasons.push('Need at least 3 boxes to distribute');
      } else if (mode === 'distribute_horizontal') {
        const sorted = [...targets].sort((a, b) => a.x - b.x);
        const totalW = sorted.reduce((s, n) => s + (n.width || 160), 0);
        const last = sorted[sorted.length - 1];
        const span = Math.max(totalW + 48 * (sorted.length - 1), last.x + (last.width || 160) - sorted[0].x);
        const gap = (span - totalW) / (sorted.length - 1);
        let cx = sorted[0].x;
        for (const n of sorted) {
          n.x = Math.round(cx);
          cx += (n.width || 160) + gap;
        }
        didAlign = true;
      } else {
        const sorted = [...targets].sort((a, b) => a.y - b.y);
        const totalH = sorted.reduce((s, n) => s + (n.height || 70), 0);
        const last = sorted[sorted.length - 1];
        const span = Math.max(totalH + 40 * (sorted.length - 1), last.y + (last.height || 70) - sorted[0].y);
        const gap = (span - totalH) / (sorted.length - 1);
        let cy = sorted[0].y;
        for (const n of sorted) {
          n.y = Math.round(cy);
          cy += (n.height || 70) + gap;
        }
        didAlign = true;
      }
    } else if (targets.length < 2) {
      reasons.push('Need at least 2 boxes to align');
    } else if (mode === 'left') {
      const minX = Math.min(...targets.map(n => n.x));
      targets.forEach(n => { n.x = Math.round(minX); });
      didAlign = true;
    } else if (mode === 'right') {
      const maxR = Math.max(...targets.map(n => n.x + (n.width || 160)));
      targets.forEach(n => { n.x = Math.round(maxR - (n.width || 160)); });
      didAlign = true;
    } else if (mode === 'center') {
      const avgCx = targets.reduce((s, n) => s + n.x + (n.width || 160) / 2, 0) / targets.length;
      targets.forEach(n => { n.x = Math.round(avgCx - (n.width || 160) / 2); });
      didAlign = true;
    } else if (mode === 'top') {
      const minY = Math.min(...targets.map(n => n.y));
      targets.forEach(n => { n.y = Math.round(minY); });
      didAlign = true;
    } else if (mode === 'bottom') {
      const maxB = Math.max(...targets.map(n => n.y + (n.height || 70)));
      targets.forEach(n => { n.y = Math.round(maxB - (n.height || 70)); });
      didAlign = true;
    } else if (mode === 'middle') {
      const avgCy = targets.reduce((s, n) => s + n.y + (n.height || 70) / 2, 0) / targets.length;
      targets.forEach(n => { n.y = Math.round(avgCy - (n.height || 70) / 2); });
      didAlign = true;
    } else {
      reasons.push(`Unsupported align mode "${alignSpec.mode}"`);
    }

    if (didAlign) {
      targets.forEach(n => { ctx.placedIds.add(n.id); n.versionNonce = (n.versionNonce || 1) + 1; });
      actions.push(`Aligned ${targets.length} boxes (${mode.replace(/_/g, ' ')})`);
      ctx.geometryChanged = true;
    }
  }

  for (const ly of layerItems) {
    if (!ly || !ly.target || !ly.order) continue;
    const order = String(ly.order).trim().toLowerCase();
    if (order !== 'front' && order !== 'back' && order !== 'forward' && order !== 'backward') {
      reasons.push(`Unsupported layer order "${ly.order}"`);
      continue;
    }
    for (const node of resolveNodes(ly.target, elements, opts)) {
      const idx = elements.indexOf(node);
      if (idx < 0) continue;
      elements.splice(idx, 1);
      const firstNonZoneRaw = elements.findIndex(e => e.type !== 'zone');
      const firstNonZone = firstNonZoneRaw >= 0 ? firstNonZoneRaw : elements.length;

      if (order === 'front') {
        elements.push(node);
      } else if (order === 'back') {
        elements.splice(firstNonZone, 0, node);
      } else if (order === 'forward') {
        let nextBoxIdx = -1;
        for (let k = idx; k < elements.length; k++) {
          if (isBoxElement(elements[k])) {
            nextBoxIdx = k + 1;
            break;
          }
        }
        elements.splice(nextBoxIdx >= 0 ? nextBoxIdx : elements.length, 0, node);
      } else {
        let prevBoxIdx = -1;
        for (let k = Math.min(idx - 1, elements.length - 1); k >= firstNonZone; k--) {
          if (isBoxElement(elements[k])) {
            prevBoxIdx = k;
            break;
          }
        }
        elements.splice(prevBoxIdx >= 0 ? prevBoxIdx : firstNonZone, 0, node);
      }
      actions.push(`Moved ${firstLine(node)} ${order}`);
    }
  }
}

function applyZoneMutations(ctx, removeZones, updateZones, addZones) {
  const { elements, opts, usedIds, addedIds, actions, reasons } = ctx;
  const touched = [];
  for (const zref of removeZones) {
    const z = resolveZone(zref, elements);
    if (!z) {
      reasons.push(`Zone "${zref}" not found`);
      continue;
    }
    const idx = elements.indexOf(z);
    if (idx >= 0) {
      elements.splice(idx, 1);
      actions.push(`Removed zone ${z.text}`);
    }
  }

  // As with boxes: a whole label is looked up before any zone is renamed, part of one waits its turn.
  const fixed = updateZones.map(uz => {
    const hit = findZone(uz?.target, elements);
    return hit.exact ? hit.zone : null;
  });
  for (const [i, uz] of updateZones.entries()) {
    if (!uz || !uz.target) continue;
    const z = fixed[i] || resolveZone(uz.target, elements);
    if (!z) {
      reasons.push(`Zone "${uz.target}" not found`);
      continue;
    }
    let zChanged = false;
    if (uz.label) {
      z.text = String(uz.label).trim().slice(0, 48);
      zChanged = true;
    }
    if (uz.color) {
      const nextCol = normalizeColor(uz.color, null);
      if (nextCol) { z.strokeColor = nextCol; zChanged = true; }
    }
    if (Array.isArray(uz.boxes) && uz.boxes.length > 0) {
      const ids = resolveUniqueNodes(uz.boxes, elements, opts).map(n => n.id);
      if (ids.length > 0) { z.memberIds = ids; zChanged = true; }
    }
    if (zChanged) {
      touched.push(z);
      z.versionNonce = (z.versionNonce || 1) + 1;
      actions.push(`Updated zone ${z.text}`);
    }
  }

  for (let i = 0; i < addZones.length; i++) {
    const az = addZones[i];
    if (!az || !az.label) continue;
    const members = resolveUniqueNodes(az.boxes, elements, opts);
    if (members.length === 0) continue;
    const zid = ensureUniqueId(slugId(az.label, `zone_${i + 1}`), usedIds);
    const zoneEl = makeZoneElement({ id: zid, label: az.label, memberNodes: members, color: az.color });
    elements.unshift(zoneEl);
    touched.push(zoneEl);
    addedIds.push(zid);
    actions.push(`Added zone ${zoneEl.text}`);
  }
  return touched;
}

/** Boxes that lie in a zone without belonging to it. Notes and labels may lie anywhere. */
export function strangersIn(zone, elements) {
  return elements.filter(e =>
    isBoxElement(e) && e.type !== 'sticky' && e.type !== 'text' && !zone.memberIds?.includes(e.id) &&
    e.x < zone.x + zone.width && e.x + e.width > zone.x && e.y < zone.y + zone.height && e.y + e.height > zone.y);
}

/**
 * Complete incremental update engine for `update_diagram`.
 */
export function applySimpleUpdate(currentElements = [], args = {}, opts = {}) {
  const addItems = Array.isArray(args.add) ? args.add : [];
  const renameItems = Array.isArray(args.rename) ? args.rename : [];
  const styleItems = Array.isArray(args.style) ? args.style : [];
  const styleArrows = Array.isArray(args.style_arrows) ? args.style_arrows : [];
  const moveItems = Array.isArray(args.move) ? args.move : [];
  const alignSpec = args.align && typeof args.align === 'object' ? args.align : null;
  const duplicateItems = Array.isArray(args.duplicate) ? args.duplicate : [];
  const layerItems = Array.isArray(args.layer) ? args.layer : [];
  const removeItems = Array.isArray(args.remove) ? args.remove : [];
  const connectItems = Array.isArray(args.connect) ? args.connect : [];
  const disconnectItems = Array.isArray(args.disconnect) ? args.disconnect : [];
  const routeItems = Array.isArray(args.route_arrows) ? args.route_arrows : [];
  const flipItems = Array.isArray(args.flip_arrows) ? args.flip_arrows : [];
  const addZones = Array.isArray(args.add_zones) ? args.add_zones : [];
  const updateZones = Array.isArray(args.update_zones) ? args.update_zones : [];
  const removeZones = Array.isArray(args.remove_zones) ? args.remove_zones : [];

  const elements = currentElements.map(el => ({
    ...el,
    ...(el.memberIds ? { memberIds: [...el.memberIds] } : {}),
    ...(el.startBinding ? { startBinding: { ...el.startBinding } } : {}),
    ...(el.endBinding ? { endBinding: { ...el.endBinding } } : {})
  }));
  const studio = opts.studioDefaults && typeof opts.studioDefaults === 'object' ? opts.studioDefaults : {};
  const initialDirection = inferDirection(
    elements.filter(isBoxElement),
    elements.filter(e => e && e.type === 'arrow')
  );

  const placeOf = el => `${el.x},${el.y},${el.width},${el.height}`;
  const placeBefore = new Map(elements.filter(isBoxElement).map(el => [el.id, placeOf(el)]));

  const ctx = {
    elements,
    // renamed: old name -> id of each box renamed in this call. shownIds: the ids the board printed before it.
    opts: { ...opts, renamed: new Map(), shownIds: shownBoxIds(elements) },
    knownEnds: new WeakMap(), // link queued by this call -> ids of the boxes it joins
    usedIds: new Set(elements.map(e => e.id).filter(Boolean)),
    addedIds: [],
    placedIds: new Set(),
    besideOf: new Map(), // new box -> the box it was put next to
    actions: [],
    reasons: [],
    alreadyDone: [],
    defaultRoughness: normalizeRoughness(studio.roughness) ?? 0.42,
    boardCurveDefault: getDominantCurveType(elements, normalizeCurveType(studio.arrow_curve, 'curved')),
    geometryChanged: false,
    arrowsChanged: false
  };

  applyRemovalsAndRenames(ctx, removeItems, renameItems);
  const { pendingAddEdges, pendingRemoveEdges, connectedUnpositionedIds } = applyNodeAdditionsAndDuplicates(
    ctx,
    addItems,
    duplicateItems,
    connectItems,
    disconnectItems
  );
  applyEdgeMutations(ctx, pendingRemoveEdges, pendingAddEdges, flipItems);
  applyBoxAndArrowStyles(ctx, styleItems, styleArrows);

  // Lock in geometric zone membership BEFORE layoutDiagramTopology moves boxes
  refitZones(elements);

  const touchedZones = applyZoneMutations(ctx, removeZones, updateZones, addZones);
  refitZones(elements);

  // A new box next to a zone's box belongs in there too. One that merely lands in a zone makes it rearrange.
  for (const [id, beside] of ctx.besideOf) {
    for (const zone of elements.filter(e => e.type === 'zone')) {
      if (!strangersIn(zone, elements).some(n => n.id === id)) continue;
      if (zone.memberIds.includes(beside)) zone.memberIds.push(id);
      else touchedZones.push(zone);
    }
  }
  refitZones(elements);

  const crowded = touchedZones.filter(z => strangersIn(z, elements).length > 0);
  const toArrange = [...connectedUnpositionedIds, ...crowded.flatMap(z => [...z.memberIds, ...strangersIn(z, elements).map(n => n.id)])];
  if (toArrange.length > 0 && moveItems.length === 0 && !alignSpec) {
    const allArrows = elements.filter(e => e && e.type === 'arrow');
    const componentIds = collectConnectedComponentIds(toArrange, allArrows, elements.filter(e => e.type === 'zone'));
    if (crowded.length > 0 && connectedUnpositionedIds.length === 0) ctx.actions.push('Moved boxes so the zone holds only its own');
    layoutDiagramTopology(elements, {
      direction: initialDirection,
      targetNodeIds: componentIds
    });
    ctx.geometryChanged = true;
  }

  applySpatialMutations(ctx, moveItems, alignSpec, layerItems);

  if (ctx.geometryChanged) makeRoom(elements, new Set([...ctx.placedIds, ...ctx.addedIds]));
  refitZones(elements);
  if (ctx.geometryChanged || ctx.arrowsChanged) {
    const movedIds = new Set(elements.filter(el => isBoxElement(el) && placeBefore.get(el.id) !== placeOf(el)).map(el => el.id));
    routeAllArrows(elements, { movedIds });
  }
  applyArrowRoutes(ctx, routeItems, initialDirection);

  const remainingIds = new Set(elements.map(e => e.id));
  const preservedSelected = new Set(Array.from(toIdSet(opts.selectedIds)).filter(id => remainingIds.has(id)));

  return {
    elements,
    addedIds: ctx.addedIds,
    changed: ctx.actions.length > 0,
    alreadyDone: ctx.actions.length === 0 && ctx.alreadyDone.length > 0,
    geometryChanged: ctx.geometryChanged,
    summary:
      ctx.actions.length > 0
        ? [...ctx.actions, ...ctx.alreadyDone, ...ctx.reasons].join(' · ')
        : ctx.alreadyDone.length > 0
          ? [...ctx.alreadyDone, ...ctx.reasons].join(' · ')
        : ctx.reasons.length > 0
          ? ctx.reasons.join('; ')
          : 'No matching boxes or arrows found',
    boardText: formatBoardText(elements, preservedSelected, { geometriesOf: opts.geometriesOf })
  };
}

const ROUTE_SIDES = new Set(['top', 'right', 'bottom', 'left', 'side', 'auto']);

function arrowName(el, byId) {
  const name = b => firstLine(byId.get(b?.elementId)) || '?';
  return `${name(el.startBinding)}->${name(el.endBinding)}`;
}

/** Routes and problems of a board, as drawn. Hand-made bends are only seen when the canvas supplies geometryOf. */
function readBoard(elements, opts, quick = false) {
  const routes = opts.geometriesOf ? opts.geometriesOf(elements, { quick }) : routeScene(elements, { quick });
  const issues = boardIssues(elements, el => routes.get(el.id));
  return { routes, issues, count: issues.through.length + issues.crossings.length + issues.overlaps.length };
}

const routeKey = g => (g ? g.samples.filter((_, i) => i % 3 === 0).map(p => `${Math.round(p.x)},${Math.round(p.y)}`).join(' ') : '');

function freshEnds(arrow, byId) {
  Object.assign(arrow, arrowEnds(byId.get(arrow.startBinding.elementId), byId.get(arrow.endBinding.elementId)), { curveOffset: 0 });
  delete arrow.avoidIds;
}

const SIDE_LIST = ['top', 'right', 'bottom', 'left'];

function setPins(arrow, out, into) {
  for (const [binding, pin] of [[arrow.startBinding, out], [arrow.endBinding, into]]) {
    if (pin) binding.pin = pin;
    else delete binding.pin;
  }
}

/** Lower is cleaner: problems on the board first, then turns, then length. */
function messScore(board, arrow) {
  const g = board.routes.get(arrow.id);
  return board.count * 10000 + (g?.route?.length || 0) * 200 + (g?.totalLen || 0);
}

/** Tries each pair of sides and keeps the one with the fewest problems, then the fewest turns and the shortest line. */
function bestPins(ctx, arrow, outs, ins) {
  const pairs = outs.flatMap(out => ins.map(into => ({ out, in: into })));
  const measure = (pair, quick) => {
    setPins(arrow, pair.out, pair.in);
    const board = readBoard(ctx.elements, ctx.opts, quick);
    return { ...pair, board, score: messScore(board, arrow) };
  };
  const byScore = (a, b) => a.score - b.score;
  // A rough look at every pair, then a careful one at the most promising.
  const short = pairs.length > 3 ? pairs.map(p => measure(p, true)).sort(byScore).slice(0, 3) : pairs;
  return short.map(p => measure(p, false)).sort(byScore)[0];
}

/** Leave / enter / avoid requests, and "clean this up". Says plainly when nothing needed to change. */
function applyArrowRoutes(ctx, items, direction) {
  const { elements, opts, actions, reasons, alreadyDone } = ctx;
  const byId = new Map(elements.filter(isBoxElement).map(n => [n.id, n]));
  for (const item of items) {
    if (!item || typeof item !== 'object') continue;
    let spec = item;
    if (!item.target && !item.from && !item.to) {
      spec = { ...item, target: resolveArrows({ target: 'this' }, elements, opts).length > 0 ? 'this' : item.clean_up ? 'all' : 'this' };
    }
    const bound = list => list.filter(a => byId.has(a.startBinding?.elementId) && byId.has(a.endBinding?.elementId) && a.startBinding.elementId !== a.endBinding.elementId);
    let arrows = bound(resolveArrows(spec, elements, opts));
    let leave = item.leave_side;
    let enter = item.enter_side;
    if (arrows.length === 0 && item.clean_up && !spec.from && !spec.to) arrows = bound(elements.filter(e => e.type === 'arrow'));
    if (arrows.length === 0 && spec.from && spec.to) {
      arrows = bound(resolveArrows({ from: spec.to, to: spec.from }, elements, opts));
      [leave, enter] = [enter, leave];
    }
    if (arrows.length === 0) {
      reasons.push(spec.from || spec.to ? `No arrow from ${spec.from || 'any box'} to ${spec.to || 'any box'}` : 'No arrow found: ask which one');
      continue;
    }

    const before = readBoard(elements, opts);
    const avoid = resolveUniqueNodes(Array.isArray(item.avoid) ? item.avoid : item.avoid ? [item.avoid] : [], elements, opts);
    // Asked for a side or a box to avoid as well: that is the more specific request.
    if (item.clean_up && !leave && !enter && avoid.length === 0) {
      if (arrows.length === 1) cleanUpArrow(ctx, arrows[0], before, byId);
      else cleanUpArrows(ctx, arrows, before, byId, direction);
      continue;
    }

    const sides = [leave, enter].map(s => String(s || '').trim().toLowerCase());
    const bad = sides.find(s => s && !ROUTE_SIDES.has(s));
    if (bad) {
      reasons.push(`Unknown side "${bad}"`);
      continue;
    }
    if (!sides[0] && !sides[1] && avoid.length === 0) {
      reasons.push('Say which side the arrow should use or which box to avoid');
      continue;
    }
    for (const arrow of arrows) {
      const [from, to] = [arrow.startBinding, arrow.endBinding].map(b => byId.get(b.elementId));
      const ids = avoid.map(n => n.id).filter(id => id !== from.id && id !== to.id);
      if (ids.length > 0) arrow.avoidIds = [...new Set([...(arrow.avoidIds || []), ...ids])];
      arrow.curveOffset = 0;
      arrow.versionNonce = (arrow.versionNonce || 1) + 1;
      if (!sides[0] && !sides[1]) continue;
      // null leaves an end to the router. "side" means whichever of left and right works out better.
      const choices = (asked, now) => (asked === 'side' ? ['left', 'right'] : asked === 'auto' ? [null] : [asked || now || null]);
      // "From the side" often names just one end; the other may join in if that makes a cleaner loop.
      const free = (asked, other, now) => (!asked && other === 'side' && !now ? [null, 'left', 'right'] : choices(asked, now));
      const outs = free(sides[0], sides[1], arrow.startBinding.pin);
      const ins = free(sides[1], sides[0], arrow.endBinding.pin);
      let best = bestPins(ctx, arrow, outs, ins);
      if (best.board.count > before.count) {
        // The asked side makes a mess on its own, so let the other end help.
        const retry = bestPins(ctx, arrow, sides[0] ? outs : SIDE_LIST, sides[1] ? ins : SIDE_LIST);
        if (retry.board.count < best.board.count) best = retry;
      }
      setPins(arrow, best.out, best.in);
    }
    const after = readBoard(elements, opts);
    const isMoved = a => routeKey(after.routes.get(a.id)) !== routeKey(before.routes.get(a.id));
    const clear = avoid.length > 0 ? `stay clear of ${avoid.map(firstLine).join(', ')}` : '';
    if (arrows.length > 2) {
      const count = arrows.filter(isMoved).length;
      const what = clear || 'use the sides you asked for';
      if (count > 0) actions.push(`Re-routed ${count} ${count === 1 ? 'arrow' : 'arrows'}: all now ${what}`);
      else alreadyDone.push(`All arrows already ${what}`);
    } else {
      for (const arrow of arrows) {
        const g = after.routes.get(arrow.id);
        const how = [
          g?.outSide && `leaves from the ${g.outSide}`,
          g?.inSide && `enters from the ${g.inSide}`,
          clear.replace('stay', 'stays')
        ].filter(Boolean).join(', ');
        (isMoved(arrow) ? actions : alreadyDone).push(`${arrowName(arrow, byId)} ${isMoved(arrow) ? 'now' : 'already'} ${how}`);
      }
    }
    if (arrows.some(isMoved)) ctx.arrowsChanged = true;
  }
}

/** One arrow: take out its bend and pins; if problems remain, look for sides that solve them. */
function cleanUpArrow(ctx, arrow, before, byId) {
  const { elements, opts, actions, alreadyDone } = ctx;
  const old = routeKey(before.routes.get(arrow.id));
  freshEnds(arrow, byId);
  let now = readBoard(elements, opts);
  if (now.count > 0) {
    // The router already picks the neatest sides, so only overrule it to get rid of a real problem.
    // Routing a big board takes a while, so there only the entry side is tried.
    const out = now.routes.get(arrow.id)?.outSide || null;
    const best = bestPins(ctx, arrow, byId.size <= 25 ? SIDE_LIST : [out], SIDE_LIST);
    if (best.board.count < now.count) {
      setPins(arrow, best.out, best.in);
      now = best.board;
    } else {
      setPins(arrow, null, null);
    }
  }
  const g = now.routes.get(arrow.id);
  if (routeKey(g) === old) {
    const [from, to] = [arrow.startBinding, arrow.endBinding].map(b => firstLine(byId.get(b.elementId)));
    alreadyDone.push(`${arrowName(arrow, byId)} already takes its cleanest path. Moving ${from} further from ${to} would open it up: offer that`);
    return;
  }
  arrow.versionNonce = (arrow.versionNonce || 1) + 1;
  ctx.arrowsChanged = true;
  actions.push(`Re-routed ${arrowName(arrow, byId)}: leaves from the ${g.outSide}, enters from the ${g.inSide}`);
}

/** Many arrows: take out bends and pins first; move boxes only if arrows still cross or nothing changed. */
function cleanUpArrows(ctx, arrows, before, byId, direction) {
  const { elements, opts, actions, alreadyDone } = ctx;
  for (const arrow of arrows) freshEnds(arrow, byId);
  let now = readBoard(elements, opts);
  const changed = board => arrows.some(a => routeKey(board.routes.get(a.id)) !== routeKey(before.routes.get(a.id)));
  const placeOf = () => new Map([...byId.values()].map(n => [n.id, [n.x, n.y]]));
  let tidied = false;
  if (now.count > 0 || !changed(now)) {
    const saved = placeOf();
    const savedArrows = elements.filter(e => e.type === 'arrow').map(e => [e, { ...e }]);
    refitZones(elements);
    layoutDiagramTopology(elements, { direction });
    routeAllArrows(elements, { clearPins: true });
    const laidOut = readBoard(elements, opts);
    const moved = [...saved].some(([id, [x, y]]) => byId.get(id).x !== x || byId.get(id).y !== y);
    if (moved && (laidOut.count < now.count || laidOut.count === 0)) {
      refitZones(elements);
      now = laidOut;
      tidied = true;
      ctx.geometryChanged = true;
    } else {
      for (const [id, [x, y]] of saved) Object.assign(byId.get(id), { x, y });
      for (const [el, copy] of savedArrows) Object.assign(el, copy);
      refitZones(elements);
    }
  }
  if (!tidied && !changed(now)) {
    alreadyDone.push('Arrows already take their cleanest paths');
    return;
  }
  ctx.arrowsChanged = true;
  const fixed = before.count - now.count;
  actions.push(`${tidied ? 'Moved boxes and re-routed the arrows' : 'Re-routed the arrows'}${fixed > 0 ? `, ${fixed} ${fixed === 1 ? 'problem' : 'problems'} fixed` : ''}`);
}

/**
 * Produces a compact JSON summary suitable for Gemini Live prompts.
 */
export function summarizeElements(elements = []) {
  const safe = Array.isArray(elements) ? elements : [];
  const nodeMap = new Map();
  const nodes = [];
  const zones = [];
  const edges = [];

  for (const el of safe) {
    if (!el || typeof el !== 'object') continue;
    if (el.type === 'zone') {
      zones.push({ id: el.id, text: String(el.text || '').trim() });
      continue;
    }
    if (!isBoxElement(el)) continue;
    const item = {
      id: el.id,
      text: boardLabel(el),
      type: el.type || 'rectangle',
      color: el.strokeColor || '#0070f3'
    };
    nodes.push(item);
    nodeMap.set(el.id, item);
  }

  for (const el of safe) {
    if (!el || el.type !== 'arrow') continue;
    const fromId = el.startBinding?.elementId || null;
    const toId = el.endBinding?.elementId || null;
    edges.push({
      id: el.id,
      from: fromId,
      fromLabel: (fromId && nodeMap.get(fromId)?.text) || fromId || '?',
      to: toId,
      toLabel: (toId && nodeMap.get(toId)?.text) || toId || '?'
    });
  }

  return {
    nodeCount: nodes.length,
    edgeCount: edges.length,
    nodes,
    edges,
    zones
  };
}
