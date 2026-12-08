import assert from 'node:assert/strict';
import test from 'node:test';

import { annotatePngBuffer, stitchComparisonPng } from '../src/compositor/annotate.mjs';
import { drawText, measureText, wrapText } from '../src/compositor/font.mjs';
import { evaluateCamera, evaluateCursor, evaluateInputBadges } from '../src/compositor/motion.mjs';
import {
  REDACTION_RGBA,
  applyRedactionsRGBA,
  composeFrame,
  resampleBicubicRGBA,
} from '../src/compositor/overlay.mjs';
import { decodePng, encodePng } from '../src/compositor/png.mjs';
import { validateScreenplaySchema } from '../src/schema/screenplay.mjs';
import { buildTimeline, storyTimeToSource } from '../src/schema/timeline.mjs';

function makeSolidRgba(w, h, r, g, b, a = 255) {
  const buf = new Uint8Array(w * h * 4);
  for (let i = 0; i < buf.length; i += 4) {
    buf[i] = r;
    buf[i + 1] = g;
    buf[i + 2] = b;
    buf[i + 3] = a;
  }
  return buf;
}

function paintRect(rgba, w, h, rx, ry, rw, rh, r, g, b, a = 255) {
  for (let y = Math.max(0, ry); y < Math.min(h, ry + rh); y++) {
    for (let x = Math.max(0, rx); x < Math.min(w, rx + rw); x++) {
      const idx = (y * w + x) * 4;
      rgba[idx] = r;
      rgba[idx + 1] = g;
      rgba[idx + 2] = b;
      rgba[idx + 3] = a;
    }
  }
}

function getPixel(rgba, w, x, y) {
  const idx = (y * w + x) * 4;
  return [rgba[idx], rgba[idx + 1], rgba[idx + 2], rgba[idx + 3]];
}

function countDifferentPixels(a, b, x0, y0, x1, y1, w) {
  let diff = 0;
  for (let y = y0; y < y1; y++) {
    for (let x = x0; x < x1; x++) {
      const idx = (y * w + x) * 4;
      if (
        a[idx] !== b[idx] ||
        a[idx + 1] !== b[idx + 1] ||
        a[idx + 2] !== b[idx + 2] ||
        a[idx + 3] !== b[idx + 3]
      ) {
        diff++;
      }
    }
  }
  return diff;
}

// ============================================================================
// 1. PNG codec tests
// ============================================================================
test('PNG encoder/decoder round-trips RGBA across all 5 scanline filters + adaptive', () => {
  const w = 47;
  const h = 31;
  const src = new Uint8Array(w * h * 4);
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const i = (y * w + x) * 4;
      src[i] = (x * 7 + y * 13) & 0xff;
      src[i + 1] = (x * 19 ^ y * 5) & 0xff;
      src[i + 2] = (255 - x * 3 + y * 11) & 0xff;
      src[i + 3] = (x + y) % 5 === 0 ? 128 : 255;
    }
  }

  for (const filter of ['none', 'sub', 'up', 'average', 'paeth', 'adaptive']) {
    const encoded = encodePng(src, w, h, { filter });
    assert.ok(Buffer.isBuffer(encoded));
    // Verify PNG signature
    assert.deepEqual(
      Array.from(encoded.subarray(0, 8)),
      [137, 80, 78, 71, 13, 10, 26, 10],
      `PNG signature valid for filter=${filter}`
    );

    const decoded = decodePng(encoded);
    assert.equal(decoded.width, w);
    assert.equal(decoded.height, h);
    assert.equal(decoded.colorType, 6);
    assert.equal(decoded.bitDepth, 8);
    assert.deepEqual(decoded.rgba, src, `Exact RGBA round-trip failed for filter=${filter}`);
  }
});

test('PNG encoder/decoder supports 8-bit RGB (3 channels) and rejects corrupt signatures', () => {
  const w = 16;
  const h = 12;
  const rgb = new Uint8Array(w * h * 3);
  for (let i = 0; i < w * h; i++) {
    rgb[i * 3] = (i * 5) & 0xff;
    rgb[i * 3 + 1] = (i * 9) & 0xff;
    rgb[i * 3 + 2] = (i * 17) & 0xff;
  }

  const encoded = encodePng(rgb, w, h, { channels: 3, filter: 'paeth' });
  const decoded = decodePng(encoded);
  assert.equal(decoded.width, w);
  assert.equal(decoded.height, h);
  assert.equal(decoded.colorType, 2);
  for (let i = 0; i < w * h; i++) {
    assert.equal(decoded.rgba[i * 4], rgb[i * 3]);
    assert.equal(decoded.rgba[i * 4 + 1], rgb[i * 3 + 1]);
    assert.equal(decoded.rgba[i * 4 + 2], rgb[i * 3 + 2]);
    assert.equal(decoded.rgba[i * 4 + 3], 255);
  }

  assert.throws(() => decodePng(Buffer.from('not a png file at all!!!!!!!')), /bad signature/i);
});

// ============================================================================
// 2. Built-in vector font tests
// ============================================================================
test('Built-in font renders ASCII and special symbols with anti-aliasing and wraps lines', () => {
  const w = 420;
  const h = 80;
  const rgba = makeSolidRgba(w, h, 10, 12, 18, 255);
  const sample = '⌘ ⇧ ⌥ ⌃ ⏎ ⌫ ⇥ ↑ ↓ ← → >> Hello 123!';
  const m = measureText(sample, 18);
  assert.ok(m.width > 120 && m.height > 15);

  drawText(rgba, w, h, sample, 12, 40, 18, [255, 255, 255, 255], { baseline: 'middle' });

  let brightPixels = 0;
  let aaPixels = 0;
  for (let i = 0; i < rgba.length; i += 4) {
    if (rgba[i] > 200) brightPixels++;
    else if (rgba[i] > 20 && rgba[i] <= 200) aaPixels++;
  }
  assert.ok(brightPixels > 200, `Expected crisp glyph pixels, got ${brightPixels}`);
  assert.ok(aaPixels > 50, `Expected anti-aliased edge pixels, got ${aaPixels}`);

  const lines = wrapText('Curved cursor clicks and smooth camera zoom demo', 18, 160);
  assert.ok(lines.length >= 2, `Expected text wrapping into >=2 lines, got ${lines.length}`);
});

// ============================================================================
// 3. Motion evaluator tests (camera, cursor, input badges)
// ============================================================================
test('evaluateCamera smooths critically-damped zoom, clamps to crop, and obeys reduced_motion', () => {
  const fullDims = { width: 960, height: 540 };
  const keyframes = [
    { at_ms: 0, center: { x: 480, y: 270 }, zoom: 1.0 },
    { at_ms: 1000, center: { x: 100, y: 80 }, zoom: 2.0 },
    { at_ms: 3000, center: { x: 480, y: 270 }, zoom: 1.0 },
  ];

  // At t=0: full frame
  const v0 = evaluateCamera(keyframes, 0, { camera_response_ms: 520 }, null, fullDims);
  assert.equal(v0.zoom, 1.0);
  assert.equal(v0.left, 0);
  assert.equal(v0.top, 0);
  assert.equal(v0.width, 960);
  assert.equal(v0.height, 540);

  // Mid-transition at t=1260: smoothly zooming in, no overshoot
  const vMid = evaluateCamera(keyframes, 1260, { camera_response_ms: 520 }, null, fullDims);
  assert.ok(vMid.zoom > 1.2 && vMid.zoom < 1.98, `Expected smooth intermediate zoom, got ${vMid.zoom}`);
  assert.ok(vMid.left >= 0 && vMid.top >= 0);

  // Settled at t=2600: near zoom 2.0 and clamped inside [0, 960] x [0, 540]
  const vSettled = evaluateCamera(keyframes, 2600, { camera_response_ms: 520 }, null, fullDims);
  assert.ok(Math.abs(vSettled.zoom - 2.0) < 0.01, `Expected settled zoom ~2.0, got ${vSettled.zoom}`);
  assert.equal(vSettled.left, 0, 'Viewport left should clamp at 0 when center is near left edge');
  assert.equal(vSettled.top, 0, 'Viewport top should clamp at 0 when center is near top edge');

  // With cropRect, viewport must stay inside cropRect
  const crop = { x: 80, y: 40, width: 800, height: 450 };
  const vCrop = evaluateCamera(keyframes, 2600, { camera_response_ms: 520 }, crop, fullDims);
  assert.ok(vCrop.left >= crop.x && vCrop.left + vCrop.width <= crop.x + crop.width + 1e-6);
  assert.ok(vCrop.top >= crop.y && vCrop.top + vCrop.height <= crop.y + crop.height + 1e-6);

  // reduced_motion keeps crop region centered at zoom 1
  const vReduced = evaluateCamera(
    keyframes,
    2000,
    { camera_response_ms: 520, reduced_motion: true },
    crop,
    fullDims
  );
  assert.equal(vReduced.zoom, 1);
  assert.equal(vReduced.left, crop.x);
  assert.equal(vReduced.top, crop.y);
  assert.equal(vReduced.width, crop.width);
  assert.equal(vReduced.height, crop.height);
});

test('evaluateCursor returns null without pointer events and animates curves, bounce, and ripples', () => {
  // Non-pointer events only -> null
  assert.equal(
    evaluateCursor([{ type: 'shortcut', story_ms: 200, key: 'K', modifiers: ['CMD'] }], 300, {}),
    null
  );

  const events = [
    { type: 'move', story_ms: 0, position: { x: 100, y: 200 } },
    { type: 'click', story_ms: 1000, position: { x: 500, y: 200 }, button: 'left' },
    { type: 'double_click', story_ms: 2000, position: { x: 300, y: 350 }, button: 'left' },
  ];

  // Mid-travel has natural arc (y deviates slightly from 200) and non-zero velocity tilt
  const mid = evaluateCursor(events, 500, { reduced_motion: false });
  assert.ok(mid && mid.visible);
  assert.ok(mid.x > 250 && mid.x < 350);
  assert.notEqual(Math.round(mid.y), 200, 'Curved pointer path should arc slightly off straight line');
  assert.ok(Math.abs(mid.rotation) > 0.01, 'Moving cursor should have velocity tilt');

  // Under reduced_motion: straight line, zero rotation, no press bounce
  const midReduced = evaluateCursor(events, 500, { reduced_motion: true });
  assert.equal(midReduced.rotation, 0);
  assert.ok(Math.abs(midReduced.y - 200) < 0.01);

  // Click press bounce & ripple shortly after t=1000
  const atClick = evaluateCursor(events, 1045, { reduced_motion: false });
  assert.ok(atClick.pressScale < 0.9, `Expected click press scale < 0.9, got ${atClick.pressScale}`);
  assert.ok(atClick.rippleProgress > 0 && atClick.rippleProgress < 1);
  assert.equal(atClick.ripples.length, 1);

  // Double-click generates two concentric ripples after 130ms
  const atDbl = evaluateCursor(events, 2180, { reduced_motion: false });
  assert.equal(atDbl.ripples.length, 2);
});

test('evaluateInputBadges formats macOS vs Windows/Linux shortcuts and all typing display modes', () => {
  const events = [
    { type: 'shortcut', story_ms: 500, modifiers: ['CMD', 'SHIFT'], key: 'K' },
    { type: 'typing', story_ms: 2500, display: { mode: 'protected' } },
    { type: 'typing', story_ms: 4500, display: { mode: 'count', characters: 14 } },
    { type: 'typing', story_ms: 6500, display: { mode: 'text', text: 'open-capture' } },
  ];

  const macBadges = evaluateInputBadges(events, 800, 'macos');
  assert.equal(macBadges.length, 1);
  assert.equal(macBadges[0].label, '⌘ ⇧ K');
  assert.equal(macBadges[0].opacity, 1);

  const winBadges = evaluateInputBadges(events, 800, 'windows');
  assert.equal(winBadges[0].label, 'Super + Shift + K');

  // Expired after 1400ms window
  assert.equal(evaluateInputBadges(events, 1950, 'macos').length, 0);

  // Typing modes
  const prot = evaluateInputBadges(events, 2800, 'macos');
  assert.equal(prot[0].label, 'Protected input');
  assert.equal(prot[0].isProtected, true);

  const cnt = evaluateInputBadges(events, 4800, 'macos');
  assert.equal(cnt[0].label, 'Typed 14 chars');

  const txt = evaluateInputBadges(events, 6800, 'macos');
  assert.equal(txt[0].label, 'open-capture');
});

// ============================================================================
// 4. Compositor + Double-pass Privacy Redaction + Bicubic tests
// ============================================================================
test('composeFrame enforces double-pass privacy redaction with ZERO bleed across zoom and overlapping overlays', () => {
  const srcW = 320;
  const srcH = 180;
  const dstW = 320;
  const dstH = 180;

  // Pure white background with a bright pure-red secret box at [100, 60, 80, 40]
  const src = makeSolidRgba(srcW, srcH, 255, 255, 255, 255);
  paintRect(src, srcW, srcH, 100, 60, 80, 40, 255, 0, 0, 255);

  const rawPlan = {
    version: 1,
    recording: {
      path: 'test.webm',
      platform: 'macos',
      dimensions: { width: srcW, height: srcH },
      events: [
        { type: 'move', source_ms: 0, position: { x: 140, y: 80 } },
        { type: 'click', source_ms: 1500, position: { x: 140, y: 80 } },
      ],
    },
    edit: {
      clips: [{ start_ms: 0, end_ms: 4000, speed: 1 }],
      cover: { at_ms: 1500 },
      camera: [
        { at_ms: 0, center: { x: 160, y: 90 }, zoom: 1.0 },
        { at_ms: 200, center: { x: 140, y: 80 }, zoom: 1.6 },
      ],
      // Deliberately overlap highlight & caption right across the redacted region!
      highlights: [
        { start_ms: 0, end_ms: 4000, rect: { x: 90, y: 50, width: 100, height: 60 } },
      ],
      captions: [
        { start_ms: 0, end_ms: 4000, text: 'Caption overlapping zoomed view' },
      ],
      redactions: [
        { start_ms: 0, end_ms: 4000, rect: { x: 100, y: 60, width: 80, height: 40 } },
      ],
      style: { accent: '#4a8fff', camera_response_ms: 100 },
    },
    render: { width: dstW, height: dstH, fps: 30 },
  };

  const validation = validateScreenplaySchema(rawPlan);
  assert.equal(validation.valid, true, JSON.stringify(validation.errors));
  const timeline = buildTimeline(validation.normalized, {
    width: srcW,
    height: srcH,
    duration_ms: 4000,
    fps: 30,
    audio_streams: 0,
  });

  const storyMs = 1540; // Zoom settled at 1.6x, click ripple active right on top of redacted rect!
  const sourceState = storyTimeToSource(timeline, storyMs);
  const out = composeFrame({
    srcRgba: src,
    srcW,
    srcH,
    dstW,
    dstH,
    storyMs,
    sourceState,
    screenplay: validation.normalized,
    timeline,
  });

  // Compute exact expected mapped redaction rectangle in output viewport
  const viewRect = evaluateCamera(
    validation.normalized.edit.camera,
    storyMs,
    validation.normalized.edit.style,
    null,
    { width: srcW, height: srcH }
  );
  assert.ok(viewRect.zoom > 1.55, 'Camera should be zoomed in');

  const scaleX = dstW / viewRect.width;
  const scaleY = dstH / viewRect.height;
  const rx0 = Math.max(0, Math.floor((100 - viewRect.left) * scaleX));
  const ry0 = Math.max(0, Math.floor((60 - viewRect.top) * scaleY));
  const rx1 = Math.min(dstW, Math.ceil((180 - viewRect.left) * scaleX));
  const ry1 = Math.min(dstH, Math.ceil((100 - viewRect.top) * scaleY));

  // Verify 100% of every single pixel inside the mapped redacted rectangle is solid #111318
  for (let y = ry0; y < ry1; y++) {
    for (let x = rx0; x < rx1; x++) {
      const px = getPixel(out, dstW, x, y);
      assert.deepEqual(
        px,
        Array.from(REDACTION_RGBA),
        `Redacted pixel (${x},${y}) leaked or was overlapped: got ${JSON.stringify(px)}`
      );
    }
  }

  // Verify ZERO red bleed anywhere outside the mask (the original source had pure red [255,0,0])
  for (let y = 0; y < dstH; y++) {
    for (let x = 0; x < dstW; x++) {
      const [r, g, b] = getPixel(out, dstW, x, y);
      // Red channel must never significantly exceed green/blue (no red leakage from the secret box!)
      assert.ok(
        r - g < 15 && r - b < 15,
        `Detected red secret bleed at (${x},${y}): rgb(${r},${g},${b})`
      );
    }
  }

  // Verify original src buffer was NOT mutated by composeFrame
  assert.deepEqual(getPixel(src, srcW, 120, 75), [255, 0, 0, 255]);
});

test('composeFrame draws highlights, cursor, input badges, fast-forward pill, and captions', () => {
  const w = 640;
  const h = 360;
  const base = makeSolidRgba(w, h, 240, 244, 248, 255);

  const screenplay = {
    version: 1,
    recording: {
      path: 'demo.webm',
      platform: 'macos',
      dimensions: { width: w, height: h },
      events: [
        { type: 'move', source_ms: 0, story_ms: 0, position: { x: 160, y: 120 } },
        { type: 'click', source_ms: 500, story_ms: 500, position: { x: 260, y: 140 }, button: 'left' },
        { type: 'shortcut', source_ms: 400, story_ms: 400, modifiers: ['CMD'], key: 'K' },
      ],
    },
    edit: {
      clips: [{ start_ms: 0, end_ms: 15000, speed: 4.0 }],
      cover: { at_ms: 500 },
      camera: [],
      highlights: [{ start_ms: 0, end_ms: 2000, rect: { x: 40, y: 200, width: 140, height: 60 } }],
      captions: [{ start_ms: 0, end_ms: 2000, text: 'Fast-forward with shortcut badge' }],
      redactions: [],
      style: { accent: '#58c98a', camera_response_ms: 520, cursor_size: 1.0, reduced_motion: false },
    },
    render: { width: w, height: h, fps: 30 },
  };

  const out = composeFrame({
    srcRgba: base,
    srcW: w,
    srcH: h,
    dstW: w,
    dstH: h,
    storyMs: 550,
    sourceState: {
      source_ms: 12000,
      clipIndex: 0,
      speed: 4.0,
      fastForwardElapsedSourceMs: 12000,
      fastForwardSpanSourceMs: 15000,
    },
    screenplay,
    timeline: { mappedEvents: screenplay.recording.events },
  });

  // 1. Highlight box region modified
  assert.ok(countDifferentPixels(base, out, 35, 195, 185, 265, w) > 500, 'Highlight should draw');
  // 2. Cursor + click ripple around (260, 140) modified
  assert.ok(countDifferentPixels(base, out, 235, 115, 295, 175, w) > 200, 'Cursor/ripple should draw');
  // 3. Top-left fast-forward pill modified
  assert.ok(countDifferentPixels(base, out, 10, 10, 120, 60, w) > 300, 'Fast-forward badge should draw');
  // 4. Top-right input shortcut badge modified
  assert.ok(countDifferentPixels(base, out, 500, 10, 630, 65, w) > 300, 'Input badge should draw');
  // 5. Bottom-center caption pill modified
  assert.ok(countDifferentPixels(base, out, 140, 295, 500, 355, w) > 1000, 'Caption pill should draw');
});

test('composeFrame shifts top-right input badges below top-right redactions without overlap', () => {
  const w = 960;
  const h = 540;
  const base = makeSolidRgba(w, h, 240, 244, 248, 255);

  const screenplay = {
    version: 1,
    recording: {
      path: 'demo.webm',
      platform: 'macos',
      dimensions: { width: w, height: h },
      events: [
        { type: 'shortcut', source_ms: 400, story_ms: 400, modifiers: ['CMD'], key: 'K' },
      ],
    },
    edit: {
      clips: [{ start_ms: 0, end_ms: 3000, speed: 1.0 }],
      cover: { at_ms: 500 },
      camera: [],
      highlights: [],
      captions: [],
      redactions: [{ start_ms: 0, end_ms: 3000, rect: { x: 708, y: 10, width: 234, height: 36 } }],
      style: { accent: '#4a8fff', camera_response_ms: 520, cursor_size: 1.0, reduced_motion: false },
    },
    render: { width: w, height: h, fps: 30 },
  };

  const out = composeFrame({
    srcRgba: base,
    srcW: w,
    srcH: h,
    dstW: w,
    dstH: h,
    storyMs: 650,
    sourceState: { source_ms: 650, clipIndex: 0, speed: 1.0, fastForwardElapsedSourceMs: 0 },
    screenplay,
    timeline: { mappedEvents: screenplay.recording.events },
  });

  // 1. Redacted region [708..942) x [10..46) remains 100% solid #111318
  for (let y = 10; y < 46; y++) {
    for (let x = 708; x < 942; x++) {
      assert.deepEqual(getPixel(out, w, x, y), Array.from(REDACTION_RGBA));
    }
  }

  // 2. Shortcut badge shifted cleanly below the redaction (y in [58..110], right side)
  const shiftedDiff = countDifferentPixels(base, out, 840, 58, 950, 110, w);
  assert.ok(
    shiftedDiff > 400,
    `Expected shortcut badge rendered below top-right redaction, got ${shiftedDiff} changed pixels`
  );

  // 3. Clean background strip between redaction outer edge (y=49) and shifted badge (y=54..57)
  //    has no accent border bleed from an overlapped badge
  for (let x = 860; x < 942; x++) {
    const [r, g, b] = getPixel(out, w, x, 53);
    assert.ok(b - r < 20, `Unexpected accent bleed at (${x}, 53): rgb(${r},${g},${b})`);
  }
});

test('drawCaptionPill constrains very long captions inside narrow/compact frames without edge clipping', () => {
  const longCaption =
    'Verifying a super long 280+ character caption with Unicode symbols ⌘ ⇧ ⌥ ⌃, quotes "hello", `code`, and emoji 🎉 across compact narrow frames so the pill truncates cleanly with an ellipsis instead of clipping off the bottom, top, left, or right edges of the output canvas!';

  for (const [w, h] of [
    [320, 240],
    [320, 180],
    [240, 180],
  ]) {
    const base = makeSolidRgba(w, h, 240, 244, 248, 255);
    const screenplay = {
      version: 1,
      recording: { path: 'demo.webm', platform: 'macos', dimensions: { width: w, height: h }, events: [] },
      edit: {
        clips: [{ start_ms: 0, end_ms: 2000, speed: 1.0 }],
        cover: { at_ms: 0 },
        camera: [],
        highlights: [],
        captions: [{ start_ms: 0, end_ms: 2000, text: longCaption }],
        redactions: [],
        style: { accent: '#4a8fff', camera_response_ms: 520, cursor_size: 1.0, reduced_motion: false },
      },
      render: { width: w, height: h, fps: 30 },
    };

    const out = composeFrame({
      srcRgba: base,
      srcW: w,
      srcH: h,
      dstW: w,
      dstH: h,
      storyMs: 500,
      sourceState: { source_ms: 500, clipIndex: 0, speed: 1.0, fastForwardElapsedSourceMs: 0 },
      screenplay,
      timeline: { mappedEvents: [] },
    });

    // Top row (y=0), bottom row (y=h-1), left col (x=0), right col (x=w-1) must remain completely untouched
    for (let x = 0; x < w; x++) {
      assert.deepEqual(getPixel(out, w, x, 0), [240, 244, 248, 255], `Top edge clipped on ${w}x${h} at x=${x}`);
      assert.deepEqual(
        getPixel(out, w, x, h - 1),
        [240, 244, 248, 255],
        `Bottom edge clipped on ${w}x${h} at x=${x}`
      );
    }
    for (let y = 0; y < h; y++) {
      assert.deepEqual(getPixel(out, w, 0, y), [240, 244, 248, 255], `Left edge clipped on ${w}x${h} at y=${y}`);
      assert.deepEqual(
        getPixel(out, w, w - 1, y),
        [240, 244, 248, 255],
        `Right edge clipped on ${w}x${h} at y=${y}`
      );
    }
    // Caption must actually have rendered inside the safe interior
    assert.ok(countDifferentPixels(base, out, 10, 10, w - 10, h - 10, w) > 500);
  }
});

test('resampleBicubicRGBA preserves solid colors and scales smoothly', () => {
  const src = makeSolidRgba(40, 30, 64, 128, 192, 255);
  const zoomed = resampleBicubicRGBA(src, 40, 30, { left: 5.5, top: 3.25, width: 20, height: 15 }, 60, 45);
  assert.equal(zoomed.length, 60 * 45 * 4);
  for (let i = 0; i < zoomed.length; i += 4) {
    assert.equal(zoomed[i], 64);
    assert.equal(zoomed[i + 1], 128);
    assert.equal(zoomed[i + 2], 192);
    assert.equal(zoomed[i + 3], 255);
  }
});

// ============================================================================
// 5. Static screenshot annotator & Before/After stitcher tests
// ============================================================================
test('annotatePngBuffer draws highlights, caption, and redactions LAST (privacy guarantee)', () => {
  const w = 400;
  const h = 240;
  const raw = makeSolidRgba(w, h, 245, 247, 250, 255);
  paintRect(raw, w, h, 150, 170, 100, 50, 255, 20, 20, 255); // Secret near caption area
  const inputPng = encodePng(raw, w, h);

  const result = annotatePngBuffer(inputPng, {
    accent: '#ef6b73',
    caption: 'Verify redaction stays on top of caption',
    highlights: [{ x: 30, y: 30, width: 100, height: 60 }],
    redactions: [{ x: 150, y: 170, width: 100, height: 50 }],
  });

  assert.equal(result.width, w);
  assert.equal(result.height, h);
  assert.ok(Buffer.isBuffer(result.pngBuffer));

  const decoded = decodePng(result.pngBuffer);
  // Highlight modified top-left region
  assert.ok(countDifferentPixels(raw, decoded.rgba, 25, 25, 135, 95, w) > 300);
  // Every single pixel inside redaction [150..250) x [170..220) MUST be solid #111318
  for (let y = 170; y < 220; y++) {
    for (let x = 150; x < 250; x++) {
      assert.deepEqual(getPixel(decoded.rgba, w, x, y), Array.from(REDACTION_RGBA));
    }
  }
});

test('stitchComparisonPng stitches two PNGs of different heights into a valid labeled side-by-side PNG', () => {
  const beforeRgba = makeSolidRgba(200, 120, 220, 80, 80, 255);
  const afterRgba = makeSolidRgba(240, 180, 70, 190, 120, 255);
  const beforePng = encodePng(beforeRgba, 200, 120);
  const afterPng = encodePng(afterRgba, 240, 180);

  const stitched = stitchComparisonPng(beforePng, afterPng, {
    beforeLabel: 'Old UI',
    afterLabel: 'New UI',
  });

  assert.ok(Buffer.isBuffer(stitched.pngBuffer));
  // Left image scales from 200x120 -> 300x180 to match 180px height; total width > 300 + 240
  assert.ok(stitched.width > 540, `Expected stitched width > 540, got ${stitched.width}`);
  assert.ok(stitched.height > 200, `Expected stitched height > 200, got ${stitched.height}`);

  const decoded = decodePng(stitched.pngBuffer);
  assert.equal(decoded.width, stitched.width);
  assert.equal(decoded.height, stitched.height);

  // Sample interior of left panel (reddish) and right panel (greenish)
  const leftSample = getPixel(decoded.rgba, decoded.width, 100, decoded.height - 60);
  const rightSample = getPixel(decoded.rgba, decoded.width, decoded.width - 100, decoded.height - 60);
  assert.ok(leftSample[0] > 180 && leftSample[1] < 110, `Expected left panel reddish, got ${leftSample}`);
  assert.ok(rightSample[1] > 150 && rightSample[0] < 100, `Expected right panel greenish, got ${rightSample}`);
});
