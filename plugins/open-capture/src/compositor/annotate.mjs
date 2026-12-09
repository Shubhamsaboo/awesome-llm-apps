/**
 * Static PNG screenshot annotator and side-by-side Before/After comparison stitcher.
 * Zero external dependencies — built on pure-JS PNG codec, vector font, and 2D SDF overlay renderer.
 */

import { drawText, measureText, truncateText } from './font.mjs';
import {
  applyRedactionsRGBA,
  drawCaptionPill,
  drawHighlightBox,
  extractRect,
  fillCircle,
  fillRoundedRect,
  parseHexColor,
  resampleBicubicRGBA,
  strokeRoundedRect,
} from './overlay.mjs';
import { decodePng, encodePng } from './png.mjs';

const DEFAULT_ACCENT = '#4a8fff';
const MAX_STITCH_DIMENSION = 16384;
const MAX_STITCH_PIXELS = 67_108_864;
const MAX_HEADER_LABEL_CHARS = 256;

function validateAnnotationRects(list, fieldName, imgW, imgH) {
  if (list === undefined || list === null) return [];
  if (!Array.isArray(list)) {
    throw new Error(`Invalid ${fieldName}: expected an array of rectangles.`);
  }
  const validated = [];
  for (let i = 0; i < list.length; i++) {
    const rect = extractRect(list[i]);
    const rectPath = `/${fieldName}/${i}`;
    if (
      !rect ||
      !Number.isFinite(rect.x) ||
      !Number.isFinite(rect.y) ||
      !Number.isFinite(rect.width) ||
      !Number.isFinite(rect.height)
    ) {
      throw new Error(
        `Invalid ${fieldName} rectangle at ${rectPath}: coordinates (${JSON.stringify(list[i])}) must be finite numbers within decoded PNG bounds ${imgW}x${imgH}.`
      );
    }
    if (
      rect.x < 0 ||
      rect.y < 0 ||
      rect.width <= 0 ||
      rect.height <= 0 ||
      rect.x + rect.width > imgW ||
      rect.y + rect.height > imgH
    ) {
      throw new Error(
        `Out-of-bounds ${fieldName} rectangle at ${rectPath}: (${rect.x}, ${rect.y}, ${rect.width}x${rect.height}) exceeds decoded PNG dimensions ${imgW}x${imgH}.`
      );
    }
    validated.push(rect);
  }
  return validated;
}

/**
 * Annotate a PNG screenshot buffer with highlights, an optional caption bar, and opaque redactions.
 * Privacy invariant: redactions are always drawn LAST so nothing can overlap or leak them.
 *
 * @param {Buffer | Uint8Array} pngBuffer
 * @param {{
 *   caption?: string | null,
 *   highlights?: Array<{ x: number, y: number, width: number, height: number } | { rect: { x: number, y: number, width: number, height: number } }>,
 *   redactions?: Array<{ x: number, y: number, width: number, height: number } | { rect: { x: number, y: number, width: number, height: number } }>,
 *   accent?: string,
 * }} [annotations]
 * @returns {{ pngBuffer: Buffer, width: number, height: number }}
 */
export function annotatePngBuffer(pngBuffer, annotations = {}) {
  const { width, height, rgba } = decodePng(pngBuffer);
  const highlights = validateAnnotationRects(annotations?.highlights, 'highlights', width, height);
  const redactions = validateAnnotationRects(annotations?.redactions, 'redactions', width, height);
  const accent = annotations?.accent || DEFAULT_ACCENT;
  const uiScale = Math.max(0.75, Math.min(2.2, height / 540));

  // 1. Highlights
  for (const rect of highlights) {
    drawHighlightBox(rgba, width, height, rect.x, rect.y, rect.width, rect.height, accent, 1, uiScale);
  }

  // 2. Caption bar (bottom-center frosted pill)
  if (typeof annotations?.caption === 'string' && annotations.caption.trim().length > 0) {
    drawCaptionPill(rgba, width, height, annotations.caption, 1, uiScale);
  }

  // 3. Opaque redactions LAST (privacy guarantee)
  if (redactions.length > 0) {
    applyRedactionsRGBA(rgba, width, height, redactions, null, null);
  }

  const outBuf = encodePng(rgba, width, height);
  return { pngBuffer: outBuf, width, height };
}

function blitRgbaOverOpaque(dst, dstW, src, srcW, srcH, dx, dy) {
  const rowBytes = srcW * 4;
  for (let y = 0; y < srcH; y++) {
    const srcOff = y * rowBytes;
    const dstOff = ((dy + y) * dstW + dx) * 4;
    let opaque = true;
    for (let x = 3; x < rowBytes; x += 4) {
      if (src[srcOff + x] !== 255) {
        opaque = false;
        break;
      }
    }
    if (opaque) {
      dst.set(src.subarray(srcOff, srcOff + rowBytes), dstOff);
      continue;
    }
    for (let x = 0; x < rowBytes; x += 4) {
      const alpha = src[srcOff + x + 3];
      if (alpha === 0) continue;
      for (let channel = 0; channel < 3; channel++) {
        const index = dstOff + x + channel;
        dst[index] = Math.round(
          (src[srcOff + x + channel] * alpha + dst[index] * (255 - alpha)) / 255
        );
      }
      // The comparison canvas is opaque; source transparency reveals its background.
      dst[dstOff + x + 3] = 255;
    }
  }
}

function drawHeaderPill(rgba, imgW, imgH, centerX, centerY, label, dotHex, uiScale, panelWidth = imgW) {
  const maxPillW = Math.max(24, panelWidth - 12);
  const fontSize = Math.max(12, Math.round(15 * uiScale));
  const padX = Math.min(Math.round(14 * uiScale), Math.max(4, Math.floor(maxPillW * 0.18)));
  const padY = Math.round(6 * uiScale);
  const dotR = Math.max(3.2, 4 * uiScale);
  const dotGap = Math.round(8 * uiScale);
  const showDot = maxPillW >= Math.ceil(dotR * 2 + padX * 2 + 6);
  const dotBlock = showDot ? dotR * 2 + dotGap : 0;

  const maxTextW = Math.max(0, maxPillW - padX * 2 - dotBlock);
  const displayLabel = truncateText(label, fontSize, maxTextW, {
    weight: 'medium',
    maxChars: MAX_HEADER_LABEL_CHARS,
  });

  const metrics = measureText(displayLabel, fontSize, { weight: 'medium' });
  const pillW = Math.min(maxPillW, Math.max(16, Math.ceil(metrics.width + dotBlock) + padX * 2));
  const pillH = Math.round(fontSize * 1.25) + padY * 2;
  const pillX = Math.round(centerX - pillW / 2);
  const pillY = Math.round(centerY - pillH / 2);
  const radius = Math.min(pillH * 0.5, 12 * uiScale);

  const [dr, dg, db] = parseHexColor(dotHex, 255);

  fillRoundedRect(rgba, imgW, imgH, pillX, pillY, pillW, pillH, radius, [24, 29, 40, 240]);
  strokeRoundedRect(rgba, imgW, imgH, pillX, pillY, pillW, pillH, radius, 1, [dr, dg, db, 140]);
  if (showDot) {
    fillCircle(rgba, imgW, imgH, pillX + padX + dotR, centerY, dotR, [dr, dg, db, 255]);
  }
  if (displayLabel) {
    drawText(
      rgba,
      imgW,
      imgH,
      displayLabel,
      pillX + padX + dotBlock,
      centerY,
      fontSize,
      [244, 246, 251, 255],
      { align: 'left', baseline: 'middle', weight: 'medium' }
    );
  }
}

/**
 * Stitch two PNGs side-by-side with labeled Before/After header pills,
 * matched heights, and a subtle vertical divider.
 *
 * @param {Buffer | Uint8Array} beforePngBuf
 * @param {Buffer | Uint8Array} afterPngBuf
 * @param {{
 *   beforeLabel?: string,
 *   afterLabel?: string,
 *   before_label?: string,
 *   after_label?: string,
 *   gap?: number,
 *   padding?: number,
 *   headerHeight?: number,
 *   background?: string,
 *   accentBefore?: string,
 *   accentAfter?: string,
 * }} [options]
 * @returns {{ pngBuffer: Buffer, width: number, height: number }}
 */
export function stitchComparisonPng(beforePngBuf, afterPngBuf, options = {}) {
  const before = decodePng(beforePngBuf);
  const after = decodePng(afterPngBuf);

  const beforeLabel = options.beforeLabel ?? options.before_label ?? 'Before';
  const afterLabel = options.afterLabel ?? options.after_label ?? 'After';
  const accentBefore = options.accentBefore ?? '#ef6b73';
  const accentAfter = options.accentAfter ?? '#58c98a';
  const [bgR, bgG, bgB] = parseHexColor(options.background ?? '#0d1017', 255);

  const computeLayout = (h) => {
    const lW =
      before.height === h
        ? before.width
        : Math.max(1, Math.round((before.width * h) / before.height));
    const rW =
      after.height === h
        ? after.width
        : Math.max(1, Math.round((after.width * h) / after.height));
    const scale = Math.max(0.75, Math.min(2.0, h / 540));
    const p = options.padding ?? Math.round(16 * scale);
    const g = options.gap ?? Math.round(18 * scale);
    const hH = options.headerHeight ?? Math.round(44 * scale);
    const cW = p * 2 + lW + g + rW;
    const cH = p * 2 + hH + h;
    return {
      leftW: lW,
      rightW: rW,
      uiScale: scale,
      pad: p,
      gap: g,
      headerH: hH,
      canvasW: cW,
      canvasH: cH,
    };
  };

  let targetH = Math.max(before.height, after.height);
  let layout = computeLayout(targetH);
  if (
    layout.canvasW > MAX_STITCH_DIMENSION ||
    layout.canvasH > MAX_STITCH_DIMENSION ||
    layout.canvasW * layout.canvasH > MAX_STITCH_PIXELS
  ) {
    const scaleW = MAX_STITCH_DIMENSION / layout.canvasW;
    const scaleH = MAX_STITCH_DIMENSION / layout.canvasH;
    const scalePx = Math.sqrt(MAX_STITCH_PIXELS / (layout.canvasW * layout.canvasH));
    targetH = Math.max(1, Math.floor(targetH * Math.min(scaleW, scaleH, scalePx)));
    layout = computeLayout(targetH);
    while (
      targetH > 1 &&
      (layout.canvasW > MAX_STITCH_DIMENSION ||
        layout.canvasH > MAX_STITCH_DIMENSION ||
        layout.canvasW * layout.canvasH > MAX_STITCH_PIXELS)
    ) {
      const adjW = MAX_STITCH_DIMENSION / layout.canvasW;
      const adjH = MAX_STITCH_DIMENSION / layout.canvasH;
      const adjPx = Math.sqrt(MAX_STITCH_PIXELS / (layout.canvasW * layout.canvasH));
      const nextH = Math.max(1, Math.floor(targetH * Math.min(adjW, adjH, adjPx) * 0.99));
      targetH = nextH < targetH ? nextH : targetH - 1;
      layout = computeLayout(targetH);
    }
  }

  if (
    layout.canvasW > MAX_STITCH_DIMENSION ||
    layout.canvasH > MAX_STITCH_DIMENSION ||
    layout.canvasW * layout.canvasH > MAX_STITCH_PIXELS
  ) {
    throw new Error(
      `Stitched comparison PNG dimensions ${layout.canvasW}x${layout.canvasH} (${layout.canvasW * layout.canvasH} px) exceed safety limits (max ${MAX_STITCH_DIMENSION}px per side, ${MAX_STITCH_PIXELS} total pixels).`
    );
  }

  const { leftW, rightW, uiScale, pad, gap, headerH, canvasW, canvasH } = layout;

  let leftRgba = before.rgba;
  if (before.height !== targetH || before.width !== leftW) {
    leftRgba = resampleBicubicRGBA(
      before.rgba,
      before.width,
      before.height,
      { left: 0, top: 0, width: before.width, height: before.height },
      leftW,
      targetH
    );
  }

  let rightRgba = after.rgba;
  if (after.height !== targetH || after.width !== rightW) {
    rightRgba = resampleBicubicRGBA(
      after.rgba,
      after.width,
      after.height,
      { left: 0, top: 0, width: after.width, height: after.height },
      rightW,
      targetH
    );
  }

  const canvas = new Uint8Array(canvasW * canvasH * 4);

  // Fill background
  for (let i = 0; i < canvas.length; i += 4) {
    canvas[i] = bgR;
    canvas[i + 1] = bgG;
    canvas[i + 2] = bgB;
    canvas[i + 3] = 255;
  }

  const leftX = pad;
  const rightX = pad + leftW + gap;
  const imgY = pad + headerH;

  // Blit images
  blitRgbaOverOpaque(canvas, canvasW, leftRgba, leftW, targetH, leftX, imgY);
  blitRgbaOverOpaque(canvas, canvasW, rightRgba, rightW, targetH, rightX, imgY);

  // Subtle borders around images
  strokeRoundedRect(canvas, canvasW, canvasH, leftX, imgY, leftW, targetH, 2, 1, [255, 255, 255, 34]);
  strokeRoundedRect(canvas, canvasW, canvasH, rightX, imgY, rightW, targetH, 2, 1, [255, 255, 255, 34]);

  // Subtle vertical divider centered in the gap
  const divX = Math.floor(pad + leftW + gap * 0.5);
  const divY0 = pad + Math.round(headerH * 0.25);
  const divY1 = canvasH - pad;
  for (let y = divY0; y < divY1; y++) {
    const idx = (y * canvasW + divX) * 4;
    canvas[idx] = Math.round(canvas[idx] * 0.8 + 255 * 0.2);
    canvas[idx + 1] = Math.round(canvas[idx + 1] * 0.8 + 255 * 0.2);
    canvas[idx + 2] = Math.round(canvas[idx + 2] * 0.8 + 255 * 0.2);
    canvas[idx + 3] = 255;
  }

  // Labeled header pills
  const headerCenterY = pad + Math.round(headerH * 0.45);
  drawHeaderPill(
    canvas,
    canvasW,
    canvasH,
    leftX + leftW * 0.5,
    headerCenterY,
    beforeLabel,
    accentBefore,
    uiScale,
    leftW
  );
  drawHeaderPill(
    canvas,
    canvasW,
    canvasH,
    rightX + rightW * 0.5,
    headerCenterY,
    afterLabel,
    accentAfter,
    uiScale,
    rightW
  );

  const pngBuffer = encodePng(canvas, canvasW, canvasH);
  return { pngBuffer, width: canvasW, height: canvasH };
}
