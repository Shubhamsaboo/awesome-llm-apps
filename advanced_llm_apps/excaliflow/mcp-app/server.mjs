#!/usr/bin/env node
import fs from 'fs';
import os from 'os';
import path from 'path';
import http from 'http';
import crypto from 'crypto';
import { fileURLToPath } from 'url';
import { z } from 'zod';
import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js';
import { StdioServerTransport } from '@modelcontextprotocol/sdk/server/stdio.js';
import { RESOURCE_MIME_TYPE } from '@modelcontextprotocol/ext-apps';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const STANDALONE_HTML_PATH = path.resolve(__dirname, '..', 'index.html');
const DEFAULT_APP_HTML_PATH = path.resolve(__dirname, 'dist', 'excaliflow-mcp-app.html');
const APP_URI = 'ui://excaliflow/app.html';
const MAX_INLINE_RESULT_BYTES = 600 * 1024; // Stay well under Antigravity's 1 MiB CallToolResult cap

const VALID_NODE_TYPES = new Set(['rectangle', 'ellipse', 'diamond', 'sticky', 'text']);
const VALID_ELEMENT_TYPES = new Set(['rectangle', 'ellipse', 'diamond', 'sticky', 'text', 'arrow', 'line', 'freedraw', 'zone']);
const PALETTE_LIST = ['#171717', '#0070f3', '#7928ca', '#10b981', '#f59e0b', '#ef4444', '#06b6d4'];
const VALID_COLORS = new Set(PALETTE_LIST);
const VALID_FLOW_MODES = new Set(['comets', 'pulses', 'neon', 'dashed']);
const VALID_SURFACES = new Set(['#faf8f4', '#000000']);
const VALID_FILL_STYLES = new Set(['solid', 'hachure', 'cross-hatch', 'none']);
const VALID_STROKE_STYLES = new Set(['solid', 'dashed', 'dotted']);

const NODE_TYPE_ALIASES = {
  box: 'rectangle', rect: 'rectangle', card: 'rectangle', service: 'rectangle',
  process: 'rectangle', node: 'rectangle', module: 'rectangle', component: 'rectangle',
  circle: 'ellipse', oval: 'ellipse', pill: 'ellipse', database: 'ellipse', db: 'ellipse',
  cylinder: 'ellipse', store: 'ellipse', storage: 'ellipse', user: 'ellipse', actor: 'ellipse',
  decision: 'diamond', branch: 'diamond', router: 'diamond', gateway: 'diamond', switch: 'diamond',
  note: 'sticky', callout: 'sticky', memo: 'sticky', annotation: 'sticky',
  label: 'text', heading: 'text', title: 'text'
};

const COLOR_NAME_MAP = {
  black: '#171717', dark: '#171717', gray: '#171717', grey: '#171717', slate: '#171717', carbon: '#171717',
  blue: '#0070f3', indigo: '#0070f3', sky: '#0070f3',
  purple: '#7928ca', violet: '#7928ca', magenta: '#7928ca',
  green: '#10b981', emerald: '#10b981', lime: '#10b981',
  amber: '#f59e0b', orange: '#f59e0b', yellow: '#f59e0b', gold: '#f59e0b',
  red: '#ef4444', rose: '#ef4444', pink: '#ef4444', crimson: '#ef4444',
  cyan: '#06b6d4', teal: '#06b6d4', aqua: '#06b6d4'
};

function normalizeNodeType(raw, fallback = 'rectangle') {
  const s = String(raw || '').trim().toLowerCase();
  if (VALID_NODE_TYPES.has(s)) return s;
  if (NODE_TYPE_ALIASES[s]) return NODE_TYPE_ALIASES[s];
  return fallback;
}

function hexToRgb(hex) {
  const m = String(hex || '').trim().match(/^#?([0-9a-f]{3}|[0-9a-f]{6})$/i);
  if (!m) return null;
  let h = m[1];
  if (h.length === 3) h = h[0] + h[0] + h[1] + h[1] + h[2] + h[2];
  return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)];
}

function normalizeColor(raw, fallback = '#0070f3') {
  const s = String(raw || '').trim().toLowerCase();
  if (!s) return fallback;
  if (VALID_COLORS.has(s)) return s;
  if (COLOR_NAME_MAP[s]) return COLOR_NAME_MAP[s];
  const rgb = hexToRgb(s);
  if (rgb) {
    let best = fallback;
    let bestDist = Infinity;
    for (const p of PALETTE_LIST) {
      const pr = hexToRgb(p);
      const d = (rgb[0] - pr[0]) ** 2 + (rgb[1] - pr[1]) ** 2 + (rgb[2] - pr[2]) ** 2;
      if (d < bestDist) { bestDist = d; best = p; }
    }
    return best;
  }
  return fallback;
}

function normalizeSurface(raw) {
  const s = String(raw || '').trim().toLowerCase();
  if (!s) return undefined;
  if (VALID_SURFACES.has(s)) return s;
  if (s === 'light' || s === 'paper' || s === 'warm' || s === 'white' || s === '#ffffff') return '#faf8f4';
  if (s === 'dark' || s === 'black' || s === 'oled' || s === 'slate' || s === '#0f1117') return '#000000';
  return undefined;
}

function normalizeDirection(raw) {
  const s = String(raw || '').trim().toLowerCase();
  if (!s) return undefined;
  if (s === 'lr' || s === 'rl' || s === 'horizontal' || s === 'left-to-right' || s === 'row' || s === 'wide') return 'LR';
  if (s === 'tb' || s === 'td' || s === 'bt' || s === 'vertical' || s === 'top-to-bottom' || s === 'top-down' || s === 'column' || s === 'stack') return 'TB';
  return undefined;
}

function normalizeFlowMode(raw, fallback = 'comets') {
  const s = String(raw || '').trim().toLowerCase();
  if (!s) return fallback;
  if (VALID_FLOW_MODES.has(s)) return s;
  if (s === 'comet' || s === 'particles' || s === 'stream' || s === 'dots') return 'comets';
  if (s === 'pulse' || s === 'wave' || s === 'energy' || s === 'burst') return 'pulses';
  if (s === 'glow' || s === 'laser' || s === 'cyber' || s === 'streak') return 'neon';
  if (s === 'dash' || s === 'marching' || s === 'ants') return 'dashed';
  return fallback;
}

function normalizeFlowSpeed(raw, fallback = 1.0) {
  if (raw === undefined || raw === null || raw === '') return fallback;
  const n = Number(raw);
  if (!Number.isFinite(n)) return fallback;
  return Math.max(0.2, Math.min(5.0, n));
}

function normalizeFillStyle(raw, fallback = 'solid') {
  const s = String(raw || '').trim().toLowerCase();
  if (!s) return fallback;
  if (VALID_FILL_STYLES.has(s)) return s;
  if (s === 'hatched' || s === 'sketch' || s === 'sketchy' || s === 'striped') return 'hachure';
  if (s === 'crosshatch' || s === 'grid') return 'cross-hatch';
  if (s === 'outline' || s === 'transparent' || s === 'empty' || s === 'clear') return 'none';
  return fallback;
}

function normalizeCurveType(raw, fallback = 'curved') {
  const s = String(raw || '').trim().toLowerCase();
  if (!s) return fallback;
  if (s === 'curved' || s === 'elbow' || s === 'straight') return s;
  if (s === 'smooth' || s === 'bezier' || s === 'arc' || s === 's-curve' || s === 'curve') return 'curved';
  if (s === 'orthogonal' || s === 'step' || s === 'manhattan' || s === 'right-angle' || s === 'ortho') return 'elbow';
  if (s === 'line' || s === 'direct' || s === 'linear') return 'straight';
  return fallback;
}

function normalizeStrokeStyle(raw, fallback = 'solid') {
  const s = String(raw || '').trim().toLowerCase();
  if (!s) return fallback;
  if (VALID_STROKE_STYLES.has(s)) return s;
  if (s === 'dash' || s === 'async' || s === 'optional') return 'dashed';
  if (s === 'dot' || s === 'dots') return 'dotted';
  return fallback;
}

function resolveNodeId(rawRef, nodes) {
  const ref = String(rawRef || '').trim();
  if (!ref || !Array.isArray(nodes) || nodes.length === 0) return null;
  if (nodes.some(n => n.id === ref)) return ref;
  const lower = ref.toLowerCase();
  const ciId = nodes.find(n => String(n.id || '').toLowerCase() === lower);
  if (ciId) return ciId.id;
  // Match by first-line display title (e.g. "User" or "Query Router")
  const titleMatch = nodes.find(n => String(n.text || '').split('\n')[0].trim().toLowerCase() === lower);
  if (titleMatch) return titleMatch.id;
  // Unique substring match on full text or id
  const subMatches = nodes.filter(n =>
    String(n.text || '').toLowerCase().includes(lower) ||
    String(n.id || '').toLowerCase().includes(lower)
  );
  if (subMatches.length === 1) return subMatches[0].id;
  return null;
}

function resolvePulseNodeIds(rawIds, elements, warnings = []) {
  if (!Array.isArray(rawIds) || rawIds.length === 0) return [];
  const nodes = (elements || []).filter(e => e.type !== 'arrow' && e.type !== 'zone');
  const seen = new Set();
  const valid = [];
  const invalid = [];
  for (const raw of rawIds) {
    const resolved = resolveNodeId(raw, nodes);
    if (resolved) {
      if (!seen.has(resolved)) {
        seen.add(resolved);
        valid.push(resolved);
      }
    } else {
      invalid.push(String(raw));
    }
  }
  if (invalid.length > 0) {
    warnings.push(`Ignored unknown pulse nodeIds: ${invalid.join(', ')}.`);
  }
  return valid;
}

function resolveDataDir() {
  for (const arg of process.argv.slice(2)) {
    if (arg.startsWith('--data_dir=')) {
      const val = arg.slice('--data_dir='.length).trim();
      if (val && !val.includes('${')) return path.resolve(val);
    }
  }
  const envDir = String(process.env.EXCALIFLOW_DATA_DIR || '').trim();
  if (envDir && !envDir.includes('${')) return path.resolve(envDir);
  return path.resolve(__dirname, '.data');
}

function initDiagramsDir() {
  const preferred = path.join(resolveDataDir(), 'diagrams');
  try {
    fs.mkdirSync(preferred, { recursive: true });
    fs.accessSync(preferred, fs.constants.W_OK);
    return { dataDir: path.dirname(preferred), diagramsDir: preferred };
  } catch {
    const fallback = path.join(os.tmpdir(), 'excaliflow-mcp-data', 'diagrams');
    fs.mkdirSync(fallback, { recursive: true });
    console.error(`[excaliflow-mcp] preferred data dir unwritable, falling back to ${fallback}`);
    return { dataDir: path.dirname(fallback), diagramsDir: fallback };
  }
}

const { dataDir: DATA_DIR, diagramsDir: DIAGRAMS_DIR } = initDiagramsDir();

let lastActiveDiagramId = null;

function safeId(raw, fallbackPrefix = 'diag') {
  const str = String(raw ?? '').trim();
  if (!str) return `${fallbackPrefix}_${crypto.randomBytes(4).toString('hex')}`;
  const cleaned = str.replace(/[^a-zA-Z0-9_-]/g, '');
  if (cleaned === str && cleaned.length <= 48) return cleaned;
  // Deterministic SHA-256 suffix prevents collisions when non-ASCII or long IDs are sanitized
  const hash = crypto.createHash('sha256').update(str).digest('hex').slice(0, 8);
  const prefix = cleaned.slice(0, 36) || fallbackPrefix;
  return `${prefix}_${hash}`;
}

function diagramPath(id) {
  return path.join(DIAGRAMS_DIR, `${safeId(id)}.excaliflow.json`);
}

function sanitizeStoredElements(rawElements) {
  if (!Array.isArray(rawElements)) return [];
  const out = [];
  for (const el of rawElements.slice(0, 500)) {
    if (!el || typeof el !== 'object') continue;
    const type = String(el.type || 'rectangle');
    if (!VALID_ELEMENT_TYPES.has(type)) continue;
    out.push(el);
  }
  return out;
}

function readExistingRecordSync(id) {
  const p = diagramPath(id);
  if (!fs.existsSync(p)) return null;
  try {
    return JSON.parse(fs.readFileSync(p, 'utf8'));
  } catch {
    return null;
  }
}

function saveDiagramRecord(record, opts = {}) {
  const id = safeId(record.diagramId);
  const existing = readExistingRecordSync(id);
  const prevRev = Number.isInteger(existing?.revision) ? existing.revision : 0;
  if (typeof opts.expectedRevision === 'number' && prevRev > opts.expectedRevision) {
    return { ...existing, staleRejected: true };
  }
  const now = new Date().toISOString();
  const normCanvasBg = normalizeSurface(record.diagram?.canvasBg);
  const userCustomSurface = typeof record.diagram?.userCustomSurface === 'boolean'
    ? record.diagram.userCustomSurface
    : Boolean(record.explicitSurface ?? existing?.diagram?.userCustomSurface);
  const full = {
    diagramId: id,
    title: String(record.title || existing?.title || 'ExcaliFlow Diagram').slice(0, 80),
    revision: prevRev + 1,
    updatedAt: now,
    diagram: {
      elements: sanitizeStoredElements(record.diagram?.elements),
      canvasBg: normCanvasBg,
      userCustomSurface,
      flowMode: VALID_FLOW_MODES.has(record.diagram?.flowMode) ? record.diagram.flowMode : 'comets',
      flowSpeed: Number.isFinite(Number(record.diagram?.flowSpeed))
        ? Math.max(0.2, Math.min(5, Number(record.diagram.flowSpeed)))
        : 1.0,
      flowEnabled: record.diagram?.flowEnabled !== false
    }
  };
  // Atomic write via temp file + rename to prevent torn reads during concurrent bridge/MCP access
  const target = diagramPath(id);
  const tmpPath = `${target}.tmp.${process.pid}.${crypto.randomBytes(3).toString('hex')}`;
  try {
    fs.writeFileSync(tmpPath, JSON.stringify(full, null, 2), 'utf8');
    try {
      fs.renameSync(tmpPath, target);
    } catch (renameErr) {
      if (renameErr && (renameErr.code === 'EPERM' || renameErr.code === 'EBUSY')) {
        fs.copyFileSync(tmpPath, target);
      } else {
        throw renameErr;
      }
    }
  } finally {
    try {
      if (fs.existsSync(tmpPath)) fs.unlinkSync(tmpPath);
    } catch {}
  }
  if (opts.updateLastActive !== false) lastActiveDiagramId = id;
  return full;
}

function loadDiagramRecord(id, opts = {}) {
  const explicit = typeof id === 'string' && id.trim().length > 0;
  const targetId = explicit ? safeId(id) : lastActiveDiagramId;
  if (targetId) {
    const rec = readExistingRecordSync(targetId);
    if (rec) {
      if (opts.updateLastActive !== false) lastActiveDiagramId = rec.diagramId;
      return rec;
    }
    // Strict lookup: if an explicit diagramId was requested and does not exist, NEVER return an unrelated diagram
    if (explicit) return null;
  }
  if (explicit) return null;

  const files = fs.readdirSync(DIAGRAMS_DIR)
    .filter(f => f.endsWith('.excaliflow.json'))
    .map(f => {
      const fp = path.join(DIAGRAMS_DIR, f);
      try {
        return { fp, mtime: fs.statSync(fp).mtimeMs };
      } catch {
        return null;
      }
    })
    .filter(Boolean)
    .sort((a, b) => b.mtime - a.mtime);

  for (const file of files) {
    try {
      const rec = JSON.parse(fs.readFileSync(file.fp, 'utf8'));
      if (rec && rec.diagramId) {
        if (opts.updateLastActive !== false) lastActiveDiagramId = rec.diagramId;
        return rec;
      }
    } catch {}
  }
  return null;
}

function listDiagramRecords() {
  const files = fs.readdirSync(DIAGRAMS_DIR).filter(f => f.endsWith('.excaliflow.json'));
  const items = [];
  for (const f of files) {
    try {
      const rec = JSON.parse(fs.readFileSync(path.join(DIAGRAMS_DIR, f), 'utf8'));
      const els = rec.diagram?.elements || [];
      items.push({
        diagramId: rec.diagramId,
        title: rec.title,
        revision: Number.isInteger(rec.revision) ? rec.revision : 1,
        updatedAt: rec.updatedAt,
        nodeCount: els.filter(e => e.type !== 'arrow' && e.type !== 'zone').length,
        edgeCount: els.filter(e => e.type === 'arrow').length
      });
    } catch {}
  }
  items.sort((a, b) => String(b.updatedAt || '').localeCompare(String(a.updatedAt || '')));
  return items;
}

function angleToSide(angle) {
  const deg = (angle * 180) / Math.PI;
  if (deg >= -45 && deg < 45) return 'right';
  if (deg >= 45 && deg < 135) return 'bottom';
  if (deg >= -135 && deg < -45) return 'top';
  return 'left';
}

function normalizeNodeText(rawText, fallback = 'Node', subtitle = '') {
  const base = String(rawText || '').trim();
  const sub = String(subtitle || '').trim();
  const combined = base && sub && !base.includes('\n') ? `${base}\n${sub}` : (base || fallback);
  const rawLines = combined
    .replace(/\r\n?/g, '\n')
    .split('\n')
    .map(l => l.trim())
    .filter(Boolean);
  if (rawLines.length === 0) return String(fallback || 'Node');
  if (rawLines.length === 1) {
    const single = rawLines[0].slice(0, 72);
    if (single.length <= 26) return single;
    const mid = Math.floor(single.length / 2);
    let bestIdx = -1;
    let bestDist = Infinity;
    for (let i = 0; i < single.length; i++) {
      if (single[i] === ' ') {
        const dist = Math.abs(i - mid);
        if (dist < bestDist) { bestDist = dist; bestIdx = i; }
      }
    }
    if (bestIdx > 4 && bestIdx < single.length - 4) {
      return `${single.slice(0, bestIdx).trim()}\n${single.slice(bestIdx + 1).trim()}`;
    }
    return single;
  }
  // Keep at most 3 concise lines so verbose essay-like prompts never overflow node boxes
  const capped = rawLines.slice(0, 3).map((line, idx) => {
    const maxLen = idx === 0 ? 32 : 38;
    return line.length > maxLen ? `${line.slice(0, maxLen - 1).trimEnd()}…` : line;
  });
  return capped.join('\n');
}

function visualCharWidth(str) {
  let w = 0;
  for (const ch of String(str || '')) {
    const cp = ch.codePointAt(0) || 0;
    // Count CJK ideographs, Hiragana/Katakana, Hangul, and emoji as wide (~1.75x Latin advance)
    if (
      (cp >= 0x1100 && cp <= 0x11ff) ||
      (cp >= 0x2e80 && cp <= 0xa4cf) ||
      (cp >= 0xac00 && cp <= 0xd7af) ||
      (cp >= 0xf900 && cp <= 0xfaff) ||
      (cp >= 0xfe10 && cp <= 0xfe6f) ||
      (cp >= 0xff00 && cp <= 0xff60) ||
      cp >= 0x1f300
    ) {
      w += 1.75;
    } else {
      w += 1.0;
    }
  }
  return w;
}

function estimateNodeSize(type, text) {
  const lines = String(text || 'Node').split('\n');
  const maxChars = Math.max(8, ...lines.map((l, idx) => Math.ceil(visualCharWidth(l) * (idx === 0 ? 1.0 : 0.84))));
  if (type === 'diamond') {
    const estW = Math.ceil(maxChars * 10.6 + 76);
    const estH = Math.ceil(lines.length * 25 + 62);
    return { width: Math.max(176, Math.min(286, estW)), height: Math.max(102, Math.min(156, estH)) };
  }
  if (type === 'ellipse') {
    const estW = Math.ceil(maxChars * 9.8 + 58);
    const estH = Math.ceil(lines.length * 22 + 38);
    return { width: Math.max(158, Math.min(276, estW)), height: Math.max(70, Math.min(126, estH)) };
  }
  const estW = Math.ceil(maxChars * 9.4 + 46);
  const estH = Math.ceil(lines.length * 22 + 34);
  const minW = type === 'sticky' ? 156 : 148;
  const minH = type === 'sticky' ? 96 : 68;
  return { width: Math.max(minW, Math.min(276, estW)), height: Math.max(minH, Math.min(168, estH)) };
}

function makeSeed(id) {
  let h = 2166136261;
  for (let i = 0; i < id.length; i++) {
    h ^= id.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return ((h >>> 0) % 900000) + 1;
}

function segmentHitsBox(p0, p1, box, pad = 12) {
  const minX = box.x - pad, maxX = box.x + box.width + pad;
  const minY = box.y - pad, maxY = box.y + box.height + pad;
  for (let s = 1; s < 14; s++) {
    const t = s / 14;
    const x = p0.x + (p1.x - p0.x) * t;
    const y = p0.y + (p1.y - p0.y) * t;
    if (x >= minX && x <= maxX && y >= minY && y <= maxY) return true;
  }
  return false;
}

function quadCurveHitsAnyBox(p0, p1, curveOffset, boxes, pad = 10) {
  const dx = p1.x - p0.x;
  const dy = p1.y - p0.y;
  const len = Math.hypot(dx, dy) || 1;
  const nx = -dy / len;
  const ny = dx / len;
  const cpx = (p0.x + p1.x) / 2 + nx * curveOffset;
  const cpy = (p0.y + p1.y) / 2 + ny * curveOffset;
  for (let s = 1; s < 24; s++) {
    const t = s / 24;
    const mt = 1 - t;
    const x = mt * mt * p0.x + 2 * mt * t * cpx + t * t * p1.x;
    const y = mt * mt * p0.y + 2 * mt * t * cpy + t * t * p1.y;
    for (const box of boxes) {
      if (x >= box.x - pad && x <= box.x + box.width + pad &&
          y >= box.y - pad && y <= box.y + box.height + pad) {
        return true;
      }
    }
  }
  return false;
}

function claimElementId(requestedId, usedIds, warnings, kind) {
  let id = requestedId;
  let suffix = 2;
  while (usedIds.has(id)) id = `${requestedId}_${suffix++}`;
  if (id !== requestedId) {
    warnings.push(`Deduplicated ${kind} id "${requestedId}" -> "${id}".`);
  }
  usedIds.add(id);
  return id;
}

function routeEdgeList(nodes, rawEdges, opts = {}) {
  const direction = opts.direction === 'TB' ? 'TB' : 'LR';
  const layerOf = opts.layerOf || null;
  const existingArrows = Array.isArray(opts.existingArrows) ? opts.existingArrows : [];
  const warnings = Array.isArray(opts.warnings) ? opts.warnings : [];
  const nodeMap = new Map(nodes.map(n => [n.id, n]));
  const usedIds = opts.usedIds || new Set([...nodes, ...existingArrows].map(e => e.id));

  // Track directed pairs (including existingArrows so patched parallel edges never stack on top of existing ones)
  const dirSet = new Set();
  const pairTotals = new Map();
  const pairSeen = new Map();
  for (const e of existingArrows) {
    const f = e.startBinding?.elementId;
    const t = e.endBinding?.elementId;
    if (f && t && f !== t) {
      const k = `${f}->${t}`;
      dirSet.add(k);
      pairTotals.set(k, (pairTotals.get(k) || 0) + 1);
      pairSeen.set(k, (pairSeen.get(k) || 0) + 1);
    }
  }
  for (const raw of rawEdges) {
    if (!raw) continue;
    const f = resolveNodeId(raw.from || raw.source, nodes);
    const t = resolveNodeId(raw.to || raw.target, nodes);
    if (!f || !t || f === t) continue;
    const key = `${f}->${t}`;
    dirSet.add(key);
    pairTotals.set(key, (pairTotals.get(key) || 0) + 1);
  }

  let outerLaneRight = 0;
  let outerLaneLeft = 0;
  let outerLaneBottom = 0;
  let outerLaneTop = 0;

  const clampOffset = (val, maxAbs = 320) => Math.max(-maxAbs, Math.min(maxAbs, Math.round(val)));

  const arrows = [];
  for (let i = 0; i < rawEdges.length; i++) {
    const raw = rawEdges[i];
    if (!raw) continue;
    const rawFrom = raw.from || raw.source;
    const rawTo = raw.to || raw.target;
    const resolvedFrom = resolveNodeId(rawFrom, nodes) || rawFrom;
    const resolvedTo = resolveNodeId(rawTo, nodes) || rawTo;
    const re = {
      ...raw,
      from: resolvedFrom,
      to: resolvedTo,
      curveType: normalizeCurveType(raw.curveType, 'curved'),
      strokeStyle: normalizeStrokeStyle(raw.strokeStyle, 'solid')
    };
    if (re.from === re.to) {
      warnings.push(`Skipped self-loop edge "${re.from} -> ${re.to}" (self-loops are not supported on bound connectors).`);
      continue;
    }
    const fromEl = nodeMap.get(re.from);
    const toEl = nodeMap.get(re.to);
    if (!fromEl || !toEl) {
      warnings.push(`Skipped edge "${re.from} -> ${re.to}": unknown node id (${!fromEl ? re.from : re.to}).`);
      continue;
    }

    const fc = { x: fromEl.x + (fromEl.width || 160) / 2, y: fromEl.y + (fromEl.height || 72) / 2 };
    const tc = { x: toEl.x + (toEl.width || 160) / 2, y: toEl.y + (toEl.height || 72) / 2 };
    const dx = tc.x - fc.x;
    const dy = tc.y - fc.y;
    const otherNodes = nodes.filter(n => n.id !== fromEl.id && n.id !== toEl.id);
    const hitsIntermediate = otherNodes.some(n => segmentHitsBox(fc, tc, n, 14));

    const hasLayers = Boolean(layerOf && layerOf.has(fromEl.id) && layerOf.has(toEl.id));
    const fromLayer = hasLayers ? layerOf.get(fromEl.id) : 0;
    const toLayer = hasLayers ? layerOf.get(toEl.id) : 0;
    const layerDiff = toLayer - fromLayer;

    const pairKey = `${fromEl.id}->${toEl.id}`;
    const revKey = `${toEl.id}->${fromEl.id}`;
    const isBidirectional = dirSet.has(revKey);
    const multiCount = pairTotals.get(pairKey) || 1;
    const multiIdx = pairSeen.get(pairKey) || 0;
    pairSeen.set(pairKey, multiIdx + 1);

    const isAdjacentForward = hasLayers && layerDiff === 1;
    const isAdjacentBidir = isBidirectional && (!hitsIntermediate || Math.abs(layerDiff) === 1) && (!hasLayers || Math.abs(layerDiff) <= 1);
    const isSameLayerAdjacent = hasLayers && layerDiff === 0 && !hitsIntermediate;
    const isTrueBackEdge = hasLayers && layerDiff < 0 && !isAdjacentBidir;
    const isSkipEdge = hasLayers && layerDiff >= 2;
    const needsOuterGutter = !isAdjacentForward && (isTrueBackEdge || isSkipEdge || hitsIntermediate) && typeof re.curveOffset !== 'number';

    const curveType = ['curved', 'elbow', 'straight'].includes(re.curveType) ? re.curveType : 'curved';
    let aOut, aIn, curveOffset = 0, lockSide = false;

    if (needsOuterGutter && curveType === 'curved') {
      lockSide = true;
      // Determine whether the chord runs primarily vertically (use left/right gutter) or horizontally (use top/bottom gutter)
      // Fixes same-row (TB) and same-column (LR) skip edges where chord normal would otherwise be orthogonal to the gutter
      const chordMostlyVertical = Math.abs(dy) >= Math.abs(dx) * 0.45;
      const useSideGutter = direction === 'TB' ? chordMostlyVertical : !chordMostlyVertical;

      if (useSideGutter) {
        const yMin = Math.min(fromEl.y, toEl.y) - 10;
        const yMax = Math.max(fromEl.y + fromEl.height, toEl.y + toEl.height) + 10;
        const spanNodes = nodes.filter(n => n.y + n.height >= yMin && n.y <= yMax);
        const maxRight = Math.max(...spanNodes.map(n => n.x + n.width), fromEl.x + fromEl.width, toEl.x + toEl.width);
        const minLeft = Math.min(...spanNodes.map(n => n.x), fromEl.x, toEl.x);
        const avgCenterX = (fc.x + tc.x) / 2;
        const midSpanX = (minLeft + maxRight) / 2;
        const useRight = isTrueBackEdge ? (outerLaneRight <= outerLaneLeft) : (avgCenterX >= midSpanX);

        if (useRight) {
          aOut = 0; aIn = 0;
          const p0 = { x: fromEl.x + fromEl.width + 5, y: fc.y };
          const p1 = { x: toEl.x + toEl.width + 5, y: tc.y };
          const segLen = Math.hypot(p1.x - p0.x, p1.y - p0.y) || 1;
          const nx = -(p1.y - p0.y) / segLen;
          const sign = nx >= 0 ? 1 : -1;
          const targetApexX = maxRight + 54 + outerLaneRight * 34;
          outerLaneRight += 1;
          const midX = (p0.x + p1.x) / 2;
          const rawOff = Math.abs(nx) > 0.25 ? (2 * (targetApexX - midX)) / nx : 140 * sign;
          curveOffset = clampOffset(rawOff, Math.max(220, segLen * 0.9));
          for (let step = 0; step < 6 && quadCurveHitsAnyBox(p0, p1, curveOffset, otherNodes, 10); step++) {
            curveOffset = clampOffset(curveOffset + sign * 36, Math.max(320, segLen * 1.1));
          }
        } else {
          aOut = Math.PI; aIn = Math.PI;
          const p0 = { x: fromEl.x - 5, y: fc.y };
          const p1 = { x: toEl.x - 5, y: tc.y };
          const segLen = Math.hypot(p1.x - p0.x, p1.y - p0.y) || 1;
          const nx = -(p1.y - p0.y) / segLen;
          const sign = nx >= 0 ? -1 : 1;
          const targetApexX = minLeft - 54 - outerLaneLeft * 34;
          outerLaneLeft += 1;
          const midX = (p0.x + p1.x) / 2;
          const rawOff = Math.abs(nx) > 0.25 ? (2 * (targetApexX - midX)) / nx : 140 * sign;
          curveOffset = clampOffset(rawOff, Math.max(220, segLen * 0.9));
          for (let step = 0; step < 6 && quadCurveHitsAnyBox(p0, p1, curveOffset, otherNodes, 10); step++) {
            curveOffset = clampOffset(curveOffset + sign * 36, Math.max(320, segLen * 1.1));
          }
        }
      } else {
        const xMin = Math.min(fromEl.x, toEl.x) - 10;
        const xMax = Math.max(fromEl.x + fromEl.width, toEl.x + toEl.width) + 10;
        const spanNodes = nodes.filter(n => n.x + n.width >= xMin && n.x <= xMax);
        const maxBottom = Math.max(...spanNodes.map(n => n.y + n.height), fromEl.y + fromEl.height, toEl.y + toEl.height);
        const minTop = Math.min(...spanNodes.map(n => n.y), fromEl.y, toEl.y);
        const useBottom = isTrueBackEdge ? (outerLaneBottom <= outerLaneTop) : ((fc.y + tc.y) / 2 >= (minTop + maxBottom) / 2);

        if (useBottom) {
          aOut = Math.PI / 2; aIn = Math.PI / 2;
          const p0 = { x: fc.x, y: fromEl.y + fromEl.height + 5 };
          const p1 = { x: tc.x, y: toEl.y + toEl.height + 5 };
          const segLen = Math.hypot(p1.x - p0.x, p1.y - p0.y) || 1;
          const ny = (p1.x - p0.x) / segLen;
          const sign = ny >= 0 ? 1 : -1;
          const targetApexY = maxBottom + 54 + outerLaneBottom * 34;
          outerLaneBottom += 1;
          const midY = (p0.y + p1.y) / 2;
          const rawOff = Math.abs(ny) > 0.25 ? (2 * (targetApexY - midY)) / ny : 140 * sign;
          curveOffset = clampOffset(rawOff, Math.max(220, segLen * 0.9));
          for (let step = 0; step < 6 && quadCurveHitsAnyBox(p0, p1, curveOffset, otherNodes, 10); step++) {
            curveOffset = clampOffset(curveOffset + sign * 36, Math.max(320, segLen * 1.1));
          }
        } else {
          aOut = -Math.PI / 2; aIn = -Math.PI / 2;
          const p0 = { x: fc.x, y: fromEl.y - 5 };
          const p1 = { x: tc.x, y: toEl.y - 5 };
          const segLen = Math.hypot(p1.x - p0.x, p1.y - p0.y) || 1;
          const ny = (p1.x - p0.x) / segLen;
          const sign = ny >= 0 ? -1 : 1;
          const targetApexY = minTop - 54 - outerLaneTop * 34;
          outerLaneTop += 1;
          const midY = (p0.y + p1.y) / 2;
          const rawOff = Math.abs(ny) > 0.25 ? (2 * (targetApexY - midY)) / ny : 140 * sign;
          curveOffset = clampOffset(rawOff, Math.max(220, segLen * 0.9));
          for (let step = 0; step < 6 && quadCurveHitsAnyBox(p0, p1, curveOffset, otherNodes, 10); step++) {
            curveOffset = clampOffset(curveOffset + sign * 36, Math.max(320, segLen * 1.1));
          }
        }
      }
    } else {
      if (isSameLayerAdjacent) {
        if (direction === 'TB') {
          aOut = dx >= 0 ? 0 : Math.PI;
          aIn = dx >= 0 ? Math.PI : 0;
        } else {
          aOut = dy >= 0 ? Math.PI / 2 : -Math.PI / 2;
          aIn = dy >= 0 ? -Math.PI / 2 : Math.PI / 2;
        }
      } else if (direction === 'TB' && Math.abs(dy) >= 20) {
        aOut = dy >= 0 ? Math.PI / 2 : -Math.PI / 2;
        aIn = dy >= 0 ? -Math.PI / 2 : Math.PI / 2;
      } else if (direction === 'LR' && Math.abs(dx) >= 20) {
        aOut = dx >= 0 ? 0 : Math.PI;
        aIn = dx >= 0 ? Math.PI : 0;
      } else {
        aOut = Math.atan2(dy, dx);
        aIn = Math.atan2(-dy, -dx);
      }

      if (typeof re.curveOffset === 'number') {
        curveOffset = re.curveOffset;
      } else if (isAdjacentBidir) {
        curveOffset = 30;
      } else if (multiCount > 1) {
        // Ensure >= 30px separation for 2+ parallel edges so they never collapse into the cubic branch
        const centered = multiIdx - (multiCount - 1) / 2;
        curveOffset = Math.round(centered * 56);
        if (Math.abs(curveOffset) < 28 && centered !== 0) curveOffset = Math.sign(centered) * 30;
      } else {
        curveOffset = 0;
      }
    }

    const id = claimElementId(String(re.id || `edge_${fromEl.id}_${toEl.id}_${i + 1}`), usedIds, warnings, 'edge');
    const strokeStyle = VALID_STROKE_STYLES.has(re.strokeStyle) ? re.strokeStyle : 'solid';
    arrows.push({
      id,
      type: 'arrow',
      x: fc.x,
      y: fc.y,
      x2: tc.x,
      y2: tc.y,
      text: '',
      label: typeof re.label === 'string' ? re.label.trim().slice(0, 60) : '',
      strokeColor: normalizeColor(re.color, fromEl.strokeColor),
      strokeWidth: Number(re.strokeWidth) || 2.0,
      strokeStyle,
      roughness: 0.42,
      curveType,
      curveOffset,
      flowEnabled: re.flowEnabled !== false,
      startBinding: { elementId: fromEl.id, focusAngle: aOut, side: angleToSide(aOut), gap: 5, ...(lockSide ? { lockSide: true } : {}) },
      endBinding: { elementId: toEl.id, focusAngle: aIn, side: angleToSide(aIn), gap: 5, ...(lockSide ? { lockSide: true } : {}) },
      seed: makeSeed(id),
      versionNonce: 1
    });
  }
  return arrows;
}

function buildElementsFromSpec(rawNodes = [], rawEdges = [], opts = {}) {
  const explicitDirection = opts.direction === 'TB' || opts.direction === 'LR' ? opts.direction : null;
  let direction = explicitDirection || 'LR';
  const rawZones = Array.isArray(opts.zones) ? opts.zones : [];
  const warnings = Array.isArray(opts.warnings) ? opts.warnings : [];
  const nodes = [];
  const nodeMap = new Map();
  const usedIds = new Set();
  const palette = ['#0070f3', '#7928ca', '#10b981', '#06b6d4', '#f59e0b', '#ef4444'];

  for (let i = 0; i < rawNodes.length; i++) {
    const rn = rawNodes[i];
    const id = claimElementId(String(rn.id || `n_${i + 1}`), usedIds, warnings, 'node');
    const type = normalizeNodeType(rn.type, 'rectangle');
    const text = normalizeNodeText(rn.text || rn.label || rn.title, id, rn.subtitle);
    const strokeColor = normalizeColor(rn.color, palette[i % palette.length]);
    const est = estimateNodeSize(type, text);
    const fillStyle = normalizeFillStyle(rn.fillStyle, 'solid');
    const w = typeof rn.width === 'number' && rn.width > 0 ? Math.max(40, rn.width) : est.width;
    const h = typeof rn.height === 'number' && rn.height > 0 ? Math.max(30, rn.height) : est.height;
    const node = {
      id,
      type,
      x: typeof rn.x === 'number' && Number.isFinite(rn.x) ? rn.x : null,
      y: typeof rn.y === 'number' && Number.isFinite(rn.y) ? rn.y : null,
      width: w,
      height: h,
      text,
      strokeColor,
      fillStyle,
      fontFamily: rn.fontFamily || 'hand',
      fontSize: Number(rn.fontSize) || 16,
      roughness: rn.roughness !== undefined ? Number(rn.roughness) : 0.42,
      strokeWidth: Number(rn.strokeWidth) || 2.0,
      strokeStyle: normalizeStrokeStyle(rn.strokeStyle, 'solid'),
      seed: makeSeed(id),
      versionNonce: 1,
      flowEnabled: true
    };
    nodes.push(node);
    nodeMap.set(id, node);
  }

  // Automatic cycle-safe DAG longest-path + 2-pass barycenter layout (LR or TB)
  const needsLayout = nodes.some(n => n.x === null || n.y === null);
  let computedLayerOf = null;
  if (needsLayout && nodes.length > 0) {
    // If mixed explicit + unpositioned nodes were passed, run full auto-layout on unpositioned nodes cleanly
    const allHaveManual = nodes.every(n => n.x !== null && n.y !== null);
    if (!allHaveManual) {
      // Clear partial manual coords if any collision risk exists so auto-layout guarantees 0 overlaps
      const hasMixed = nodes.some(n => n.x !== null) && nodes.some(n => n.x === null);
      if (hasMixed) {
        for (const n of nodes) { n.x = null; n.y = null; }
      }
    }

    const out = new Map(nodes.map(n => [n.id, []]));
    const inc = new Map(nodes.map(n => [n.id, []]));
    const inDeg = new Map(nodes.map(n => [n.id, 0]));
    for (const raw of rawEdges) {
      if (!raw) continue;
      const fromId = resolveNodeId(raw.from || raw.source, nodes);
      const toId = resolveNodeId(raw.to || raw.target, nodes);
      if (fromId && toId && fromId !== toId) {
        out.get(fromId).push(toId);
        inc.get(toId).push(fromId);
        inDeg.set(toId, (inDeg.get(toId) || 0) + 1);
      }
    }

    const connectedNodes = nodes.filter(n => (inDeg.get(n.id) || 0) > 0 || (out.get(n.id)?.length || 0) > 0);
    const isolatedNodes = connectedNodes.length > 0
      ? nodes.filter(n => (inDeg.get(n.id) || 0) === 0 && (out.get(n.id)?.length || 0) === 0)
      : [];

    if (connectedNodes.length === 0) {
      // Edge-less diagram: arrange in a clean balanced 2D grid instead of a 1D strip
      const cols = Math.max(1, Math.min(4, Math.ceil(Math.sqrt(nodes.length))));
      const colGap = 44;
      const rowGap = 40;
      const layerOf = new Map();
      let curY = 72;
      for (let r = 0; r < Math.ceil(nodes.length / cols); r++) {
        const rowNodes = nodes.slice(r * cols, (r + 1) * cols);
        const rowH = Math.max(...rowNodes.map(n => n.height));
        const rowW = rowNodes.reduce((s, n) => s + n.width, 0) + colGap * Math.max(0, rowNodes.length - 1);
        let curX = Math.round(480 - rowW / 2);
        for (const n of rowNodes) {
          n.x = Math.round(curX);
          n.y = Math.round(curY + (rowH - n.height) / 2);
          curX += n.width + colGap;
          layerOf.set(n.id, r);
        }
        curY += rowH + rowGap;
      }
      computedLayerOf = layerOf;
    } else {
      const mainNodes = connectedNodes;
      const backEdges = new Set();
      const visitState = new Map();
      const dfsMarkCycles = (u) => {
        visitState.set(u, 1);
        for (const v of out.get(u)) {
          const st = visitState.get(v) || 0;
          if (st === 1) backEdges.add(`${u}->${v}`);
          else if (st === 0) dfsMarkCycles(v);
        }
        visitState.set(u, 2);
      };
      for (const n of mainNodes) {
        if ((inDeg.get(n.id) || 0) === 0 && !visitState.get(n.id)) dfsMarkCycles(n.id);
      }
      for (const n of mainNodes) {
        if (!visitState.get(n.id)) dfsMarkCycles(n.id);
      }

      const layerOf = new Map(mainNodes.map(n => [n.id, 0]));
      for (let pass = 0; pass < mainNodes.length; pass++) {
        let changed = false;
        for (const n of mainNodes) {
          const lu = layerOf.get(n.id);
          for (const v of out.get(n.id)) {
            if (backEdges.has(`${n.id}->${v}`)) continue;
            if (lu + 1 > (layerOf.get(v) ?? 0)) {
              layerOf.set(v, lu + 1);
              changed = true;
            }
          }
        }
        if (!changed) break;
      }

      let maxD = 0;
      for (const d of layerOf.values()) if (d > maxD) maxD = d;
      const layers = Array.from({ length: maxD + 1 }, () => []);
      for (const n of mainNodes) layers[layerOf.get(n.id)].push(n);

      const getIdxMap = () => {
        const m = new Map();
        for (const col of layers) col.forEach((n, idx) => m.set(n.id, idx));
        return m;
      };
      for (let sweep = 0; sweep < 2; sweep++) {
        let idxMap = getIdxMap();
        for (let l = 1; l < layers.length; l++) {
          layers[l].sort((a, b) => {
            const pa = inc.get(a.id).filter(p => layerOf.get(p) === l - 1);
            const pb = inc.get(b.id).filter(p => layerOf.get(p) === l - 1);
            const ba = pa.length ? pa.reduce((s, p) => s + (idxMap.get(p) ?? 0), 0) / pa.length : (idxMap.get(a.id) ?? 0);
            const bb = pb.length ? pb.reduce((s, p) => s + (idxMap.get(p) ?? 0), 0) / pb.length : (idxMap.get(b.id) ?? 0);
            return ba - bb;
          });
        }
        idxMap = getIdxMap();
        for (let l = layers.length - 2; l >= 0; l--) {
          layers[l].sort((a, b) => {
            const ca = out.get(a.id).filter(c => layerOf.get(c) === l + 1);
            const cb = out.get(b.id).filter(c => layerOf.get(c) === l + 1);
            const ba = ca.length ? ca.reduce((s, c) => s + (idxMap.get(c) ?? 0), 0) / ca.length : (idxMap.get(a.id) ?? 0);
            const bb = cb.length ? cb.reduce((s, c) => s + (idxMap.get(c) ?? 0), 0) / cb.length : (idxMap.get(b.id) ?? 0);
            return ba - bb;
          });
        }
      }

      const hasZones = rawZones.length > 0;
      const nonEmpty = layers.filter(col => col.length > 0);
      // Intra-layer gaps exceed zone padding (2*padX=56, padTop+padBottom=48) so adjacent same-layer zones never collide
      const lrColGap = hasZones ? 74 : 58;
      const lrRowGap = hasZones ? 58 : 32;
      const tbRowGap = hasZones ? 70 : 54;
      const tbColGap = hasZones ? 68 : 40;
      const estLrW = nonEmpty.reduce((s, col) => s + Math.max(...col.map(n => n.width)), 0) + lrColGap * Math.max(0, nonEmpty.length - 1);
      const estLrH = Math.max(120, ...nonEmpty.map(col => col.reduce((s, n) => s + n.height, 0) + lrRowGap * Math.max(0, col.length - 1)));
      const estTbW = Math.max(200, ...nonEmpty.map(row => row.reduce((s, n) => s + n.width, 0) + tbColGap * Math.max(0, row.length - 1)));
      const estTbH = nonEmpty.reduce((s, row) => s + Math.max(...row.map(n => n.height)), 0) + tbRowGap * Math.max(0, nonEmpty.length - 1);
      const lrZoomEst = Math.min(700 / Math.max(1, estLrW), 480 / Math.max(1, estLrH));
      const tbZoomEst = Math.min(700 / Math.max(1, estTbW), 580 / Math.max(1, estTbH));
      if (direction === 'LR' && (estLrW > 920 || (!explicitDirection && nonEmpty.length >= 4)) && tbZoomEst > lrZoomEst * 1.12) {
        direction = 'TB';
        if (explicitDirection === 'LR') warnings.push('Auto-switched layout from LR to TB for readable framing.');
      } else if (direction === 'TB' && estTbW > 920 && lrZoomEst > tbZoomEst * 1.12) {
        direction = 'LR';
        if (explicitDirection === 'TB') warnings.push('Auto-switched layout from TB to LR for readable framing.');
      }

      if (direction === 'TB') {
        let curY = 72;
        for (const row of nonEmpty) {
          const rowH = Math.max(...row.map(n => n.height));
          const rowW = row.reduce((s, n) => s + n.width, 0) + tbColGap * Math.max(0, row.length - 1);
          let curX = Math.round(480 - rowW / 2);
          for (const n of row) {
            if (n.x === null) n.x = Math.round(curX);
            if (n.y === null) n.y = Math.round(curY + (rowH - n.height) / 2);
            curX += n.width + tbColGap;
          }
          curY += rowH + tbRowGap;
        }
      } else {
        let curX = 72;
        for (const col of nonEmpty) {
          const colW = Math.max(...col.map(n => n.width));
          const colH = col.reduce((s, n) => s + n.height, 0) + lrRowGap * Math.max(0, col.length - 1);
          let curY = Math.round(300 - colH / 2);
          for (const n of col) {
            if (n.x === null) n.x = Math.round(curX + (colW - n.width) / 2);
            if (n.y === null) n.y = Math.round(curY);
            curY += n.height + lrRowGap;
          }
          curX += colW + lrColGap;
        }
      }

      // Place isolated sticky/callout nodes cleanly in wrapped rows of up to 3 below the main diagram
      if (isolatedNodes.length > 0) {
        let minX = Infinity, maxX = -Infinity, maxY = -Infinity;
        for (const n of mainNodes) {
          minX = Math.min(minX, n.x);
          maxX = Math.max(maxX, n.x + n.width);
          maxY = Math.max(maxY, n.y + n.height);
        }
        const gapX = 36, gapY = 32;
        const perRow = 3;
        let rowY = Math.round(maxY + 56);
        for (let r = 0; r < Math.ceil(isolatedNodes.length / perRow); r++) {
          const rowItems = isolatedNodes.slice(r * perRow, (r + 1) * perRow);
          const stripW = rowItems.reduce((s, n) => s + n.width, 0) + gapX * Math.max(0, rowItems.length - 1);
          const rowH = Math.max(...rowItems.map(n => n.height));
          let cx = Math.round(((minX + maxX) / 2) - stripW / 2);
          for (const iso of rowItems) {
            if (iso.x === null) iso.x = cx;
            if (iso.y === null) iso.y = rowY;
            cx += iso.width + gapX;
            layerOf.set(iso.id, maxD + 2 + r);
          }
          rowY += rowH + gapY;
        }
      }
      computedLayerOf = layerOf;
    }
  }

  // Build validated, non-overlapping semantic zone backdrops (persisting memberIds for patch refit/pruning)
  const boxesOverlap = (a, b, pad = 2) =>
    a.x - pad < b.x + b.width &&
    a.x + a.width + pad > b.x &&
    a.y - pad < b.y + b.height &&
    a.y + a.height + pad > b.y;

  const zones = [];
  for (let i = 0; i < rawZones.length; i++) {
    const rz = rawZones[i];
    if (!rz || !Array.isArray(rz.nodeIds) || rz.nodeIds.length === 0) continue;
    const zLabel = rz.label || rz.title || rz.text || `Layer ${i + 1}`;
    const members = [];
    const seenMembers = new Set();
    for (const rawId of rz.nodeIds) {
      const resolved = resolveNodeId(rawId, nodes);
      if (resolved && !seenMembers.has(resolved) && nodeMap.has(resolved)) {
        seenMembers.add(resolved);
        members.push(nodeMap.get(resolved));
      }
    }
    if (members.length === 0) {
      warnings.push(`Skipped zone "${zLabel}": none of nodeIds exist.`);
      continue;
    }

    const sortedMembers = [...members].sort((a, b) => (computedLayerOf?.get(a.id) ?? 0) - (computedLayerOf?.get(b.id) ?? 0));
    const clusters = [];
    for (const m of sortedMembers) {
      const mLayer = computedLayerOf?.get(m.id) ?? 0;
      const prev = clusters[clusters.length - 1];
      if (!prev || Math.abs(mLayer - prev.maxLayer) > 1) {
        clusters.push({ nodes: [m], maxLayer: mLayer });
      } else {
        prev.nodes.push(m);
        prev.maxLayer = Math.max(prev.maxLayer, mLayer);
      }
    }
    const validClusters = clusters.length === 1 ? clusters : clusters.filter(c => c.nodes.length >= 2);
    if (validClusters.length === 0) {
      warnings.push(`Skipped zone "${rz.label || rz.id || i + 1}": member nodes span non-adjacent layers across the diagram.`);
      continue;
    }
    for (let ci = 0; ci < validClusters.length; ci++) {
      const clusterNodes = validClusters[ci].nodes;
      const memberIds = clusterNodes.map(m => m.id);
      const memberSet = new Set(memberIds);
      let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
      for (const m of clusterNodes) {
        minX = Math.min(minX, m.x);
        minY = Math.min(minY, m.y);
        maxX = Math.max(maxX, m.x + m.width);
        maxY = Math.max(maxY, m.y + m.height);
      }
      const padX = 28;
      const padTop = 30;
      const padBottom = 18;
      const candBox = {
        x: Math.round(minX - padX),
        y: Math.round(minY - padTop),
        width: Math.round((maxX - minX) + padX * 2),
        height: Math.round((maxY - minY) + padTop + padBottom)
      };
      const swallowsNonMember = nodes.some(n => !memberSet.has(n.id) && boxesOverlap(candBox, n, -4));
      const overlapsZone = zones.some(z => boxesOverlap(candBox, z, 2));
      if (swallowsNonMember || overlapsZone) {
        warnings.push(`Skipped zone "${rz.label || rz.id || i + 1}": bounding box would overlap ${swallowsNonMember ? 'non-member nodes' : 'another zone'}.`);
        continue;
      }

      const color = normalizeColor(rz.color, clusterNodes[0].strokeColor);
      const zid = claimElementId(String(rz.id || `zone_${i + 1}`) + (ci > 0 ? `_${ci + 1}` : ''), usedIds, warnings, 'zone');
      zones.push({
        id: zid,
        type: 'zone',
        memberIds,
        x: candBox.x,
        y: candBox.y,
        width: candBox.width,
        height: candBox.height,
        text: String(rz.label || rz.text || 'Layer').slice(0, 48),
        strokeColor: color,
        fillStyle: 'solid',
        strokeWidth: 1.5,
        strokeStyle: 'dashed',
        roughness: 0,
        seed: makeSeed(zid),
        versionNonce: 1,
        flowEnabled: false
      });
    }
  }

  const arrows = routeEdgeList(nodes, rawEdges, { direction, layerOf: computedLayerOf, usedIds, warnings });
  return [...zones, ...nodes, ...arrows];
}

// Sequence diagram: participants in a row with dashed lifelines, messages top to bottom in order.
// A message to itself draws a loop to the right; `reply: true` makes it dashed.
function buildSequenceElements(rawParticipants = [], rawMessages = [], opts = {}) {
  const warnings = Array.isArray(opts.warnings) ? opts.warnings : [];
  const palette = ['#0070f3', '#7928ca', '#10b981', '#06b6d4', '#f59e0b', '#ef4444'];
  const labelPx = text => Math.max(...String(text || '').split('\n').map(l => visualCharWidth(l))) * 7.8 + 28;
  const parts = [];
  const byId = new Map();
  rawParticipants.forEach((rp, i) => {
    if (!rp || typeof rp !== 'object') return;
    let id = String(rp.id || `p_${i + 1}`);
    if (byId.has(id)) {
      let n = 2;
      while (byId.has(`${id}_${n}`)) n++;
      warnings.push(`Deduplicated duplicate participant id "${id}" -> "${id}_${n}".`);
      id = `${id}_${n}`;
    }
    const rawType = normalizeNodeType(rp.type, 'rectangle');
    const type = rawType === 'ellipse' ? 'ellipse' : 'rectangle';
    const text = normalizeNodeText(rp.text || rp.label || rp.title, id, rp.subtitle);
    const est = estimateNodeSize(type, text);
    const p = { id, type, text, strokeColor: normalizeColor(rp.color, palette[i % palette.length]), width: est.width, height: est.height };
    parts.push(p);
    byId.set(id, p);
  });
  if (parts.length === 0) return [];

  const index = new Map(parts.map((p, i) => [p.id, i]));
  const messages = [];
  (Array.isArray(rawMessages) ? rawMessages : []).forEach((rm, i) => {
    if (!rm || typeof rm !== 'object') return;
    const from = resolveNodeId(rm.from || rm.source, parts) || rm.from || rm.source;
    const to = resolveNodeId(rm.to || rm.target, parts) || rm.to || rm.target;
    if (!index.has(from) || !index.has(to)) {
      warnings.push(`Skipped message ${i + 1} "${from} -> ${to}": unknown participant (${!index.has(from) ? from : to}).`);
      return;
    }
    const label = typeof rm.label === 'string' ? rm.label.trim().slice(0, 60) : (typeof rm.text === 'string' ? rm.text.trim().slice(0, 60) : '');
    const strokeStyle = rm.reply === true ? 'dashed' : normalizeStrokeStyle(rm.strokeStyle, 'solid');
    messages.push({ a: index.get(from), b: index.get(to), label, strokeStyle, color: rm.color });
  });

  // Column gaps: room for both headers, and for every message label between its two lifelines.
  const gaps = parts.slice(1).map((p, i) => parts[i].width / 2 + p.width / 2 + 56);
  for (const m of messages) {
    if (m.a === m.b) {
      if (m.a < gaps.length && m.label) gaps[m.a] = Math.max(gaps[m.a], 78 + labelPx(m.label) / 2 + 24);
      continue;
    }
    const lo = Math.min(m.a, m.b), hi = Math.max(m.a, m.b);
    const need = (m.label ? labelPx(m.label) : 0) + 56;
    for (let k = lo; k < hi; k++) gaps[k] = Math.max(gaps[k], need / (hi - lo));
  }
  const centers = [parts[0].width / 2];
  gaps.forEach((g, k) => centers.push(centers[k] + g));
  const headerH = Math.max(...parts.map(p => p.height));

  const nodes = parts.map((p, i) => ({
    id: p.id, type: p.type,
    x: Math.round(centers[i] - p.width / 2), y: 0, width: p.width, height: headerH,
    text: p.text, strokeColor: p.strokeColor, fillStyle: 'solid', fontFamily: 'hand', fontSize: 16,
    roughness: 0.42, strokeWidth: 2.0, strokeStyle: 'solid', seed: makeSeed(p.id), versionNonce: 1, flowEnabled: true
  }));

  const arrowBase = (id, color) => ({
    id, type: 'arrow', text: '', strokeColor: color, roughness: 0.42, curveType: 'straight', curveOffset: 0,
    startBinding: null, endBinding: null, seed: makeSeed(id), versionNonce: 1
  });
  const msgEls = [];
  let y = headerH + 56;
  messages.forEach((m, i) => {
    const color = normalizeColor(m.color, parts[m.a].strokeColor);
    const lines = m.label ? m.label.split('\n').length : 1;
    const el = { ...arrowBase(`msg_${i + 1}`, color), label: m.label, strokeStyle: m.strokeStyle, strokeWidth: 2.0, flowEnabled: true };
    if (m.a === m.b) {
      // Loop out to the right and back onto the same lifeline.
      Object.assign(el, { x: centers[m.a], y, x2: centers[m.a], y2: y + 44, curveType: 'curved', curveOffset: -156 });
      y += 44 + 52 + (lines - 1) * 18;
    } else {
      Object.assign(el, { x: centers[m.a], y, x2: centers[m.b], y2: y });
      y += 56 + (lines - 1) * 18;
    }
    msgEls.push(el);
  });
  const lifelines = parts.map((p, i) => ({
    ...arrowBase(`life_${p.id}`, p.strokeColor),
    x: centers[i], y: headerH + 6, x2: centers[i], y2: Math.max(y, headerH + 120),
    label: '', endArrowhead: null, strokeStyle: 'dashed', strokeWidth: 1.4, flowEnabled: false
  }));
  return [...nodes, ...lifelines, ...msgEls];
}

// Black and white for documents: one ink color for every shape, line, zone and label.
// Shapes keep their meaning (ellipses, diamonds, dashed replies), and fills stay a light gray tint.
const MONO_INK = '#171717';
function applyPalette(elements, palette) {
  if (String(palette || '').toLowerCase() !== 'mono') return elements;
  return elements.map(el => ({ ...el, strokeColor: MONO_INK }));
}

function buildDiagramElements(args, warnings) {
  const participants = Array.isArray(args.participants) ? args.participants : [];
  const rawNodes = Array.isArray(args.nodes) ? args.nodes : [];
  let elements = [];
  if (participants.length > 0) {
    if (rawNodes.length > 0) warnings.push('Drew a sequence diagram from participants/messages; nodes/edges were ignored.');
    elements = buildSequenceElements(participants, args.messages || [], { warnings });
  } else if (rawNodes.length > 0) {
    elements = buildElementsFromSpec(rawNodes, args.edges || [], {
      direction: normalizeDirection(args.direction),
      zones: args.zones || [],
      warnings
    });
  }
  return applyPalette(elements, args.palette);
}

function getDefaultStarterRecord() {
  return saveDiagramRecord({
    diagramId: 'canvas_1',
    title: 'ExcaliFlow',
    diagram: { elements: [], flowMode: 'comets', flowSpeed: 1.0, flowEnabled: true }
  });
}

function summarizeRecord(rec, warnings = []) {
  const els = rec.diagram?.elements || [];
  const nodes = els.filter(e => e.type !== 'arrow' && e.type !== 'zone');
  const arrows = els.filter(e => e.type === 'arrow');
  const zones = els.filter(e => e.type === 'zone');
  const lines = [
    `ExcaliFlow diagram "${rec.title}" (id: ${rec.diagramId}, rev: ${rec.revision || 1}) — ${nodes.length} nodes, ${arrows.length} connectors${zones.length ? `, ${zones.length} zones` : ''}.`
  ];
  if (nodes.length > 0) {
    lines.push(`Nodes: ${nodes.map(n => `${n.id} ("${String(n.text || '').replace(/\n/g, ' / ')}")`).join(', ')}`);
  }
  if (arrows.length > 0) {
    lines.push(`Edges: ${arrows.map(a => `${a.id} (${a.startBinding?.elementId || '?'}->${a.endBinding?.elementId || '?'})`).join(', ')}`);
  }
  if (zones.length > 0) {
    lines.push(`Zones: ${zones.map(z => `${z.id} ("${z.text}")`).join(', ')}`);
  }
  if (warnings.length > 0) {
    lines.push(`Notes: ${warnings.join(' ')}`);
  }
  return lines.join('\n');
}

function buildStructuredDiagramPayload(rec, extra = {}) {
  const base = {
    diagramId: rec.diagramId,
    title: rec.title,
    revision: rec.revision || 1,
    explicitSurface: Boolean(extra.explicitSurface ?? rec.diagram?.userCustomSurface),
    openUrl: getOpenUrl(rec.diagramId),
    ...extra
  };
  const withDiag = { ...base, diagram: rec.diagram };
  // Stay safely under Antigravity's 1 MiB CallToolResult trajectory cap
  if (Buffer.byteLength(JSON.stringify(withDiag), 'utf8') > MAX_INLINE_RESULT_BYTES) {
    return { ...base, loadFromServer: true };
  }
  return withDiag;
}

// Localhost-only (127.0.0.1) HTTP Bridge so "Open in ExcaliFlow" launches standalone ExcaliFlow with live sync
let bridgePort = null;
let bridgeServer = null;

function startLocalBridge() {
  return new Promise((resolve) => {
    const requestedPort = Number(process.env.EXCALIFLOW_BRIDGE_PORT) || 0;
    const createSrv = () => http.createServer((req, res) => {
      // Protect localhost bridge against DNS rebinding and cross-origin writes
      const hostHeader = String(req.headers.host || '').toLowerCase();
      const allowedHosts = new Set([`127.0.0.1:${bridgePort}`, `localhost:${bridgePort}`]);
      if (bridgePort && (!hostHeader || !allowedHosts.has(hostHeader))) {
        res.writeHead(403, { 'Content-Type': 'text/plain' });
        res.end('403 Forbidden (invalid Host)');
        return;
      }
      if (req.method === 'PUT' && req.headers.origin) {
        const origin = String(req.headers.origin).toLowerCase();
        const allowedOrigins = new Set([`http://127.0.0.1:${bridgePort}`, `http://localhost:${bridgePort}`]);
        if (!allowedOrigins.has(origin)) {
          res.writeHead(403, { 'Content-Type': 'application/json' });
          res.end(JSON.stringify({ error: 'Forbidden origin' }));
          return;
        }
      }

      const urlPath = (req.url || '/').split('?')[0];

      if (urlPath === '/' || urlPath === '/index.html') {
        if (req.method !== 'GET' && req.method !== 'HEAD') {
          res.writeHead(405, { 'Content-Type': 'text/plain' });
          res.end('405 Method Not Allowed');
          return;
        }
        try {
          const html = fs.readFileSync(STANDALONE_HTML_PATH);
          res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-cache' });
          res.end(req.method === 'HEAD' ? undefined : html);
        } catch {
          res.writeHead(500, { 'Content-Type': 'text/plain' });
          res.end('Standalone index.html missing');
        }
        return;
      }

      const diagMatch = urlPath.match(/^\/api\/diagram\/([a-zA-Z0-9_-]+)$/);
      if (diagMatch) {
        const id = diagMatch[1];
        if (req.method === 'GET') {
          const rec = loadDiagramRecord(id, { updateLastActive: false });
          if (!rec) {
            res.writeHead(404, { 'Content-Type': 'application/json' });
            res.end(JSON.stringify({ error: 'Diagram not found' }));
            return;
          }
          res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' });
          res.end(JSON.stringify(rec));
          return;
        }
        if (req.method === 'PUT') {
          let total = 0;
          let tooLarge = false;
          const chunks = [];
          req.on('error', () => {});
          req.on('data', c => {
            if (tooLarge) return;
            total += c.length;
            if (total > 1024 * 1024) {
              tooLarge = true;
              res.writeHead(413, { 'Content-Type': 'application/json' });
              res.end(JSON.stringify({ error: 'Payload Too Large (max 1 MiB)' }));
              return;
            }
            chunks.push(c);
          });
          req.on('end', () => {
            if (tooLarge) return;
            let body;
            try {
              body = JSON.parse(Buffer.concat(chunks).toString('utf8'));
            } catch {
              res.writeHead(400, { 'Content-Type': 'application/json' });
              res.end(JSON.stringify({ error: 'Invalid JSON' }));
              return;
            }
            try {
              const expectedRevision = typeof body?.expectedRevision === 'number' ? body.expectedRevision : undefined;
              const saved = saveDiagramRecord(
                { diagramId: id, title: body?.title, diagram: body?.diagram },
                { expectedRevision }
              );
              if (saved.staleRejected) {
                res.writeHead(409, { 'Content-Type': 'application/json; charset=utf-8' });
                res.end(JSON.stringify({
                  staleRejected: true,
                  diagramId: saved.diagramId,
                  title: saved.title,
                  revision: saved.revision,
                  updatedAt: saved.updatedAt,
                  diagram: saved.diagram
                }));
                return;
              }
              res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8' });
              res.end(JSON.stringify({ ok: true, diagramId: saved.diagramId, revision: saved.revision, updatedAt: saved.updatedAt }));
            } catch {
              res.writeHead(500, { 'Content-Type': 'application/json' });
              res.end(JSON.stringify({ error: 'Failed to persist diagram' }));
            }
          });
          return;
        }
      }

      if (urlPath === '/api/ai-status' && req.method === 'GET') {
        res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8' });
        res.end(JSON.stringify({ available: false, provider: null, model: null }));
        return;
      }

      res.writeHead(404, { 'Content-Type': 'text/plain' });
      res.end('Not Found');
    });

    const tryListen = (port, allowFallback) => {
      const srv = createSrv();
      srv.on('error', (err) => {
        if (allowFallback && err?.code === 'EADDRINUSE' && port !== 0) {
          tryListen(0, false);
          return;
        }
        bridgePort = null;
        resolve(null);
      });
      srv.listen(port, '127.0.0.1', () => {
        const addr = srv.address();
        bridgePort = typeof addr === 'object' && addr ? addr.port : null;
        bridgeServer = srv;
        srv.unref();
        resolve(bridgePort);
      });
    };

    tryListen(requestedPort, true);
  });
}

function getOpenUrl(diagramId) {
  if (!bridgePort) return null;
  return `http://127.0.0.1:${bridgePort}/?diagram=${encodeURIComponent(safeId(diagramId))}`;
}

function readAppHtml() {
  const target = process.env.EXCALIFLOW_APP_HTML
    ? path.resolve(process.env.EXCALIFLOW_APP_HTML)
    : DEFAULT_APP_HTML_PATH;
  if (!fs.existsSync(target)) {
    throw new Error(`ExcaliFlow MCP App bundle not found at ${target}. Run "npm run build" in mcp-app/ first.`);
  }
  return fs.readFileSync(target, 'utf8');
}

const NodeInputSchema = z.object({
  id: z.string().min(1).describe('Unique short identifier used by edges and zones'),
  text: z.string().optional().describe('Two-tier label: "Main Title\\nShort Subtitle" (2 lines max, concise)'),
  label: z.string().optional().describe('Alias for text'),
  title: z.string().optional().describe('Alias for text'),
  subtitle: z.string().optional().describe('Optional second line appended below title'),
  type: z.string().optional().describe('Shape: rectangle (services), ellipse (entry/stores/databases), diamond (routers/decisions), sticky (callouts), text. Common aliases (box, circle, database, note) are auto-normalized.'),
  color: z.string().optional().describe('Semantic color (#0070f3 blue client/API, #7928ca purple orchestrator/LLM, #10b981 emerald compute, #06b6d4 cyan cache/data, #f59e0b amber queue/eval, #ef4444 rose alert, #171717 carbon). Named colors & arbitrary hexes auto-map to nearest palette color.'),
  fillStyle: z.string().optional().describe('Fill style: solid (default soft pastel), hachure (sparingly on 1-2 hero nodes), cross-hatch, or none'),
  x: z.number().optional().describe('Optional explicit X coordinate'),
  y: z.number().optional().describe('Optional explicit Y coordinate'),
  width: z.number().optional().describe('Optional explicit positive width'),
  height: z.number().optional().describe('Optional explicit positive height')
}).passthrough();

const EdgeInputSchema = z.object({
  id: z.string().optional().describe('Optional unique edge ID'),
  from: z.string().optional().describe('Source node id (or source alias)'),
  to: z.string().optional().describe('Target node id (or target alias)'),
  label: z.string().optional().describe('Optional short text on the connector (1-3 words), e.g. "yes", "no", "on failure". Use for decision branches and loops; leave unlabeled otherwise'),
  source: z.string().optional().describe('Alias for from'),
  target: z.string().optional().describe('Alias for to'),
  curveType: z.string().optional().describe('Connector geometry: curved (default smooth S-curve), elbow (orthogonal), or straight'),
  strokeStyle: z.string().optional().describe('Line style: solid (default), dashed (async/optional), or dotted'),
  color: z.string().optional().describe('Optional connector color (defaults to source node color)')
}).passthrough();

const ZoneInputSchema = z.object({
  id: z.string().optional().describe('Optional unique zone ID'),
  label: z.string().optional().describe('Short architectural layer/group title (e.g. "Client Layer", "Worker Pool", "Storage")'),
  title: z.string().optional().describe('Alias for label'),
  text: z.string().optional().describe('Alias for label'),
  nodeIds: z.array(z.string()).optional().describe('IDs of adjacent nodes in the same stage/layer enclosed inside this zone backdrop (never combine start and end nodes from opposite ends of a flow)'),
  color: z.string().optional().describe('Optional zone accent color')
}).passthrough();

const ParticipantInputSchema = z.object({
  id: z.string().min(1).describe('Unique short identifier used by messages'),
  text: z.string().optional().describe('Participant name, e.g. "Client", "API Gateway", "LLM Agent"'),
  label: z.string().optional().describe('Alias for text'),
  type: z.string().optional().describe('rectangle (services, default) or ellipse (people/actors)'),
  color: z.string().optional().describe('Optional semantic color, as for nodes')
}).passthrough();

const MessageInputSchema = z.object({
  from: z.string().optional().describe('Sender participant id'),
  to: z.string().optional().describe('Receiver participant id (same as from for a self-call loop)'),
  label: z.string().optional().describe('Short message text, e.g. "POST /appeal", "check evidence", "200 OK"'),
  reply: z.boolean().optional().describe('true for a response; drawn dashed'),
  strokeStyle: z.string().optional().describe('Optional solid, dashed or dotted'),
  color: z.string().optional().describe('Optional color (defaults to the sender color)')
}).passthrough();

const SEQUENCE_AND_PALETTE_ARGS = {
  participants: z.array(ParticipantInputSchema).optional().describe('Sequence diagram mode: participants left to right. When set, nodes/edges/zones are ignored and messages are drawn top to bottom in order. Use for "who calls whom, in what order" (API calls, agent handoffs)'),
  messages: z.array(MessageInputSchema).optional().describe('Sequence diagram messages in time order'),
  palette: z.string().optional().describe('color (default) or mono: black-and-white ink for diagrams pasted into black-and-white documents (export the PNG from the canvas)')
};

const RESOURCE_UI_META = {
  ui: {
    prefersBorder: false,
    csp: {
      resourceDomains: []
    }
  }
};

const server = new McpServer({
  name: 'excaliflow',
  version: '1.2.0'
});

server.registerResource(
  'ExcaliFlow Interactive Studio',
  APP_URI,
  {
    title: 'ExcaliFlow Interactive Studio',
    description: 'Hand-drawn diagramming & live causal flow studio UI',
    mimeType: RESOURCE_MIME_TYPE,
    _meta: RESOURCE_UI_META
  },
  async () => ({
    contents: [
      {
        uri: APP_URI,
        mimeType: RESOURCE_MIME_TYPE,
        text: readAppHtml(),
        _meta: RESOURCE_UI_META
      }
    ]
  })
);

const INLINE_META = {
  ui: { resourceUri: APP_URI }
};

const PANE_META = {
  ui: { resourceUri: APP_URI },
  'com.google.antigravity/ui': {
    entrypoints: [
      { type: 'aux_pane', title: 'ExcaliFlow' },
      { type: 'global', title: 'ExcaliFlow' }
    ]
  }
};

const APP_ONLY_META = {
  ui: { visibility: ['app'] }
};

const DIAGRAM_DESIGN_GUIDE =
  'IMPORTANT — call AT MOST ONE ExcaliFlow UI tool per turn (each call opens its own diagram card). If the user asks to draw/patch AND pulse in the same prompt, pass `pulseNodeIds` directly here instead of chaining a second `pulse_flow` call. Design tips: use 4-9 nodes with concise 2-line "Title\\nSubtitle" labels, pick semantic shapes (ellipse for entry/stores, diamond for routers/decisions, rectangle for services), group adjacent layer nodes with `zones`, keep default soft pastel `solid` fills (optionally `hachure` on 1 hero node), and omit `surface` so the canvas adapts automatically to the user\'s light/dark theme. Label decision branches on their edges ("yes"/"no"). For "who calls whom, in what order" (API calls, agent handoffs), pass `participants` + `messages` instead of nodes/edges to draw a sequence diagram. For diagrams going into black-and-white documents, pass `palette: "mono"`.';

server.registerTool(
  'open_excaliflow',
  {
    title: 'ExcaliFlow',
    description: `Open or update the interactive ExcaliFlow studio workspace (renders in a side pane or sidebar on hosts that support it, or inline/fullscreen otherwise). Use this when the user wants a persistent workspace alongside chat; use draw_diagram for inline chat cards. Calling with {} opens the latest diagram; passing nodes/edges/pulseNodeIds draws and pulses live in one single call (never chain open_excaliflow + draw_diagram or pulse_flow). ${DIAGRAM_DESIGN_GUIDE}`,
    inputSchema: {
      diagramId: z.string().optional().describe('Existing diagram ID to load or update'),
      title: z.string().optional().describe('Short diagram title'),
      direction: z.string().optional().describe('Preferred layout direction: LR (left-to-right pipeline) or TB (top-to-bottom stack); auto-optimized if needed'),
      nodes: z.array(NodeInputSchema).optional().describe('Optional nodes to draw live in the pane (omit to load existing diagram)'),
      edges: z.array(EdgeInputSchema).optional().describe('Optional directed connectors between nodes'),
      zones: z.array(ZoneInputSchema).optional().describe('Optional translucent architectural layer backdrops grouping adjacent nodeIds'),
      flowMode: z.string().optional().describe('Animated flow particle style: comets (default), pulses, neon, or dashed'),
      flowSpeed: z.number().optional().describe('Flow particle speed multiplier from 0.2 to 5.0 (default: 1.0)'),
      surface: z.string().optional().describe('Optional fixed surface (#faf8f4 warm white or #000000 dark black); omit to follow the user\'s light/dark theme'),
      pulseNodeIds: z.array(z.string()).optional().describe('Optional node IDs (or titles) to fire a causal energy pulse from immediately after opening/drawing'),
      pulseMessage: z.string().optional().describe('Optional short toast caption when pulsing'),
      ...SEQUENCE_AND_PALETTE_ARGS
    },
    _meta: PANE_META
  },
  async (args = {}) => {
    let rec;
    let animateDrawIn = false;
    const warnings = [];
    const normSurface = normalizeSurface(args.surface);
    const normFlowMode = normalizeFlowMode(args.flowMode, 'comets');
    const normFlowSpeed = normalizeFlowSpeed(args.flowSpeed, 1.0);

    const hasSequence = Array.isArray(args.participants) && args.participants.length > 0;
    if (Array.isArray(args.nodes) || hasSequence) {
      if (!hasSequence && args.nodes.length === 0) {
        rec = saveDiagramRecord({
          diagramId: args.diagramId,
          title: args.title || 'Blank Canvas',
          explicitSurface: Boolean(normSurface),
          diagram: {
            elements: [],
            canvasBg: normSurface,
            flowMode: normFlowMode,
            flowSpeed: normFlowSpeed,
            flowEnabled: true
          }
        });
      } else {
        const elements = buildDiagramElements(args, warnings);
        rec = saveDiagramRecord({
          diagramId: args.diagramId,
          title: args.title || 'ExcaliFlow Diagram',
          explicitSurface: Boolean(normSurface),
          diagram: {
            elements,
            canvasBg: normSurface,
            flowMode: normFlowMode,
            flowSpeed: normFlowSpeed,
            flowEnabled: true
          }
        });
        animateDrawIn = true;
      }
    } else if (args.diagramId) {
      rec = loadDiagramRecord(args.diagramId);
      if (!rec) {
        const avail = listDiagramRecords().map(d => `${d.diagramId} ("${d.title}")`).slice(0, 10);
        return {
          isError: true,
          content: [{ type: 'text', text: `Diagram "${args.diagramId}" not found.${avail.length ? ` Available diagrams: ${avail.join(', ')}` : ''}` }]
        };
      }
    } else {
      rec = loadDiagramRecord() || getDefaultStarterRecord();
    }

    const pulseIds = resolvePulseNodeIds(args.pulseNodeIds, rec.diagram?.elements, warnings);
    const openUrl = getOpenUrl(rec.diagramId);
    const pulseNote = pulseIds.length ? `\nPulsed nodes: [${pulseIds.join(', ')}].` : '';
    return {
      content: [{ type: 'text', text: `${summarizeRecord(rec, warnings)}${pulseNote}${openUrl ? `\nStandalone URL: ${openUrl}` : ''}` }],
      structuredContent: buildStructuredDiagramPayload(rec, {
        explicitSurface: Boolean(normSurface || rec.diagram?.userCustomSurface),
        animateDrawIn,
        ...(pulseIds.length ? { pulseNodeIds: pulseIds, toast: args.pulseMessage || `Pulsed ${pulseIds.join(', ')}` } : {})
      })
    };
  }
);

server.registerTool(
  'draw_diagram',
  {
    title: 'Draw ExcaliFlow Diagram (Inline)',
    description: `Draw an animated hand-drawn architecture or workflow diagram inline directly in chat with live progressive draw-in, soft pastel fills, semantic zones, flowing causal connectors, and optional immediate flow pulse (via \`pulseNodeIds\`). Use open_excaliflow instead when the user asks to open the side pane. ${DIAGRAM_DESIGN_GUIDE}`,
    inputSchema: {
      title: z.string().optional().describe('Short diagram title'),
      direction: z.string().optional().describe('Preferred layout direction: LR (left-to-right) or TB (top-to-bottom); auto-optimized for readability'),
      nodes: z.array(NodeInputSchema).optional().describe('Nodes in the diagram (omit or pass [] for a blank canvas)'),
      edges: z.array(EdgeInputSchema).optional().describe('Directed connectors between nodes'),
      zones: z.array(ZoneInputSchema).optional().describe('Optional translucent layer backdrops grouping adjacent nodeIds'),
      diagramId: z.string().optional().describe('Optional explicit diagram ID to create or overwrite'),
      flowMode: z.string().optional().describe('Animated flow particle style: comets (default), pulses, neon, or dashed'),
      flowSpeed: z.number().optional().describe('Flow particle speed multiplier from 0.2 to 5.0 (default: 1.0)'),
      surface: z.string().optional().describe('Optional fixed surface (#faf8f4 warm white or #000000 dark black); omit to follow the user\'s light/dark theme'),
      pulseNodeIds: z.array(z.string()).optional().describe('Optional node IDs (or titles) to fire a causal energy pulse from right after draw-in — use this instead of a separate pulse_flow call'),
      pulseMessage: z.string().optional().describe('Optional short toast caption when pulsing'),
      ...SEQUENCE_AND_PALETTE_ARGS
    },
    _meta: INLINE_META
  },
  async (args = {}) => {
    const warnings = [];
    const normSurface = normalizeSurface(args.surface);
    const normFlowMode = normalizeFlowMode(args.flowMode, 'comets');
    const normFlowSpeed = normalizeFlowSpeed(args.flowSpeed, 1.0);
    const elements = buildDiagramElements(args, warnings);
    const rec = saveDiagramRecord({
      diagramId: args.diagramId,
      title: args.title || (elements.length > 0 ? 'ExcaliFlow Diagram' : 'Blank Canvas'),
      explicitSurface: Boolean(normSurface),
      diagram: {
        elements,
        canvasBg: normSurface,
        flowMode: normFlowMode,
        flowSpeed: normFlowSpeed,
        flowEnabled: true
      }
    });
    const pulseIds = resolvePulseNodeIds(args.pulseNodeIds, rec.diagram?.elements, warnings);
    const openUrl = getOpenUrl(rec.diagramId);
    const pulseNote = pulseIds.length ? `\nPulsed nodes: [${pulseIds.join(', ')}].` : '';
    return {
      content: [{ type: 'text', text: `Drew ${summarizeRecord(rec, warnings)}${pulseNote}${openUrl ? `\nOpen in ExcaliFlow: ${openUrl}` : ''}` }],
      structuredContent: buildStructuredDiagramPayload(rec, {
        explicitSurface: Boolean(normSurface),
        animateDrawIn: elements.length > 0,
        ...(pulseIds.length ? { pulseNodeIds: pulseIds, toast: args.pulseMessage || `Pulsed ${pulseIds.join(', ')}` } : {})
      })
    };
  }
);

function refitZonesAroundMembers(els) {
  const nodeMap = new Map(els.filter(e => e.type !== 'arrow' && e.type !== 'zone').map(n => [n.id, n]));
  return els.filter(el => {
    if (el.type !== 'zone') return true;
    // Match by persisted memberIds or geometric containment fallback for legacy zones
    const members = Array.isArray(el.memberIds)
      ? el.memberIds.map(id => nodeMap.get(id)).filter(Boolean)
      : Array.from(nodeMap.values()).filter(n => {
          const ncx = n.x + (n.width || 0) / 2;
          const ncy = n.y + (n.height || 0) / 2;
          return ncx >= el.x && ncx <= el.x + el.width && ncy >= el.y && ncy <= el.y + el.height;
        });
    if (members.length === 0) return false;
    el.memberIds = members.map(m => m.id);
    let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    for (const m of members) {
      minX = Math.min(minX, m.x);
      minY = Math.min(minY, m.y);
      maxX = Math.max(maxX, m.x + (m.width || 150));
      maxY = Math.max(maxY, m.y + (m.height || 70));
    }
    el.x = Math.round(minX - 28);
    el.y = Math.round(minY - 30);
    el.width = Math.round((maxX - minX) + 56);
    el.height = Math.round((maxY - minY) + 48);
    return true;
  });
}

server.registerTool(
  'patch_diagram',
  {
    title: 'Patch ExcaliFlow Diagram',
    description: 'Incrementally add, update, or remove nodes, connectors, and zones (or change surface/direction/flow settings and pulse nodes) on an existing ExcaliFlow diagram without redrawing from scratch. Call ONCE per turn — pass `pulseNodeIds` here instead of chaining a separate `pulse_flow` call.',
    inputSchema: {
      diagramId: z.string().optional().describe('Target diagram ID (defaults to most recently active diagram; returns error if explicit ID does not exist)'),
      title: z.string().optional().describe('Optional new diagram title'),
      direction: z.string().optional().describe('Optional relayout direction: LR or TB (re-layouts diagram cleanly in that direction when provided)'),
      surface: z.string().optional().describe('Optional fixed surface (#faf8f4 warm white or #000000 dark black, or light/dark)'),
      addNodes: z.array(NodeInputSchema).optional().describe('New nodes to append cleanly without overlapping existing nodes'),
      updateNodes: z.array(z.object({
        id: z.string().describe('Existing node ID (or display title) to update'),
        text: z.string().optional().describe('Updated 2-line "Title\\nSubtitle" label'),
        label: z.string().optional().describe('Alias for text'),
        subtitle: z.string().optional().describe('Optional subtitle line'),
        type: z.string().optional().describe('Updated shape type (rectangle, ellipse, diamond, sticky, text)'),
        color: z.string().optional().describe('Updated semantic color'),
        fillStyle: z.string().optional().describe('Updated fill style (solid, hachure, cross-hatch, none)')
      }).passthrough()).optional().describe('Existing nodes to modify in place'),
      removeNodeIds: z.array(z.string()).optional().describe('Node IDs (or titles) to delete (connected edges and emptied zones are pruned automatically)'),
      addEdges: z.array(EdgeInputSchema).optional().describe('New directed connectors between existing or newly added nodes'),
      removeEdgeIds: z.array(z.string()).optional().describe('Edge IDs to remove'),
      addZones: z.array(ZoneInputSchema).optional().describe('New semantic zone backdrops grouping adjacent existing/added nodeIds'),
      removeZoneIds: z.array(z.string()).optional().describe('Zone IDs to remove'),
      flowMode: z.string().optional().describe('Updated flow particle style: comets, pulses, neon, or dashed'),
      flowSpeed: z.number().optional().describe('Updated flow speed multiplier (0.2-5.0)'),
      flowEnabled: z.boolean().optional().describe('Enable or pause animated flow particles'),
      pulseNodeIds: z.array(z.string()).optional().describe('Optional node IDs (or titles) to fire a causal energy pulse from after patching — use this instead of a separate pulse_flow call'),
      pulseMessage: z.string().optional().describe('Optional short toast caption when pulsing')
    },
    _meta: INLINE_META
  },
  async (args = {}) => {
    const existing = args.diagramId
      ? loadDiagramRecord(args.diagramId)
      : (loadDiagramRecord() || getDefaultStarterRecord());
    if (!existing) {
      const avail = listDiagramRecords().map(d => `${d.diagramId} ("${d.title}")`).slice(0, 10);
      return {
        isError: true,
        content: [{ type: 'text', text: `Diagram "${args.diagramId}" not found.${avail.length ? ` Available diagrams: ${avail.join(', ')}` : ''}` }]
      };
    }

    let els = structuredClone(existing.diagram?.elements || []);
    const addedIds = [];
    const warnings = [];
    let mutationCount = 0;

    const existingNodesInit = els.filter(e => e.type !== 'arrow' && e.type !== 'zone');
    const removeNodes = new Set();
    for (const rawRid of (args.removeNodeIds || [])) {
      const resolved = resolveNodeId(rawRid, existingNodesInit);
      if (resolved) removeNodes.add(resolved);
      else warnings.push(`Remove target "${rawRid}" did not exist.`);
    }
    const removeEdges = new Set(args.removeEdgeIds || []);
    const removeZones = new Set(args.removeZoneIds || []);

    const existingIdSet = new Set(els.map(e => e.id));
    for (const rid of [...removeEdges, ...removeZones]) {
      if (!existingIdSet.has(rid)) warnings.push(`Remove target "${rid}" did not exist.`);
    }

    if (removeNodes.size > 0 || removeEdges.size > 0 || removeZones.size > 0) {
      const before = els.length;
      els = els.filter(e => {
        if (removeNodes.has(e.id) || removeEdges.has(e.id) || removeZones.has(e.id)) return false;
        if (e.type === 'arrow' && (removeNodes.has(e.startBinding?.elementId) || removeNodes.has(e.endBinding?.elementId))) {
          return false;
        }
        return true;
      });
      mutationCount += before - els.length;
    }

    const currentNodesForUpdate = els.filter(e => e.type !== 'arrow' && e.type !== 'zone');
    for (const upd of (args.updateNodes || [])) {
      const resolvedId = resolveNodeId(upd.id, currentNodesForUpdate);
      const target = resolvedId ? els.find(e => e.id === resolvedId && e.type !== 'arrow' && e.type !== 'zone') : null;
      if (!target) {
        warnings.push(`Update node "${upd.id}" not found (must be an existing node ID).`);
        continue;
      }
      if (upd.type) target.type = normalizeNodeType(upd.type, target.type);
      const updText = upd.text !== undefined ? upd.text : upd.label;
      if (updText !== undefined || upd.subtitle !== undefined) {
        target.text = normalizeNodeText(updText !== undefined ? updText : target.text.split('\n')[0], target.id, upd.subtitle);
        const est = estimateNodeSize(target.type, target.text);
        target.width = Math.max(target.width || 0, est.width);
        target.height = Math.max(target.height || 0, est.height);
      }
      if (upd.color) target.strokeColor = normalizeColor(upd.color, target.strokeColor);
      if (upd.fillStyle) target.fillStyle = normalizeFillStyle(upd.fillStyle, target.fillStyle);
      mutationCount += 1;
    }

    const existingNodes = els.filter(e => e.type !== 'arrow' && e.type !== 'zone');
    const existingArrows = els.filter(e => e.type === 'arrow');
    const usedIds = new Set(els.map(e => e.id));
    const minX = existingNodes.reduce((m, n) => Math.min(m, n.x || 0), Infinity);
    const maxRight = existingNodes.reduce((m, n) => Math.max(m, (n.x || 0) + (n.width || 164)), 80);
    const minY = existingNodes.reduce((m, n) => Math.min(m, n.y || 0), Infinity);
    const maxBottom = existingNodes.reduce((m, n) => Math.max(m, (n.y || 0) + (n.height || 74)), 140);
    const spanW = Number.isFinite(minX) ? (maxRight - minX) : 600;
    const spanH = Number.isFinite(minY) ? (maxBottom - minY) : 300;
    const inferredDir = spanH > spanW * 0.9 ? 'TB' : 'LR';
    const centerX = Number.isFinite(minX) ? (minX + maxRight) / 2 : 360;
    const centerY = Number.isFinite(minY) ? (minY + maxBottom) / 2 : 240;

    // Precompute actual sizes and cumulative prefix sums so heterogeneous multi-node patches NEVER overlap
    const rawAdds = (args.addNodes || []).map((rn, idx) => {
      const id = claimElementId(String(rn.id || `n_add_${idx + 1}`), usedIds, warnings, 'node');
      const normType = normalizeNodeType(rn.type, 'rectangle');
      const normText = normalizeNodeText(rn.text || rn.label || rn.title, id, rn.subtitle);
      const est = estimateNodeSize(normType, normText);
      const w = typeof rn.width === 'number' && rn.width > 0 ? Math.max(40, rn.width) : est.width;
      const h = typeof rn.height === 'number' && rn.height > 0 ? Math.max(30, rn.height) : est.height;
      return { rn: { ...rn, id, type: normType, text: normText, width: w, height: h }, w, h };
    });

    const unpositioned = rawAdds.filter(item => !(typeof item.rn.x === 'number' && typeof item.rn.y === 'number'));
    const gapTB = 38;
    const gapLR = 34;
    const totalW = unpositioned.reduce((s, it) => s + it.w, 0) + gapTB * Math.max(0, unpositioned.length - 1);
    const totalH = unpositioned.reduce((s, it) => s + it.h, 0) + gapLR * Math.max(0, unpositioned.length - 1);
    let cursorX = Math.round(centerX - totalW / 2);
    let cursorY = Math.round(centerY - totalH / 2);
    const newNodeSpecs = rawAdds.map(item => {
      if (typeof item.rn.x === 'number' && typeof item.rn.y === 'number') return item.rn;
      if (inferredDir === 'TB') {
        const spec = { ...item.rn, x: cursorX, y: Math.round(maxBottom + 64) };
        cursorX += item.w + gapTB;
        return spec;
      }
      const spec = { ...item.rn, x: Math.round(maxRight + 78), y: cursorY };
      cursorY += item.h + gapLR;
      return spec;
    });

    const builtNewNodes = buildElementsFromSpec(newNodeSpecs, [], { warnings });
    for (const bn of builtNewNodes) {
      els.push(bn);
      addedIds.push(bn.id);
      mutationCount += 1;
    }

    if (Array.isArray(args.addZones) && args.addZones.length > 0) {
      const allNodesNow = els.filter(e => e.type !== 'arrow' && e.type !== 'zone');
      const nodeMap = new Map(allNodesNow.map(n => [n.id, n]));
      for (let i = 0; i < args.addZones.length; i++) {
        const rz = args.addZones[i];
        const zLabel = rz?.label || rz?.title || rz?.text || 'Layer';
        const members = (rz?.nodeIds || [])
          .map(rawId => resolveNodeId(rawId, allNodesNow))
          .map(id => (id ? nodeMap.get(id) : null))
          .filter(Boolean);
        if (members.length === 0) {
          warnings.push(`Skipped zone "${zLabel}": none of nodeIds exist.`);
          continue;
        }
        const zid = claimElementId(String(rz.id || `zone_${crypto.randomBytes(2).toString('hex')}`), usedIds, warnings, 'zone');
        const zEl = {
          id: zid,
          type: 'zone',
          memberIds: members.map(m => m.id),
          x: 0, y: 0, width: 100, height: 100,
          text: String(zLabel).slice(0, 48),
          strokeColor: normalizeColor(rz.color, members[0].strokeColor),
          fillStyle: 'solid',
          strokeWidth: 1.5,
          strokeStyle: 'dashed',
          roughness: 0,
          seed: makeSeed(zid),
          versionNonce: 1,
          flowEnabled: false
        };
        els.unshift(zEl);
        addedIds.push(zid);
        mutationCount += 1;
      }
    }

    els = refitZonesAroundMembers(els);

    if (Array.isArray(args.addEdges) && args.addEdges.length > 0) {
      const allNodes = els.filter(e => e.type !== 'arrow' && e.type !== 'zone');
      const routedEdges = routeEdgeList(
        allNodes,
        args.addEdges.map(re => ({
          ...re,
          id: re.id || `edge_${re.from || re.source}_${re.to || re.target}_${crypto.randomBytes(2).toString('hex')}`
        })),
        { direction: inferredDir, existingArrows, usedIds, warnings }
      );
      for (const arr of routedEdges) {
        els.push(arr);
        addedIds.push(arr.id);
        mutationCount += 1;
      }
    }

    // Optional explicit relayout (e.g. user asked "flip it vertical" or "make it left-to-right")
    const requestedDir = normalizeDirection(args.direction);
    if (requestedDir) {
      const curNodes = els.filter(e => e.type !== 'arrow' && e.type !== 'zone');
      const curArrows = els.filter(e => e.type === 'arrow' && e.startBinding?.elementId && e.endBinding?.elementId);
      const curZones = els.filter(e => e.type === 'zone');
      if (curNodes.length > 0) {
        els = buildElementsFromSpec(
          curNodes.map(n => ({
            id: n.id,
            type: n.type,
            text: n.text,
            color: n.strokeColor,
            fillStyle: n.fillStyle,
            fontFamily: n.fontFamily,
            fontSize: n.fontSize,
            roughness: n.roughness,
            strokeWidth: n.strokeWidth,
            strokeStyle: n.strokeStyle
          })),
          curArrows.map(a => ({
            id: a.id,
            from: a.startBinding.elementId,
            to: a.endBinding.elementId,
            curveType: a.curveType,
            strokeStyle: a.strokeStyle,
            color: a.strokeColor
          })),
          {
            direction: requestedDir,
            zones: curZones.map(z => ({
              id: z.id,
              label: z.text,
              color: z.strokeColor,
              nodeIds: Array.isArray(z.memberIds) ? z.memberIds : []
            })),
            warnings
          }
        );
        mutationCount += 1;
      }
    }

    const normSurface = normalizeSurface(args.surface);
    const nextFlowMode = args.flowMode ? normalizeFlowMode(args.flowMode, existing.diagram?.flowMode || 'comets') : (existing.diagram?.flowMode || 'comets');
    const nextFlowSpeed = args.flowSpeed !== undefined ? normalizeFlowSpeed(args.flowSpeed, existing.diagram?.flowSpeed ?? 1.0) : (existing.diagram?.flowSpeed ?? 1.0);

    if (args.title || normSurface || args.flowMode !== undefined || args.flowSpeed !== undefined || args.flowEnabled !== undefined) {
      mutationCount += 1;
    }

    const updated = saveDiagramRecord({
      diagramId: existing.diagramId,
      title: args.title || existing.title,
      explicitSurface: normSurface ? true : existing.diagram?.userCustomSurface,
      diagram: {
        ...existing.diagram,
        elements: els,
        canvasBg: normSurface || existing.diagram?.canvasBg,
        userCustomSurface: normSurface ? true : existing.diagram?.userCustomSurface,
        flowMode: nextFlowMode,
        flowSpeed: nextFlowSpeed,
        flowEnabled: args.flowEnabled ?? existing.diagram?.flowEnabled ?? true
      }
    });
    const pulseIds = resolvePulseNodeIds(args.pulseNodeIds, updated.diagram?.elements, warnings);
    const pulseNote = pulseIds.length ? ` Pulsed [${pulseIds.join(', ')}].` : '';
    return {
      content: [{ type: 'text', text: `Patched ${summarizeRecord(updated, warnings)} (+${addedIds.length} new items).${pulseNote}` }],
      structuredContent: buildStructuredDiagramPayload(updated, {
        explicitSurface: Boolean(normSurface || updated.diagram?.userCustomSurface),
        animateDrawIn: addedIds.length > 0,
        animateElementIds: addedIds,
        ...(pulseIds.length ? { pulseNodeIds: pulseIds } : {}),
        toast: args.pulseMessage || (pulseIds.length
          ? `Updated & pulsed ${pulseIds.join(', ')}`
          : (addedIds.length > 0
              ? `Added ${addedIds.length} element${addedIds.length === 1 ? '' : 's'}`
              : (mutationCount > 0 ? 'Diagram updated' : 'No matching elements changed')))
      })
    };
  }
);

server.registerTool(
  'pulse_flow',
  {
    title: 'Pulse Flow Burst',
    description: 'Fire an animated causal energy pulse burst from one or more nodes on an ALREADY-DRAWN diagram. Use ONLY as a standalone follow-up turn; if drawing or patching in the same turn, pass `pulseNodeIds` directly to `draw_diagram`, `patch_diagram`, or `open_excaliflow` instead so you do not open two diagram windows.',
    inputSchema: {
      diagramId: z.string().optional().describe('Target diagram ID (defaults to most recently active diagram; returns error if explicit ID does not exist)'),
      nodeIds: z.array(z.string()).min(1).describe('Existing node IDs (or display titles) to pulse from'),
      message: z.string().optional().describe('Optional short toast caption shown on canvas')
    },
    _meta: INLINE_META
  },
  async (args) => {
    const rec = args.diagramId
      ? loadDiagramRecord(args.diagramId)
      : (loadDiagramRecord() || getDefaultStarterRecord());
    if (!rec) {
      const avail = listDiagramRecords().map(d => `${d.diagramId} ("${d.title}")`).slice(0, 10);
      return {
        isError: true,
        content: [{ type: 'text', text: `Diagram "${args.diagramId}" not found.${avail.length ? ` Available diagrams: ${avail.join(', ')}` : ''}` }]
      };
    }
    const els = rec.diagram?.elements || [];
    const warnings = [];
    const validIds = resolvePulseNodeIds(args.nodeIds, els, warnings);
    if (validIds.length === 0) {
      const allIds = els.filter(e => e.type !== 'arrow' && e.type !== 'zone').map(n => n.id);
      return {
        isError: true,
        content: [{ type: 'text', text: `None of nodeIds [${args.nodeIds.join(', ')}] exist in "${rec.title}". Valid node IDs: ${allIds.join(', ')}` }]
      };
    }
    return {
      content: [{ type: 'text', text: `Pulsed nodes [${validIds.join(', ')}] in "${rec.title}".${warnings.length ? ` ${warnings.join(' ')}` : ''}` }],
      structuredContent: buildStructuredDiagramPayload(rec, {
        pulseNodeIds: validIds,
        toast: args.message || `Pulsed ${validIds.join(', ')}`
      })
    };
  }
);

server.registerTool(
  'app_save_diagram',
  {
    title: 'Save Diagram (App Internal)',
    description: 'Persist user edits from the ExcaliFlow MCP App iframe to plugin storage.',
    inputSchema: {
      diagramId: z.string().optional(),
      title: z.string().optional(),
      expectedRevision: z.number().optional(),
      explicitSurface: z.boolean().optional(),
      diagram: z.object({
        elements: z.array(z.any()),
        canvasBg: z.string().optional(),
        userCustomSurface: z.boolean().optional(),
        flowMode: z.string().optional(),
        flowSpeed: z.number().optional(),
        flowEnabled: z.boolean().optional()
      })
    },
    _meta: APP_ONLY_META
  },
  async (args) => {
    const saved = saveDiagramRecord(
      {
        diagramId: args.diagramId,
        title: args.title,
        explicitSurface: args.explicitSurface,
        diagram: args.diagram
      },
      { expectedRevision: args.expectedRevision }
    );
    return {
      content: [{ type: 'text', text: saved.staleRejected ? `Skipped stale save for ${saved.diagramId} (server rev ${saved.revision})` : `Saved ${saved.diagramId} (rev ${saved.revision})` }],
      structuredContent: {
        diagramId: saved.diagramId,
        title: saved.title,
        revision: saved.revision,
        staleRejected: Boolean(saved.staleRejected),
        updatedAt: saved.updatedAt,
        openUrl: getOpenUrl(saved.diagramId)
      }
    };
  }
);

server.registerTool(
  'app_load_diagram',
  {
    title: 'Load Diagram (App Internal)',
    description: 'Fetch the full latest diagram record by ID (supports large diagrams >1 MiB and live revision pull sync).',
    inputSchema: {
      diagramId: z.string().optional(),
      sinceRevision: z.number().optional()
    },
    _meta: APP_ONLY_META
  },
  async (args = {}) => {
    const rec = loadDiagramRecord(args.diagramId, { updateLastActive: false });
    if (!rec) {
      return {
        isError: true,
        content: [{ type: 'text', text: `Diagram "${args.diagramId || ''}" not found.` }]
      };
    }
    const rev = Number.isInteger(rec.revision) ? rec.revision : 1;
    if (typeof args.sinceRevision === 'number' && rev <= args.sinceRevision) {
      return {
        content: [{ type: 'text', text: `Unchanged (${rec.diagramId} rev ${rev})` }],
        structuredContent: { diagramId: rec.diagramId, revision: rev, unchanged: true, openUrl: getOpenUrl(rec.diagramId) }
      };
    }
    return {
      content: [{ type: 'text', text: `Loaded ${rec.diagramId} (rev ${rev})` }],
      structuredContent: {
        diagramId: rec.diagramId,
        title: rec.title,
        revision: rev,
        updatedAt: rec.updatedAt,
        diagram: rec.diagram,
        explicitSurface: Boolean(rec.diagram?.userCustomSurface),
        openUrl: getOpenUrl(rec.diagramId)
      }
    };
  }
);

server.registerTool(
  'app_list_diagrams',
  {
    title: 'List Diagrams (App Internal)',
    description: 'List diagrams persisted in ExcaliFlow plugin storage.',
    inputSchema: {},
    _meta: APP_ONLY_META
  },
  async () => {
    const items = listDiagramRecords();
    return {
      content: [{ type: 'text', text: `${items.length} saved diagrams` }],
      structuredContent: { diagrams: items }
    };
  }
);

let shuttingDown = false;
function shutdown() {
  if (shuttingDown) return;
  shuttingDown = true;
  try { bridgeServer?.close(); } catch {}
  process.exit(0);
}

async function main() {
  await startLocalBridge();
  const transport = new StdioServerTransport();
  transport.onclose = shutdown;
  process.stdin.on('end', shutdown);
  process.stdin.on('close', shutdown);
  await server.connect(transport);
  console.error(`[excaliflow-mcp] stdio ready (bridge: ${bridgePort ? `http://127.0.0.1:${bridgePort}` : 'disabled'}, data: ${DATA_DIR})`);
}

main().catch(err => {
  console.error('[excaliflow-mcp] fatal:', err);
  process.exit(1);
});

process.on('SIGINT', shutdown);
process.on('SIGTERM', shutdown);
