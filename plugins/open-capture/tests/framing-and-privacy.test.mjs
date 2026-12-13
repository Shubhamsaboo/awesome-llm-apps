import assert from "node:assert/strict";
import { execFile } from "node:child_process";
import fsp from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { PassThrough } from "node:stream";
import { after, before, describe, it } from "node:test";
import { promisify } from "node:util";

import { stitchComparisonPng } from "../src/compositor/annotate.mjs";
import { decodePng, encodePng } from "../src/compositor/png.mjs";
import { startCapture } from "../src/helpers/cdp-recorder.mjs";
import { assessPrVisualChange } from "../src/mcp/pr-heuristics.mjs";
import {
  executeTool,
  runStitchComparison,
  startMcpServer,
} from "../src/mcp/server.mjs";
import {
  createVideoEncoder,
  createVideoFrameReader,
  getFfmpegPath,
  stitchVideosSideBySide,
} from "../src/media/ffmpeg.mjs";
import { renderPreviewFrame, renderScreenplay } from "../src/media/render.mjs";
import { validateTimeline } from "../src/schema/timeline.mjs";

const execFileAsync = promisify(execFile);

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

describe("Framing, Symlink & Privacy Invariants", () => {
  let tmpDir;
  let threeBandVideo;

  before(async () => {
    tmpDir = await fsp.mkdtemp(path.join(os.tmpdir(), "open-capture-r2-"));
    // 2s 10fps video: [0..500ms) BLUE, [500..1000ms) bright RED (trimmed secret gap), [1000..2000ms) GREEN
    threeBandVideo = path.join(tmpDir, "three-band.webm");
    const ffmpeg = getFfmpegPath();
    await execFileAsync(ffmpeg, [
      "-y",
      "-v",
      "error",
      "-f",
      "lavfi",
      "-i",
      "color=c=0x2244ff:s=160x120:r=10:d=0.5",
      "-f",
      "lavfi",
      "-i",
      "color=c=0xff0000:s=160x120:r=10:d=0.5",
      "-f",
      "lavfi",
      "-i",
      "color=c=0x00cc44:s=160x120:r=10:d=1.0",
      "-filter_complex",
      "[0:v][1:v][2:v]concat=n=3:v=1:a=0[v]",
      "-map",
      "[v]",
      "-c:v",
      "libvpx-vp9",
      "-pix_fmt",
      "yuv420p",
      threeBandVideo,
    ]);
  });

  after(async () => {
    if (tmpDir) {
      await fsp.rm(tmpDir, { recursive: true, force: true }).catch(() => {});
    }
  });

  it("enforces minSourceMs in createVideoFrameReader across trimmed-out secret gaps", async () => {
    const reader = createVideoFrameReader(threeBandVideo, {
      width: 160,
      height: 120,
      fps: 10,
      durationMs: 2000,
    });
    try {
      // Read inside Clip 0 [160..500) so stream cadence lands at 60, 160, ..., 960, 1060ms
      const f0 = await reader.getFrameAt(160, { minSourceMs: 160 });
      assert.ok(f0.length === 160 * 120 * 4);

      // Jump across trimmed RED gap [500..1000) into Clip 1 [1000..2000) with minSourceMs=1000
      const f1 = await reader.getFrameAt(1000, { minSourceMs: 1000 });
      const idx = (60 * 160 + 80) * 4;
      assert.ok(
        f1[idx] < 60 && f1[idx + 1] > 120,
        `Leaked trimmed RED frame across clip boundary! RGB=[${f1[idx]}, ${f1[idx + 1]}, ${f1[idx + 2]}]`
      );
    } finally {
      await reader.close();
    }
  });

  it("flushes final typing burst with async exposeFunction, catches Shadow DOM host [data-sensitive], tightens pre-existing dir mode, and rejects symlink dir", async () => {
    // 1. Pre-existing 0o755 dir gets tightened to 0o700
    const capDir = path.join(tmpDir, "preexisting-cdp");
    await fsp.mkdir(capDir, { recursive: true, mode: 0o755 });
    if (process.platform !== "win32") {
      await fsp.chmod(capDir, 0o755);
    }

    // 2. Symlink capture dir is rejected
    const symDir = path.join(tmpDir, "sym-cdp");
    await fsp.symlink(capDir, symDir);
    const noopPage = { context: () => ({ newCDPSession: async () => ({}) }) };
    await assert.rejects(() => startCapture(noopPage, symDir), /symlink|symbolic link/i);

    const exposed = {};
    const cdpListeners = {};
    const mockWindow = {
      innerWidth: 640,
      innerHeight: 480,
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
    const mockDoc = {
      head: { appendChild() {} },
      documentElement: { appendChild() {} },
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
      // Simulate real Playwright async exposeFunction (delivers over CDP on a later tick!)
      async exposeFunction(name, fn) {
        exposed[name] = (arg) =>
          new Promise((resolve) => {
            setTimeout(() => {
              fn(arg);
              resolve();
            }, 8);
          });
      },
      async addInitScript() {},
      async evaluate(fn, arg) {
        const prevWin = globalThis.window;
        const prevDoc = globalThis.document;
        const prevPerf = globalThis.performance;
        globalThis.window = Object.assign(mockWindow, exposed);
        globalThis.document = mockDoc;
        globalThis.performance = { timeOrigin: 1000_000, now: () => 50 };
        try {
          return await fn(arg);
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

    const session = await startCapture(mockPage, capDir, { hideCursor: true });
    if (process.platform !== "win32") {
      const st = await fsp.lstat(capDir);
      assert.equal(st.mode & 0o077, 0, "Pre-existing capture dir must be tightened to 0o700");
    }

    await cdpListeners["Page.screencastFrame"]({
      data: makeSolidPng(80, 60, 20, 30, 40).toString("base64"),
      sessionId: 1,
      metadata: { timestamp: 1000.0, deviceWidth: 80, deviceHeight: 60 },
    });

    // Shadow DOM host carries data-sensitive while inner <input type="text"> does not!
    const shadowHost = {
      tagName: "SECRET-INPUT",
      getAttribute: (k) => (k === "data-sensitive" ? "" : null),
      closest: () => null,
    };
    const innerPlainInput = {
      tagName: "INPUT",
      type: "text",
      getAttribute: (k) => (k === "type" ? "text" : null),
      closest: () => null, // stops at shadow root!
    };

    const prevWin = globalThis.window;
    const prevPerf = globalThis.performance;
    globalThis.window = Object.assign(mockWindow, exposed);
    globalThis.performance = { timeOrigin: 1000_000, now: () => 120 };
    try {
      for (const fn of mockWindow.listeners.keydown || []) {
        fn({
          isTrusted: true,
          key: "s",
          altKey: false,
          ctrlKey: false,
          metaKey: false,
          shiftKey: false,
          target: shadowHost,
          composedPath: () => [innerPlainInput, { nodeType: 11 }, shadowHost],
          timeStamp: 120,
        });
      }
    } finally {
      if (prevWin === undefined) delete globalThis.window;
      else globalThis.window = prevWin;
      if (prevPerf === undefined) delete globalThis.performance;
      else globalThis.performance = prevPerf;
    }

    // Immediately stop() — async exposeFunction must flush before stopped = true!
    const res = await session.stop("async-flush", "passed");
    assert.equal(res.manifest.events.length, 1, "Final typing burst must not be dropped by async exposeFunction");
    assert.deepEqual(res.manifest.events[0].display, { mode: "protected" });
  });

  it("caps extreme stitchComparisonPng dimensions/pixels, rejects impossible extreme-aspect strips, and truncates huge labels in O(N)", () => {
    const tall = makeSolidPng(390, 2400, 100, 40, 40);
    const wide = makeSolidPng(2400, 300, 40, 100, 40);

    const res = stitchComparisonPng(tall, wide, {
      beforeLabel: "Before",
      afterLabel: "After",
    });

    assert.ok(res.width <= 16384 && res.height <= 16384, `Dimensions exceeded 16384: ${res.width}x${res.height}`);
    assert.ok(res.width * res.height <= 67_108_864, `Pixel count exceeded 67M: ${res.width * res.height}`);
    // Decodes back cleanly with decodePng
    const decoded = decodePng(res.pngBuffer);
    assert.equal(decoded.width, res.width);
    assert.equal(decoded.height, res.height);

    // Decoupled 50_000-char label truncation timing assertion on a small 120x80 pair
    const smallA = makeSolidPng(120, 80, 100, 40, 40);
    const smallB = makeSolidPng(120, 80, 40, 100, 40);
    const hugeLabel = "A".repeat(50_000);
    const startMs = Date.now();
    const labelRes = stitchComparisonPng(smallA, smallB, {
      beforeLabel: hugeLabel,
      afterLabel: hugeLabel,
    });
    const elapsedMs = Date.now() - startMs;
    assert.ok(labelRes.pngBuffer.length > 0);
    assert.ok(elapsedMs < 1000, `50k-char label truncation took too long (${elapsedMs}ms)`);

    // Two extreme-aspect 16384x1 PNGs cannot fit side-by-side within MAX_STITCH_DIMENSION
    const stripA = makeSolidPng(16384, 1, 10, 20, 30);
    const stripB = makeSolidPng(16384, 1, 30, 20, 10);
    assert.throws(
      () => stitchComparisonPng(stripA, stripB),
      /16384|dimension|exceed|limit|fit/i
    );
  });

  it("rejects PNG+PNG stitched to video extensions, rejects CLI/library symlink outputs, and hardens MCP framing & parameter strictness", async () => {
    const p1 = path.join(tmpDir, "a.png");
    const p2 = path.join(tmpDir, "b.png");
    await fsp.writeFile(p1, makeSolidPng(32, 32, 10, 20, 30));
    await fsp.writeFile(p2, makeSolidPng(32, 32, 30, 20, 10));

    // 1. PNG + PNG -> .mp4 MUST fail
    await assert.rejects(
      () => runStitchComparison(p1, p2, path.join(tmpDir, "wrong.mp4")),
      /\.png/i
    );

    // 2. Symlink refusal on renderPreviewFrame, renderScreenplay, and stitchVideosSideBySide
    const symOutPng = path.join(tmpDir, "sym-frame.png");
    const symOutWebm = path.join(tmpDir, "sym-render.webm");
    await fsp.symlink(p1, symOutPng);
    await fsp.symlink(threeBandVideo, symOutWebm);

    const validPlan = {
      version: 1,
      recording: { path: threeBandVideo },
      edit: { clips: [{ start_ms: 1000, end_ms: 1500, speed: 1 }], cover: { at_ms: 100 } },
      render: { width: 160, height: 120, fps: 10 },
    };
    await assert.rejects(() => renderPreviewFrame(validPlan, 100, symOutPng), /symbolic link|symlink/i);
    await assert.rejects(() => renderScreenplay(validPlan, symOutWebm), /symbolic link|symlink/i);
    await assert.rejects(() => stitchVideosSideBySide(threeBandVideo, threeBandVideo, symOutWebm), /symbolic link|symlink/i);
    await assert.rejects(
      async () => await createVideoEncoder(symOutWebm, { width: 160, height: 120, fps: 10 }),
      /symbolic link|symlink/i
    );

    // 3. MCP parameter strictness: non-integer at_ms & empty string screen rejected
    await assert.rejects(
      () => executeTool("capture_render_frame", { screenplay: validPlan, at_ms: 12.5, output: path.join(tmpDir, "f.png") }),
      /integer/i
    );
    await assert.rejects(
      () => executeTool("capture_screenshot", { output: path.join(tmpDir, "s.png"), screen: "   " }),
      /non-empty|screen/i
    );

    // 4a. MCP stdio rejects invalid Content-Length: 100abc
    const badIn = new PassThrough();
    const badOut = new PassThrough();
    const badChunks = [];
    badOut.on("data", (c) => badChunks.push(c));
    const badServer = startMcpServer({ input: badIn, output: badOut });
    const req = JSON.stringify({ jsonrpc: "2.0", id: 1, method: "ping" });
    badIn.write(`Content-Length: 100abc\r\n\r\n${req}`);
    badIn.end();
    await badServer.whenIdle();
    assert.match(Buffer.concat(badChunks).toString("utf8"), /"code":-32600|"code":-32700/);

    // 4b. MCP stdio: half-closed stdin does NOT prematurely abort in-flight signal, and delivers valid response
    const input = new PassThrough();
    const output = new PassThrough();
    const chunks = [];
    output.on("data", (c) => chunks.push(c));
    const server = startMcpServer({ input, output });
    input.write(`Content-Length: ${Buffer.byteLength(req, "utf8")}\r\n\r\n${req}`);
    input.end();
    assert.equal(server.signal.aborted, false, "Half-closed stdin must not prematurely abort in-flight signal");
    await server.whenIdle();
    assert.match(Buffer.concat(chunks).toString("utf8"), /"id":1/);
  });

  it("ignores non-media GitLab /uploads/ attachments and allows Math.ceil(storyDurationMs) caption end_ms", () => {
    const nonMediaUpload = assessPrVisualChange({
      title: "feat: new sidebar drawer",
      body: "Debug logs: [trace.json](/uploads/0123456789abcdef0123456789abcdef/trace.json)",
      changedFiles: ["src/Sidebar.tsx"],
      autoCapture: "always",
    });
    assert.equal(nonMediaUpload.has_existing_media, false);
    assert.equal(nonMediaUpload.recommended_action, "auto_draft");

    const mediaUpload = assessPrVisualChange({
      title: "feat: new sidebar drawer",
      body: "Demo: [demo.webm](/uploads/0123456789abcdef0123456789abcdef/demo.webm)",
      changedFiles: ["src/Sidebar.tsx"],
      autoCapture: "always",
    });
    assert.equal(mediaUpload.has_existing_media, true);
    assert.equal(mediaUpload.recommended_action, "none");

    // Fractional storyDurationMs (1000 / 3 = 333.333ms) allows integer caption end_ms = 334
    const fracRes = validateTimeline(
      {
        version: 1,
        recording: { path: "rec.webm" },
        edit: {
          clips: [{ start_ms: 0, end_ms: 1000, speed: 3 }],
          cover: { at_ms: 100 },
          captions: [{ start_ms: 0, end_ms: 334, text: "Covers fractional tail" }],
        },
        render: { width: 320, height: 180, fps: 30 },
      },
      { width: 320, height: 180, duration_ms: 2000, fps: 30, audio_streams: 0 }
    );
    assert.equal(fracRes.valid, true, JSON.stringify(fracRes.errors));
  });
});
