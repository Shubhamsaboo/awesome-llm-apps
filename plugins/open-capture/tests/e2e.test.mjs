import test, { describe, before, after } from "node:test";
import assert from "node:assert/strict";
import { execFile, spawn } from "node:child_process";
import { promisify } from "node:util";
import fs from "node:fs/promises";
import path from "node:path";
import os from "node:os";
import { fileURLToPath } from "node:url";

import { decodePng, encodePng } from "../src/compositor/png.mjs";
import { evaluateCamera } from "../src/compositor/motion.mjs";
import { REDACTION_RGBA } from "../src/compositor/overlay.mjs";

const execFileAsync = promisify(execFile);

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const REPO_ROOT = path.resolve(__dirname, "..");
const CLI_PATH = path.join(REPO_ROOT, "src", "cli", "index.mjs");
const PNG_SIGNATURE = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);

async function runCli(args, envOverrides = {}) {
  const { stdout, stderr } = await execFileAsync(process.execPath, [CLI_PATH, ...args], {
    cwd: REPO_ROOT,
    env: { ...process.env, ...envOverrides },
    maxBuffer: 16 * 1024 * 1024,
  });
  return { stdout, stderr };
}

async function runCliJson(args, envOverrides = {}) {
  const { stdout, stderr } = await runCli([...args, "--json"], envOverrides);
  try {
    return { data: JSON.parse(stdout), stdout, stderr };
  } catch (err) {
    throw new Error(`CLI did not output valid JSON for "${args.join(" ")}": ${err.message}\nSTDOUT:\n${stdout}\nSTDERR:\n${stderr}`);
  }
}

async function ffprobeJson(videoPath) {
  const { stdout } = await execFileAsync("ffprobe", [
    "-v",
    "quiet",
    "-print_format",
    "json",
    "-show_format",
    "-show_streams",
    videoPath,
  ]);
  return JSON.parse(stdout);
}

function makeSolidPng(width, height, r, g, b, a = 255) {
  const rgba = new Uint8Array(width * height * 4);
  for (let i = 0; i < rgba.length; i += 4) {
    rgba[i] = r;
    rgba[i + 1] = g;
    rgba[i + 2] = b;
    rgba[i + 3] = a;
  }
  return encodePng(rgba, width, height);
}

function assertSolidRedactionPixels(decoded, x0, y0, x1, y1, label) {
  const [mr, mg, mb, ma] = REDACTION_RGBA;
  const cx0 = Math.max(0, Math.floor(x0));
  const cy0 = Math.max(0, Math.floor(y0));
  const cx1 = Math.min(decoded.width, Math.ceil(x1));
  const cy1 = Math.min(decoded.height, Math.ceil(y1));

  assert.ok(cx1 > cx0 && cy1 > cy0, `${label}: redacted region must be non-empty inside frame`);

  let checked = 0;
  for (let py = cy0; py < cy1; py++) {
    for (let px = cx0; px < cx1; px++) {
      const idx = (py * decoded.width + px) * 4;
      const r = decoded.rgba[idx];
      const g = decoded.rgba[idx + 1];
      const b = decoded.rgba[idx + 2];
      const a = decoded.rgba[idx + 3];
      if (r !== mr || g !== mg || b !== mb || a !== ma) {
        assert.fail(
          `${label}: pixel bleed detected at (${px}, ${py}): expected [${mr},${mg},${mb},${ma}], got [${r},${g},${b},${a}]`
        );
      }
      checked += 1;
    }
  }
  assert.ok(checked > 0, `${label}: checked ${checked} redacted pixels`);
  return checked;
}

class StdioMcpClient {
  constructor(child) {
    this.child = child;
    this.buffer = "";
    this.pending = new Map();
    this.nextId = 1;
    this.stderrChunks = [];

    child.stdout.setEncoding("utf8");
    child.stdout.on("data", (chunk) => {
      this.buffer += chunk;
      let nl;
      while ((nl = this.buffer.indexOf("\n")) !== -1) {
        const line = this.buffer.slice(0, nl).trim();
        this.buffer = this.buffer.slice(nl + 1);
        if (!line) continue;
        const msg = JSON.parse(line);
        if (Object.prototype.hasOwnProperty.call(msg, "id") && this.pending.has(msg.id)) {
          const { resolve } = this.pending.get(msg.id);
          this.pending.delete(msg.id);
          resolve(msg);
        }
      }
    });

    child.stderr.setEncoding("utf8");
    child.stderr.on("data", (chunk) => {
      this.stderrChunks.push(chunk);
    });
  }

  request(method, params = {}) {
    const id = this.nextId++;
    const payload = JSON.stringify({ jsonrpc: "2.0", id, method, params }) + "\n";
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        this.pending.delete(id);
        reject(new Error(`MCP request "${method}" (id=${id}) timed out. stderr: ${this.stderrChunks.join("")}`));
      }, 15000);
      this.pending.set(id, {
        resolve: (msg) => {
          clearTimeout(timer);
          resolve(msg);
        },
      });
      this.child.stdin.write(payload);
    });
  }

  notify(method, params = {}) {
    const payload = JSON.stringify({ jsonrpc: "2.0", method, params }) + "\n";
    this.child.stdin.write(payload);
  }

  async close() {
    this.child.stdin.end();
    await new Promise((resolve) => {
      if (this.child.exitCode !== null) return resolve();
      this.child.once("exit", resolve);
      setTimeout(() => {
        this.child.kill("SIGTERM");
        resolve();
      }, 3000);
    });
  }
}

describe("open-capture E2E verification suite", () => {
  let tmpDir;
  let configDir;
  let sourceVideoPath;
  let screenplayPath;
  let screenplayObj;
  let previewPngPath;

  before(async () => {
    tmpDir = await fs.mkdtemp(path.join(os.tmpdir(), "open-capture-e2e-"));
    configDir = path.join(tmpDir, "config");
    await fs.mkdir(configDir, { recursive: true });

    sourceVideoPath = path.join(tmpDir, "synthetic-source.webm");
    // Generate 4s 960x540 30fps synthetic test video with 440Hz audio tone
    await execFileAsync("ffmpeg", [
      "-y",
      "-f",
      "lavfi",
      "-i",
      "testsrc2=size=960x540:rate=30:duration=4",
      "-f",
      "lavfi",
      "-i",
      "sine=frequency=440:duration=4",
      "-c:v",
      "libvpx-vp9",
      "-crf",
      "28",
      "-b:v",
      "0",
      "-row-mt",
      "1",
      "-cpu-used",
      "6",
      "-pix_fmt",
      "yuv420p",
      "-c:a",
      "libopus",
      "-b:a",
      "64k",
      sourceVideoPath,
    ]);

    screenplayPath = path.join(tmpDir, "screenplay.json");
    previewPngPath = path.join(tmpDir, "preview-1500.png");

    // Full Screenplay v1 exercising trim, 2x speedup, cover, zoom, captions, highlights,
    // double-pass privacy redactions, pointer events, shortcut, typing (protected & count), and accent.
    // Clips:
    //   [200..1200] @ 1.0x -> 1000ms story (0..1000)
    //   [1200..2800] @ 2.0x -> 800ms story (1000..1800)
    //   [3000..3800] @ 1.0x -> 800ms story (1800..2600)
    // Total story = 2600ms
    screenplayObj = {
      version: 1,
      recording: {
        path: sourceVideoPath,
        platform: "macos",
        dimensions: { width: 960, height: 540 },
        events: [
          { type: "move", source_ms: 100, position: { x: 80, y: 80 } }, // trimmed out
          { type: "move", source_ms: 300, position: { x: 200, y: 180 } },
          { type: "click", source_ms: 600, position: { x: 420, y: 260 }, button: "left" },
          { type: "shortcut", source_ms: 900, modifiers: ["CMD", "SHIFT"], key: "K" },
          { type: "typing", source_ms: 1300, display: { mode: "protected" } },
          {
            type: "drag",
            source_ms: 1800,
            from: { x: 300, y: 200 },
            to: { x: 600, y: 340 },
            button: "left",
          },
          { type: "typing", source_ms: 3200, display: { mode: "count", characters: 14 } },
        ],
      },
      edit: {
        clips: [
          { start_ms: 200, end_ms: 1200, speed: 1.0 },
          { start_ms: 1200, end_ms: 2800, speed: 2.0 },
          { start_ms: 3000, end_ms: 3800, speed: 1.0 },
        ],
        cover: { at_ms: 2000 },
        camera: [
          { at_ms: 0, center: { x: 480, y: 270 }, zoom: 1.0 },
          { at_ms: 600, center: { x: 480, y: 270 }, zoom: 1.45 },
          { at_ms: 2100, center: { x: 480, y: 270 }, zoom: 1.0 },
        ],
        captions: [
          { start_ms: 100, end_ms: 1000, text: "Open search palette and select filter" },
          { start_ms: 1100, end_ms: 2500, text: "Mask sensitive credentials during zoom" },
        ],
        highlights: [
          // Intentionally overlaps the redaction rect to prove double-pass privacy invariance
          { start_ms: 1000, end_ms: 2200, rect: { x: 350, y: 170, width: 260, height: 200 } },
        ],
        redactions: [
          { start_ms: 0, end_ms: 2600, rect: { x: 400, y: 210, width: 160, height: 120 } },
        ],
        style: {
          accent: "#58c98a",
          camera_response_ms: 520,
          cursor_size: 1.1,
          reduced_motion: false,
        },
      },
      render: {
        width: 960,
        height: 540,
        fps: 30,
        format: "webm",
      },
    };

    await fs.writeFile(screenplayPath, JSON.stringify(screenplayObj, null, 2), "utf8");
  });

  after(async () => {
    if (tmpDir) {
      await fs.rm(tmpDir, { recursive: true, force: true });
    }
  });

  test("1. CLI doctor --json and schema --json report healthy toolchain & Draft 2020-12 schema", async () => {
    const { data: doctor } = await runCliJson(["doctor"]);
    assert.equal(doctor.ready, true);
    assert.equal(doctor.ok, true);
    assert.equal(doctor.ffmpeg?.available, true);
    assert.equal(doctor.ffprobe?.available, true);
    assert.equal(doctor.encoders?.["libvpx-vp9"], true);
    assert.equal(doctor.encoders?.libopus, true);
    assert.equal(doctor.encoders?.libx264, true);

    const { data: schema } = await runCliJson(["schema"]);
    assert.equal(schema.$schema, "https://json-schema.org/draft/2020-12/schema");
    assert.equal(schema.title, "Screenplay");
    assert.deepEqual(schema.required, ["version", "recording", "edit", "render"]);
    assert.equal(schema.additionalProperties, false);

    const { data: annSchema } = await runCliJson(["schema", "--annotations"]);
    assert.equal(annSchema.$schema, "https://json-schema.org/draft/2020-12/schema");
    assert.ok(annSchema.properties?.redactions);
    assert.ok(annSchema.properties?.highlights);
  });

  test("2. CLI inspect verifies dimensions, duration, fps, and audio_streams of synthetic video", async () => {
    const { data: info } = await runCliJson(["inspect", sourceVideoPath]);
    assert.equal(info.width, 960);
    assert.equal(info.height, 540);
    assert.ok(info.duration_ms >= 3800 && info.duration_ms <= 4250, `unexpected duration_ms=${info.duration_ms}`);
    assert.ok(info.fps >= 29 && info.fps <= 31, `unexpected fps=${info.fps}`);
    assert.ok(info.audio_streams >= 1, `expected audio_streams >= 1, got ${info.audio_streams}`);
    assert.equal(info.pixel_format, "yuv420p");
    assert.ok(String(info.codec).toLowerCase().includes("vp9"));
  });

  test("3. CLI validate + frame (--at-ms 1500) verifies valid PNG and 100% solid zero-bleed privacy redaction", async () => {
    const { data: val } = await runCliJson(["validate", screenplayPath]);
    assert.equal(val.valid, true, `validation errors: ${JSON.stringify(val.errors)}`);
    assert.equal(val.timeline.story_duration_ms, 2600);
    assert.equal(val.timeline.total_frames, Math.round((2600 * 30) / 1000) + 1);
    assert.equal(val.timeline.cover_at_ms, 2000);
    assert.equal(val.timeline.segments.length, 3);
    assert.equal(val.timeline.mapped_events.length, 7);
    assert.equal(val.timeline.mapped_events[0].omitted, true, "event at source_ms=100 should be trimmed/omitted");
    assert.equal(val.timeline.mapped_events[1].omitted, false);

    const { data: frameRes } = await runCliJson([
      "frame",
      screenplayPath,
      "--at-ms",
      "1500",
      "-o",
      previewPngPath,
    ]);
    assert.equal(frameRes.width, 960);
    assert.equal(frameRes.height, 540);
    assert.equal(frameRes.at_ms, 1500);
    assert.ok(frameRes.bytes > 1000);

    const pngBuf = await fs.readFile(previewPngPath);
    assert.ok(pngBuf.subarray(0, 8).equals(PNG_SIGNATURE), "preview.png must start with PNG magic bytes");

    const decoded = decodePng(pngBuf);
    assert.equal(decoded.width, 960);
    assert.equal(decoded.height, 540);

    // Compute exact mapped viewport coordinates of the redaction rect at storyMs = 1500
    const viewRect = evaluateCamera(
      screenplayObj.edit.camera,
      1500,
      screenplayObj.edit.style,
      { x: 0, y: 0, width: 960, height: 540 },
      { width: 960, height: 540 }
    );
    const scaleX = 960 / viewRect.width;
    const scaleY = 540 / viewRect.height;
    const r = screenplayObj.edit.redactions[0].rect;
    const mappedX0 = (r.x - viewRect.left) * scaleX;
    const mappedY0 = (r.y - viewRect.top) * scaleY;
    const mappedX1 = mappedX0 + r.width * scaleX;
    const mappedY1 = mappedY0 + r.height * scaleY;

    const checked = assertSolidRedactionPixels(
      decoded,
      mappedX0,
      mappedY0,
      mappedX1,
      mappedY1,
      "frame@1500ms zoomed double-pass redaction"
    );
    assert.ok(checked > 25000, `expected >25k zoomed redacted pixels checked, got ${checked}`);
  });

  test("4. CLI render produces valid VP9 yuv420p WebM verified via ffprobe (plus audio-enabled contiguous speed-1 render)", async () => {
    const outWebm = path.join(tmpDir, "demo.webm");
    const { data: renderRes } = await runCliJson(["render", screenplayPath, "-o", outWebm]);
    assert.equal(renderRes.format, "webm");
    assert.deepEqual(renderRes.dimensions, [960, 540]);
    assert.equal(renderRes.pixel_format, "yuv420p");
    assert.equal(renderRes.audio_streams, 0);
    assert.equal(renderRes.cover_at_ms, 2000);
    assert.ok(renderRes.bytes > 1000);

    const probe = await ffprobeJson(outWebm);
    const vStream = probe.streams.find((s) => s.codec_type === "video");
    const aStreams = probe.streams.filter((s) => s.codec_type === "audio");
    assert.ok(vStream, "rendered WebM must contain a video stream");
    assert.equal(vStream.codec_name, "vp9");
    assert.equal(vStream.pix_fmt, "yuv420p");
    assert.equal(vStream.width, 960);
    assert.equal(vStream.height, 540);
    assert.equal(aStreams.length, 0);
    assert.ok(Number(probe.format.duration) > 2.2, `expected duration > 2.2s, got ${probe.format.duration}`);

    // Audio-enabled contiguous speed-1 screenplay render
    const audioScreenplayPath = path.join(tmpDir, "screenplay-audio.json");
    const audioScreenplay = {
      version: 1,
      recording: {
        path: sourceVideoPath,
        dimensions: { width: 960, height: 540 },
      },
      edit: {
        clips: [
          { start_ms: 500, end_ms: 1500, speed: 1.0 },
          { start_ms: 1500, end_ms: 2500, speed: 1.0 },
        ],
        cover: { at_ms: 1000 },
        audio: { source_track: 0 },
        captions: [{ start_ms: 0, end_ms: 2000, text: "Contiguous audio preserved" }],
      },
      render: { width: 640, height: 360, fps: 30, format: "webm" },
    };
    await fs.writeFile(audioScreenplayPath, JSON.stringify(audioScreenplay, null, 2), "utf8");

    const outAudioWebm = path.join(tmpDir, "demo-audio.webm");
    const { data: audioRenderRes } = await runCliJson(["render", audioScreenplayPath, "-o", outAudioWebm]);
    assert.equal(audioRenderRes.audio_streams, 1);
    assert.equal(audioRenderRes.pixel_format, "yuv420p");

    const audioProbe = await ffprobeJson(outAudioWebm);
    const avVideo = audioProbe.streams.find((s) => s.codec_type === "video");
    const avAudio = audioProbe.streams.find((s) => s.codec_type === "audio");
    assert.ok(avVideo && avVideo.codec_name === "vp9" && avVideo.pix_fmt === "yuv420p");
    assert.ok(avAudio, "audio-enabled WebM must contain an audio stream");
    assert.equal(avAudio.codec_name, "opus");
    assert.equal(Number(avAudio.sample_rate), 48000);
  });

  test("5. CLI annotate and stitch produce valid annotated & side-by-side comparison PNGs", async () => {
    const beforePng = path.join(tmpDir, "before.png");
    const afterPng = path.join(tmpDir, "after.png");
    await fs.writeFile(beforePng, makeSolidPng(480, 270, 220, 60, 60));
    await fs.writeFile(afterPng, makeSolidPng(480, 270, 60, 190, 110));

    const annJsonPath = path.join(tmpDir, "annotations.json");
    const annotations = {
      accent: "#ef6b73",
      caption: "Redacted token stays opaque on top of highlight",
      highlights: [{ x: 80, y: 60, width: 220, height: 120 }],
      redactions: [{ x: 120, y: 80, width: 140, height: 80 }],
    };
    await fs.writeFile(annJsonPath, JSON.stringify(annotations, null, 2), "utf8");

    const annotatedPng = path.join(tmpDir, "annotated.png");
    const { data: annRes } = await runCliJson(["annotate", beforePng, annJsonPath, "-o", annotatedPng]);
    assert.equal(annRes.width, 480);
    assert.equal(annRes.height, 270);
    assert.ok(annRes.bytes > 500);

    const annBuf = await fs.readFile(annotatedPng);
    assert.ok(annBuf.subarray(0, 8).equals(PNG_SIGNATURE));
    const annDecoded = decodePng(annBuf);
    assertSolidRedactionPixels(annDecoded, 120, 80, 260, 160, "annotate PNG redaction");

    const stitchedPng = path.join(tmpDir, "stitched.png");
    const { data: stitchRes } = await runCliJson([
      "stitch",
      annotatedPng,
      afterPng,
      "--before-label",
      "Before",
      "--after-label",
      "After",
      "-o",
      stitchedPng,
    ]);
    assert.equal(stitchRes.mode, "image");
    assert.ok(stitchRes.width > 480 * 2);
    assert.ok(stitchRes.height > 270);

    const stitchedBuf = await fs.readFile(stitchedPng);
    assert.ok(stitchedBuf.subarray(0, 8).equals(PNG_SIGNATURE));
    const stitchedDecoded = decodePng(stitchedBuf);
    assert.equal(stitchedDecoded.width, stitchRes.width);
    assert.equal(stitchedDecoded.height, stitchRes.height);
  });

  test("6. CLI encode-capture converts synthetic CDP manifest.json + PNG frames to VP9 WebM + normalized recording.json", async () => {
    const cdpDir = path.join(tmpDir, "cdp-session");
    await fs.mkdir(cdpDir, { recursive: true });

    const f0 = path.join(cdpDir, "frame-000000.png");
    const f1 = path.join(cdpDir, "frame-000001.png");
    const f2 = path.join(cdpDir, "frame-000002.png");
    await fs.writeFile(f0, makeSolidPng(640, 360, 40, 80, 140));
    await fs.writeFile(f1, makeSolidPng(640, 360, 70, 130, 180));
    await fs.writeFile(f2, makeSolidPng(640, 360, 90, 180, 120));

    const t0 = 1700000000.0;
    const manifest = {
      firstFrameEpochSeconds: t0,
      stopEpochSeconds: t0 + 1.5,
      platform: "macos",
      task: "e2e-cdp-test",
      outcome: "passed",
      geometry: { viewportWidth: 320, viewportHeight: 180, devicePixelRatio: 2 },
      frames: [
        { file: "frame-000000.png", epochSeconds: t0 },
        { file: "frame-000001.png", epochSeconds: t0 + 0.5 },
        { file: "frame-000002.png", epochSeconds: t0 + 1.0 },
      ],
      events: [
        { type: "pointermove", epochSeconds: t0 + 0.2, x: 50, y: 40 },
        { type: "click", epochSeconds: t0 + 0.6, x: 160, y: 90, button: "left" },
        { type: "pointerdown", epochSeconds: t0 + 0.8, x: 100, y: 50, button: "left" },
        { type: "pointerup", epochSeconds: t0 + 1.1, x: 200, y: 120, button: "left" },
        { type: "shortcut", epochSeconds: t0 + 1.2, modifiers: ["CMD"], key: "K" },
        { type: "typing", epochSeconds: t0 + 1.3, display: { mode: "protected" } },
      ],
    };

    const manifestPath = path.join(cdpDir, "manifest.json");
    await fs.writeFile(manifestPath, JSON.stringify(manifest, null, 2), "utf8");

    const cdpWebm = path.join(tmpDir, "cdp-encoded.webm");
    const { data: encRes } = await runCliJson(["encode-capture", manifestPath, "--fps", "30", "-o", cdpWebm]);
    assert.equal(encRes.width, 640);
    assert.equal(encRes.height, 360);
    assert.equal(encRes.fps, 30);
    assert.ok(encRes.encoded_frames >= 44 && encRes.encoded_frames <= 46);

    const probe = await ffprobeJson(cdpWebm);
    const vStream = probe.streams.find((s) => s.codec_type === "video");
    assert.ok(vStream);
    assert.equal(vStream.codec_name, "vp9");
    assert.equal(vStream.pix_fmt, "yuv420p");
    assert.equal(vStream.width, 640);
    assert.equal(vStream.height, 360);

    const metaJsonPath = path.join(tmpDir, "cdp-encoded.json");
    const meta = JSON.parse(await fs.readFile(metaJsonPath, "utf8"));
    assert.deepEqual(meta.recording.dimensions, { width: 640, height: 360 });
    assert.equal(meta.recording.platform, "macos");

    // Verify CSS (320x180) -> Video (640x360) 2x coordinate normalization and source_ms anchoring
    const clickEv = meta.recording.events.find((e) => e.type === "click");
    assert.ok(clickEv, "normalized recording.json must include click event");
    assert.equal(clickEv.source_ms, 600);
    assert.deepEqual(clickEv.position, { x: 320, y: 180 });

    const dragEv = meta.recording.events.find((e) => e.type === "drag");
    assert.ok(dragEv, "pointerdown + pointerup should synthesize drag event");
    assert.deepEqual(dragEv.from, { x: 200, y: 100 });
    assert.deepEqual(dragEv.to, { x: 400, y: 240 });

    const typingEv = meta.recording.events.find((e) => e.type === "typing");
    assert.deepEqual(typingEv?.display, { mode: "protected" });
  });

  test("7. Stdio MCP server (`node src/cli/index.mjs mcp`) handles initialize, tools/list, and 6 tool invocations", async () => {
    const child = spawn(process.execPath, [CLI_PATH, "mcp"], {
      cwd: REPO_ROOT,
      env: { ...process.env, OPEN_CAPTURE_CONFIG_DIR: configDir },
      stdio: ["pipe", "pipe", "pipe"],
    });
    const client = new StdioMcpClient(child);

    try {
      const initRes = await client.request("initialize", {
        protocolVersion: "2025-03-26",
        capabilities: {},
        clientInfo: { name: "e2e-verifier", version: "1.0.0" },
      });
      assert.equal(initRes.result?.serverInfo?.name, "open-capture");
      assert.ok(initRes.result?.capabilities?.tools);

      client.notify("notifications/initialized");

      const listRes = await client.request("tools/list", {});
      const toolNames = (listRes.result?.tools || []).map((t) => t.name);
      assert.equal(toolNames.length, 15, `expected 15 MCP tools, got ${toolNames.length}`);
      for (const requiredTool of [
        "capture_doctor",
        "capture_assess_pr",
        "capture_get_auto_capture",
        "capture_set_auto_capture",
        "capture_validate_screenplay",
        "capture_render_frame",
      ]) {
        assert.ok(toolNames.includes(requiredTool), `missing tool ${requiredTool}`);
      }

      const callTool = async (name, args = {}) => {
        const resp = await client.request("tools/call", { name, arguments: args });
        assert.equal(resp.error, undefined, `JSON-RPC error on ${name}: ${JSON.stringify(resp.error)}`);
        assert.notEqual(resp.result?.isError, true, `Tool ${name} returned isError: ${JSON.stringify(resp.result)}`);
        const text = resp.result?.content?.[0]?.text;
        assert.equal(typeof text, "string", `Tool ${name} missing text content`);
        return JSON.parse(text);
      };

      const doctorData = await callTool("capture_doctor");
      assert.equal(doctorData.ready, true);

      const prData = await callTool("capture_assess_pr", {
        title: "Add animated filter bar to dashboard",
        body: "Improves search dropdown UX.",
        changed_files: ["src/components/FilterBar.tsx", "src/styles/filter.css"],
      });
      assert.equal(prData.eligibility, "visual");
      assert.equal(prData.has_existing_media, false);
      assert.ok(["video", "screenshot"].includes(prData.suggested_format));

      const initialPref = await callTool("capture_get_auto_capture");
      assert.equal(initialPref.auto_capture, null);

      const updatedPref = await callTool("capture_set_auto_capture", { mode: "always" });
      assert.equal(updatedPref.auto_capture, "always");

      const confirmPref = await callTool("capture_get_auto_capture");
      assert.equal(confirmPref.auto_capture, "always");

      const valData = await callTool("capture_validate_screenplay", {
        screenplay_path: screenplayPath,
      });
      assert.equal(valData.valid, true);
      assert.equal(valData.timeline.story_duration_ms, 2600);

      const mcpFramePath = path.join(tmpDir, "mcp-frame.png");
      const frameData = await callTool("capture_render_frame", {
        screenplay_path: screenplayPath,
        at_ms: 1500,
        output: mcpFramePath,
      });
      assert.equal(frameData.width, 960);
      assert.equal(frameData.height, 540);
      const mcpFrameBuf = await fs.readFile(mcpFramePath);
      assert.ok(mcpFrameBuf.subarray(0, 8).equals(PNG_SIGNATURE));
    } finally {
      await client.close();
    }
  });

  test("8. Universal plugin manifests (plugin.json, .claude-plugin, .cursor-plugin, .codex-plugin, .mcp.json, mcp_config.json, skills/*/SKILL.md)", async () => {
    // 8a. plugin.json validation against Antigravity plugin spec
    const pluginJson = JSON.parse(await fs.readFile(path.join(REPO_ROOT, "plugin.json"), "utf8"));
    const allowedPluginFields = new Set([
      "name",
      "displayName",
      "version",
      "description",
      "logo",
      "license",
      "keywords",
      "suggestedPrompts",
      "author",
      "homepage",
      "repository",
      "disabled",
    ]);
    for (const key of Object.keys(pluginJson)) {
      assert.ok(allowedPluginFields.has(key), `plugin.json contains unsupported Antigravity top-level key "${key}"`);
    }
    assert.match(pluginJson.name, /^[a-z0-9]+(?:-[a-z0-9]+)*$/, "plugin.json name must be lowercase kebab-case");
    assert.equal(typeof pluginJson.description, "string");
    assert.ok(pluginJson.description.length > 10);
    if (pluginJson.logo && !pluginJson.logo.startsWith("http")) {
      const logoStat = await fs.stat(path.join(REPO_ROOT, pluginJson.logo));
      assert.ok(logoStat.isFile() && logoStat.size > 0, `plugin.json logo "${pluginJson.logo}" must exist`);
    }
    if (pluginJson.suggestedPrompts) {
      assert.ok(Array.isArray(pluginJson.suggestedPrompts) && pluginJson.suggestedPrompts.length <= 3);
    }

    // 8b. mcp_config.json validation against Antigravity MCP spec
    const mcpConfig = JSON.parse(await fs.readFile(path.join(REPO_ROOT, "mcp_config.json"), "utf8"));
    assert.ok(mcpConfig.mcpServers && typeof mcpConfig.mcpServers === "object");
    const serverCfg = mcpConfig.mcpServers["open-capture"];
    assert.ok(serverCfg, "mcp_config.json must define mcpServers['open-capture']");
    assert.equal(typeof serverCfg.command, "string");
    assert.ok(Array.isArray(serverCfg.args) && serverCfg.args.length >= 2);
    assert.ok(
      serverCfg.args[0].startsWith("${PLUGIN_ROOT}/"),
      `mcp_config.json args[0] should use \${PLUGIN_ROOT}/ for plugin-relative resolution (got "${serverCfg.args[0]}")`
    );
    const resolvedEntry = serverCfg.args[0].replace("${PLUGIN_ROOT}", REPO_ROOT);
    await fs.access(resolvedEntry);

    // 8b2. Multi-agent plugin manifests (.claude-plugin, .mcp.json, .cursor-plugin, .codex-plugin)
    const claudePlugin = JSON.parse(await fs.readFile(path.join(REPO_ROOT, ".claude-plugin", "plugin.json"), "utf8"));
    assert.equal(claudePlugin.name, pluginJson.name);
    assert.equal(claudePlugin.version, pluginJson.version);

    const claudeMcp = JSON.parse(await fs.readFile(path.join(REPO_ROOT, ".mcp.json"), "utf8"));
    assert.ok(claudeMcp.mcpServers?.["open-capture"]);
    assert.ok(claudeMcp.mcpServers["open-capture"].args[0].startsWith("${CLAUDE_PLUGIN_ROOT}/"));
    await fs.access(claudeMcp.mcpServers["open-capture"].args[0].replace("${CLAUDE_PLUGIN_ROOT}", REPO_ROOT));

    const cursorPlugin = JSON.parse(await fs.readFile(path.join(REPO_ROOT, ".cursor-plugin", "plugin.json"), "utf8"));
    assert.equal(cursorPlugin.name, pluginJson.name);
    assert.equal(cursorPlugin.version, pluginJson.version);
    assert.ok(cursorPlugin.mcpServers?.["open-capture"]);

    const codexPlugin = JSON.parse(await fs.readFile(path.join(REPO_ROOT, ".codex-plugin", "plugin.json"), "utf8"));
    assert.equal(codexPlugin.name, pluginJson.name);
    assert.equal(codexPlugin.version, pluginJson.version);
    assert.ok(codexPlugin.mcpServers?.["open-capture"]);

    // 8c. All skills/*/SKILL.md frontmatter validation
    const skillsDir = path.join(REPO_ROOT, "skills");
    const skillDirs = (await fs.readdir(skillsDir, { withFileTypes: true }))
      .filter((d) => d.isDirectory())
      .map((d) => d.name)
      .sort();
    assert.deepEqual(skillDirs, [
      "capture-edit",
      "capture-plan",
      "capture-pr-offer",
      "capture-screenshot",
      "capture-share",
      "capture-video",
    ]);

    for (const dirName of skillDirs) {
      const skillMd = await fs.readFile(path.join(skillsDir, dirName, "SKILL.md"), "utf8");
      const fmMatch = skillMd.match(/^---\r?\n([\s\S]*?)\r?\n---/);
      assert.ok(fmMatch, `skills/${dirName}/SKILL.md missing YAML frontmatter`);
      const fm = fmMatch[1];
      const nameMatch = fm.match(/^name:\s*([a-z0-9-]+)\s*$/m);
      assert.ok(nameMatch, `skills/${dirName}/SKILL.md missing valid lowercase hyphenated 'name'`);
      assert.equal(nameMatch[1], dirName, `skills/${dirName}/SKILL.md name must match directory name`);
      assert.match(fm, /^description:\s*\S+/m, `skills/${dirName}/SKILL.md missing 'description'`);
    }
  });
});
