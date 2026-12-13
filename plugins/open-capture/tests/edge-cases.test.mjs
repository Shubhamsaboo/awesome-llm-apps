import { describe, it, before, after } from "node:test";
import assert from "node:assert/strict";
import { spawn, execFile } from "node:child_process";
import fs from "node:fs";
import fsp from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { PassThrough } from "node:stream";
import { promisify } from "node:util";
import { deflateSync } from "node:zlib";
import { fileURLToPath } from "node:url";

import { validateScreenplaySchema } from "../src/schema/screenplay.mjs";
import {
  buildTimeline,
  validateTimeline,
  storyTimeToSource,
  sourceTimeToStory,
} from "../src/schema/timeline.mjs";
import { decodePng, encodePng } from "../src/compositor/png.mjs";
import { evaluateCamera } from "../src/compositor/motion.mjs";
import { composeFrame, drawCaptionPill, REDACTION_RGBA } from "../src/compositor/overlay.mjs";
import { wrapText, measureText } from "../src/compositor/font.mjs";
import { annotatePngBuffer, stitchComparisonPng } from "../src/compositor/annotate.mjs";
import {
  getFfmpegPath,
  inspectVideo,
  stitchVideosSideBySide,
} from "../src/media/ffmpeg.mjs";
import {
  encodeCdpCapture,
  renderScreenplay,
  renderPreviewFrame,
} from "../src/media/render.mjs";
import { startMcpServer, validateScreenplayEndToEnd } from "../src/mcp/server.mjs";
import { getAutoCapture, setAutoCapture, getConfigPath } from "../src/mcp/prefs.mjs";
import { assessPrVisualChange } from "../src/mcp/pr-heuristics.mjs";

const execFileAsync = promisify(execFile);
const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, "..");
const CLI_PATH = path.join(REPO_ROOT, "src", "cli", "index.mjs");

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function makePlan(overrides = {}) {
  return {
    version: 1,
    recording: {
      path: "recording.webm",
      ...(overrides.recording || {}),
    },
    edit: {
      clips: [{ start_ms: 0, end_ms: 4000 }],
      cover: { at_ms: 0 },
      ...(overrides.edit || {}),
    },
    render: {
      width: 640,
      fps: 30,
      ...(overrides.render || {}),
    },
  };
}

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

function makeSolidPng(w, h, r, g, b, a = 255) {
  return encodePng(makeSolidRgba(w, h, r, g, b, a), w, h);
}

// Low-level PNG chunk builder for testing non-RGBA color types (grayscale, gray+alpha, indexed PLTE+tRNS)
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

function pngChunk(type, data) {
  const buf = Buffer.alloc(12 + data.length);
  buf.writeUInt32BE(data.length, 0);
  buf.write(type, 4, 4, "ascii");
  data.copy(buf, 8);
  let c = 0xffffffff;
  for (let i = 4; i < 8 + data.length; i++) {
    c = CRC32_TABLE[(c ^ buf[i]) & 0xff] ^ (c >>> 8);
  }
  buf.writeUInt32BE((c ^ 0xffffffff) >>> 0, 8 + data.length);
  return buf;
}

function buildCustomPng({ width, height, bitDepth = 8, colorType, scanlines, plte = null, trns = null }) {
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(width, 0);
  ihdr.writeUInt32BE(height, 4);
  ihdr[8] = bitDepth;
  ihdr[9] = colorType;
  ihdr[10] = 0;
  ihdr[11] = 0;
  ihdr[12] = 0;

  const chunks = [PNG_SIG, pngChunk("IHDR", ihdr)];
  if (plte) chunks.push(pngChunk("PLTE", Buffer.from(plte)));
  if (trns) chunks.push(pngChunk("tRNS", Buffer.from(trns)));
  chunks.push(pngChunk("IDAT", deflateSync(Buffer.from(scanlines))));
  chunks.push(pngChunk("IEND", Buffer.alloc(0)));
  return Buffer.concat(chunks);
}

function parseContentLengthFrames(rawBuffer) {
  const messages = [];
  let buf = Buffer.isBuffer(rawBuffer) ? rawBuffer : Buffer.from(rawBuffer, "utf8");
  while (buf.length > 0) {
    let start = 0;
    while (start < buf.length && (buf[start] === 0x0d || buf[start] === 0x0a)) start++;
    if (start > 0) buf = buf.subarray(start);
    if (buf.length === 0) break;

    const sepIdx = buf.indexOf("\r\n\r\n");
    assert.notEqual(sepIdx, -1, `Expected Content-Length header separator in: ${buf.toString("utf8")}`);
    const header = buf.subarray(0, sepIdx).toString("ascii");
    const match = header.match(/content-length\s*:\s*(\d+)/i);
    assert.ok(match, `Missing Content-Length header in: ${header}`);
    const byteLen = Number.parseInt(match[1], 10);
    const bodyStart = sepIdx + 4;
    assert.ok(
      buf.length >= bodyStart + byteLen,
      `Truncated Content-Length frame: expected ${byteLen} bytes, only ${buf.length - bodyStart} available`
    );
    const bodyBuf = buf.subarray(bodyStart, bodyStart + byteLen);
    assert.equal(bodyBuf.length, byteLen);
    const jsonText = bodyBuf.toString("utf8");
    messages.push({ byteLen, jsonText, parsed: JSON.parse(jsonText) });
    buf = buf.subarray(bodyStart + byteLen);
  }
  return messages;
}

function frameContentLength(obj) {
  const json = typeof obj === "string" ? obj : JSON.stringify(obj);
  const byteLen = Buffer.byteLength(json, "utf8");
  return Buffer.from(`Content-Length: ${byteLen}\r\n\r\n${json}`, "utf8");
}

async function runCliSubprocess(args, env = {}) {
  return new Promise((resolve, reject) => {
    const child = spawn(process.execPath, [CLI_PATH, ...args], {
      cwd: REPO_ROOT,
      env: { ...process.env, ...env },
      stdio: ["ignore", "pipe", "pipe"],
    });
    let stdout = "";
    let stderr = "";
    child.stdout.on("data", (d) => (stdout += d.toString("utf8")));
    child.stderr.on("data", (d) => (stderr += d.toString("utf8")));
    child.on("error", reject);
    child.on("close", (code) => resolve({ code, stdout, stderr }));
  });
}

async function createTestVideo(outPath, { width = 640, height = 360, durationSec = 2, fps = 30, color = "0x224466", audio = false } = {}) {
  const ffmpeg = getFfmpegPath();
  const args = [
    "-y",
    "-v",
    "error",
    "-f",
    "lavfi",
    "-i",
    `color=c=${color}:s=${width}x${height}:r=${fps}:d=${durationSec}`,
  ];
  if (audio) {
    args.push("-f", "lavfi", "-i", `sine=frequency=440:sample_rate=48000:duration=${durationSec}`);
  }
  args.push("-c:v", "libvpx-vp9", "-crf", "32", "-b:v", "0", "-cpu-used", "5", "-pix_fmt", "yuv420p");
  if (audio) {
    args.push("-c:a", "libopus", "-b:a", "64k");
  } else {
    args.push("-an");
  }
  args.push(outPath);
  await execFileAsync(ffmpeg, args, { timeout: 60000 });
}

// ===========================================================================
// 1. MCP Protocol & Framing Edge Cases (src/mcp/server.mjs)
// ===========================================================================
describe("1. MCP Protocol & Framing Edge Cases", () => {
  it("handles Content-Length framing with multi-byte UTF-8 characters without byte/char length mismatch", async () => {
    const input = new PassThrough();
    const output = new PassThrough();
    const outChunks = [];
    output.on("data", (c) => outChunks.push(Buffer.isBuffer(c) ? c : Buffer.from(c, "utf8")));

    const srv = startMcpServer({ input, output });

    const unicodeTitle = "⌘+K modal — 日本語 UI update 🎉";
    const unicodeBody = "Added dark mode sidebar with emoji 🎉, em-dash —, and ⌘ shortcut.";
    const req1 = {
      jsonrpc: "2.0",
      id: 1,
      method: "tools/call",
      params: {
        name: "capture_assess_pr",
        arguments: {
          title: unicodeTitle,
          body: unicodeBody,
          changed_files: ["src/components/Modal.tsx"],
        },
      },
    };
    const req2 = {
      jsonrpc: "2.0",
      id: 2,
      method: "ping",
    };

    const req1Json = JSON.stringify(req1);
    assert.ok(
      Buffer.byteLength(req1Json, "utf8") > req1Json.length,
      "Sanity check: test payload must contain multi-byte UTF-8 characters"
    );

    input.write(frameContentLength(req1));
    input.write(frameContentLength(req2));
    input.end();
    await srv.whenIdle();

    const frames = parseContentLengthFrames(Buffer.concat(outChunks));
    assert.equal(frames.length, 2, "Expected both UTF-8 request and follow-up ping responses");
    assert.equal(frames[0].parsed.id, 1);
    assert.equal(frames[0].parsed.result.isError, undefined);
    const assessment = JSON.parse(frames[0].parsed.result.content[0].text);
    assert.equal(assessment.eligibility, "visual");
    assert.equal(frames[1].parsed.id, 2);
    assert.deepEqual(frames[1].parsed.result, {});
  });

  it("handles Content-Length framing when response itself contains multi-byte UTF-8", async () => {
    const input = new PassThrough();
    const output = new PassThrough();
    const outChunks = [];
    output.on("data", (c) => outChunks.push(Buffer.isBuffer(c) ? c : Buffer.from(c, "utf8")));

    const srv = startMcpServer({ input, output });

    // Unknown tool with multi-byte UTF-8 name forces multi-byte UTF-8 into the JSON-RPC response
    const req = {
      jsonrpc: "2.0",
      id: "utf8-⌘-日本語-🎉",
      method: "tools/call",
      params: {
        name: "tool_⌘_—_日本語_🎉",
        arguments: {},
      },
    };
    input.write(frameContentLength(req));
    input.end();
    await srv.whenIdle();

    const frames = parseContentLengthFrames(Buffer.concat(outChunks));
    assert.equal(frames.length, 1);
    assert.equal(frames[0].byteLen, Buffer.byteLength(frames[0].jsonText, "utf8"));
    assert.ok(frames[0].byteLen > frames[0].jsonText.length);
    assert.equal(frames[0].parsed.id, "utf8-⌘-日本語-🎉");
    assert.equal(frames[0].parsed.result.isError, true);
    assert.ok(frames[0].parsed.result.content[0].text.includes("tool_⌘_—_日本語_🎉"));
  });

  it("handles fragmented stdin writes split mid-header and mid-UTF8 byte sequence", async () => {
    const input = new PassThrough();
    const output = new PassThrough();
    const outChunks = [];
    output.on("data", (c) => outChunks.push(Buffer.isBuffer(c) ? c : Buffer.from(c, "utf8")));

    const srv = startMcpServer({ input, output });

    const req = {
      jsonrpc: "2.0",
      id: 42,
      method: "tools/call",
      params: {
        name: "capture_assess_pr",
        arguments: {
          title: "🎉日本語⌘—modal",
          changed_files: ["src/App.tsx"],
        },
      },
    };
    const fullBuf = frameContentLength(req);

    // Find the 4-byte UTF-8 sequence for 🎉 (F0 9F 8E 89)
    const emojiIdx = fullBuf.indexOf(Buffer.from("🎉", "utf8"));
    assert.ok(emojiIdx > 10, "Must locate emoji bytes in framed buffer");

    // Split into 3 chunks: mid-header ("Content-L"), mid-emoji (2 bytes of 🎉), and remainder
    const chunk1 = fullBuf.subarray(0, 9);
    const chunk2 = fullBuf.subarray(9, emojiIdx + 2);
    const chunk3 = fullBuf.subarray(emojiIdx + 2);

    input.write(chunk1);
    await new Promise((r) => setTimeout(r, 5));
    input.write(chunk2);
    await new Promise((r) => setTimeout(r, 5));
    input.write(chunk3);
    input.end();
    await srv.whenIdle();

    const frames = parseContentLengthFrames(Buffer.concat(outChunks));
    assert.equal(frames.length, 1);
    assert.equal(frames[0].parsed.id, 42);
    const payload = JSON.parse(frames[0].parsed.result.content[0].text);
    assert.equal(payload.eligibility, "visual");
  });

  it("handles Content-Length header preceded by Content-Type header (LSP/MCP header order)", async () => {
    const input = new PassThrough();
    const output = new PassThrough();
    const outChunks = [];
    output.on("data", (c) => outChunks.push(Buffer.isBuffer(c) ? c : Buffer.from(c, "utf8")));

    const srv = startMcpServer({ input, output });

    const body = JSON.stringify({ jsonrpc: "2.0", id: 77, method: "ping" });
    const framed = Buffer.from(
      `Content-Type: application/vscode-jsonrpc; charset=utf-8\r\nContent-Length: ${Buffer.byteLength(body, "utf8")}\r\n\r\n${body}`,
      "utf8"
    );

    input.write(framed);
    input.end();
    await srv.whenIdle();

    const frames = parseContentLengthFrames(Buffer.concat(outChunks));
    assert.equal(frames.length, 1, "Should parse single JSON-RPC response even with Content-Type before Content-Length");
    assert.equal(frames[0].parsed.id, 77);
    assert.deepEqual(frames[0].parsed.result, {});
  });

  it("handles batched/pipelined writes (3 JSON-RPC requests in a single chunk)", async () => {
    // Test both Content-Length batched AND NDJSON batched
    for (const mode of ["content-length", "ndjson"]) {
      const input = new PassThrough();
      const output = new PassThrough();
      const outChunks = [];
      output.on("data", (c) => outChunks.push(Buffer.isBuffer(c) ? c : Buffer.from(c, "utf8")));

      const srv = startMcpServer({ input, output });

      const reqs = [
        { jsonrpc: "2.0", id: 101, method: "initialize", params: { protocolVersion: "2025-03-26" } },
        { jsonrpc: "2.0", id: 102, method: "tools/list" },
        { jsonrpc: "2.0", id: 103, method: "ping" },
      ];

      const singleChunk =
        mode === "content-length"
          ? Buffer.concat(reqs.map(frameContentLength))
          : Buffer.from(reqs.map((r) => JSON.stringify(r)).join("\n") + "\n", "utf8");

      input.write(singleChunk);
      input.end();
      await srv.whenIdle();

      const rawOut = Buffer.concat(outChunks);
      const responses =
        mode === "content-length"
          ? parseContentLengthFrames(rawOut).map((f) => f.parsed)
          : rawOut
              .toString("utf8")
              .trim()
              .split("\n")
              .map((l) => JSON.parse(l));

      assert.equal(responses.length, 3, `Expected 3 responses in ${mode} mode`);
      assert.deepEqual(
        responses.map((r) => r.id),
        [101, 102, 103]
      );
      assert.equal(responses[0].result.protocolVersion, "2025-03-26");
      assert.ok(Array.isArray(responses[1].result.tools) && responses[1].result.tools.length >= 10);
      assert.deepEqual(responses[2].result, {});
    }
  });

  it("recovers cleanly from malformed JSON, unknown method, unknown tool, missing required args, and invalid arg types", async () => {
    const input = new PassThrough();
    const output = new PassThrough();
    const outChunks = [];
    output.on("data", (c) => outChunks.push(Buffer.isBuffer(c) ? c : Buffer.from(c, "utf8")));

    const srv = startMcpServer({ input, output });

    const lines = [
      "{malformed json here!!!",
      JSON.stringify({ jsonrpc: "2.0", id: 1, method: "unknown/method" }),
      JSON.stringify({ jsonrpc: "2.0", id: 2, method: "tools/call", params: { name: "nonexistent_tool", arguments: {} } }),
      JSON.stringify({ jsonrpc: "2.0", id: 3, method: "tools/call", params: { name: "capture_render_frame", arguments: {} } }),
      JSON.stringify({ jsonrpc: "2.0", id: 4, method: "tools/call", params: { name: "capture_assess_pr", arguments: { changed_files: "not-an-array" } } }),
      JSON.stringify({ jsonrpc: "2.0", id: 5, method: "tools/call", params: { name: "capture_render_frame", arguments: { at_ms: "not-a-num", output: "/tmp/x.png" } } }),
      JSON.stringify({ jsonrpc: "2.0", id: 6, method: "tools/call", params: { name: "capture_set_auto_capture", arguments: { mode: 12345 } } }),
      JSON.stringify({ jsonrpc: "2.0", id: 7, method: "tools/call", params: { name: "capture_schema", arguments: { target: 999 } } }),
      // Notification (must produce NO response)
      JSON.stringify({ jsonrpc: "2.0", method: "notifications/initialized" }),
      // Falsy id: 0 must STILL get a response, proving server stayed alive
      JSON.stringify({ jsonrpc: "2.0", id: 0, method: "ping" }),
    ];

    input.write(lines.join("\n") + "\n");
    input.end();
    await srv.whenIdle();

    const responses = Buffer.concat(outChunks)
      .toString("utf8")
      .trim()
      .split("\n")
      .map((l) => JSON.parse(l));

    assert.equal(responses.length, 9, "Expected 8 error responses + 1 final ping (no notification response)");
    // 0: parse error
    assert.equal(responses[0].error.code, -32700);
    // 1: method not found
    assert.equal(responses[1].id, 1);
    assert.equal(responses[1].error.code, -32601);
    // 2..7: tool errors with isError: true
    for (let i = 2; i <= 7; i++) {
      assert.equal(responses[i].id, i);
      assert.equal(responses[i].result.isError, true, `Expected isError:true for request id=${i}`);
    }
    // 8: final ping with id: 0 proves server survived
    assert.equal(responses[8].id, 0);
    assert.deepEqual(responses[8].result, {});
  });
});

// ===========================================================================
// 2. Schema & Timeline Boundary Conditions (src/schema/)
// ===========================================================================
describe("2. Schema & Timeline Boundary Conditions", () => {
  const BASE_META = {
    width: 1280,
    height: 720,
    duration_ms: 30000,
    fps: 30,
    audio_streams: 1,
  };

  it("handles fractional speeds (0.25, 0.5, 2.5, 10.0) accurately across source<->story mapping", () => {
    const plan = makePlan({
      edit: {
        clips: [
          { start_ms: 0, end_ms: 1000, speed: 0.25 }, // story: 4000ms [0..4000)
          { start_ms: 1000, end_ms: 2000, speed: 0.5 }, // story: 2000ms [4000..6000)
          { start_ms: 2000, end_ms: 7000, speed: 2.5 }, // story: 2000ms [6000..8000)
          { start_ms: 7000, end_ms: 17000, speed: 10.0 }, // story: 1000ms [8000..9000)
        ],
        cover: { at_ms: 0 },
      },
      render: { width: 640, fps: 30 },
    });

    const timeline = buildTimeline(plan, BASE_META);
    assert.equal(timeline.storyDurationMs, 9000);
    assert.equal(timeline.storyFrames, 270);
    assert.equal(timeline.totalFrames, 271);

    // Round-trip checks inside each segment
    assert.equal(sourceTimeToStory(timeline, 500), 2000); // 0.25x
    assert.equal(storyTimeToSource(timeline, 2000).source_ms, 500);

    assert.equal(sourceTimeToStory(timeline, 1500), 5000); // 0.5x
    assert.equal(storyTimeToSource(timeline, 5000).source_ms, 1500);

    assert.equal(sourceTimeToStory(timeline, 4500), 7000); // 2.5x
    assert.equal(storyTimeToSource(timeline, 7000).source_ms, 4500);

    assert.equal(sourceTimeToStory(timeline, 12000), 8500); // 10.0x
    assert.equal(storyTimeToSource(timeline, 8500).source_ms, 12000);
  });

  it("handles 1-frame clip cleanly and rejects sub-1-frame clip", () => {
    // 34ms at 30fps -> round(1.02) = 1 story frame, 2 total frames (cover + 1)
    const oneFramePlan = makePlan({
      edit: {
        clips: [{ start_ms: 0, end_ms: 34 }],
        cover: { at_ms: 0 },
      },
      render: { width: 640, fps: 30 },
    });
    const tl = buildTimeline(oneFramePlan, BASE_META);
    assert.equal(tl.storyFrames, 1);
    assert.equal(tl.totalFrames, 2);

    // 10ms at 30fps -> round(0.3) = 0 story frames -> must reject
    const zeroFramePlan = makePlan({
      edit: {
        clips: [{ start_ms: 0, end_ms: 10 }],
        cover: { at_ms: 0 },
      },
      render: { width: 640, fps: 30 },
    });
    const res = validateTimeline(zeroFramePlan, BASE_META);
    assert.equal(res.valid, false);
    assert.ok(res.errors.some((e) => e.path === "/edit/clips"));
  });

  it("tracks consecutive speedup clips crossing 10s boundary (9900ms vs 10100ms fastForwardElapsedSourceMs)", () => {
    const plan = makePlan({
      edit: {
        clips: [
          { start_ms: 0, end_ms: 6000, speed: 2.0 }, // story [0..3000), source 6000ms
          { start_ms: 6000, end_ms: 14000, speed: 4.0 }, // story [3000..5000), source 8000ms -> total span 14000ms
        ],
        cover: { at_ms: 0 },
      },
      render: { width: 640, fps: 30 },
    });
    const tl = buildTimeline(plan, BASE_META);

    // At story 3975ms: clip 1 offset = 975ms * 4 = 3900ms -> elapsed = 6000 + 3900 = 9900ms
    const before10s = storyTimeToSource(tl, 3975);
    assert.equal(before10s.fastForwardElapsedSourceMs, 9900);
    assert.equal(before10s.fastForwardSpanSourceMs, 14000);

    // At story 4025ms: clip 1 offset = 1025ms * 4 = 4100ms -> elapsed = 6000 + 4100 = 10100ms
    const after10s = storyTimeToSource(tl, 4025);
    assert.equal(after10s.fastForwardElapsedSourceMs, 10100);
    assert.equal(after10s.fastForwardSpanSourceMs, 14000);

    // Verify a sub-10s span (9900ms) stays <= 10000ms
    const shortSpanPlan = makePlan({
      edit: {
        clips: [
          { start_ms: 0, end_ms: 5000, speed: 2.0 },
          { start_ms: 5000, end_ms: 9900, speed: 3.0 },
        ],
        cover: { at_ms: 0 },
      },
    });
    const shortTl = buildTimeline(shortSpanPlan, BASE_META);
    const shortState = storyTimeToSource(shortTl, 3000);
    assert.equal(shortState.fastForwardSpanSourceMs, 9900);
  });

  it("enforces cover.at_ms bounds: allows 0 and storyDurationMs - 1, REJECTS storyDurationMs", () => {
    const plan0 = makePlan({
      edit: { clips: [{ start_ms: 0, end_ms: 4000 }], cover: { at_ms: 0 } },
    });
    assert.equal(validateTimeline(plan0, BASE_META).valid, true);

    const planLastValid = makePlan({
      edit: { clips: [{ start_ms: 0, end_ms: 4000 }], cover: { at_ms: 3999 } },
    });
    assert.equal(validateTimeline(planLastValid, BASE_META).valid, true);

    // cover.at_ms === storyDurationMs MUST be rejected (clips are half-open [start_ms, end_ms))
    const planAtEnd = makePlan({
      edit: { clips: [{ start_ms: 0, end_ms: 4000 }], cover: { at_ms: 4000 } },
    });
    const res = validateTimeline(planAtEnd, BASE_META);
    assert.equal(res.valid, false, "cover.at_ms === storyDurationMs must be rejected");
    assert.ok(
      res.errors.some((e) => e.path === "/edit/cover/at_ms"),
      `Expected error at /edit/cover/at_ms, got: ${JSON.stringify(res.errors)}`
    );
  });

  it("computes positive even output width & height for tricky aspect ratios when render.height is omitted", () => {
    const cases = [
      { label: "mobile portrait 390x844 @ w=390", meta: { width: 390, height: 844 }, renderWidth: 390 },
      { label: "mobile portrait 390x844 @ w=400", meta: { width: 390, height: 844 }, renderWidth: 400 },
      { label: "odd source 641x361 @ w=640", meta: { width: 641, height: 361 }, renderWidth: 640 },
      { label: "odd source 641x361 @ w=322", meta: { width: 641, height: 361 }, renderWidth: 322 },
      { label: "ultrawide 2560x600 @ w=1280", meta: { width: 2560, height: 600 }, renderWidth: 1280 },
      { label: "ultrawide 2560x600 @ w=10", meta: { width: 2560, height: 600 }, renderWidth: 10 },
      { label: "extreme tall 100x5000 @ w=500", meta: { width: 100, height: 5000 }, renderWidth: 500 },
    ];

    for (const c of cases) {
      const plan = makePlan({ render: { width: c.renderWidth, fps: 30 } });
      const tl = buildTimeline(plan, { ...BASE_META, ...c.meta });
      const { width, height } = tl.outputDimensions;
      assert.equal(width, c.renderWidth, c.label);
      assert.ok(Number.isInteger(width) && width >= 2 && width % 2 === 0, `${c.label}: width=${width}`);
      assert.ok(
        Number.isInteger(height) && height >= 2 && height <= 16384 && height % 2 === 0,
        `${c.label}: height=${height} must be positive even integer <= 16384`
      );
    }
  });

  it("preserves duplicate source_ms events in order and marks events in skipped gaps as omitted", () => {
    const plan = makePlan({
      recording: {
        path: "recording.webm",
        platform: "macos",
        events: [
          { type: "move", source_ms: 1000, position: { x: 10, y: 10 } },
          { type: "click", source_ms: 1000, position: { x: 10, y: 10 } },
          { type: "shortcut", source_ms: 1000, key: "K", modifiers: ["CMD"] },
          { type: "typing", source_ms: 1000, display: { mode: "count", characters: 5 } },
          // In skipped gap [2000, 4000)
          { type: "click", source_ms: 2000, position: { x: 20, y: 20 } },
          { type: "move", source_ms: 3000, position: { x: 30, y: 30 } },
          // In second clip [4000, 6000)
          { type: "click", source_ms: 4500, position: { x: 40, y: 40 } },
        ],
      },
      edit: {
        clips: [
          { start_ms: 0, end_ms: 2000 },
          { start_ms: 4000, end_ms: 6000 },
        ],
        cover: { at_ms: 0 },
      },
    });

    const tl = buildTimeline(plan, BASE_META);
    assert.deepEqual(
      tl.mappedEvents.slice(0, 4).map((e) => e.type),
      ["move", "click", "shortcut", "typing"]
    );
    for (let i = 0; i < 4; i++) {
      assert.equal(tl.mappedEvents[i].story_ms, 1000);
      assert.equal(tl.mappedEvents[i].omitted, false);
    }

    // Gap events omitted
    assert.equal(tl.mappedEvents[4].omitted, true);
    assert.equal(tl.mappedEvents[4].story_ms, null);
    assert.equal(tl.mappedEvents[5].omitted, true);
    assert.equal(tl.mappedEvents[5].story_ms, null);

    // Second clip event mapped cleanly: 2000 + (4500 - 4000) = 2500
    assert.equal(tl.mappedEvents[6].omitted, false);
    assert.equal(tl.mappedEvents[6].story_ms, 2500);
  });

  it("rejects edit.audio with non-contiguous clips, speed != 1, and silent video", () => {
    // Non-contiguous clips
    const nonContig = makePlan({
      edit: {
        clips: [
          { start_ms: 0, end_ms: 1000, speed: 1 },
          { start_ms: 1001, end_ms: 2000, speed: 1 },
        ],
        cover: { at_ms: 0 },
        audio: { source_track: 0 },
      },
    });
    const r1 = validateTimeline(nonContig, BASE_META);
    assert.equal(r1.valid, false);
    assert.ok(r1.errors.some((e) => e.path === "/edit/clips/1/start_ms"));

    // Speed != 1 (both slow-mo 0.5 and fast-forward 2.0)
    for (const badSpeed of [0.5, 2.0]) {
      const badSpeedPlan = makePlan({
        edit: {
          clips: [{ start_ms: 0, end_ms: 2000, speed: badSpeed }],
          cover: { at_ms: 0 },
          audio: { source_track: 0 },
        },
      });
      const r2 = validateTimeline(badSpeedPlan, BASE_META);
      assert.equal(r2.valid, false, `Expected rejection for audio at speed=${badSpeed}`);
      assert.ok(r2.errors.some((e) => e.path === "/edit/clips/0/speed"));
    }

    // Silent video (audio_streams: 0)
    const silentPlan = makePlan({
      edit: {
        clips: [{ start_ms: 0, end_ms: 2000, speed: 1 }],
        cover: { at_ms: 0 },
        audio: { source_track: 0 },
      },
    });
    const r3 = validateTimeline(silentPlan, { ...BASE_META, audio_streams: 0 });
    assert.equal(r3.valid, false);
    assert.ok(r3.errors.some((e) => e.path === "/edit/audio/source_track"));
  });
});

// ===========================================================================
// 3. Compositor & Visual Torture (src/compositor/)
// ===========================================================================
describe("3. Compositor & Visual Torture", () => {
  it("handles portrait (390x844), ultrawide (1600x400), and tiny (240x180) with zoom 4.0 and 8.0 at all 4 corners", () => {
    const shapes = [
      { name: "portrait", w: 390, h: 844 },
      { name: "ultrawide", w: 1600, h: 400 },
      { name: "tiny", w: 240, h: 180 },
    ];

    for (const { name, w, h } of shapes) {
      const srcRgba = makeSolidRgba(w, h, 35, 65, 110, 255);
      const corners = [
        { x: 0, y: 0 },
        { x: w, y: 0 },
        { x: 0, y: h },
        { x: w, y: h },
      ];

      for (const zoom of [4.0, 8.0]) {
        for (const corner of corners) {
          const camera = [{ at_ms: 0, center: corner, zoom }];
          const view = evaluateCamera(camera, 500, {}, null, { width: w, height: h });

          for (const field of ["left", "top", "width", "height", "zoom"]) {
            assert.ok(
              Number.isFinite(view[field]),
              `${name} zoom=${zoom} corner=(${corner.x},${corner.y}) ${field} must be finite`
            );
          }
          assert.ok(view.left >= -1e-6 && view.left + view.width <= w + 1e-6);
          assert.ok(view.top >= -1e-6 && view.top + view.height <= h + 1e-6);

          const out = composeFrame({
            srcRgba,
            srcW: w,
            srcH: h,
            dstW: w,
            dstH: h,
            storyMs: 500,
            screenplay: {
              recording: { platform: "macos", events: [] },
              edit: { camera },
            },
          });
          assert.equal(out.length, w * h * 4);
          // Spot check no NaN / corrupt alpha
          for (let i = 3; i < out.length; i += Math.max(4, Math.floor(out.length / 200) * 4)) {
            assert.equal(out[i], 255);
          }
        }
      }
    }
  });

  it("wraps very long 180+ char Unicode/emoji/quotes/backticks caption cleanly within wide and narrow (320px / 240px) frames without clipping past canvas edges", () => {
    const longCaption =
      'Press `⌘+⇧+K` — then type "filter:status=open" to verify 🎉 superlongtokenwithoutanyspacesanywhere1234567890abcdefghijklmnopqrstuvwxyz — across multiple narrow & wide viewports with `backticks`, \'quotes\', and symbols ↑↓←→ ✓! Extra text ensures multi-line wrapping fits cleanly even on compact 320x180 and 240x180 frames.';
    assert.ok(longCaption.length >= 280);

    const frameConfigs = [
      { label: "wide 1280x720", w: 1280, h: 720 },
      { label: "narrow 320x240", w: 320, h: 240 },
      { label: "narrow short 320x180", w: 320, h: 180 },
      { label: "tiny 240x180", w: 240, h: 180 },
    ];

    for (const { label, w, h } of frameConfigs) {
      const uiScale = Math.max(0.75, Math.min(2.2, h / 540));
      const fontSize = Math.max(13, Math.round(18 * uiScale));
      const padX = Math.round(18 * uiScale);
      const maxTextW = Math.max(120, Math.round(w * 0.8) - padX * 2);

      const lines = wrapText(longCaption, fontSize, maxTextW, { weight: "medium" });
      assert.ok(lines.length >= 2, `${label}: long caption should wrap into multiple lines`);
      for (const line of lines) {
        const mw = measureText(line, fontSize, { weight: "medium" }).width;
        assert.ok(mw <= maxTextW + 0.5, `${label}: wrapped line "${line}" (${mw}px) exceeded maxTextW (${maxTextW}px)`);
      }

      const rgba = makeSolidRgba(w, h, 240, 240, 245, 255);
      // Must not throw
      drawCaptionPill(rgba, w, h, longCaption, 1, uiScale);

      // Verify pixels changed (caption was rendered) and outer 1px left/right border wasn't clipped over
      let changedPixels = 0;
      for (let i = 0; i < rgba.length; i += 4) {
        if (rgba[i] !== 240 || rgba[i + 1] !== 240 || rgba[i + 2] !== 245) changedPixels++;
      }
      assert.ok(changedPixels > 200, `${label}: expected caption pixels to render`);

      // Check that the bottom-most row y = h - 1 does NOT have solid dark pill interior bleeding past bottom canvas edge
      const bottomRowSolidPillPixels = (() => {
        let count = 0;
        for (let x = 0; x < w; x++) {
          const idx = ((h - 1) * w + x) * 4;
          // Caption pill fill is rgb(15,18,24) @ alpha 224 over rgb(240,240,245) -> ~(42, 45, 51)
          if (rgba[idx] < 60 && rgba[idx + 1] < 60 && rgba[idx + 2] < 65) count++;
        }
        return count;
      })();
      assert.equal(
        bottomRowSolidPillPixels,
        0,
        `${label}: caption pill clipped past bottom edge of canvas (found ${bottomRowSolidPillPixels} dark pill pixels at y=${h - 1})`
      );
    }
  });

  it("collision storm: redactions remain 100% solid #111318 with ZERO bleed under highlights, 3 badges, >> >10s, caption, and cursor ripple", () => {
    const W = 640;
    const H = 360;
    // Bright neon magenta background inside everything to make ANY bleed immediately obvious
    const srcRgba = makeSolidRgba(W, H, 255, 0, 255, 255);

    const topRightRedaction = { x: W - 210, y: 12, width: 196, height: 86 };
    const bottomCenterRedaction = { x: 180, y: H - 78, width: 280, height: 64 };

    const screenplay = {
      recording: {
        platform: "macos",
        events: [
          { type: "move", source_ms: 0, position: { x: 100, y: 100 } },
          // Click directly inside top-right redaction so cursor + ripple land right on it!
          { type: "click", source_ms: 950, position: { x: W - 110, y: 55 } },
          // 3 stacked input badges active simultaneously at storyMs = 1000
          { type: "shortcut", source_ms: 700, key: "K", modifiers: ["CMD", "SHIFT"] },
          { type: "typing", source_ms: 800, display: { mode: "protected" } },
          { type: "typing", source_ms: 900, display: { mode: "count", characters: 12 } },
        ],
      },
      edit: {
        style: { accent: "#00ff88", reduced_motion: false, cursor_size: 1.5 },
        camera: [
          { at_ms: 0, center: { x: W / 2, y: H / 2 }, zoom: 1.0 },
        ],
        // Overlapping highlights covering both redaction zones
        highlights: [
          { start_ms: 0, end_ms: 3000, rect: { x: W - 220, y: 4, width: 214, height: 102 } },
          { start_ms: 0, end_ms: 3000, rect: { x: 160, y: H - 88, width: 320, height: 80 } },
        ],
        captions: [
          {
            start_ms: 0,
            end_ms: 3000,
            text: "Long bottom caption deliberately overlapping the bottom-center redaction area",
          },
        ],
        redactions: [
          { start_ms: 0, end_ms: 3000, rect: topRightRedaction },
          { start_ms: 0, end_ms: 3000, rect: bottomCenterRedaction },
        ],
      },
    };

    const mappedEvents = screenplay.recording.events.map((e) => ({
      ...e,
      story_ms: e.source_ms,
      omitted: false,
    }));

    const out = composeFrame({
      srcRgba,
      srcW: W,
      srcH: H,
      dstW: W,
      dstH: H,
      storyMs: 1000,
      sourceState: {
        source_ms: 12500,
        clipIndex: 0,
        speed: 4,
        fastForwardElapsedSourceMs: 12500,
        fastForwardSpanSourceMs: 15000,
      },
      screenplay,
      timeline: { mappedEvents },
    });

    const [mr, mg, mb, ma] = REDACTION_RGBA;
    for (const [label, rect] of [
      ["top-right", topRightRedaction],
      ["bottom-center", bottomCenterRedaction],
    ]) {
      for (let y = rect.y; y < rect.y + rect.height; y++) {
        for (let x = rect.x; x < rect.x + rect.width; x++) {
          const idx = (y * W + x) * 4;
          if (
            out[idx] !== mr ||
            out[idx + 1] !== mg ||
            out[idx + 2] !== mb ||
            out[idx + 3] !== ma
          ) {
            assert.fail(
              `Bleed in ${label} redaction at (${x},${y}): got [${out[idx]},${out[idx + 1]},${out[idx + 2]},${out[idx + 3]}], expected [${mr},${mg},${mb},${ma}]`
            );
          }
        }
      }
    }
  });

  it("PNG codec handles 1x1, 8-bit grayscale, 8-bit grayscale+alpha, indexed palette (PLTE+tRNS), and extreme stitch aspect ratios", () => {
    // 1x1 RGBA & RGB round-trip
    const px1 = new Uint8Array([12, 34, 56, 200]);
    const png1 = encodePng(px1, 1, 1);
    const dec1 = decodePng(png1);
    assert.equal(dec1.width, 1);
    assert.equal(dec1.height, 1);
    assert.deepEqual(Array.from(dec1.rgba), [12, 34, 56, 200]);

    const rgb1 = encodePng(new Uint8Array([90, 100, 110]), 1, 1, { channels: 3 });
    const decRgb1 = decodePng(rgb1);
    assert.deepEqual(Array.from(decRgb1.rgba), [90, 100, 110, 255]);

    // 8-bit grayscale (colorType 0) 2x1 with tRNS making gray=42 transparent
    const grayPng = buildCustomPng({
      width: 2,
      height: 1,
      bitDepth: 8,
      colorType: 0,
      scanlines: [0, 42, 200],
      trns: [0, 42],
    });
    const decGray = decodePng(grayPng);
    assert.deepEqual(Array.from(decGray.rgba), [42, 42, 42, 0, 200, 200, 200, 255]);

    // 8-bit grayscale + alpha (colorType 4) 2x1
    const grayAlphaPng = buildCustomPng({
      width: 2,
      height: 1,
      bitDepth: 8,
      colorType: 4,
      scanlines: [0, 10, 128, 250, 255],
    });
    const decGrayA = decodePng(grayAlphaPng);
    assert.deepEqual(Array.from(decGrayA.rgba), [10, 10, 10, 128, 250, 250, 250, 255]);

    // Indexed palette (colorType 3) with PLTE + tRNS
    const indexedPng = buildCustomPng({
      width: 3,
      height: 1,
      bitDepth: 8,
      colorType: 3,
      plte: [255, 0, 0, 0, 255, 0, 0, 0, 255],
      trns: [0, 128], // index 0 -> alpha 0, index 1 -> alpha 128, index 2 -> default 255
      scanlines: [0, 0, 1, 2],
    });
    const decIdx = decodePng(indexedPng);
    assert.deepEqual(
      Array.from(decIdx.rgba),
      [255, 0, 0, 0, 0, 255, 0, 128, 0, 0, 255, 255]
    );

    // Extreme aspect ratio stitch: 200x600 vs 800x200
    const tallPng = makeSolidPng(200, 600, 200, 60, 60);
    const widePng = makeSolidPng(800, 200, 60, 200, 60);
    const stitched = stitchComparisonPng(tallPng, widePng, {
      beforeLabel: "Before (Tall)",
      afterLabel: "After (Wide)",
    });
    const decStitched = decodePng(stitched.pngBuffer);
    assert.equal(decStitched.width, stitched.width);
    assert.equal(decStitched.height, stitched.height);
    assert.ok(decStitched.width > 2600, `Expected wide scaled canvas, got ${decStitched.width}`);
    assert.ok(decStitched.height > 600);

    // Tiny 1x1 vs 1x1 stitch must not throw or crash
    const tinyStitched = stitchComparisonPng(png1, png1);
    const decTiny = decodePng(tinyStitched.pngBuffer);
    assert.equal(decTiny.width, tinyStitched.width);
    assert.equal(decTiny.height, tinyStitched.height);
  });
});

// ===========================================================================
// 4. Media & FFmpeg Edge Cases (src/media/)
// ===========================================================================
describe("4. Media & FFmpeg Edge Cases", () => {
  let tmpDir;
  let baseVideo1s;
  let baseVideo3s;

  before(async () => {
    tmpDir = await fsp.mkdtemp(path.join(os.tmpdir(), "open-capture-edge-"));
    baseVideo1s = path.join(tmpDir, "before_640x360_1s.webm");
    baseVideo3s = path.join(tmpDir, "after_800x600_3s.webm");
    await Promise.all([
      createTestVideo(baseVideo1s, { width: 640, height: 360, durationSec: 1, fps: 30, color: "0xcc4444" }),
      createTestVideo(baseVideo3s, { width: 800, height: 600, durationSec: 3, fps: 30, color: "0x44cc66" }),
    ]);
  });

  after(async () => {
    if (tmpDir) {
      await fsp.rm(tmpDir, { recursive: true, force: true }).catch(() => {});
    }
  });

  it("handles filenames with spaces, parentheses, quotes, ampersands, and Unicode across inspect, frame, render, annotate, stitch, and encode-capture", async () => {
    const specialDir = path.join(tmpDir, "dir (v2) — 'test' & 日本語");
    await fsp.mkdir(specialDir, { recursive: true });

    const specialVideo = path.join(specialDir, "my demo (v2) — test.webm");
    await fsp.copyFile(baseVideo1s, specialVideo);

    // 1. inspect
    const inspRes = await runCliSubprocess(["inspect", specialVideo, "--json"]);
    assert.equal(inspRes.code, 0, inspRes.stderr);
    const inspJson = JSON.parse(inspRes.stdout);
    assert.equal(inspJson.width, 640);
    assert.equal(inspJson.height, 360);

    // 2. screenplay frame + render
    const spPath = path.join(specialDir, "plan (v2) — 'demo'.json");
    await fsp.writeFile(
      spPath,
      JSON.stringify({
        version: 1,
        recording: { path: path.basename(specialVideo) },
        edit: {
          clips: [{ start_ms: 0, end_ms: 500 }],
          cover: { at_ms: 100 },
          captions: [{ start_ms: 0, end_ms: 500, text: "Unicode — ⌘ test" }],
        },
        render: { width: 320, fps: 15 },
      }),
      "utf8"
    );

    const frameOut = path.join(specialDir, "preview (v2) — frame.png");
    const frameRes = await runCliSubprocess(["frame", spPath, "--at-ms", "200", "-o", frameOut, "--json"]);
    assert.equal(frameRes.code, 0, frameRes.stderr);
    const frameJson = JSON.parse(frameRes.stdout);
    assert.equal(frameJson.width, 320);

    const renderOut = path.join(specialDir, "rendered (v2) — 'out'.webm");
    const renderRes = await runCliSubprocess(["render", spPath, "-o", renderOut, "--json"]);
    assert.equal(renderRes.code, 0, renderRes.stderr);
    const renderJson = JSON.parse(renderRes.stdout);
    assert.equal(renderJson.width, 320);

    // 3. annotate + stitch with ampersands/spaces/quotes
    const imgA = path.join(specialDir, "before & after (1).png");
    const imgB = path.join(specialDir, "after 'v2' — test.png");
    await fsp.writeFile(imgA, makeSolidPng(160, 120, 200, 80, 80));
    await fsp.writeFile(imgB, makeSolidPng(160, 120, 80, 200, 80));

    const annJsonPath = path.join(specialDir, "ann (v2) & notes.json");
    await fsp.writeFile(
      annJsonPath,
      JSON.stringify({ caption: "Before & After", highlights: [{ x: 10, y: 10, width: 40, height: 30 }] }),
      "utf8"
    );
    const annOut = path.join(specialDir, "annotated (v2) — out.png");
    const annRes = await runCliSubprocess(["annotate", imgA, annJsonPath, "-o", annOut, "--json"]);
    assert.equal(annRes.code, 0, annRes.stderr);
    assert.equal(JSON.parse(annRes.stdout).width, 160);

    const stitchOut = path.join(specialDir, "before & after — stitched.png");
    const stitchRes = await runCliSubprocess(["stitch", imgA, imgB, "-o", stitchOut, "--json"]);
    assert.equal(stitchRes.code, 0, stitchRes.stderr);
    assert.equal(JSON.parse(stitchRes.stdout).mode, "image");

    // 4. encode-capture
    const cdpManifest = path.join(specialDir, "manifest (v2) — cdp.json");
    await fsp.writeFile(
      cdpManifest,
      JSON.stringify({
        version: 1,
        platform: "macos",
        firstFrameEpochSeconds: 1000,
        stopEpochSeconds: 1000.5,
        geometry: { viewportWidth: 160, viewportHeight: 120, devicePixelRatio: 1 },
        frames: [{ file: path.basename(imgA), epochSeconds: 1000 }],
        events: [],
      }),
      "utf8"
    );
    const cdpOut = path.join(specialDir, "cdp (v2) — 'encoded'.webm");
    const cdpRes = await runCliSubprocess(["encode-capture", cdpManifest, "--fps", "15", "-o", cdpOut, "--json"]);
    assert.equal(cdpRes.code, 0, cdpRes.stderr);
    assert.equal(JSON.parse(cdpRes.stdout).width, 160);
  });

  it("handles sparse/weird CDP manifests: single frame, 4s gap, zero events, out-of-range events, Retina dpr 2 & 3, and missing frame PNG", async () => {
    const cdpDir = path.join(tmpDir, "cdp-weird");
    await fsp.mkdir(cdpDir, { recursive: true });
    await fsp.writeFile(path.join(cdpDir, "f0.png"), makeSolidPng(320, 240, 20, 40, 80));
    await fsp.writeFile(path.join(cdpDir, "f1.png"), makeSolidPng(320, 240, 80, 40, 20));
    await fsp.writeFile(path.join(cdpDir, "retina2.png"), makeSolidPng(800, 600, 40, 80, 120));
    await fsp.writeFile(path.join(cdpDir, "retina3.png"), makeSolidPng(900, 600, 120, 80, 40));

    // A. Single frame only + zero events
    const singleManifest = path.join(cdpDir, "single.json");
    await fsp.writeFile(
      singleManifest,
      JSON.stringify({
        version: 1,
        firstFrameEpochSeconds: 500,
        stopEpochSeconds: 500,
        frames: [{ file: "f0.png", epochSeconds: 500 }],
        events: [],
      })
    );
    const singleOut = path.join(cdpDir, "single.webm");
    const singleRes = await encodeCdpCapture(singleManifest, singleOut, { fps: 15 });
    assert.equal(singleRes.encoded_frames, 1);
    assert.deepEqual(singleRes.recording.events, []);
    const singleMeta = await inspectVideo(singleOut);
    assert.equal(singleMeta.width, 320);
    assert.equal(singleMeta.height, 240);

    // B. 2 frames 4 seconds apart + events BEFORE firstFrameEpochSeconds and AFTER stopEpochSeconds
    const gapManifest = path.join(cdpDir, "gap4s.json");
    await fsp.writeFile(
      gapManifest,
      JSON.stringify({
        version: 1,
        platform: "macos",
        firstFrameEpochSeconds: 1000.0,
        stopEpochSeconds: 1004.5,
        geometry: { viewportWidth: 320, viewportHeight: 240, devicePixelRatio: 1 },
        frames: [
          { file: "f0.png", epochSeconds: 1000.0 },
          { file: "f1.png", epochSeconds: 1004.0 },
        ],
        events: [
          { type: "click", epochSeconds: 998.0, x: 50, y: 60 }, // BEFORE start -> clamp to 0
          { type: "click", epochSeconds: 1002.0, x: 100, y: 120 }, // middle -> 2000ms
          { type: "click", epochSeconds: 1020.0, x: 200, y: 180 }, // AFTER stop -> clamp to <= video duration_ms
        ],
      })
    );
    const gapOut = path.join(cdpDir, "gap4s.webm");
    const gapRes = await encodeCdpCapture(gapManifest, gapOut, { fps: 10 });
    assert.ok(gapRes.duration_ms >= 4000, `Expected >=4000ms for 4s gap, got ${gapRes.duration_ms}`);
    assert.equal(gapRes.recording.events.length, 3);
    assert.equal(gapRes.recording.events[0].source_ms, 0);
    assert.equal(gapRes.recording.events[1].source_ms, 2000);
    assert.ok(
      gapRes.recording.events[2].source_ms <= gapRes.duration_ms,
      `Clamped post-stop event source_ms (${gapRes.recording.events[2].source_ms}) must not exceed actual video duration_ms (${gapRes.duration_ms}) or downstream screenplay validation will fail!`
    );

    // Confirm the generated recording section actually validates in a screenplay end-to-end!
    const validCheck = await validateScreenplayEndToEnd({
      version: 1,
      recording: {
        ...gapRes.recording,
        path: gapOut,
      },
      edit: {
        clips: [{ start_ms: 0, end_ms: gapRes.duration_ms }],
        cover: { at_ms: 0 },
      },
      render: { width: 320, fps: 10 },
    });
    assert.equal(validCheck.valid, true, `Generated CDP recording failed validation: ${JSON.stringify(validCheck.errors)}`);

    // B2. 2-frame 30fps capture where WebM duration_ms (66) < Math.round(2*1000/30) (67):
    // post-stop events must clamp to <= outMeta.duration_ms so generated recording.json validates!
    const twoFrameManifest = path.join(cdpDir, "twoframe30fps.json");
    await fsp.writeFile(
      twoFrameManifest,
      JSON.stringify({
        version: 1,
        platform: "macos",
        firstFrameEpochSeconds: 100.0,
        stopEpochSeconds: 100.0 + 2 / 30,
        geometry: { viewportWidth: 320, viewportHeight: 240, devicePixelRatio: 1 },
        frames: [{ file: "f0.png", epochSeconds: 100.0 }],
        events: [{ type: "click", epochSeconds: 200.0, x: 50, y: 50 }],
      })
    );
    const twoFrameOut = path.join(cdpDir, "twoframe30fps.webm");
    const twoFrameRes = await encodeCdpCapture(twoFrameManifest, twoFrameOut, { fps: 30 });
    assert.ok(
      twoFrameRes.recording.events[0].source_ms <= twoFrameRes.duration_ms,
      `Post-stop event source_ms (${twoFrameRes.recording.events[0].source_ms}) exceeds WebM duration_ms (${twoFrameRes.duration_ms})`
    );
    const twoFrameValid = await validateScreenplayEndToEnd({
      version: 1,
      recording: { ...twoFrameRes.recording, path: twoFrameOut },
      edit: { clips: [{ start_ms: 0, end_ms: twoFrameRes.duration_ms }], cover: { at_ms: 0 } },
      render: { width: 320, fps: 30 },
    });
    assert.equal(
      twoFrameValid.valid,
      true,
      `2-frame 30fps CDP recording failed validation: ${JSON.stringify(twoFrameValid.errors)}`
    );

    // B3. Odd-dimension PNG (321x241) + mismatched resize frame + identical timestamps
    await fsp.writeFile(path.join(cdpDir, "odd321x241.png"), makeSolidPng(321, 241, 60, 100, 140));
    const oddManifest = path.join(cdpDir, "odd.json");
    await fsp.writeFile(
      oddManifest,
      JSON.stringify({
        version: 1,
        firstFrameEpochSeconds: 200,
        stopEpochSeconds: 200.4,
        frames: [
          { file: "odd321x241.png", epochSeconds: 200 },
          { file: "f1.png", epochSeconds: 200 },
        ],
        events: [],
      })
    );
    const oddRes = await encodeCdpCapture(oddManifest, path.join(cdpDir, "odd.webm"), { fps: 15 });
    assert.equal(oddRes.width % 2, 0);
    assert.equal(oddRes.height % 2, 0);

    // C. Retina dpr: 2 (via viewportWidth/Height) and dpr: 3 (via devicePixelRatio fallback)
    const dpr2Manifest = path.join(cdpDir, "dpr2.json");
    await fsp.writeFile(
      dpr2Manifest,
      JSON.stringify({
        version: 1,
        firstFrameEpochSeconds: 100,
        stopEpochSeconds: 100.5,
        geometry: { viewportWidth: 400, viewportHeight: 300, devicePixelRatio: 2 },
        frames: [{ file: "retina2.png", epochSeconds: 100 }],
        events: [{ type: "click", epochSeconds: 100.1, x: 150, y: 120 }],
      })
    );
    const dpr2Res = await encodeCdpCapture(dpr2Manifest, path.join(cdpDir, "dpr2.webm"), { fps: 10 });
    assert.deepEqual(dpr2Res.recording.events[0].position, { x: 300, y: 240 });

    const dpr3Manifest = path.join(cdpDir, "dpr3.json");
    await fsp.writeFile(
      dpr3Manifest,
      JSON.stringify({
        version: 1,
        firstFrameEpochSeconds: 100,
        stopEpochSeconds: 100.5,
        geometry: { viewportWidth: 0, viewportHeight: 0, devicePixelRatio: 3 },
        frames: [{ file: "retina3.png", epochSeconds: 100 }],
        events: [{ type: "click", epochSeconds: 100.1, x: 100, y: 80 }],
      })
    );
    const dpr3Res = await encodeCdpCapture(dpr3Manifest, path.join(cdpDir, "dpr3.webm"), { fps: 10 });
    assert.deepEqual(dpr3Res.recording.events[0].position, { x: 300, y: 240 });

    // D. Missing frame PNG -> clean error, no partial output left behind
    const missingManifest = path.join(cdpDir, "missing.json");
    await fsp.writeFile(
      missingManifest,
      JSON.stringify({
        version: 1,
        firstFrameEpochSeconds: 100,
        stopEpochSeconds: 101,
        frames: [
          { file: "f0.png", epochSeconds: 100 },
          { file: "does-not-exist.png", epochSeconds: 100.5 },
        ],
        events: [],
      })
    );
    const missingOut = path.join(cdpDir, "missing.webm");
    await assert.rejects(() => encodeCdpCapture(missingManifest, missingOut, { fps: 10 }), /ENOENT/);
    assert.equal(fs.existsSync(missingOut), false, "Partial output WebM should be cleaned up on error");
  });

  it("stitches videos with mismatched durations (1s vs 3s) and sizes (640x360 vs 800x600) into playable WebM & MP4", async () => {
    const outWebm = path.join(tmpDir, "stitched-mismatch.webm");
    const outMp4 = path.join(tmpDir, "stitched-mismatch.mp4");

    const webmRes = await stitchVideosSideBySide(baseVideo1s, baseVideo3s, outWebm, {
      beforeLabel: "1s 640x360",
      afterLabel: "3s 800x600",
    });
    assert.equal(webmRes.format, "webm");
    assert.ok(webmRes.width % 2 === 0 && webmRes.height % 2 === 0);
    assert.ok(webmRes.duration_ms >= 2800, `Expected padded ~3s WebM, got ${webmRes.duration_ms}ms`);
    assert.ok(String(webmRes.codec).toLowerCase().includes("vp9"));
    assert.equal(webmRes.pixel_format, "yuv420p");

    const mp4Res = await stitchVideosSideBySide(baseVideo1s, baseVideo3s, outMp4, {
      beforeLabel: "Before",
      afterLabel: "After",
    });
    assert.equal(mp4Res.format, "mp4");
    assert.ok(mp4Res.width % 2 === 0 && mp4Res.height % 2 === 0);
    assert.ok(mp4Res.duration_ms >= 2800, `Expected padded ~3s MP4, got ${mp4Res.duration_ms}ms`);
    assert.ok(String(mp4Res.codec).toLowerCase().includes("h264"));
    assert.equal(mp4Res.pixel_format, "yuv420p");
  });

  it("CLI returns clean non-zero exit + valid JSON error for nonexistent, 0-byte, non-video, and invalid screenplay files", async () => {
    const zeroByte = path.join(tmpDir, "empty.webm");
    const fakeVideo = path.join(tmpDir, "not-a-video.webm");
    const badJsonSp = path.join(tmpDir, "broken-syntax.json");
    const badSchemaSp = path.join(tmpDir, "bad-schema.json");

    await fsp.writeFile(zeroByte, Buffer.alloc(0));
    await fsp.writeFile(fakeVideo, "this is plain text pretending to be a webm video\n", "utf8");
    await fsp.writeFile(badJsonSp, "{ invalid json !!!", "utf8");
    await fsp.writeFile(badSchemaSp, JSON.stringify({ version: 99, recording: {} }), "utf8");

    const cases = [
      { label: "nonexistent inspect", args: ["inspect", path.join(tmpDir, "nope.webm"), "--json"] },
      { label: "0-byte inspect", args: ["inspect", zeroByte, "--json"] },
      { label: "text-as-webm inspect", args: ["inspect", fakeVideo, "--json"] },
      { label: "broken JSON validate", args: ["validate", badJsonSp, "--json"] },
      { label: "invalid schema validate", args: ["validate", badSchemaSp, "--json"] },
      { label: "broken JSON render", args: ["render", badJsonSp, "-o", path.join(tmpDir, "x.webm"), "--json"] },
    ];

    for (const c of cases) {
      const res = await runCliSubprocess(c.args);
      assert.notEqual(res.code, 0, `${c.label}: expected non-zero exit code`);
      let parsed;
      try {
        parsed = JSON.parse(res.stdout);
      } catch (err) {
        assert.fail(`${c.label}: expected valid JSON on stdout with --json, got: ${JSON.stringify(res.stdout)} (stderr: ${res.stderr})`);
      }
      assert.ok(
        parsed.ok === false || parsed.valid === false,
        `${c.label}: expected ok:false or valid:false, got ${JSON.stringify(parsed)}`
      );
    }
  });
});

// ===========================================================================
// 5. Prefs & PR Heuristics Edge Cases (src/mcp/prefs.mjs, src/mcp/pr-heuristics.mjs)
// ===========================================================================
describe("5. Prefs & PR Heuristics Edge Cases", () => {
  let configDir;
  let prevEnv;

  before(async () => {
    configDir = await fsp.mkdtemp(path.join(os.tmpdir(), "open-capture-prefs-edge-"));
    prevEnv = process.env.OPEN_CAPTURE_CONFIG_DIR;
    process.env.OPEN_CAPTURE_CONFIG_DIR = configDir;
  });

  after(async () => {
    if (prevEnv === undefined) delete process.env.OPEN_CAPTURE_CONFIG_DIR;
    else process.env.OPEN_CAPTURE_CONFIG_DIR = prevEnv;
    await fsp.rm(configDir, { recursive: true, force: true }).catch(() => {});
  });

  it("recovers cleanly from corrupted preferences.json (invalid JSON, arrays, primitives, wrong field types)", async () => {
    const cfgPath = getConfigPath();
    const corruptPayloads = [
      "{ not valid json at all",
      "",
      "[]",
      "[1, 2, 3]",
      '"just a string"',
      "42",
      "null",
      JSON.stringify({ auto_capture: 12345 }),
      JSON.stringify({ auto_capture: "invalid_mode" }),
      JSON.stringify({ auto_capture: { nested: true } }),
      JSON.stringify({ auto_capture: true }),
    ];

    for (const raw of corruptPayloads) {
      await fsp.writeFile(cfgPath, raw, "utf8");
      const state = getAutoCapture();
      assert.equal(state.auto_capture, null, `Expected null recovery for payload: ${raw}`);
    }

    // Verify setAutoCapture still succeeds after corrupt file on disk
    await fsp.writeFile(cfgPath, "{ broken !!!", "utf8");
    const updated = setAutoCapture("always");
    assert.equal(updated.auto_capture, "always");
    assert.equal(getAutoCapture().auto_capture, "always");
  });

  it("PR heuristics: handles empty inputs and case-insensitive negations", () => {
    const empty = assessPrVisualChange();
    assert.equal(empty.eligibility, "non_visual");
    assert.equal(empty.has_existing_media, false);
    assert.equal(empty.suggested_format, "none");

    const negations = [
      "No User-Facing Changes",
      "NO VISUAL IMPACT on UI",
      "Pure Backend-Only refactor",
      "NON-VISUAL cleanup of Sidebar.tsx",
      "internal-only plumbing",
    ];
    for (const text of negations) {
      const res = assessPrVisualChange({
        title: text,
        changedFiles: ["src/components/Sidebar.tsx", "src/styles/app.css"],
      });
      assert.equal(res.eligibility, "non_visual", `Expected non_visual for negation "${text}"`);
      assert.equal(res.suggested_format, "none");
    }
  });

  it("PR heuristics: HTML comments and inline/fenced code blocks do NOT falsely trigger has_existing_media", () => {
    // 1. HTML comment template placeholder (super common in GitHub PR templates!)
    const commentHidden = assessPrVisualChange({
      title: "Redesign settings modal",
      body: `## Summary\nUpdated modal spacing.\n<!-- Attach before/after screenshots here:\n![placeholder](https://example.com/fake.png)\n<video src="https://example.com/demo.mp4"></video>\n-->`,
      changedFiles: ["src/components/SettingsModal.tsx"],
    });
    assert.equal(
      commentHidden.has_existing_media,
      false,
      "Media inside <!-- HTML comments --> must NOT trigger has_existing_media"
    );

    // 2. Backticked inline code mentioning <video> or <img src="..."> or ![alt](url.png)
    const backtickInline = assessPrVisualChange({
      title: "Fix video player button styling",
      body: "Updated `<video>` controls and replaced `<img src=\"icon.png\">` with inline SVG. See `![example](a.png)` syntax.",
      changedFiles: ["src/components/Player.tsx"],
    });
    assert.equal(
      backtickInline.has_existing_media,
      false,
      "Media tags inside inline `code` must NOT trigger has_existing_media"
    );

    // 3. Fenced code block containing HTML/Markdown media examples
    const fencedBlock = assessPrVisualChange({
      title: "Document media embed helper",
      body: "Example usage:\n```html\n<video controls src=\"https://example.com/clip.webm\"></video>\n<img src=\"https://example.com/a.png\" />\n```\n",
      changedFiles: ["src/components/Embed.tsx"],
    });
    assert.equal(
      fencedBlock.has_existing_media,
      false,
      "Media tags inside fenced ```code``` blocks must NOT trigger has_existing_media"
    );

    // 4. Real media OUTSIDE comment/code still triggers true!
    const realMedia = assessPrVisualChange({
      title: "Update modal with real screenshot",
      body: "<!-- ![commented](fake.png) -->\nHere is the actual screenshot:\n![real](https://github.com/user-attachments/assets/abc-123)",
      changedFiles: ["src/components/Modal.tsx"],
    });
    assert.equal(realMedia.has_existing_media, true);

    // 5. GitHub PR template HTML comment containing negation guidance must NOT suppress a real visual PR!
    const templateCommentNegation = assessPrVisualChange({
      title: "Polish command palette modal",
      body: "Updated modal layout and button spacing.\n<!-- If this PR has no UI changes, you can skip attaching screenshots. -->",
      changedFiles: ["src/components/CommandPalette.tsx"],
    });
    assert.equal(
      templateCommentNegation.eligibility,
      "visual",
      "Negation phrase inside <!-- HTML comment --> must NOT override a real visual PR"
    );
  });

  it("PR heuristics: accurately classifies large multi-file mixed diff", () => {
    const files = [
      // Excluded tests, stories, generated, build, fixtures
      ...Array.from({ length: 15 }, (_, i) => `src/components/Widget${i}.test.tsx`),
      ...Array.from({ length: 10 }, (_, i) => `src/stories/Button${i}.stories.tsx`),
      "dist/bundle.min.css",
      "__fixtures__/mock.tsx",
      "generated/icons.jsx",
      // Non-UI backend / config files
      ...Array.from({ length: 15 }, (_, i) => `server/handlers/route${i}.ts`),
      "package.json",
      "migrations/001_init.sql",
      // Real UI files across multiple platforms
      "src/components/CommandPalette.tsx",
      "src/styles/palette.scss",
      "ios/Views/SettingsModal.swift",
      "android/ui/ProfileScreen.kt",
      "lib/pages/checkout_screen.dart",
    ];

    const res = assessPrVisualChange({
      title: "Cross-platform command palette and profile screen polish",
      body: "Improves keyboard navigation and focus transitions.",
      changedFiles: files,
      diffText: "+ const [open, setOpen] = useState(false);\n+ onKeyDown={handleShortcut}\n",
    });

    assert.equal(res.eligibility, "visual");
    assert.equal(res.suggested_format, "video");
    assert.equal(res.matched_files.length, 5);
    assert.ok(res.confidence >= 0.9);
  });
});
