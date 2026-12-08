/**
 * Pure-JS 2D RGBA pixel-buffer compositor & separable Catmull-Rom bicubic resampler.
 *
 * Enforces the double-pass privacy redaction invariant:
 *   Pass 1: Opaque redactions applied in recording space BEFORE bicubic resampling
 *           (eliminating filter-tap bleed across mask boundaries).
 *   Pass 2: Opaque redactions re-applied in viewport space AFTER all overlays
 *           (guaranteeing highlights, cursor, badges, and captions never overlap or leak).
 */

import { drawText, measureText, truncateText, wrapText } from './font.mjs';
import { evaluateCamera, evaluateCursor, evaluateInputBadges } from './motion.mjs';

export const REDACTION_HEX = '#111318';
export const REDACTION_RGBA = Object.freeze([17, 19, 24, 255]);
const DEFAULT_ACCENT = '#4a8fff';

function clamp(v, min, max) {
  return v < min ? min : v > max ? max : v;
}

function clampByte(v) {
  if (v <= 0) return 0;
  if (v >= 255) return 255;
  return (v + 0.5) | 0;
}

/**
 * Parse a `#RRGGBB` (or `#RGB`) hex string into `[r, g, b, alpha]`.
 *
 * @param {string} hex
 * @param {number} [alpha=255]
 * @returns {[number, number, number, number]}
 */
export function parseHexColor(hex, alpha = 255) {
  const s = typeof hex === 'string' ? hex.trim() : DEFAULT_ACCENT;
  if (/^#[0-9a-fA-F]{6}$/.test(s)) {
    return [
      parseInt(s.slice(1, 3), 16),
      parseInt(s.slice(3, 5), 16),
      parseInt(s.slice(5, 7), 16),
      alpha,
    ];
  }
  if (/^#[0-9a-fA-F]{3}$/.test(s)) {
    return [
      parseInt(s[1] + s[1], 16),
      parseInt(s[2] + s[2], 16),
      parseInt(s[3] + s[3], 16),
      alpha,
    ];
  }
  return [74, 143, 255, alpha];
}

function blendOver(rgba, idx, r, g, b, sa) {
  if (sa <= 0) return;
  if (sa >= 1) {
    rgba[idx] = r;
    rgba[idx + 1] = g;
    rgba[idx + 2] = b;
    rgba[idx + 3] = 255;
    return;
  }
  const da = rgba[idx + 3] / 255;
  const invSa = 1 - sa;
  const outA = sa + da * invSa;
  if (outA <= 0) return;
  const invOutA = 1 / outA;
  const daTerm = da * invSa;
  rgba[idx] = clampByte((r * sa + rgba[idx] * daTerm) * invOutA);
  rgba[idx + 1] = clampByte((g * sa + rgba[idx + 1] * daTerm) * invOutA);
  rgba[idx + 2] = clampByte((b * sa + rgba[idx + 2] * daTerm) * invOutA);
  rgba[idx + 3] = clampByte(outA * 255);
}

/**
 * Exact signed distance from point (px, py) to a rounded rectangle centered at (cx, cy)
 * with half-extents (hw, hh) and corner radius r.
 * Negative inside, 0 on boundary, positive outside.
 */
function roundedRectSDF(px, py, cx, cy, hw, hh, r) {
  const qx = Math.abs(px - cx) - (hw - r);
  const qy = Math.abs(py - cy) - (hh - r);
  const ox = qx > 0 ? qx : 0;
  const oy = qy > 0 ? qy : 0;
  const outside = Math.hypot(ox, oy);
  const inside = Math.min(Math.max(qx, qy), 0);
  return outside + inside - r;
}

export function fillRoundedRect(rgba, imgW, imgH, x, y, w, h, radius, color) {
  if (w <= 0 || h <= 0 || color[3] <= 0) return;
  const r = Math.max(0, Math.min(radius, w * 0.5, h * 0.5));
  const cx = x + w * 0.5;
  const cy = y + h * 0.5;
  const hw = w * 0.5;
  const hh = h * 0.5;

  const x0 = Math.max(0, Math.floor(x) - 1);
  const y0 = Math.max(0, Math.floor(y) - 1);
  const x1 = Math.min(imgW, Math.ceil(x + w) + 1);
  const y1 = Math.min(imgH, Math.ceil(y + h) + 1);
  if (x0 >= x1 || y0 >= y1) return;

  const cr = color[0];
  const cg = color[1];
  const cb = color[2];
  const baseA = color[3] / 255;

  for (let py = y0; py < y1; py++) {
    const sy = py + 0.5;
    const row = py * imgW;
    for (let px = x0; px < x1; px++) {
      const d = roundedRectSDF(px + 0.5, sy, cx, cy, hw, hh, r);
      if (d >= 0.65) continue;
      const cov = d <= -0.65 ? 1 : (0.65 - d) / 1.3;
      blendOver(rgba, (row + px) * 4, cr, cg, cb, cov * baseA);
    }
  }
}

export function strokeRoundedRect(rgba, imgW, imgH, x, y, w, h, radius, strokeWidth, color) {
  if (w <= 0 || h <= 0 || strokeWidth <= 0 || color[3] <= 0) return;
  const r = Math.max(0, Math.min(radius, w * 0.5, h * 0.5));
  const cx = x + w * 0.5;
  const cy = y + h * 0.5;
  const hw = w * 0.5;
  const hh = h * 0.5;
  const halfStroke = strokeWidth * 0.5;
  const pad = Math.ceil(halfStroke) + 2;

  const x0 = Math.max(0, Math.floor(x) - pad);
  const y0 = Math.max(0, Math.floor(y) - pad);
  const x1 = Math.min(imgW, Math.ceil(x + w) + pad);
  const y1 = Math.min(imgH, Math.ceil(y + h) + pad);
  if (x0 >= x1 || y0 >= y1) return;

  const cr = color[0];
  const cg = color[1];
  const cb = color[2];
  const baseA = color[3] / 255;

  for (let py = y0; py < y1; py++) {
    const sy = py + 0.5;
    const row = py * imgW;
    for (let px = x0; px < x1; px++) {
      const d = Math.abs(roundedRectSDF(px + 0.5, sy, cx, cy, hw, hh, r)) - halfStroke;
      if (d >= 0.65) continue;
      const cov = d <= -0.65 ? 1 : (0.65 - d) / 1.3;
      blendOver(rgba, (row + px) * 4, cr, cg, cb, cov * baseA);
    }
  }
}

export function drawRoundedRectGlow(rgba, imgW, imgH, x, y, w, h, radius, spread, color) {
  if (w <= 0 || h <= 0 || spread <= 0 || color[3] <= 0) return;
  const r = Math.max(0, Math.min(radius, w * 0.5, h * 0.5));
  const cx = x + w * 0.5;
  const cy = y + h * 0.5;
  const hw = w * 0.5;
  const hh = h * 0.5;
  const pad = Math.ceil(spread) + 1;

  const x0 = Math.max(0, Math.floor(x) - pad);
  const y0 = Math.max(0, Math.floor(y) - pad);
  const x1 = Math.min(imgW, Math.ceil(x + w) + pad);
  const y1 = Math.min(imgH, Math.ceil(y + h) + pad);
  if (x0 >= x1 || y0 >= y1) return;

  const cr = color[0];
  const cg = color[1];
  const cb = color[2];
  const baseA = color[3] / 255;
  const invSpread = 1 / spread;

  for (let py = y0; py < y1; py++) {
    const sy = py + 0.5;
    const row = py * imgW;
    for (let px = x0; px < x1; px++) {
      const d = roundedRectSDF(px + 0.5, sy, cx, cy, hw, hh, r);
      if (d <= 0 || d >= spread) continue;
      const t = 1 - d * invSpread;
      blendOver(rgba, (row + px) * 4, cr, cg, cb, t * t * baseA);
    }
  }
}

export function drawRoundedRectShadow(rgba, imgW, imgH, x, y, w, h, radius, blur, dx, dy, color) {
  if (w <= 0 || h <= 0 || blur <= 0 || color[3] <= 0) return;
  const sx = x + dx;
  const sy = y + dy;
  const r = Math.max(0, Math.min(radius, w * 0.5, h * 0.5));
  const cx = sx + w * 0.5;
  const cy = sy + h * 0.5;
  const hw = w * 0.5;
  const hh = h * 0.5;
  const pad = Math.ceil(blur) + 1;

  const x0 = Math.max(0, Math.floor(sx) - pad);
  const y0 = Math.max(0, Math.floor(sy) - pad);
  const x1 = Math.min(imgW, Math.ceil(sx + w) + pad);
  const y1 = Math.min(imgH, Math.ceil(sy + h) + pad);
  if (x0 >= x1 || y0 >= y1) return;

  const cr = color[0];
  const cg = color[1];
  const cb = color[2];
  const baseA = color[3] / 255;
  const invBlur = 1 / blur;

  for (let py = y0; py < y1; py++) {
    const pyc = py + 0.5;
    const row = py * imgW;
    for (let px = x0; px < x1; px++) {
      const d = roundedRectSDF(px + 0.5, pyc, cx, cy, hw, hh, r);
      if (d >= blur) continue;
      const falloff = d <= 0 ? 1 : (1 - d * invBlur) * (1 - d * invBlur);
      blendOver(rgba, (row + px) * 4, cr, cg, cb, falloff * baseA);
    }
  }
}

export function fillCircle(rgba, imgW, imgH, cx, cy, radius, color) {
  if (radius <= 0 || color[3] <= 0) return;
  const x0 = Math.max(0, Math.floor(cx - radius - 1));
  const y0 = Math.max(0, Math.floor(cy - radius - 1));
  const x1 = Math.min(imgW, Math.ceil(cx + radius + 1));
  const y1 = Math.min(imgH, Math.ceil(cy + radius + 1));
  if (x0 >= x1 || y0 >= y1) return;

  const cr = color[0];
  const cg = color[1];
  const cb = color[2];
  const baseA = color[3] / 255;

  for (let py = y0; py < y1; py++) {
    const dy = py + 0.5 - cy;
    const row = py * imgW;
    for (let px = x0; px < x1; px++) {
      const dx = px + 0.5 - cx;
      const d = Math.hypot(dx, dy) - radius;
      if (d >= 0.65) continue;
      const cov = d <= -0.65 ? 1 : (0.65 - d) / 1.3;
      blendOver(rgba, (row + px) * 4, cr, cg, cb, cov * baseA);
    }
  }
}

export function strokeCircle(rgba, imgW, imgH, cx, cy, radius, strokeWidth, color) {
  if (radius <= 0 || strokeWidth <= 0 || color[3] <= 0) return;
  const halfStroke = strokeWidth * 0.5;
  const outer = radius + halfStroke + 1;
  const x0 = Math.max(0, Math.floor(cx - outer));
  const y0 = Math.max(0, Math.floor(cy - outer));
  const x1 = Math.min(imgW, Math.ceil(cx + outer));
  const y1 = Math.min(imgH, Math.ceil(cy + outer));
  if (x0 >= x1 || y0 >= y1) return;

  const cr = color[0];
  const cg = color[1];
  const cb = color[2];
  const baseA = color[3] / 255;

  for (let py = y0; py < y1; py++) {
    const dy = py + 0.5 - cy;
    const row = py * imgW;
    for (let px = x0; px < x1; px++) {
      const dx = px + 0.5 - cx;
      const d = Math.abs(Math.hypot(dx, dy) - radius) - halfStroke;
      if (d >= 0.65) continue;
      const cov = d <= -0.65 ? 1 : (0.65 - d) / 1.3;
      blendOver(rgba, (row + px) * 4, cr, cg, cb, cov * baseA);
    }
  }
}

// Vector arrow cursor polygon (hotspot tip at (0, 0), ~22px tall at scale 1.0)
const CURSOR_POLY = [
  [0.0, 0.0],
  [0.0, 17.8],
  [4.5, 13.7],
  [7.9, 20.6],
  [10.6, 19.3],
  [7.1, 12.5],
  [12.7, 12.2],
];

function polygonSignedDistance(px, py, verts) {
  let minDistSq = Infinity;
  let inside = false;
  const n = verts.length;

  for (let i = 0, j = n - 1; i < n; j = i++) {
    const xi = verts[i][0];
    const yi = verts[i][1];
    const xj = verts[j][0];
    const yj = verts[j][1];

    // Ray-cast parity test
    if ((yi > py) !== (yj > py) && px < ((xj - xi) * (py - yi)) / (yj - yi) + xi) {
      inside = !inside;
    }

    // Distance to edge (xj, yj) -> (xi, yi)
    const dx = xi - xj;
    const dy = yi - yj;
    const lenSq = dx * dx + dy * dy;
    let t = lenSq > 1e-8 ? ((px - xj) * dx + (py - yj) * dy) / lenSq : 0;
    if (t < 0) t = 0;
    else if (t > 1) t = 1;
    const ex = px - (xj + t * dx);
    const ey = py - (yj + t * dy);
    const dSq = ex * ex + ey * ey;
    if (dSq < minDistSq) minDistSq = dSq;
  }

  const dist = Math.sqrt(minDistSq);
  return inside ? -dist : dist;
}

export function drawCursorArrow(rgba, imgW, imgH, tipX, tipY, scale = 1.0, rotation = 0) {
  const cos = Math.cos(rotation);
  const sin = Math.sin(rotation);
  const verts = CURSOR_POLY.map(([vx, vy]) => {
    const sx = vx * scale;
    const sy = vy * scale;
    return [tipX + sx * cos - sy * sin, tipY + sx * sin + sy * cos];
  });

  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  for (const [vx, vy] of verts) {
    if (vx < minX) minX = vx;
    if (vy < minY) minY = vy;
    if (vx > maxX) maxX = vx;
    if (vy > maxY) maxY = vy;
  }

  const outlineW = Math.max(1.2, 1.6 * scale);
  const shadowBlur = Math.max(3, 5 * scale);
  const pad = Math.ceil(outlineW + shadowBlur) + 3;

  const x0 = Math.max(0, Math.floor(minX) - pad);
  const y0 = Math.max(0, Math.floor(minY) - pad);
  const x1 = Math.min(imgW, Math.ceil(maxX) + pad);
  const y1 = Math.min(imgH, Math.ceil(maxY) + pad);
  if (x0 >= x1 || y0 >= y1) return;

  const shadowDx = 1.5 * scale;
  const shadowDy = 2.4 * scale;

  for (let py = y0; py < y1; py++) {
    const yc = py + 0.5;
    const row = py * imgW;
    for (let px = x0; px < x1; px++) {
      const xc = px + 0.5;
      const idx = (row + px) * 4;

      // Soft drop shadow
      const sdShadow = polygonSignedDistance(xc - shadowDx, yc - shadowDy, verts) - outlineW;
      if (sdShadow < shadowBlur) {
        const sCov =
          sdShadow <= 0 ? 1 : (1 - sdShadow / shadowBlur) * (1 - sdShadow / shadowBlur);
        blendOver(rgba, idx, 0, 0, 0, sCov * 0.34);
      }

      // White outer border + crisp dark interior
      const sd = polygonSignedDistance(xc, yc, verts);
      if (sd < outlineW + 0.65) {
        const outerCov = clamp((outlineW + 0.65 - sd) / 1.3, 0, 1);
        blendOver(rgba, idx, 255, 255, 255, outerCov);

        if (sd < 0.65) {
          const innerCov = clamp((0.65 - sd) / 1.3, 0, 1);
          blendOver(rgba, idx, 17, 19, 24, innerCov);
        }
      }
    }
  }
}

/**
 * Draw a highlight box (soft outer glow + translucent fill + crisp rounded border).
 */
export function drawHighlightBox(rgba, imgW, imgH, x, y, w, h, accentHex, opacity = 1, uiScale = 1) {
  if (w <= 0 || h <= 0 || opacity <= 0) return;
  const [ar, ag, ab] = parseHexColor(accentHex, 255);
  const radius = Math.min(8 * uiScale, Math.min(w, h) * 0.25);
  const strokeW = Math.max(2, 2.5 * uiScale);
  const glowSpread = Math.max(6, 10 * uiScale);

  drawRoundedRectGlow(rgba, imgW, imgH, x, y, w, h, radius, glowSpread, [
    ar,
    ag,
    ab,
    Math.round(90 * opacity),
  ]);
  fillRoundedRect(rgba, imgW, imgH, x, y, w, h, radius, [
    ar,
    ag,
    ab,
    Math.round(36 * opacity),
  ]);
  strokeRoundedRect(rgba, imgW, imgH, x, y, w, h, radius, strokeW, [
    ar,
    ag,
    ab,
    Math.round(238 * opacity),
  ]);
}

/**
 * Draw a bottom-center frosted dark caption pill with auto-wrapped high-contrast white text.
 * Always constrains width and height within safe canvas margins, truncating overflow with `…`.
 */
export function drawCaptionPill(rgba, imgW, imgH, text, opacity = 1, uiScale = 1) {
  const clean = String(text ?? '').trim();
  if (!clean || opacity <= 0 || imgW < 32 || imgH < 32) return;

  const fontSize = Math.max(12, Math.round(18 * uiScale));
  const sideMargin = Math.max(8, Math.min(Math.round(12 * uiScale), Math.floor(imgW * 0.08)));
  const topMargin = Math.max(8, Math.min(Math.round(12 * uiScale), Math.floor(imgH * 0.08)));
  const bottomMargin = Math.max(12, Math.min(Math.round(26 * uiScale), Math.floor(imgH * 0.14)));

  const maxBoxW = Math.max(24, imgW - sideMargin * 2);
  const padX = Math.max(6, Math.min(Math.round(18 * uiScale), Math.floor(maxBoxW * 0.14)));
  const padY = Math.max(6, Math.min(Math.round(10 * uiScale), Math.floor(imgH * 0.08)));
  const maxTextW = Math.max(16, Math.min(Math.round(imgW * 0.84), maxBoxW) - padX * 2);

  const allLines = wrapText(clean, fontSize, maxTextW, { weight: 'medium' });
  if (allLines.length === 0) return;

  const metrics = measureText('Mg', fontSize, { weight: 'medium' });
  const lineH = metrics.lineHeight;

  const availH = Math.max(lineH + padY * 2, imgH - topMargin - bottomMargin);
  // Keep captions readable without swallowing the entire frame on small canvases
  const maxBoxH = Math.min(availH, Math.max(lineH + padY * 2, Math.round(imgH * 0.55)));
  const maxLines = Math.max(1, Math.floor((maxBoxH - padY * 2) / lineH));

  let lines = allLines;
  if (allLines.length > maxLines) {
    lines = allLines.slice(0, maxLines);
    const ellipsis = '…';
    const chars = Array.from(lines[maxLines - 1].trimEnd());
    while (
      chars.length > 0 &&
      measureText(chars.join('').trimEnd() + ellipsis, fontSize, { weight: 'medium' }).width >
        maxTextW
    ) {
      chars.pop();
    }
    lines[maxLines - 1] = chars.join('').trimEnd() + ellipsis;
  }

  let maxLineW = 0;
  for (const line of lines) {
    const mw = measureText(line, fontSize, { weight: 'medium' }).width;
    if (mw > maxLineW) maxLineW = mw;
  }

  const boxW = Math.min(maxBoxW, Math.ceil(maxLineW) + padX * 2);
  const textBlockH = lines.length * lineH;
  const boxH = Math.min(availH, textBlockH + padY * 2);
  const boxX = Math.max(sideMargin, Math.round((imgW - boxW) / 2));
  const boxY = Math.max(topMargin, imgH - bottomMargin - boxH);
  const radius = Math.min(12 * uiScale, boxH * 0.45);

  const shadowDy = Math.min(Math.round(4 * uiScale), Math.max(1, Math.floor(bottomMargin * 0.25)));
  const maxShadowBlur = Math.max(2, imgH - 2 - (boxY + boxH + shadowDy));
  const shadowBlur = Math.min(Math.round(12 * uiScale), maxShadowBlur);

  drawRoundedRectShadow(
    rgba,
    imgW,
    imgH,
    boxX,
    boxY,
    boxW,
    boxH,
    radius,
    shadowBlur,
    0,
    shadowDy,
    [0, 0, 0, Math.round(115 * opacity)]
  );
  fillRoundedRect(rgba, imgW, imgH, boxX, boxY, boxW, boxH, radius, [
    15,
    18,
    24,
    Math.round(224 * opacity),
  ]);
  strokeRoundedRect(rgba, imgW, imgH, boxX, boxY, boxW, boxH, radius, 1, [
    255,
    255,
    255,
    Math.round(38 * opacity),
  ]);

  const textColor = [248, 250, 252, Math.round(255 * opacity)];
  const innerTop = boxY + Math.max(0, (boxH - textBlockH) * 0.5);
  for (let i = 0; i < lines.length; i++) {
    const cy = innerTop + i * lineH + lineH * 0.5;
    drawText(rgba, imgW, imgH, lines[i], imgW * 0.5, cy, fontSize, textColor, {
      align: 'center',
      baseline: 'middle',
      weight: 'medium',
      shadow: { dx: 0, dy: 1, color: [0, 0, 0, Math.round(90 * opacity)] },
    });
  }
}

function findClearPillY(pillX, startY, pillW, pillH, avoidRects, gapY, shadowPad, maxBottom) {
  let y = startY;
  if (!avoidRects || avoidRects.length === 0) return y;
  // Iterate up to avoidRects.length + 1 times so stacked avoid rects are cleared cleanly
  for (let pass = 0; pass <= avoidRects.length; pass++) {
    let bumped = false;
    for (const r of avoidRects) {
      const horizOverlap = pillX - shadowPad < r.x + r.width && pillX + pillW + shadowPad > r.x;
      const vertOverlap = y - shadowPad < r.y + r.height && y + pillH + shadowPad > r.y;
      if (horizOverlap && vertOverlap) {
        const nextY = Math.ceil(r.y + r.height + gapY + shadowPad);
        if (nextY > y && nextY + pillH <= maxBottom) {
          y = nextY;
          bumped = true;
        }
      }
    }
    if (!bumped) break;
  }
  return y;
}

function drawInputBadges(rgba, imgW, imgH, badges, accentHex, uiScale, avoidRects = []) {
  if (!badges || badges.length === 0) return;
  const [ar, ag, ab] = parseHexColor(accentHex, 255);
  const fontSize = Math.max(12, Math.round(15 * uiScale));
  const padX = Math.round(12 * uiScale);
  const padY = Math.round(7 * uiScale);
  const margin = Math.max(14, Math.round(18 * uiScale));
  const gapY = Math.round(8 * uiScale);
  const shadowBlur = Math.round(8 * uiScale);
  const shadowPad = Math.max(2, Math.round(4 * uiScale));
  // Reserve bottom caption band so badges never crash into bottom captions
  const maxBottom = Math.max(margin + 60, imgH - Math.round(84 * uiScale));

  let curY = margin;
  // Show at most the 3 most recent active badges stacked in top-right corner
  const visible = badges.slice(-3);

  const maxPillW = Math.max(24, imgW - margin * 2);

  for (const badge of visible) {
    const op = clamp(badge.opacity ?? 1, 0, 1);
    if (op <= 0.01) continue;

    const dotSpace = badge.isProtected ? Math.round(14 * uiScale) : 0;
    const maxTextW = Math.max(0, maxPillW - padX * 2 - dotSpace);
    const rawLabel = String(badge.label ?? '');
    const displayLabel = truncateText(rawLabel, fontSize, maxTextW, {
      weight: 'medium',
      maxChars: 128,
    });
    const textMetrics = measureText(displayLabel, fontSize, { weight: 'medium' });
    const pillW = Math.min(maxPillW, Math.ceil(textMetrics.width) + padX * 2 + dotSpace);
    const pillH = Math.round(fontSize * 1.3) + padY * 2;
    const pillX = Math.max(margin, imgW - margin - pillW);
    const pillY = findClearPillY(pillX, curY, pillW, pillH, avoidRects, gapY, shadowPad, maxBottom);
    const radius = Math.min(10 * uiScale, pillH * 0.5);

    drawRoundedRectShadow(
      rgba,
      imgW,
      imgH,
      pillX,
      pillY,
      pillW,
      pillH,
      radius,
      shadowBlur,
      0,
      Math.round(3 * uiScale),
      [0, 0, 0, Math.round(95 * op)]
    );
    fillRoundedRect(rgba, imgW, imgH, pillX, pillY, pillW, pillH, radius, [
      17,
      20,
      28,
      Math.round(226 * op),
    ]);
    strokeRoundedRect(rgba, imgW, imgH, pillX, pillY, pillW, pillH, radius, 1, [
      ar,
      ag,
      ab,
      Math.round(120 * op),
    ]);

    if (badge.isProtected) {
      fillCircle(
        rgba,
        imgW,
        imgH,
        pillX + padX + Math.round(4 * uiScale),
        pillY + pillH * 0.5,
        Math.max(3, 3.8 * uiScale),
        [ar, ag, ab, Math.round(240 * op)]
      );
    }

    if (displayLabel) {
      drawText(
        rgba,
        imgW,
        imgH,
        displayLabel,
        pillX + padX + dotSpace,
        pillY + pillH * 0.5,
        fontSize,
        [245, 247, 252, Math.round(255 * op)],
        { align: 'left', baseline: 'middle', weight: 'medium' }
      );
    }

    curY = pillY + pillH + gapY;
  }
}

function drawFastForwardBadge(rgba, imgW, imgH, sourceState, accentHex, uiScale, avoidRects = []) {
  if (!sourceState || !(sourceState.speed > 1)) return;
  const [ar, ag, ab] = parseHexColor(accentHex, 255);

  const elapsedMs = sourceState.fastForwardElapsedSourceMs ?? 0;
  const spanMs = sourceState.fastForwardSpanSourceMs ?? elapsedMs;
  const showElapsed = spanMs > 10000 || elapsedMs > 10000;
  const elapsedSec = Math.floor(elapsedMs / 1000);
  const label = showElapsed ? `>> ${elapsedSec}s` : '>>';

  const fontSize = Math.max(12, Math.round(15 * uiScale));
  const padX = Math.round(12 * uiScale);
  const padY = Math.round(7 * uiScale);
  const margin = Math.max(14, Math.round(18 * uiScale));
  const gapY = Math.round(8 * uiScale);
  const shadowPad = Math.max(2, Math.round(4 * uiScale));
  const maxBottom = Math.max(margin + 60, imgH - Math.round(84 * uiScale));
  const textMetrics = measureText(label, fontSize, { weight: 'bold' });
  const pillW = Math.ceil(textMetrics.width) + padX * 2;
  const pillH = Math.round(fontSize * 1.3) + padY * 2;
  const pillY = findClearPillY(margin, margin, pillW, pillH, avoidRects, gapY, shadowPad, maxBottom);
  const radius = Math.min(10 * uiScale, pillH * 0.5);

  drawRoundedRectShadow(
    rgba,
    imgW,
    imgH,
    margin,
    pillY,
    pillW,
    pillH,
    radius,
    Math.round(8 * uiScale),
    0,
    Math.round(3 * uiScale),
    [0, 0, 0, 100]
  );
  fillRoundedRect(rgba, imgW, imgH, margin, pillY, pillW, pillH, radius, [17, 20, 28, 226]);
  strokeRoundedRect(rgba, imgW, imgH, margin, pillY, pillW, pillH, radius, 1, [ar, ag, ab, 150]);

  drawText(
    rgba,
    imgW,
    imgH,
    label,
    margin + padX,
    pillY + pillH * 0.5,
    fontSize,
    [ar, ag, ab, 255],
    { align: 'left', baseline: 'middle', weight: 'bold' }
  );
}

/**
 * Separable 4-tap Catmull-Rom bicubic crop + zoom + scale resampler in pure JS.
 *
 * @param {Uint8Array} srcRgba
 * @param {number} srcW
 * @param {number} srcH
 * @param {{ left: number, top: number, width: number, height: number }} viewRect
 * @param {number} dstW
 * @param {number} dstH
 * @returns {Uint8Array}
 */
export function resampleBicubicRGBA(srcRgba, srcW, srcH, viewRect, dstW, dstH) {
  const vx = viewRect?.left ?? 0;
  const vy = viewRect?.top ?? 0;
  const vw = viewRect?.width ?? srcW;
  const vh = viewRect?.height ?? srcH;

  // Fast path 1: exact 1:1 full-frame copy
  if (
    dstW === srcW &&
    dstH === srcH &&
    Math.abs(vx) < 1e-6 &&
    Math.abs(vy) < 1e-6 &&
    Math.abs(vw - srcW) < 1e-6 &&
    Math.abs(vh - srcH) < 1e-6
  ) {
    return new Uint8Array(srcRgba);
  }

  // Fast path 2: exact integer-aligned 1:1 crop
  const intVx = Math.round(vx);
  const intVy = Math.round(vy);
  if (
    Math.abs(vx - intVx) < 1e-4 &&
    Math.abs(vy - intVy) < 1e-4 &&
    Math.abs(vw - dstW) < 1e-4 &&
    Math.abs(vh - dstH) < 1e-4 &&
    intVx >= 0 &&
    intVy >= 0 &&
    intVx + dstW <= srcW &&
    intVy + dstH <= srcH
  ) {
    const out = new Uint8Array(dstW * dstH * 4);
    const rowBytes = dstW * 4;
    for (let y = 0; y < dstH; y++) {
      const srcOff = ((intVy + y) * srcW + intVx) * 4;
      out.set(srcRgba.subarray(srcOff, srcOff + rowBytes), y * rowBytes);
    }
    return out;
  }

  // Precompute horizontal 4-tap Catmull-Rom indices (in byte offsets) & weights
  const xIdx = new Int32Array(dstW * 4);
  const xW = new Float32Array(dstW * 4);
  const scaleX = vw / dstW;
  const maxSrcX = srcW - 1;

  for (let dx = 0; dx < dstW; dx++) {
    const sx = vx + (dx + 0.5) * scaleX - 0.5;
    const ix = Math.floor(sx);
    const t = sx - ix;
    const t2 = t * t;
    const t3 = t2 * t;

    const base = dx * 4;
    xIdx[base] = clamp(ix - 1, 0, maxSrcX) * 4;
    xIdx[base + 1] = clamp(ix, 0, maxSrcX) * 4;
    xIdx[base + 2] = clamp(ix + 1, 0, maxSrcX) * 4;
    xIdx[base + 3] = clamp(ix + 2, 0, maxSrcX) * 4;

    xW[base] = -0.5 * t + t2 - 0.5 * t3;
    xW[base + 1] = 1.0 - 2.5 * t2 + 1.5 * t3;
    xW[base + 2] = 0.5 * t + 2.0 * t2 - 1.5 * t3;
    xW[base + 3] = -0.5 * t2 + 0.5 * t3;
  }

  // Separable Catmull-Rom bicubic with a 4-row horizontal ring buffer cache
  // (at most 4 * dstW * 4 floats allocated; rows shared across adjacent dy scanlines
  // are horizontally convolved at most once).
  const scaleY = vh / dstH;
  const maxSrcY = srcH - 1;
  const dstRowStride = dstW * 4;
  const srcRowStride = srcW * 4;
  const rowCache = new Float32Array(4 * dstRowStride);
  const cachedRowIdx = new Int32Array([-1, -1, -1, -1]);
  const ywBuf = new Float32Array(4);

  function getHorizRowOffset(sy) {
    const slot = sy & 3;
    const hRowOff = slot * dstRowStride;
    if (cachedRowIdx[slot] !== sy) {
      cachedRowIdx[slot] = sy;
      const sRowOff = sy * srcRowStride;
      for (let dx = 0; dx < dstW; dx++) {
        const b = dx * 4;
        const i0 = sRowOff + xIdx[b];
        const i1 = sRowOff + xIdx[b + 1];
        const i2 = sRowOff + xIdx[b + 2];
        const i3 = sRowOff + xIdx[b + 3];
        const w0 = xW[b];
        const w1 = xW[b + 1];
        const w2 = xW[b + 2];
        const w3 = xW[b + 3];

        const hOff = hRowOff + b;
        rowCache[hOff] =
          srcRgba[i0] * w0 + srcRgba[i1] * w1 + srcRgba[i2] * w2 + srcRgba[i3] * w3;
        rowCache[hOff + 1] =
          srcRgba[i0 + 1] * w0 + srcRgba[i1 + 1] * w1 + srcRgba[i2 + 1] * w2 + srcRgba[i3 + 1] * w3;
        rowCache[hOff + 2] =
          srcRgba[i0 + 2] * w0 + srcRgba[i1 + 2] * w1 + srcRgba[i2 + 2] * w2 + srcRgba[i3 + 2] * w3;
        rowCache[hOff + 3] =
          srcRgba[i0 + 3] * w0 + srcRgba[i1 + 3] * w1 + srcRgba[i2 + 3] * w2 + srcRgba[i3 + 3] * w3;
      }
    }
    return hRowOff;
  }

  const dst = new Uint8Array(dstW * dstH * 4);
  for (let dy = 0; dy < dstH; dy++) {
    const sy = vy + (dy + 0.5) * scaleY - 0.5;
    const iy = Math.floor(sy);
    const t = sy - iy;
    const t2 = t * t;
    const t3 = t2 * t;

    const r0 = clamp(iy - 1, 0, maxSrcY);
    const r1 = clamp(iy, 0, maxSrcY);
    const r2 = clamp(iy + 1, 0, maxSrcY);
    const r3 = clamp(iy + 2, 0, maxSrcY);

    ywBuf[0] = -0.5 * t + t2 - 0.5 * t3;
    ywBuf[1] = 1.0 - 2.5 * t2 + 1.5 * t3;
    ywBuf[2] = 0.5 * t + 2.0 * t2 - 1.5 * t3;
    ywBuf[3] = -0.5 * t2 + 0.5 * t3;

    const h0 = getHorizRowOffset(r0);
    const h1 = getHorizRowOffset(r1);
    const h2 = getHorizRowOffset(r2);
    const h3 = getHorizRowOffset(r3);
    const w0 = ywBuf[0];
    const w1 = ywBuf[1];
    const w2 = ywBuf[2];
    const w3 = ywBuf[3];

    const dRowOff = dy * dstRowStride;
    for (let k = 0; k < dstRowStride; k++) {
      const val =
        rowCache[h0 + k] * w0 +
        rowCache[h1 + k] * w1 +
        rowCache[h2 + k] * w2 +
        rowCache[h3 + k] * w3;
      dst[dRowOff + k] = clampByte(val);
    }
  }

  return dst;
}

export function extractRect(item) {
  if (!item || typeof item !== 'object') return null;
  const r = item.rect && typeof item.rect === 'object' ? item.rect : item;
  if (
    typeof r.x !== 'number' ||
    typeof r.y !== 'number' ||
    typeof r.width !== 'number' ||
    typeof r.height !== 'number'
  ) {
    return null;
  }
  return r;
}

function isOverlayActive(item, storyMs, storyDurationMs) {
  if (storyMs === null || storyMs === undefined) return true;
  if (typeof item.start_ms === 'number' && typeof item.end_ms === 'number') {
    if (storyMs >= item.start_ms && storyMs < item.end_ms) return true;
    if (
      typeof storyDurationMs === 'number' &&
      Number.isFinite(storyDurationMs) &&
      storyDurationMs > 0 &&
      storyMs >= item.start_ms &&
      storyMs <= storyDurationMs + 1e-6 &&
      (Math.abs(storyMs - storyDurationMs) <= 1e-6 || storyMs >= Math.floor(storyDurationMs)) &&
      item.end_ms >= Math.floor(storyDurationMs) - 1e-6
    ) {
      return true;
    }
    return false;
  }
  return true;
}

function mapRect(rect, transform) {
  if (!transform) {
    return { x: rect.x, y: rect.y, width: rect.width, height: rect.height };
  }
  const left = transform.left ?? 0;
  const top = transform.top ?? 0;
  const scaleX = transform.scaleX ?? 1;
  const scaleY = transform.scaleY ?? 1;
  return {
    x: (rect.x - left) * scaleX,
    y: (rect.y - top) * scaleY,
    width: rect.width * scaleX,
    height: rect.height * scaleY,
  };
}

/**
 * Apply opaque dark rounded redaction masks (`#111318`) to an RGBA buffer in-place.
 * Guarantees 100% solid opaque coverage of every pixel inside each redacted rectangle.
 *
 * @param {Uint8Array} rgba
 * @param {number} w
 * @param {number} h
 * @param {Array<object>} redactions
 * @param {number | null} [storyMs]
 * @param {{ left?: number, top?: number, scaleX?: number, scaleY?: number } | null} [transform]
 * @param {{ preResample?: boolean }} [options]
 * @returns {Uint8Array}
 */
export function applyRedactionsRGBA(
  rgba,
  w,
  h,
  redactions,
  storyMs = null,
  transform = null,
  options = {}
) {
  if (!Array.isArray(redactions) || redactions.length === 0) return rgba;
  const [mr, mg, mb, ma] = REDACTION_RGBA;
  const preResample = Boolean(options.preResample);
  const storyDurationMs = options.storyDurationMs;

  for (const item of redactions) {
    if (!isOverlayActive(item, storyMs, storyDurationMs)) continue;
    const rawRect = extractRect(item);
    if (!rawRect) continue;
    const rect = mapRect(rawRect, transform);
    if (rect.width <= 0 || rect.height <= 0) continue;

    // Clipped integer bounding box guaranteeing 100% opaque coverage of the entire rect
    const ix0 = Math.max(0, Math.floor(rect.x));
    const iy0 = Math.max(0, Math.floor(rect.y));
    const ix1 = Math.min(w, Math.ceil(rect.x + rect.width));
    const iy1 = Math.min(h, Math.ceil(rect.y + rect.height));
    if (ix0 >= ix1 || iy0 >= iy1) continue;

    if (!preResample) {
      // Draw crisp anti-aliased rounded mask expanded outward so inner rect corners are 100% solid
      const radius = Math.min(6, Math.max(0, Math.floor(Math.min(rect.width, rect.height) * 0.18)));
      const pad = radius > 0 ? Math.ceil(0.3 * radius + 1.0) : 0;
      fillRoundedRect(
        rgba,
        w,
        h,
        rect.x - pad,
        rect.y - pad,
        rect.width + pad * 2,
        rect.height + pad * 2,
        radius,
        REDACTION_RGBA
      );
    }

    // Hard solid stamp across the entire mapped rect to guarantee zero corner/sub-pixel leakage
    for (let py = iy0; py < iy1; py++) {
      const row = py * w;
      for (let px = ix0; px < ix1; px++) {
        const idx = (row + px) * 4;
        rgba[idx] = mr;
        rgba[idx + 1] = mg;
        rgba[idx + 2] = mb;
        rgba[idx + 3] = ma;
      }
    }
  }

  return rgba;
}

function inferStoryDurationFromClips(clips) {
  if (!Array.isArray(clips) || clips.length === 0) return undefined;
  let total = 0;
  for (const c of clips) {
    if (
      !c ||
      typeof c.start_ms !== 'number' ||
      typeof c.end_ms !== 'number' ||
      c.end_ms <= c.start_ms
    ) {
      return undefined;
    }
    const speed = typeof c.speed === 'number' && Number.isFinite(c.speed) && c.speed > 0 ? c.speed : 1;
    total += (c.end_ms - c.start_ms) / speed;
    const rounded = Math.round(total);
    if (Math.abs(total - rounded) <= 1e-6) total = rounded;
  }
  return total > 0 ? total : undefined;
}

/**
 * Compose one video story frame from raw recording RGBA pixels.
 *
 * @param {{
 *   srcRgba: Uint8Array,
 *   srcW: number,
 *   srcH: number,
 *   dstW: number,
 *   dstH: number,
 *   storyMs: number,
 *   sourceState?: { source_ms?: number, clipIndex?: number, speed?: number, fastForwardElapsedSourceMs?: number, fastForwardSpanSourceMs?: number } | null,
 *   screenplay: object,
 *   timeline?: object | null,
 *   storyDurationMs?: number,
 * }} params
 * @returns {Uint8Array}
 */
export function composeFrame({
  srcRgba,
  srcW,
  srcH,
  dstW,
  dstH,
  storyMs,
  sourceState = null,
  screenplay,
  timeline = null,
  storyDurationMs,
}) {
  const edit = screenplay?.edit ?? {};
  const effectiveStoryDurationMs =
    storyDurationMs ?? timeline?.storyDurationMs ?? inferStoryDurationFromClips(edit.clips);
  const style = {
    accent: DEFAULT_ACCENT,
    camera_response_ms: 520,
    cursor_size: 1.0,
    reduced_motion: false,
    ...(edit.style ?? {}),
  };
  const redactions = edit.redactions ?? [];

  // Stage 1: Privacy Pass 1 — redact recording pixels BEFORE bicubic resampling
  let workSrc = srcRgba;
  const hasActiveRedactions = redactions.some((r) =>
    isOverlayActive(r, storyMs, effectiveStoryDurationMs)
  );
  if (hasActiveRedactions) {
    workSrc = new Uint8Array(srcRgba);
    applyRedactionsRGBA(workSrc, srcW, srcH, redactions, storyMs, null, {
      preResample: true,
      storyDurationMs: effectiveStoryDurationMs,
    });
  }

  // Stage 2: Camera evaluation & bicubic resampling
  const cropRect = edit.crop ?? null;
  const viewRect = evaluateCamera(edit.camera, storyMs, style, cropRect, {
    width: srcW,
    height: srcH,
  });
  const rgba = resampleBicubicRGBA(workSrc, srcW, srcH, viewRect, dstW, dstH);

  const transform = {
    left: viewRect.left,
    top: viewRect.top,
    scaleX: dstW / viewRect.width,
    scaleY: dstH / viewRect.height,
  };
  const uiScale = Math.max(0.75, Math.min(2.2, dstH / 540));

  // Stage 3: Highlights
  const highlights = edit.highlights ?? [];
  for (const h of highlights) {
    if (!isOverlayActive(h, storyMs, effectiveStoryDurationMs)) continue;
    const rawRect = extractRect(h);
    if (!rawRect) continue;
    const mapped = mapRect(rawRect, transform);
    let fade = 1;
    if (!style.reduced_motion && typeof h.start_ms === 'number' && typeof h.end_ms === 'number') {
      const fadeMs = Math.min(120, (h.end_ms - h.start_ms) * 0.25);
      if (fadeMs > 0) {
        const dtStart = storyMs - h.start_ms;
        const dtEnd = h.end_ms - storyMs;
        if (dtStart < fadeMs) fade = clamp(dtStart / fadeMs, 0, 1);
        else if (dtEnd < fadeMs) fade = clamp(dtEnd / fadeMs, 0, 1);
      }
    }
    drawHighlightBox(
      rgba,
      dstW,
      dstH,
      mapped.x,
      mapped.y,
      mapped.width,
      mapped.height,
      style.accent,
      fade,
      uiScale
    );
  }

  // Stage 4: Synthetic animated cursor + click ripples
  const mappedEvents = timeline?.mappedEvents ?? screenplay?.recording?.events ?? [];
  const cursor = evaluateCursor(mappedEvents, storyMs, style);
  if (cursor && cursor.visible) {
    const [ar, ag, ab] = parseHexColor(style.accent, 255);
    // Draw click ripples first so cursor stays on top
    for (const rip of cursor.ripples) {
      const rx = (rip.x - transform.left) * transform.scaleX;
      const ry = (rip.y - transform.top) * transform.scaleY;
      const easeOut = 1 - (1 - rip.progress) * (1 - rip.progress);
      const radius = (6 + 24 * easeOut) * uiScale;
      fillCircle(rgba, dstW, dstH, rx, ry, radius, [
        ar,
        ag,
        ab,
        Math.round(70 * rip.alpha),
      ]);
      strokeCircle(rgba, dstW, dstH, rx, ry, radius, Math.max(1.5, 2.2 * uiScale), [
        ar,
        ag,
        ab,
        Math.round(230 * rip.alpha),
      ]);
    }

    const cx = (cursor.x - transform.left) * transform.scaleX;
    const cy = (cursor.y - transform.top) * transform.scaleY;
    drawCursorArrow(rgba, dstW, dstH, cx, cy, cursor.scale * uiScale, cursor.rotation);
  }

  // Compute mapped viewport footprints of active redactions so corner badges avoid colliding with them
  const activeRedactionAvoidRects = [];
  if (hasActiveRedactions) {
    for (const item of redactions) {
      if (!isOverlayActive(item, storyMs, effectiveStoryDurationMs)) continue;
      const rawRect = extractRect(item);
      if (!rawRect) continue;
      const mapped = mapRect(rawRect, transform);
      if (mapped.width <= 0 || mapped.height <= 0) continue;
      const radius = Math.min(
        6,
        Math.max(0, Math.floor(Math.min(mapped.width, mapped.height) * 0.18))
      );
      const pad = radius > 0 ? Math.ceil(0.3 * radius + 1.0) : 0;
      activeRedactionAvoidRects.push({
        x: mapped.x - pad,
        y: mapped.y - pad,
        width: mapped.width + pad * 2,
        height: mapped.height + pad * 2,
      });
    }
  }

  // Stage 5: Input badges (shortcuts & safe typing summaries), shifted clear of active redactions
  const platform = screenplay?.recording?.platform ?? 'macos';
  const badges = evaluateInputBadges(mappedEvents, storyMs, platform);
  if (badges.length > 0) {
    drawInputBadges(rgba, dstW, dstH, badges, style.accent, uiScale, activeRedactionAvoidRects);
  }

  // Stage 6: Fast-forward indicator (`>>` + elapsed seconds when accelerated span > 10s)
  if (sourceState && sourceState.speed > 1) {
    drawFastForwardBadge(
      rgba,
      dstW,
      dstH,
      sourceState,
      style.accent,
      uiScale,
      activeRedactionAvoidRects
    );
  }

  // Stage 7: Captions (bottom-center frosted pill)
  const captions = edit.captions ?? [];
  for (const cap of captions) {
    if (!isOverlayActive(cap, storyMs, effectiveStoryDurationMs)) continue;
    let fade = 1;
    if (!style.reduced_motion && typeof cap.start_ms === 'number' && typeof cap.end_ms === 'number') {
      const fadeMs = Math.min(120, (cap.end_ms - cap.start_ms) * 0.2);
      if (fadeMs > 0) {
        const dtStart = storyMs - cap.start_ms;
        const dtEnd = cap.end_ms - storyMs;
        if (dtStart < fadeMs) fade = clamp(dtStart / fadeMs, 0, 1);
        else if (dtEnd < fadeMs) fade = clamp(dtEnd / fadeMs, 0, 1);
      }
    }
    drawCaptionPill(rgba, dstW, dstH, cap.text, fade, uiScale);
  }

  // Stage 8: Privacy Pass 2 — re-apply redactions in viewport space AFTER all overlays
  if (hasActiveRedactions) {
    applyRedactionsRGBA(rgba, dstW, dstH, redactions, storyMs, transform, {
      storyDurationMs: effectiveStoryDurationMs,
    });
  }

  return rgba;
}
