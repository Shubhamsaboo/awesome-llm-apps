import assert from "node:assert/strict";
import { execFile } from "node:child_process";
import fs from "node:fs";
import fsp from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { PassThrough } from "node:stream";
import { after, before, describe, it } from "node:test";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";
import { deflateSync } from "node:zlib";

import { annotatePngBuffer, stitchComparisonPng } from "../src/compositor/annotate.mjs";
import { drawText, getGlyphMask } from "../src/compositor/font.mjs";
import { evaluateCursor } from "../src/compositor/motion.mjs";
import { REDACTION_RGBA } from "../src/compositor/overlay.mjs";
import { decodePng, encodePng } from "../src/compositor/png.mjs";
import { startCapture } from "../src/helpers/cdp-recorder.mjs";
import { assessPrVisualChange } from "../src/mcp/pr-heuristics.mjs";
import { executeTool, startMcpServer, validateScreenplayEndToEnd } from "../src/mcp/server.mjs";
import {
  extractFrameRgba,
  getFfmpegPath,
  inspectVideo,
  stitchVideosSideBySide,
} from "../src/media/ffmpeg.mjs";
import { assertSafeSidecarWrite, listCaptureSources } from "../src/media/recorder.mjs";
import { encodeCdpCapture, renderPreviewFrame, renderScreenplay } from "../src/media/render.mjs";
import { validateAnnotationsSchema, validateScreenplaySchema } from "../src/schema/screenplay.mjs";
import { buildTimeline, storyTimeToSource, validateTimeline } from "../src/schema/timeline.mjs";

const execFileAsync = promisify(execFile);
const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, "..");
const CLI_PATH = path.join(REPO_ROOT, "src", "cli", "index.mjs");

const PNG_SIG = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]);
const CRC32_TABLE = (() => {
  const t = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = (c & 1) !== 0 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    t[n] = c >>> 0;
  }
  return t;
})();

function pngChunk(type, data, corruptCrc = false) {
  const buf = Buffer.alloc(12 + data.length);
  buf.writeUInt32BE(data.length, 0);
  buf.write(type, 4, 4, "ascii");
  data.copy(buf, 8);
  let c = 0xffffffff;
  for (let i = 4; i < 8 + data.length; i++) {
    c = CRC32_TABLE[(c ^ buf[i]) & 0xff] ^ (c >>> 8);
  }
  let crc = (c ^ 0xffffffff) >>> 0;
  if (corruptCrc) crc = (crc ^ 0x12345678) >>> 0;
  buf.writeUInt32BE(crc, 8 + data.length);
  return buf;
}

function buildCustomPng({
  width,
  height,
  bitDepth = 8,
  colorType = 6,
  interlace = 0,
  rawPayload,
  plte = null,
  corruptCrc = false,
  omitIend = false,
}) {
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(width, 0);
  ihdr.writeUInt32BE(height, 4);
  ihdr[8] = bitDepth;
  ihdr[9] = colorType;
  ihdr[10] = 0;
  ihdr[11] = 0;
  ihdr[12] = interlace;

  const chunks = [PNG_SIG, pngChunk("IHDR", ihdr)];
  if (plte) chunks.push(pngChunk("PLTE", Buffer.from(plte)));
  chunks.push(pngChunk("IDAT", deflateSync(Buffer.from(rawPayload)), corruptCrc));
  if (!omitIend) chunks.push(pngChunk("IEND", Buffer.alloc(0)));
  return Buffer.concat(chunks);
}

function makeSolidPng(w, h, r, g, b, a = 255) {
  const rgba = new Uint8Array(w * h * 4);
  for (let i = 0; i < rgba.length; i += 4) {
    rgba[i] = r;
    rgba[i + 1] = g;
    rgba[i + 2] = b;
    rgba[i + 3] = a;
  }
  return encodePng(rgba, w, h);
}

async function runCli(args, envOverrides = {}) {
  try {
    const { stdout, stderr } = await execFileAsync(process.execPath, [CLI_PATH, ...args], {
      cwd: REPO_ROOT,
      env: { ...process.env, ...envOverrides },
    });
    return { code: 0, stdout, stderr };
  } catch (err) {
    return {
      code: typeof err.code === "number" ? err.code : 1,
      stdout: err.stdout || "",
      stderr: err.stderr || "",
    };
  }
}

describe("Security & Privacy Hardening", () => {
  let tmpDir;
  let secretPrefixVideo;

  before(async () => {
    tmpDir = await fsp.mkdtemp(path.join(os.tmpdir(), "open-capture-r1-"));
    // Build a 2s synthetic video whose first 1s [0..1000ms) is bright RED (simulating a secret screen)
    // and whose second 1s [1000..2000ms) is bright GREEN (the kept clip).
    secretPrefixVideo = path.join(tmpDir, "secret-prefix.webm");
    const ffmpeg = getFfmpegPath();
    await execFileAsync(ffmpeg, [
      "-y",
      "-v",
      "error",
      "-f",
      "lavfi",
      "-i",
      "color=c=0xff0000:s=320x180:r=20:d=1",
      "-f",
      "lavfi",
      "-i",
      "color=c=0x00cc44:s=320x180:r=20:d=1",
      "-filter_complex",
      "[0:v][1:v]concat=n=2:v=1:a=0[v]",
      "-map",
      "[v]",
      "-c:v",
      "libvpx-vp9",
      "-pix_fmt",
      "yuv420p",
      secretPrefixVideo,
    ]);
  });

  after(async () => {
    if (tmpDir) {
      await fsp.rm(tmpDir, { recursive: true, force: true }).catch(() => {});
    }
  });

  it("package.json exports ./cdp-recorder cleanly", async () => {
    const pkg = JSON.parse(await fsp.readFile(path.join(REPO_ROOT, "package.json"), "utf8"));
    assert.equal(pkg.exports["./cdp-recorder"], "./src/helpers/cdp-recorder.mjs");
    const resolved = path.join(REPO_ROOT, pkg.exports["./cdp-recorder"]);
    const mod = await import(resolved);
    assert.equal(typeof mod.startCapture, "function");
  });

  it("enforces clip.speed [0.1..100], non-whitespace captions, cursor_size <= 20, non-overlapping captions, 8K pixel cap, and snaps speed-3 IEEE-754 storyDurationMs", () => {
    // 1. Speed < 0.1 and > 100 rejected; whitespace-only caption and cursor_size > 20 rejected
    const badSchema = validateScreenplaySchema({
      version: 1,
      recording: { path: "rec.webm" },
      edit: {
        clips: [
          { start_ms: 0, end_ms: 1000, speed: 0.01 },
          { start_ms: 1000, end_ms: 2000, speed: 101 },
        ],
        cover: { at_ms: 0 },
        captions: [{ start_ms: 0, end_ms: 100, text: "   \t  " }],
        style: { cursor_size: 25 },
      },
      render: { width: 640, fps: 30 },
    });
    assert.equal(badSchema.valid, false);
    const badPaths = new Set(badSchema.errors.map((e) => e.path));
    assert.ok(badPaths.has("/edit/clips/0/speed"));
    assert.ok(badPaths.has("/edit/clips/1/speed"));
    assert.ok(badPaths.has("/edit/captions/0/text"));
    assert.ok(badPaths.has("/edit/style/cursor_size"));

    const badAnn = validateAnnotationsSchema({ caption: "   " });
    assert.equal(badAnn.valid, false);

    // 2. Three 200ms clips at speed: 3 sum to exact integer 200ms (no 199.99999999999997 rejection!)
    const speed3Plan = {
      version: 1,
      recording: { path: "rec.webm" },
      edit: {
        clips: [
          { start_ms: 0, end_ms: 200, speed: 3 },
          { start_ms: 200, end_ms: 400, speed: 3 },
          { start_ms: 400, end_ms: 600, speed: 3 },
        ],
        cover: { at_ms: 100 },
        camera: [
          { at_ms: 0, center: { x: 320, y: 180 }, zoom: 1 },
          { at_ms: 200, center: { x: 320, y: 180 }, zoom: 1.2 },
        ],
        captions: [
          { start_ms: 0, end_ms: 100, text: "First" },
          { start_ms: 100, end_ms: 200, text: "Touching second" },
        ],
        redactions: [{ start_ms: 0, end_ms: 200, rect: { x: 10, y: 10, width: 40, height: 20 } }],
      },
      render: { width: 640, height: 360, fps: 30 },
    };
    const videoMeta = { width: 640, height: 360, duration_ms: 2000, fps: 30, audio_streams: 0 };
    const tl = buildTimeline(speed3Plan, videoMeta);
    assert.equal(tl.storyDurationMs, 200);
    assert.notEqual(storyTimeToSource(tl, 200), null);

    // 3. Overlapping captions rejected
    const overlapPlan = structuredClone(speed3Plan);
    overlapPlan.edit.captions = [
      { start_ms: 0, end_ms: 120, text: "First" },
      { start_ms: 119, end_ms: 200, text: "Overlapping" },
    ];
    const overlapRes = validateTimeline(overlapPlan, videoMeta);
    assert.equal(overlapRes.valid, false);
    assert.ok(overlapRes.errors.some((e) => e.path === "/edit/captions/1/start_ms"));

    // 4. 16384x16384 exceeds 8K total pixel budget and fails cleanly
    const hugePlan = structuredClone(speed3Plan);
    hugePlan.render = { width: 16384, height: 16384, fps: 30 };
    const hugeRes = validateTimeline(hugePlan, videoMeta);
    assert.equal(hugeRes.valid, false);
    assert.ok(hugeRes.errors.some((e) => e.path === "/render/width"));
  });

  it("hardens PNG codec against zip-bombs, CRC mismatches, missing IEND, illegal (colorType, bitDepth), 16-bit rounding, Adam7, and prototype keys", () => {
    // 1. CRC mismatch rejected
    const badCrc = buildCustomPng({
      width: 1,
      height: 1,
      colorType: 6,
      rawPayload: [0, 10, 20, 30, 255],
      corruptCrc: true,
    });
    assert.throws(() => decodePng(badCrc), /CRC mismatch/i);

    // 2. Missing IEND rejected
    const noIend = buildCustomPng({
      width: 1,
      height: 1,
      colorType: 6,
      rawPayload: [0, 10, 20, 30, 255],
      omitIend: true,
    });
    assert.throws(() => decodePng(noIend), /IEND/i);

    // 3. Illegal (colorType, bitDepth) combinations rejected
    const badCombo1 = buildCustomPng({
      width: 2,
      height: 1,
      bitDepth: 4,
      colorType: 6,
      rawPayload: [0, 0, 0, 0, 0],
    });
    assert.throws(() => decodePng(badCombo1), /bitDepth|colorType|bit depth|color type/i);

    const badCombo2 = buildCustomPng({
      width: 1,
      height: 1,
      bitDepth: 16,
      colorType: 3,
      plte: [255, 0, 0],
      rawPayload: [0, 0, 0],
    });
    assert.throws(() => decodePng(badCombo2), /bitDepth|colorType|bit depth|color type/i);

    // 4. Oversized IDAT stream (zip-bomb exceeding expected scanline bytes) rejected via maxOutputLength
    const oversizedIdat = buildCustomPng({
      width: 2,
      height: 2,
      bitDepth: 8,
      colorType: 6,
      rawPayload: Buffer.alloc(64 * 1024, 0), // expected only 2*(1 + 8) = 18 bytes
    });
    assert.throws(() => decodePng(oversizedIdat), /exceeds expected size|Invalid PNG/i);

    // 5. 16-bit RGBA exact /257 rounding: 0x8080 -> 128, 0xffff -> 255, 0x0101 -> 1
    const raw16 = Buffer.from([
      0, // filter None
      0x80, 0x80, // R = 128
      0xff, 0xff, // G = 255
      0x01, 0x01, // B = 1
      0x80, 0x80, // A = 128
    ]);
    const png16 = buildCustomPng({ width: 1, height: 1, bitDepth: 16, colorType: 6, rawPayload: raw16 });
    const dec16 = decodePng(png16);
    assert.deepEqual(Array.from(dec16.rgba), [128, 255, 1, 128]);

    // 6. Adam7 interlaced 2x2 RGBA PNG decode
    // Pass 1: (0,0) -> 1x1; Pass 2: none; Pass 3: none; Pass 4: (2..)->none; Pass 5: (0,1)->none? Wait:
    // For 2x2:
    // Pass 1 (x0=0,dx=8, y0=0,dy=8): pixel (0,0) -> 1 row of 1 px = 5 bytes
    // Pass 5 (x0=0,dx=4, y0=2,dy=4): 0 rows
    // Pass 6 (x0=1,dx=2, y0=0,dy=2): pixel (1,0) -> 1 row of 1 px = 5 bytes
    // Pass 7 (x0=0,dx=1, y0=1,dy=2): pixels (0,1), (1,1) -> 1 row of 2 px = 9 bytes
    const adam7Raw = Buffer.from([
      0, 255, 0, 0, 255, // Pass 1: (0,0) Red
      0, 0, 255, 0, 255, // Pass 6: (1,0) Green
      0, 0, 0, 255, 255, 255, 255, 0, 255, // Pass 7: (0,1) Blue, (1,1) Yellow
    ]);
    const adam7Png = buildCustomPng({
      width: 2,
      height: 2,
      bitDepth: 8,
      colorType: 6,
      interlace: 1,
      rawPayload: adam7Raw,
    });
    const decAdam7 = decodePng(adam7Png);
    assert.deepEqual(
      Array.from(decAdam7.rgba),
      [
        255, 0, 0, 255,
        0, 255, 0, 255,
        0, 0, 255, 255,
        255, 255, 0, 255,
      ]
    );

    // 7. Object.prototype keys in font.mjs and encodePng filter do not crash
    const mask = getGlyphMask("constructor", 16);
    assert.ok(mask && mask.width >= 0);
    const canvas = new Uint8Array(80 * 30 * 4);
    assert.doesNotThrow(() => drawText(canvas, 80, 30, "constructor toString valueOf", 4, 4, 14, [255, 255, 255, 255]));
    const protoPng = encodePng(new Uint8Array([1, 2, 3, 255]), 1, 1, { filter: "toString" });
    assert.deepEqual(Array.from(decodePng(protoPng).rgba), [1, 2, 3, 255]);
  });

  it("enforces fail-closed bounds checking on annotatePngBuffer and truncates long stitch labels on narrow panels", () => {
    const basePng = makeSolidPng(200, 120, 240, 240, 240);

    // Out-of-bounds redaction (e.g. 2x Retina coords on 1x image) MUST throw with actual image dimensions
    assert.throws(
      () =>
        annotatePngBuffer(basePng, {
          redactions: [{ x: 180, y: 10, width: 40, height: 20 }],
        }),
      /200x120/
    );

    // Out-of-bounds highlight MUST also throw
    assert.throws(
      () =>
        annotatePngBuffer(basePng, {
          highlights: [{ x: 0, y: 100, width: 50, height: 30 }],
        }),
      /200x120/
    );

    // Narrow 80x60 stitch with very long labels truncates cleanly without throwing
    const narrow = makeSolidPng(80, 60, 40, 80, 160);
    const stitched = stitchComparisonPng(narrow, narrow, {
      beforeLabel: "Extremely Long Before Header Label That Would Overflow 80px Panel",
      afterLabel: "Extremely Long After Header Label That Would Overflow 80px Panel",
    });
    const decoded = decodePng(stitched.pngBuffer);
    assert.equal(decoded.width, stitched.width);
  });

  it("prevents extractFrameRgba raw-frame-0 fallback leak, keeps full-story redaction active at storyDurationMs, and blocks HLS SSRF via -protocol_whitelist", async () => {
    // 1. Requesting a timestamp near/past EOF with minSourceMs=1000 must NEVER return the RED (0..1000ms) secret prefix!
    const rgba = await extractFrameRgba(secretPrefixVideo, 2500, 320, 180, { minSourceMs: 1200 });
    // Center pixel must be GREEN (R < 50, G > 140), never RED
    const centerIdx = (90 * 320 + 160) * 4;
    assert.ok(rgba[centerIdx] < 60 && rgba[centerIdx + 1] > 130, `Leaked prefix frame! RGB=[${rgba[centerIdx]}, ${rgba[centerIdx + 1]}, ${rgba[centerIdx + 2]}]`);

    // 2. Full-story redaction [0, 800) remains active when renderPreviewFrame is called at exact storyDurationMs (800)
    const plan = {
      version: 1,
      recording: { path: secretPrefixVideo },
      edit: {
        clips: [{ start_ms: 1100, end_ms: 1900, speed: 1 }],
        cover: { at_ms: 400 },
        redactions: [{ start_ms: 0, end_ms: 800, rect: { x: 40, y: 40, width: 120, height: 80 } }],
      },
      render: { width: 320, height: 180, fps: 20 },
    };
    const endFramePng = path.join(tmpDir, "end-frame.png");
    await renderPreviewFrame(plan, 800, endFramePng);
    const decEnd = decodePng(await fsp.readFile(endFramePng));
    const maskPx = (80 * 320 + 100) * 4;
    assert.deepEqual(
      [decEnd.rgba[maskPx], decEnd.rgba[maskPx + 1], decEnd.rgba[maskPx + 2], decEnd.rgba[maskPx + 3]],
      Array.from(REDACTION_RGBA),
      "Full-story redaction must stay active at storyMs === storyDurationMs"
    );

    // 3. Disguised HLS playlist renamed .webm is blocked by -protocol_whitelist file without making HTTP requests
    const fakeHls = path.join(tmpDir, "disguised-hls.webm");
    await fsp.writeFile(
      fakeHls,
      "#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-TARGETDURATION:2\n#EXTINF:2.0,\nhttp://127.0.0.1:9/ssrf-probe.ts\n#EXT-X-ENDLIST\n",
      "utf8"
    );
    await assert.rejects(() => inspectVideo(fakeHls), /Protocol 'http' not on whitelist|Invalid data|ffprobe/i);
  });

  it("coalesces real browser drags (pointerdown + intermediate pointermoves + pointerup + click) and double-clicks, and blocks CDP manifest path traversal", async () => {
    const cdpDir = path.join(tmpDir, "cdp-drag");
    await fsp.mkdir(cdpDir, { recursive: true });
    const framePng = makeSolidPng(400, 300, 30, 40, 55);
    await fsp.writeFile(path.join(cdpDir, "frame-000000.png"), framePng);
    await fsp.writeFile(path.join(cdpDir, "frame-000001.png"), framePng);

    const manifestPath = path.join(cdpDir, "manifest.json");
    const manifest = {
      version: 1,
      platform: "macos",
      firstFrameEpochSeconds: 100.0,
      stopEpochSeconds: 101.0,
      geometry: { viewportWidth: 400, viewportHeight: 300, devicePixelRatio: 1 },
      frames: [
        { file: "frame-000000.png", epochSeconds: 100.0, metadata: { deviceWidth: 400, deviceHeight: 300 } },
        { file: "frame-000001.png", epochSeconds: 100.5, metadata: { deviceWidth: 400, deviceHeight: 300 } },
      ],
      events: [
        // Real browser drag from (50, 60) -> (250, 200) across 300ms with intermediate pointermoves + trailing synthetic click
        { type: "pointerdown", epochSeconds: 100.1, x: 50, y: 60, button: "left" },
        { type: "pointermove", epochSeconds: 100.15, x: 90, y: 90 },
        { type: "pointermove", epochSeconds: 100.22, x: 150, y: 130 },
        { type: "pointermove", epochSeconds: 100.3, x: 210, y: 175 },
        { type: "pointerup", epochSeconds: 100.4, x: 250, y: 200, button: "left" },
        { type: "click", epochSeconds: 100.41, x: 250, y: 200, button: "left" },
        // Real browser double-click: click, click, dblclick
        { type: "click", epochSeconds: 100.7, x: 300, y: 220, button: "left" },
        { type: "click", epochSeconds: 100.78, x: 300, y: 220, button: "left" },
        { type: "dblclick", epochSeconds: 100.79, x: 300, y: 220, button: "left" },
      ],
    };
    await fsp.writeFile(manifestPath, JSON.stringify(manifest, null, 2));

    const outWebm = path.join(tmpDir, "cdp-drag.webm");
    const encoded = await encodeCdpCapture(manifestPath, outWebm, { fps: 30 });
    const types = encoded.recording.events.map((e) => e.type);
    // Must contain exactly ["drag", "double_click"] — intermediate moves, trailing drag click, and pre-dblclick clicks suppressed!
    assert.deepEqual(types, ["drag", "double_click"]);

    // Verify synthetic cursor X moves monotonically forward during drag [100ms..400ms] with zero backward snap
    const mapped = encoded.recording.events.map((e) => ({ ...e, story_ms: e.source_ms, speed: 1, omitted: false }));
    let prevX = -Infinity;
    for (let t = 100; t <= 500; t += 20) {
      const cur = evaluateCursor(mapped, t);
      assert.ok(cur.x + 1e-4 >= prevX, `Cursor snapped backward at t=${t}: ${cur.x} < ${prevX}`);
      prevX = cur.x;
    }

    // Path traversal in manifest.json frames[].file MUST be rejected
    const outsidePng = path.join(tmpDir, "outside-secret.png");
    await fsp.writeFile(outsidePng, framePng);
    const evilManifestPath = path.join(cdpDir, "evil-manifest.json");
    await fsp.writeFile(
      evilManifestPath,
      JSON.stringify({
        ...manifest,
        frames: [{ file: "../outside-secret.png", epochSeconds: 100.0 }],
      })
    );
    await assert.rejects(() => encodeCdpCapture(evilManifestPath, path.join(tmpDir, "evil.webm")), /outside|relative|manifest/i);
  });

  it("protects password Alt/Option/AltGr chords, Shadow DOM inputs, and <textarea> secrets in cdp-recorder, enforces 0o700/0o600, and rejects format: jpeg", async () => {
    const capDir = path.join(tmpDir, "cdp-privacy");

    let initFn = null;
    let initArg = null;
    const exposed = {};
    const cdpListeners = {};
    const mockWindow = {
      innerWidth: 800,
      innerHeight: 600,
      devicePixelRatio: 1,
      listeners: {},
      addEventListener(type, fn) {
        (this.listeners[type] ??= []).push(fn);
      },
      removeEventListener(type, fn) {
        this.listeners[type] = (this.listeners[type] || []).filter((f) => f !== fn);
      },
      getComputedStyle() {
        return { webkitTextSecurity: "none" };
      },
    };
    const styleAppended = [];
    const mockDoc = {
      head: null, // Simulate document_start where document.head is null!
      documentElement: {
        appendChild(node) {
          styleAppended.push(node);
        },
      },
      createElement(tag) {
        return { tag, textContent: "", setAttribute() {}, remove() {} };
      },
    };

    const mockPage = {
      context() {
        return {
          async newCDPSession() {
            return {
              on(ev, fn) {
                cdpListeners[ev] = fn;
              },
              off(ev) {
                delete cdpListeners[ev];
              },
              async send() {},
              async detach() {},
            };
          },
        };
      },
      async exposeFunction(name, fn) {
        exposed[name] = fn;
      },
      async addInitScript(fn, arg) {
        initFn = fn;
        initArg = arg;
      },
      async evaluate(fn, arg) {
        const prevWin = globalThis.window;
        const prevDoc = globalThis.document;
        const prevPerf = globalThis.performance;
        globalThis.window = Object.assign(mockWindow, exposed);
        globalThis.document = mockDoc;
        globalThis.performance = { timeOrigin: 1000_000, now: () => 50 };
        try {
          return fn(arg);
        } finally {
          if (prevWin === undefined) delete globalThis.window;
          else globalThis.window = prevWin;
          if (prevDoc === undefined) delete globalThis.document;
          else globalThis.document = prevDoc;
          if (prevPerf === undefined) delete globalThis.performance;
          else globalThis.performance = prevPerf;
        }
      },
    };

    await assert.rejects(() => startCapture(mockPage, capDir, { format: "jpeg" }), /png/i);
    const session = await startCapture(mockPage, capDir, { hideCursor: true });
    assert.ok(styleAppended.length >= 1, "Cursor style must append to documentElement even when document.head is null");
    assert.ok(initFn && initArg);

    const dirStat = await fsp.stat(capDir);
    if (process.platform !== "win32") {
      assert.equal(dirStat.mode & 0o077, 0, "Raw capture directory must be 0o700 user-private");
    }

    // Emit one frame
    await cdpListeners["Page.screencastFrame"]({
      data: makeSolidPng(100, 80, 20, 30, 40).toString("base64"),
      sessionId: 1,
      metadata: { timestamp: 1000.0, deviceWidth: 100, deviceHeight: 80 },
    });

    // Simulate Shadow DOM retargeted password input receiving Alt+@ and AltGr+# keystrokes,
    // plus a <textarea name="api_token"> receiving plain typing
    const shadowHost = { tagName: "CUSTOM-LOGIN", getAttribute: () => null };
    const realPwInput = {
      tagName: "INPUT",
      type: "password",
      getAttribute: (k) => (k === "type" ? "password" : null),
    };
    const secretTextarea = {
      tagName: "TEXTAREA",
      name: "api_token",
      getAttribute: (k) => (k === "name" ? "api_token" : null),
    };

    const prevWin = globalThis.window;
    const prevPerf = globalThis.performance;
    globalThis.window = Object.assign(mockWindow, exposed);
    globalThis.performance = { timeOrigin: 1000_000, now: () => 100 };
    try {
      for (const fn of mockWindow.listeners.keydown || []) {
        // Option+@ in Shadow DOM password input
        fn({
          isTrusted: true,
          key: "@",
          altKey: true,
          ctrlKey: false,
          metaKey: false,
          shiftKey: false,
          target: shadowHost,
          composedPath: () => [realPwInput, shadowHost],
          timeStamp: 120,
        });
        // AltGr+# (ctrl+alt) in Shadow DOM password input
        fn({
          isTrusted: true,
          key: "#",
          altKey: true,
          ctrlKey: true,
          metaKey: false,
          shiftKey: false,
          target: shadowHost,
          composedPath: () => [realPwInput, shadowHost],
          timeStamp: 140,
        });
        // Secret textarea keystroke
        fn({
          isTrusted: true,
          key: "x",
          altKey: false,
          ctrlKey: false,
          metaKey: false,
          shiftKey: false,
          target: secretTextarea,
          composedPath: () => [secretTextarea],
          timeStamp: 900,
        });
      }
    } finally {
      if (prevWin === undefined) delete globalThis.window;
      else globalThis.window = prevWin;
      if (prevPerf === undefined) delete globalThis.performance;
      else globalThis.performance = prevPerf;
    }

    const result = await session.stop("privacy-check", "passed");
    const serialized = JSON.stringify(result.manifest.events);
    assert.ok(!serialized.includes('"@"' ) && !serialized.includes('"#"') && !serialized.includes('"x"'), `Leaked secret characters in manifest: ${serialized}`);
    assert.ok(
      result.manifest.events.every((e) => e.type === "typing" && e.display.mode === "protected"),
      `Expected only protected typing events, got: ${serialized}`
    );
  });

  it("refuses to clobber non-sidecar JSON files (e.g. package.json), detects render.format vs extension conflicts, and renders MP4, GIF, and vector-labeled stitched video", async () => {
    // 1. assertSafeSidecarWrite refuses overwriting arbitrary JSON like package.json
    const fakePkgJson = path.join(tmpDir, "package.json");
    await fsp.writeFile(fakePkgJson, JSON.stringify({ name: "my-app", version: "1.0.0" }));
    await assert.rejects(
      () => assertSafeSidecarWrite(fakePkgJson, path.join(tmpDir, "package.webm")),
      /sidecar|overwrite|Refusing/i
    );

    // 2. Explicit render.format: "webm" with -o conflict.mp4 throws unless options.format overrides
    const conflictPlan = {
      version: 1,
      recording: { path: secretPrefixVideo },
      edit: {
        clips: [{ start_ms: 1000, end_ms: 1800, speed: 1 }],
        cover: { at_ms: 200 },
      },
      render: { width: 320, height: 180, fps: 15, format: "webm" },
    };
    await assert.rejects(
      () => renderScreenplay(conflictPlan, path.join(tmpDir, "conflict.mp4")),
      /conflicts with screenplay render\.format/i
    );

    // Omitting render.format cleanly infers MP4 and GIF, and stitchVideosSideBySide renders mixed-case vector headers
    const flexPlan = {
      ...conflictPlan,
      render: { width: 320, height: 180, fps: 12 },
    };
    const outMp4 = path.join(tmpDir, "clean.mp4");
    const outGif = path.join(tmpDir, "clean.gif");
    const mp4Res = await renderScreenplay(flexPlan, outMp4);
    assert.equal(mp4Res.format, "mp4");
    assert.equal(mp4Res.codec, "h264");

    const gifRes = await renderScreenplay(flexPlan, outGif);
    assert.equal(gifRes.format, "gif");
    assert.equal(gifRes.codec, "gif");

    const stitchedVideo = path.join(tmpDir, "stitched-mixed.webm");
    const stitchRes = await stitchVideosSideBySide(secretPrefixVideo, outMp4, stitchedVideo, {
      beforeLabel: "Before: Bug #42_a",
      afterLabel: "After: Fix #42_b ✓",
    });
    assert.equal(stitchRes.format, "webm");
    assert.ok(stitchRes.bytes > 0);
  });

  it("handles PR checklist templates, deleted UI files in diffs, relative GitLab upload links, and single-call recommended_action", () => {
    // 1. Unchecked "- [ ] Backend-only / no UI changes" must NOT trigger false-negative non_visual!
    const checklistVisual = assessPrVisualChange({
      title: "feat(ui): add command palette modal",
      body: "## Summary\nAdds modal.\n\n## Checklist\n- [x] UI change\n- [ ] Backend-only / no UI changes",
      changedFiles: ["src/components/CommandPalette.tsx", "src/components/CommandPalette.css"],
      autoCapture: "always",
    });
    assert.equal(checklistVisual.eligibility, "visual");
    assert.equal(checklistVisual.recommended_action, "auto_draft");

    // Checked "- [x] Backend-only / no UI changes" MUST trigger non_visual!
    const checklistNegated = assessPrVisualChange({
      title: "refactor: move modal types",
      body: "- [x] Backend-only / no UI changes",
      changedFiles: ["src/components/CommandPalette.tsx"],
      autoCapture: "always",
    });
    assert.equal(checklistNegated.eligibility, "non_visual");
    assert.equal(checklistNegated.recommended_action, "none");

    // 2. Deleted UI file in diffText must NOT trigger visual!
    const deletedOnly = assessPrVisualChange({
      title: "chore: remove dead file",
      diffText:
        "diff --git a/src/OldUnusedModal.tsx b/src/OldUnusedModal.tsx\ndeleted file mode 100644\n--- a/src/OldUnusedModal.tsx\n+++ /dev/null\n@@ -1,2 +0,0 @@\n-export const x = 1;\n",
      autoCapture: "ask",
    });
    assert.equal(deletedOnly.eligibility, "non_visual");
    assert.deepEqual(deletedOnly.matched_files, []);
    assert.equal(deletedOnly.recommended_action, "none");

    // 3. Relative GitLab upload link marks has_existing_media: true -> recommended_action: "none"
    const gitlabMedia = assessPrVisualChange({
      title: "feat: new sidebar drawer",
      body: "### Demo\n\n[demo.webm](/uploads/0123456789abcdef0123456789abcdef/demo.webm)",
      changedFiles: ["src/Sidebar.tsx"],
      autoCapture: "always",
    });
    assert.equal(gitlabMedia.has_existing_media, true);
    assert.equal(gitlabMedia.recommended_action, "none");

    // 4. Weak prose-only match (0 UI files, single keyword) under "always" downgrades from auto_draft to offer
    const weakProse = assessPrVisualChange({
      title: "fix: adjust worker screen logging",
      body: "Updates log formatting.",
      changedFiles: ["src/server/logger.ts"],
      autoCapture: "always",
    });
    assert.equal(weakProse.eligibility, "visual");
    assert.equal(weakProse.recommended_action, "offer");
  });

  it("validates CLI unknown flags, --bool=false, --help --json, structured missing-recording validate output, and MCP framing + parameter guards", async () => {
    // 1. Unknown CLI flag fails fast instead of swallowing value
    const unknownFlag = await runCli(["assess-pr", "--changed_files", "src/App.tsx", "--json"]);
    assert.notEqual(unknownFlag.code, 0);
    assert.match(JSON.parse(unknownFlag.stdout).error, /Unknown flag "--changed_files"/);

    // 2. --json=false outputs human text, whereas --help --json outputs JSON
    const helpJson = await runCli(["--help", "--json"]);
    assert.equal(helpJson.code, 0);
    const parsedHelp = JSON.parse(helpJson.stdout);
    assert.equal(parsedHelp.name, "open-capture");

    const humanPrefs = await runCli(["prefs", "get", "--json=false"], {
      OPEN_CAPTURE_CONFIG_DIR: path.join(tmpDir, "cli-prefs"),
    });
    assert.equal(humanPrefs.code, 0);
    assert.throws(() => JSON.parse(humanPrefs.stdout));

    // 3. Invalid --fps 0 and --duration-ms 0 rejected on CLI
    const badFps = await runCli(["encode-capture", "missing.json", "--fps", "0", "-o", path.join(tmpDir, "x.webm"), "--json"]);
    assert.notEqual(badFps.code, 0);
    assert.match(badFps.stdout, /fps/i);

    const badDur = await runCli(["record", "--duration-ms", "0", "-o", path.join(tmpDir, "x.webm"), "--json"]);
    assert.notEqual(badDur.code, 0);
    assert.match(badDur.stdout, /duration/i);

    // 4. Missing recording in validateScreenplayEndToEnd returns structured { valid: false, stage: "recording" }
    const missingRecRes = await validateScreenplayEndToEnd({
      version: 1,
      recording: { path: path.join(tmpDir, "does-not-exist.webm") },
      edit: { clips: [{ start_ms: 0, end_ms: 1000, speed: 1 }], cover: { at_ms: 0 } },
      render: { width: 640, fps: 30 },
    });
    assert.equal(missingRecRes.valid, false);
    assert.equal(missingRecRes.stage, "recording");
    assert.equal(missingRecRes.errors[0].path, "/recording/path");

    // 5. MCP capture_record requires duration_ms [100..300000], rejects unknown extra args, and rejects symlink outputs
    await assert.rejects(() => executeTool("capture_record", { output: path.join(tmpDir, "a.webm") }), /duration_ms/i);
    await assert.rejects(
      () => executeTool("capture_record", { output: path.join(tmpDir, "a.webm"), duration_ms: 999_999 }),
      /duration_ms/i
    );
    await assert.rejects(
      () => executeTool("capture_doctor", { bogusExtraKey: true }),
      /Unknown|additional|unexpected/i
    );

    const targetPng = path.join(tmpDir, "real-target.png");
    const symlinkPng = path.join(tmpDir, "link-output.png");
    await fsp.writeFile(targetPng, makeSolidPng(20, 20, 10, 20, 30));
    await fsp.symlink(targetPng, symlinkPng);
    await assert.rejects(
      () =>
        executeTool("capture_annotate", {
          input: targetPng,
          output: symlinkPng,
          annotations: { caption: "blocked" },
        }),
      /symlink|symbolic link/i
    );

    // 6. MCP stdio framing with \n\n header terminator whose JSON body contains \r\n\r\n
    const input = new PassThrough();
    const output = new PassThrough();
    const chunks = [];
    output.on("data", (c) => chunks.push(c));
    const server = startMcpServer({ input, output });

    const rpcBody = JSON.stringify({
      jsonrpc: "2.0",
      id: 77,
      method: "tools/call",
      params: {
        name: "capture_assess_pr",
        arguments: {
          title: "feat: modal dialog",
          body: "Paragraph 1\r\n\r\nParagraph 2",
          changed_files: ["src/Modal.tsx"],
        },
      },
    });
    const framed = `Content-Length: ${Buffer.byteLength(rpcBody, "utf8")}\n\n${rpcBody}`;
    input.write(framed);
    input.end();
    await server.whenIdle();

    const rawOut = Buffer.concat(chunks).toString("utf8");
    assert.match(rawOut, /"id":77/);
    assert.match(rawOut, /recommended_action/);

    // 7. macOS helper cache uses user-private getConfigDir()/cache/helpers (0o700), never os.tmpdir(),
    //    and refuses symlinked cache/helpers directories with status: "helper_unavailable" (not false TCC denial)
    if (process.platform === "darwin") {
      const { getConfigDir } = await import("../src/mcp/prefs.mjs");
      const prevCfg = process.env.OPEN_CAPTURE_CONFIG_DIR;
      const isolatedCfg = path.join(tmpDir, "private-cfg");
      const symlinkCfg = path.join(tmpDir, "private-cfg-symlink");
      try {
        process.env.OPEN_CAPTURE_CONFIG_DIR = isolatedCfg;
        const srcList = await listCaptureSources({ requestPermission: false });
        assert.ok(srcList && Array.isArray(srcList.screens));
        if (fs.existsSync("/usr/bin/swiftc")) {
          const helperDir = path.join(getConfigDir(), "cache", "helpers");
          const st = await fsp.lstat(helperDir);
          assert.equal(st.isSymbolicLink(), false);
          assert.equal(st.mode & 0o077, 0);
        } else {
          assert.equal(srcList.status, "helper_unavailable");
        }

        await fsp.mkdir(path.join(symlinkCfg, "cache"), { recursive: true });
        const realTargetDir = path.join(tmpDir, "evil-helper-target");
        await fsp.mkdir(realTargetDir, { recursive: true });
        await fsp.symlink(realTargetDir, path.join(symlinkCfg, "cache", "helpers"));
        process.env.OPEN_CAPTURE_CONFIG_DIR = symlinkCfg;
        const symRes = await listCaptureSources({ requestPermission: false });
        assert.equal(symRes.status, "helper_unavailable");
      } finally {
        if (prevCfg === undefined) delete process.env.OPEN_CAPTURE_CONFIG_DIR;
        else process.env.OPEN_CAPTURE_CONFIG_DIR = prevCfg;
      }
    }
  });
});
