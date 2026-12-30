import { describe, it, before, after } from "node:test";
import assert from "node:assert/strict";
import { execFile } from "node:child_process";
import fs from "node:fs";
import fsp from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { promisify } from "node:util";

import {
  getFfmpegPath,
  detectMediaToolchain,
  inspectVideo,
  extractFrameRgba,
  decodeVideoFrames,
  createVideoFrameReader,
  stitchVideosSideBySide,
} from "../src/media/ffmpeg.mjs";
import {
  listCaptureSources,
  parseAvfoundationDevices,
  getAdjacentMetadataPath,
} from "../src/media/recorder.mjs";
import {
  renderScreenplay,
  renderPreviewFrame,
  encodeCdpCapture,
} from "../src/media/render.mjs";
import { validateScreenplaySchema } from "../src/schema/screenplay.mjs";
import { encodePng, decodePng } from "../src/compositor/png.mjs";

const execFileAsync = promisify(execFile);

let tmpDir;
let syntheticAvPath;
let syntheticShortPath;

function makeSolidRgba(width, height, r, g, b, a = 255) {
  const buf = new Uint8Array(width * height * 4);
  for (let i = 0; i < width * height; i++) {
    const o = i * 4;
    buf[o] = r;
    buf[o + 1] = g;
    buf[o + 2] = b;
    buf[o + 3] = a;
  }
  return buf;
}

function frameMeanAbsDiff(a, b) {
  assert.equal(a.length, b.length);
  let sum = 0;
  const pixels = a.length / 4;
  for (let i = 0; i < a.length; i += 4) {
    sum += Math.abs(a[i] - b[i]) + Math.abs(a[i + 1] - b[i + 1]) + Math.abs(a[i + 2] - b[i + 2]);
  }
  return sum / (pixels * 3);
}

describe("media-engine", () => {
  before(async () => {
    tmpDir = await fsp.mkdtemp(path.join(os.tmpdir(), "open-capture-media-test-"));
    syntheticAvPath = path.join(tmpDir, "source-av.webm");
    syntheticShortPath = path.join(tmpDir, "source-short.webm");

    const ffmpeg = getFfmpegPath();

    // Generate 3s 320x180 24fps testsrc2 + 440Hz sine audio WebM
    await execFileAsync(
      ffmpeg,
      [
        "-y",
        "-v",
        "error",
        "-f",
        "lavfi",
        "-i",
        "testsrc2=size=320x180:rate=24:duration=3",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440:sample_rate=48000:duration=3",
        "-c:v",
        "libvpx-vp9",
        "-crf",
        "32",
        "-b:v",
        "0",
        "-cpu-used",
        "6",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "libopus",
        "-b:a",
        "64k",
        syntheticAvPath,
      ],
      { timeout: 60000 }
    );

    // Generate 1.5s 320x180 24fps secondary test video for stitching
    await execFileAsync(
      ffmpeg,
      [
        "-y",
        "-v",
        "error",
        "-f",
        "lavfi",
        "-i",
        "smptebars=size=320x180:rate=24:duration=1.5",
        "-c:v",
        "libvpx-vp9",
        "-crf",
        "32",
        "-b:v",
        "0",
        "-cpu-used",
        "6",
        "-pix_fmt",
        "yuv420p",
        "-an",
        syntheticShortPath,
      ],
      { timeout: 60000 }
    );
  });

  after(async () => {
    if (tmpDir) {
      await fsp.rm(tmpDir, { recursive: true, force: true }).catch(() => {});
    }
  });

  describe("ffmpeg toolchain & inspection", () => {
    it("detectMediaToolchain reports ffmpeg, ffprobe, and required encoders", async () => {
      const report = await detectMediaToolchain();
      assert.equal(report.ok, true);
      assert.equal(report.ffmpeg.available, true);
      assert.equal(report.ffprobe.available, true);
      assert.equal(report.encoders["libvpx-vp9"], true);
      assert.equal(report.encoders.libopus, true);
      assert.equal(report.encoders.libx264, true);
      assert.equal(report.platform, process.platform);
      assert.equal(report.arch, process.arch);
      assert.deepEqual(report.issues, []);
    });

    it("inspectVideo returns accurate dimensions, fps, duration, codec, and audio streams", async () => {
      const meta = await inspectVideo(syntheticAvPath);
      assert.equal(meta.width, 320);
      assert.equal(meta.height, 180);
      assert.ok(meta.duration_ms >= 2800 && meta.duration_ms <= 3200, `duration_ms=${meta.duration_ms}`);
      assert.ok(Math.abs(meta.fps - 24) < 0.5, `fps=${meta.fps}`);
      assert.equal(meta.codec, "vp9");
      assert.equal(meta.pixel_format, "yuv420p");
      assert.equal(meta.audio_streams, 1);
      assert.ok(meta.bytes > 0);
    });

    it("extractFrameRgba decodes distinct RGBA frames across timestamps including near-EOF", async () => {
      const f0 = await extractFrameRgba(syntheticAvPath, 0, 320, 180);
      const f1500 = await extractFrameRgba(syntheticAvPath, 1500, 320, 180);
      const fEnd = await extractFrameRgba(syntheticAvPath, 3000, 320, 180);

      assert.equal(f0.byteLength, 320 * 180 * 4);
      assert.equal(f1500.byteLength, 320 * 180 * 4);
      assert.equal(fEnd.byteLength, 320 * 180 * 4);
      assert.equal(f0[3], 255);
      assert.ok(frameMeanAbsDiff(f0, f1500) > 1, "Frames at 0ms and 1500ms should differ");
    });

    it("decodeVideoFrames and createVideoFrameReader stream frames without per-frame spawns", async () => {
      let count = 0;
      for await (const frame of decodeVideoFrames(syntheticShortPath, 320, 180, 12)) {
        assert.equal(frame.rgba.byteLength, 320 * 180 * 4);
        assert.equal(frame.index, count);
        count += 1;
        if (count >= 10) break;
      }
      assert.equal(count, 10);

      const reader = createVideoFrameReader(syntheticAvPath, {
        width: 320,
        height: 180,
        fps: 24,
        durationMs: 3000,
      });
      try {
        const a = await reader.getFrameAt(100);
        const b = await reader.getFrameAt(100); // repeat hold
        const c = await reader.getFrameAt(1800); // forward step
        assert.equal(a.byteLength, 320 * 180 * 4);
        assert.equal(b.byteLength, 320 * 180 * 4);
        assert.equal(c.byteLength, 320 * 180 * 4);
        assert.ok(frameMeanAbsDiff(a, c) > 1, "Forward read should advance to later frame");
      } finally {
        await reader.close();
      }
    });

    it("stitchVideosSideBySide creates labeled WebM and MP4 comparisons", async () => {
      const outWebm = path.join(tmpDir, "stitched.webm");
      const resWebm = await stitchVideosSideBySide(syntheticShortPath, syntheticAvPath, outWebm, {
        beforeLabel: "Before",
        afterLabel: "After",
      });
      assert.equal(resWebm.codec, "vp9");
      assert.equal(resWebm.pixel_format, "yuv420p");
      assert.equal(resWebm.width, 320 + 4 + 320);
      assert.equal(resWebm.height, 180 + 44);
      assert.ok(resWebm.duration_ms >= 2500, `Expected padded max duration, got ${resWebm.duration_ms}`);
      assert.ok(resWebm.bytes > 0);

      const outMp4 = path.join(tmpDir, "stitched.mp4");
      const resMp4 = await stitchVideosSideBySide(syntheticShortPath, syntheticShortPath, outMp4, {
        beforeLabel: "Old",
        afterLabel: "New",
      });
      assert.equal(resMp4.codec, "h264");
      assert.equal(resMp4.pixel_format, "yuv420p");
      assert.ok(resMp4.bytes > 0);
    });
  });

  describe("native recorder helpers", () => {
    it("listCaptureSources returns clean status without crashing when headless", async () => {
      const res = await listCaptureSources({ requestPermission: false });
      assert.ok(["macos", "linux", "windows"].includes(res.backend));
      assert.ok(typeof res.permission_granted === "boolean");
      assert.ok(Array.isArray(res.screens));
      assert.ok(Array.isArray(res.windows));
      if (!res.permission_granted && res.backend === "macos") {
        assert.equal(res.status, "permission_required");
        assert.ok(res.remediation.includes("Screen Recording"));
      }
    });

    it("parseAvfoundationDevices parses video and audio device lists", () => {
      const sample = `
[AVFoundation indev @ 0x1] AVFoundation video devices:
[AVFoundation indev @ 0x1] [0] FaceTime HD Camera
[AVFoundation indev @ 0x1] [1] Capture screen 0
[AVFoundation indev @ 0x1] [2] Capture screen 1
[AVFoundation indev @ 0x1] AVFoundation audio devices:
[AVFoundation indev @ 0x1] [0] MacBook Pro Microphone
[AVFoundation indev @ 0x1] [1] BlackHole 2ch
`;
      const parsed = parseAvfoundationDevices(sample);
      assert.equal(parsed.video.length, 3);
      assert.equal(parsed.video[1].name, "Capture screen 0");
      assert.equal(parsed.audio.length, 2);
      assert.equal(parsed.audio[1].name, "BlackHole 2ch");
    });

    it("getAdjacentMetadataPath maps video extensions to sibling .json", () => {
      assert.equal(getAdjacentMetadataPath("/tmp/demo.webm"), "/tmp/demo.json");
      assert.equal(getAdjacentMetadataPath("/tmp/demo.mp4"), "/tmp/demo.json");
    });
  });

  describe("encodeCdpCapture", () => {
    it("encodes variable-interval PNG frames to constant-fps WebM and normalizes events", async () => {
      const cdpDir = path.join(tmpDir, "cdp-session");
      await fsp.mkdir(cdpDir, { recursive: true });

      const w = 320;
      const h = 180;
      await fsp.writeFile(path.join(cdpDir, "frame-000000.png"), encodePng(makeSolidRgba(w, h, 40, 80, 180), w, h));
      await fsp.writeFile(path.join(cdpDir, "frame-000001.png"), encodePng(makeSolidRgba(w, h, 40, 160, 100), w, h));
      await fsp.writeFile(path.join(cdpDir, "frame-000002.png"), encodePng(makeSolidRgba(w, h, 180, 70, 70), w, h));

      const t0 = 1700000000.0;
      const manifest = {
        version: 1,
        platform: "macos",
        task: "Test CDP encode",
        outcome: "ok",
        firstFrameEpochSeconds: t0,
        stopEpochSeconds: t0 + 1.5,
        geometry: {
          viewportWidth: 160,
          viewportHeight: 90,
          devicePixelRatio: 2,
        },
        frames: [
          { file: "frame-000000.png", epochSeconds: t0 },
          { file: "frame-000001.png", epochSeconds: t0 + 0.5 },
          { file: "frame-000002.png", epochSeconds: t0 + 1.0 },
        ],
        events: [
          { type: "pointermove", epochSeconds: t0 + 0.1, x: 50, y: 25, button: "left" },
          { type: "click", epochSeconds: t0 + 0.4, x: 80, y: 45, button: "left" },
          { type: "pointerdown", epochSeconds: t0 + 0.6, x: 20, y: 20, button: "left" },
          { type: "pointerup", epochSeconds: t0 + 0.8, x: 100, y: 60, button: "left" },
          { type: "shortcut", epochSeconds: t0 + 0.9, key: "K", modifiers: ["CMD"] },
          { type: "typing", epochSeconds: t0 + 1.1, display: { mode: "protected" } },
          { type: "typing", epochSeconds: t0 + 1.25, display: { mode: "count", characters: 7 } },
        ],
      };

      const manifestPath = path.join(cdpDir, "manifest.json");
      await fsp.writeFile(manifestPath, JSON.stringify(manifest, null, 2));

      const outWebm = path.join(tmpDir, "cdp-recording.webm");
      const res = await encodeCdpCapture(manifestPath, outWebm, { fps: 24 });

      assert.equal(res.width, 320);
      assert.equal(res.height, 180);
      assert.equal(res.fps, 24);
      assert.equal(res.codec, "vp9");
      assert.equal(res.pixel_format, "yuv420p");
      assert.ok(res.encoded_frames >= 35 && res.encoded_frames <= 38, `encoded_frames=${res.encoded_frames}`);
      assert.ok(fs.existsSync(res.metadata_path));

      const sidecar = JSON.parse(await fsp.readFile(res.metadata_path, "utf8"));
      assert.equal(sidecar.recording.path, "cdp-recording.webm");
      assert.equal(sidecar.recording.dimensions.width, 320);
      assert.equal(sidecar.recording.dimensions.height, 180);

      // Verify 2x CSS -> pixel scaling & relative timestamps
      const clickEv = sidecar.recording.events.find((e) => e.type === "click");
      assert.ok(clickEv);
      assert.equal(clickEv.source_ms, 400);
      assert.equal(clickEv.position.x, 160);
      assert.equal(clickEv.position.y, 90);

      const dragEv = sidecar.recording.events.find((e) => e.type === "drag");
      assert.ok(dragEv);
      assert.equal(dragEv.from.x, 40);
      assert.equal(dragEv.to.x, 200);

      // Verify generated recording section validates cleanly inside a full Screenplay v1
      const planCheck = validateScreenplaySchema({
        version: 1,
        recording: sidecar.recording,
        edit: {
          clips: [{ start_ms: 0, end_ms: 1400 }],
          cover: { at_ms: 500 },
        },
        render: { width: 320, height: 180, fps: 24 },
      });
      assert.equal(planCheck.valid, true, JSON.stringify(planCheck.errors));
    });

    it("scales coordinates from pre-pad PNG and frame.metadata.deviceWidth/Height for Chrome cropped & downscaled frames", async () => {
      // Case 1: Real Chrome cropped odd-height frame (1280x633 PNG padded -> 1280x634 WebM)
      // where window.innerHeight is 720, dpr is 2, and metadata reports deviceWidth=1280, deviceHeight=633.
      const croppedDir = path.join(tmpDir, "cdp-chrome-cropped");
      await fsp.mkdir(croppedDir, { recursive: true });

      const rawW = 320;
      const rawH = 159; // odd height -> padded to 160 in WebM
      await fsp.writeFile(
        path.join(croppedDir, "frame-000000.png"),
        encodePng(makeSolidRgba(rawW, rawH, 30, 40, 60), rawW, rawH)
      );

      const t0 = 1700001000.0;
      const croppedManifestPath = path.join(croppedDir, "manifest.json");
      await fsp.writeFile(
        croppedManifestPath,
        JSON.stringify({
          version: 1,
          platform: "macos",
          firstFrameEpochSeconds: t0,
          stopEpochSeconds: t0 + 0.5,
          geometry: { viewportWidth: 320, viewportHeight: 180, devicePixelRatio: 2 },
          frames: [
            {
              file: "frame-000000.png",
              epochSeconds: t0,
              metadata: { deviceWidth: 320, deviceHeight: 159, pageScaleFactor: 1 },
            },
          ],
          events: [
            {
              type: "click",
              epochSeconds: t0 + 0.2,
              x: 160,
              y: 93.5,
              button: "left",
              geometry: { viewportWidth: 320, viewportHeight: 180, devicePixelRatio: 2 },
            },
          ],
        })
      );

      const croppedOut = path.join(tmpDir, "cdp-cropped.webm");
      const croppedRes = await encodeCdpCapture(croppedManifestPath, croppedOut, { fps: 12 });
      assert.equal(croppedRes.width, 320);
      assert.equal(croppedRes.height, 160); // padded even
      const click1 = croppedRes.recording.events.find((e) => e.type === "click");
      assert.ok(click1);
      // Must map 1:1 to pre-pad 320x159 without vertical 160/180 shift!
      assert.equal(click1.position.x, 160);
      assert.equal(click1.position.y, 93.5);

      // Case 2: maxWidth/maxHeight downscaled odd-height frame (200x113 PNG -> 200x114 WebM)
      // with deviceWidth=400, deviceHeight=226 -> exact 0.5x scale on both axes.
      const scaledDir = path.join(tmpDir, "cdp-downscaled");
      await fsp.mkdir(scaledDir, { recursive: true });
      await fsp.writeFile(
        path.join(scaledDir, "frame-000000.png"),
        encodePng(makeSolidRgba(200, 113, 50, 70, 90), 200, 113)
      );
      const scaledManifestPath = path.join(scaledDir, "manifest.json");
      await fsp.writeFile(
        scaledManifestPath,
        JSON.stringify({
          version: 1,
          platform: "macos",
          firstFrameEpochSeconds: t0,
          stopEpochSeconds: t0 + 0.5,
          geometry: { viewportWidth: 400, viewportHeight: 240, devicePixelRatio: 2 },
          frames: [
            {
              file: "frame-000000.png",
              epochSeconds: t0,
              metadata: { deviceWidth: 400, deviceHeight: 226, pageScaleFactor: 1 },
            },
          ],
          events: [{ type: "click", epochSeconds: t0 + 0.1, x: 200, y: 113, button: "left" }],
        })
      );
      const scaledOut = path.join(tmpDir, "cdp-downscaled.webm");
      const scaledRes = await encodeCdpCapture(scaledManifestPath, scaledOut, { fps: 12 });
      const click2 = scaledRes.recording.events.find((e) => e.type === "click");
      assert.ok(click2);
      assert.equal(click2.position.x, 100);
      assert.equal(click2.position.y, 56.5);
    });
  });

  describe("renderPreviewFrame & renderScreenplay", () => {
    it("renderPreviewFrame composes PNG with opaque privacy redactions", async () => {
      const screenplayPath = path.join(tmpDir, "preview-plan.json");
      const plan = {
        version: 1,
        recording: {
          path: "source-av.webm",
          platform: "macos",
          dimensions: { width: 320, height: 180 },
          events: [
            { type: "move", source_ms: 0, position: { x: 40, y: 40 } },
            { type: "click", source_ms: 500, position: { x: 160, y: 90 } },
          ],
        },
        edit: {
          clips: [{ start_ms: 0, end_ms: 2000, speed: 1 }],
          cover: { at_ms: 500 },
          captions: [{ start_ms: 0, end_ms: 2000, text: "Testing preview render" }],
          highlights: [
            { start_ms: 0, end_ms: 2000, rect: { x: 20, y: 20, width: 80, height: 40 } },
          ],
          redactions: [
            { start_ms: 0, end_ms: 2000, rect: { x: 200, y: 20, width: 100, height: 50 } },
          ],
          style: { accent: "#58c98a" },
        },
        render: { width: 320, height: 180, fps: 24 },
      };
      await fsp.writeFile(screenplayPath, JSON.stringify(plan, null, 2));

      const outPng = path.join(tmpDir, "preview.png");
      const res = await renderPreviewFrame(screenplayPath, 500, outPng);
      assert.equal(res.width, 320);
      assert.equal(res.height, 180);
      assert.equal(res.at_ms, 500);
      assert.ok(res.bytes > 0);

      const decoded = decodePng(await fsp.readFile(outPng));
      assert.equal(decoded.width, 320);
      assert.equal(decoded.height, 180);

      // Center of redacted rect (x=250, y=45) must be solid opaque mask #111318
      const idx = (45 * 320 + 250) * 4;
      assert.equal(decoded.rgba[idx], 0x11);
      assert.equal(decoded.rgba[idx + 1], 0x13);
      assert.equal(decoded.rgba[idx + 2], 0x18);
      assert.equal(decoded.rgba[idx + 3], 0xff);
    });

    it("renderScreenplay renders multi-clip speedup WebM with frame 0 cover", async () => {
      const plan = {
        version: 1,
        recording: {
          path: syntheticAvPath,
          platform: "macos",
          dimensions: { width: 320, height: 180 },
          events: [
            { type: "move", source_ms: 0, position: { x: 30, y: 30 } },
            { type: "shortcut", source_ms: 400, key: "K", modifiers: ["CMD"] },
            { type: "click", source_ms: 800, position: { x: 160, y: 90 } },
            { type: "typing", source_ms: 2200, display: { mode: "protected" } },
          ],
        },
        edit: {
          clips: [
            { start_ms: 0, end_ms: 1000, speed: 1 },
            { start_ms: 1000, end_ms: 2600, speed: 2 },
          ],
          cover: { at_ms: 1200 },
          camera: [
            { at_ms: 0, center: { x: 160, y: 90 }, zoom: 1 },
            { at_ms: 800, center: { x: 160, y: 90 }, zoom: 1.3 },
            { at_ms: 1600, center: { x: 160, y: 90 }, zoom: 1 },
          ],
          captions: [{ start_ms: 0, end_ms: 1500, text: "Fast forward demo" }],
          redactions: [
            { start_ms: 0, end_ms: 1800, rect: { x: 220, y: 10, width: 80, height: 40 } },
          ],
        },
        render: { width: 320, height: 180, fps: 12 },
      };

      const outWebm = path.join(tmpDir, "demo-speedup.webm");
      const report = await renderScreenplay(plan, outWebm);

      assert.equal(report.output, outWebm);
      assert.deepEqual(report.dimensions, [320, 180]);
      assert.equal(report.fps, 12);
      assert.equal(report.codec, "vp9");
      assert.equal(report.pixel_format, "yuv420p");
      assert.equal(report.audio_streams, 0);
      assert.equal(report.cover_at_ms, 1200);
      // Story duration: 1000 + 800 = 1800ms -> 22 story frames + 1 cover = 23 frames
      assert.equal(report.frame_count, 23);
      assert.ok(report.duration_ms > 1500);
      assert.ok(report.bytes > 0);
    });

    it("renderScreenplay encodes cover frame at frame 0 before story t=0", async () => {
      // Build a 2-color video: 0..1s solid blue, 1..2s solid green
      const twoColorPath = path.join(tmpDir, "two-color.webm");
      const ffmpeg = getFfmpegPath();
      await execFileAsync(
        ffmpeg,
        [
          "-y",
          "-v",
          "error",
          "-f",
          "lavfi",
          "-i",
          "color=c=0x1040e0:s=160x120:r=10:d=1",
          "-f",
          "lavfi",
          "-i",
          "color=c=0x20d050:s=160x120:r=10:d=1",
          "-filter_complex",
          "[0:v][1:v]concat=n=2:v=1:a=0[v]",
          "-map",
          "[v]",
          "-c:v",
          "libvpx-vp9",
          "-crf",
          "24",
          "-b:v",
          "0",
          "-pix_fmt",
          "yuv420p",
          twoColorPath,
        ],
        { timeout: 60000 }
      );

      const plan = {
        version: 1,
        recording: {
          path: twoColorPath,
          dimensions: { width: 160, height: 120 },
          events: [],
        },
        edit: {
          clips: [{ start_ms: 0, end_ms: 2000, speed: 1 }],
          cover: { at_ms: 1500 }, // green cover
        },
        render: { width: 160, height: 120, fps: 10 },
      };

      const outWebm = path.join(tmpDir, "cover-check.webm");
      const report = await renderScreenplay(plan, outWebm);
      assert.equal(report.frame_count, 21); // 1 cover + 20 story frames

      const frames = [];
      for await (const f of decodeVideoFrames(outWebm, 160, 120, 10)) {
        frames.push(f.rgba);
        if (frames.length >= 3) break;
      }
      assert.ok(frames.length >= 2);

      // Center pixel of frame 0 (cover at 1500ms) must be strongly GREEN (g > b + 60)
      const cIdx = (60 * 160 + 80) * 4;
      assert.ok(
        frames[0][cIdx + 1] > frames[0][cIdx + 2] + 60,
        `Frame 0 should be green cover, got rgb(${frames[0][cIdx]},${frames[0][cIdx + 1]},${frames[0][cIdx + 2]})`
      );
      // Center pixel of frame 1 (story t=0) must be strongly BLUE (b > g + 60)
      assert.ok(
        frames[1][cIdx + 2] > frames[1][cIdx + 1] + 60,
        `Frame 1 should be blue story start, got rgb(${frames[1][cIdx]},${frames[1][cIdx + 1]},${frames[1][cIdx + 2]})`
      );
    });

    it("renderScreenplay supports audio track (Opus WebM, AAC MP4) and 2-pass GIF", async () => {
      const audioPlan = {
        version: 1,
        recording: {
          path: syntheticAvPath,
          platform: "macos",
          dimensions: { width: 320, height: 180 },
          events: [],
        },
        edit: {
          clips: [{ start_ms: 200, end_ms: 1400, speed: 1 }],
          cover: { at_ms: 600 },
          audio: { source_track: 0 },
        },
        render: { width: 320, height: 180, fps: 12 },
      };

      // WebM with Opus audio
      const outWebm = path.join(tmpDir, "demo-audio.webm");
      const webmReport = await renderScreenplay(audioPlan, outWebm);
      assert.equal(webmReport.codec, "vp9");
      assert.equal(webmReport.pixel_format, "yuv420p");
      assert.equal(webmReport.audio_streams, 1);
      assert.ok(webmReport.bytes > 0);

      // MP4 with H.264 + AAC audio (inferred from .mp4 extension!)
      const outMp4 = path.join(tmpDir, "demo-audio.mp4");
      const mp4Report = await renderScreenplay(audioPlan, outMp4);
      assert.equal(mp4Report.codec, "h264");
      assert.equal(mp4Report.pixel_format, "yuv420p");
      assert.equal(mp4Report.audio_streams, 1);
      assert.ok(mp4Report.bytes > 0);

      // 2-pass palette GIF
      const outGif = path.join(tmpDir, "demo.gif");
      const gifReport = await renderScreenplay(audioPlan, outGif, { format: "gif" });
      assert.equal(gifReport.format, "gif");
      assert.equal(gifReport.codec, "gif");
      assert.ok(gifReport.bytes > 0);
      const gifHeader = (await fsp.readFile(outGif)).subarray(0, 6).toString("ascii");
      assert.equal(gifHeader, "GIF89a");
    });

    it("renderScreenplay refuses to write over the source recording", async () => {
      const recording = path.join(tmpDir, "demo.webm");
      const hardLink = path.join(tmpDir, "demo-link.webm");
      await fsp.copyFile(syntheticShortPath, recording);
      await fsp.link(recording, hardLink);
      const original = await fsp.readFile(recording);
      const plan = {
        version: 1,
        recording: { path: recording },
        edit: { clips: [{ start_ms: 0, end_ms: 500, speed: 1 }], cover: { at_ms: 100 } },
        render: { width: 160, height: 90, fps: 10 },
      };

      for (const output of [recording, hardLink]) {
        const error = await renderScreenplay(plan, output).then(() => null, (err) => err);
        const kept = fs.existsSync(output) && original.equals(fs.readFileSync(output));
        assert.ok(kept, `the recording was lost by rendering to ${path.basename(output)}`);
        assert.match(String(error), /must not overwrite the source recording/);
      }
    });
  });

  describe("render output safety", () => {
    const refused = /must not overwrite the source recording/;
    const plan = (recording) => ({
      version: 1,
      recording: { path: recording },
      edit: { clips: [{ start_ms: 0, end_ms: 500, speed: 1 }], cover: { at_ms: 100 } },
      render: { width: 160, height: 90, fps: 10 },
    });
    const partials = (dir) => fs.readdirSync(dir).filter((name) => name.includes(".partial."));
    async function fixture() {
      const dir = await fsp.mkdtemp(path.join(tmpDir, "output-"));
      const take = path.join(dir, "take.webm");
      await fsp.copyFile(syntheticShortPath, take);
      return { dir, take, out: path.join(dir, "out.webm"), original: await fsp.readFile(take) };
    }

    it("checks the same normalized paths as ffmpeg, including aliases", async () => {
      const { dir, take } = await fixture();
      const gif = path.join(dir, "take.gif");
      await execFileAsync(getFfmpegPath(), ["-v", "error", "-i", take, gif]);
      const original = await fsp.readFile(gif);
      const link = path.join(dir, "link.gif");
      await fsp.link(gif, link);
      const cases = [
        [plan(gif), gif],
        [{ screenplay: plan("take.gif"), baseDir: dir }, gif],
        [plan(`${dir}/missing/../take.gif`), gif],
        [plan(gif), `${dir}/missing/../take.gif`],
        [plan(`${dir}//./take.gif`), gif],
        [plan(gif), link],
      ];
      if (process.platform !== "win32") {
        const nested = path.join(dir, "a", "b");
        await fsp.mkdir(nested, { recursive: true });
        await fsp.symlink(nested, path.join(dir, "jump"));
        await fsp.symlink(gif, path.join(dir, "alias.gif"));
        await fsp.symlink(dir, path.join(dir, "via"));
        cases.push(
          [plan(`${dir}/jump/../take.gif`), gif],
          [plan(path.join(dir, "alias.gif")), gif],
          [plan(gif), path.join(dir, "via", "take.gif")]
        );
      }
      for (const [input, output] of cases) {
        await assert.rejects(renderScreenplay(input, output), refused);
        assert.deepEqual(await fsp.readFile(gif), original);
        assert.deepEqual(partials(dir), []);
      }
    });

    it("refuses case aliases on case-insensitive filesystems", async (t) => {
      const { dir, take, original } = await fixture();
      const alias = path.join(dir, "TAKE.WEBM");
      if (!fs.existsSync(alias)) return t.skip("case-sensitive filesystem");
      await assert.rejects(renderScreenplay(plan(take), alias), refused);
      assert.deepEqual(await fsp.readFile(take), original);
    });

    it("fails closed when stat or realpath cannot identify either file", async (t) => {
      const { dir, take, out, original } = await fixture();
      await fsp.writeFile(out, "previous");
      for (const method of ["stat", "realpath"]) {
        const originalMethod = fsp[method];
        for (const failingPath of [take, out]) {
          for (const code of ["EIO", "EACCES", "ELOOP"]) {
            const cause = Object.assign(new Error("injected failure"), { code });
            const stub = t.mock.method(fsp, method, async (file, ...rest) => {
              if (file === failingPath) throw cause;
              return originalMethod(file, ...rest);
            });
            await assert.rejects(renderScreenplay(plan(take), out), (err) =>
              err.code === code && err.cause === cause
            );
            stub.mock.restore();
          }
        }
      }
      assert.deepEqual(await fsp.readFile(take), original);
      assert.equal(await fsp.readFile(out, "utf8"), "previous");
      assert.deepEqual(partials(dir), []);
    });

    it("reports missing recordings for both ENOENT and ENOTDIR", async () => {
      const { dir, take, out } = await fixture();
      for (const missing of [path.join(dir, "missing.webm"), path.join(take, "file.webm")]) {
        await assert.rejects(renderScreenplay(plan(missing), out), {
          message: `Video file not found: ${missing}`,
        });
      }
      assert.deepEqual(await fsp.readdir(dir), ["take.webm"]);
    });

    it("refuses a hard link created after the initial output check", async (t) => {
      const { dir, take, out, original } = await fixture();
      const stat = fsp.stat;
      let linked = false;
      t.mock.method(fsp, "stat", async (file, ...rest) => {
        try {
          return await stat(file, ...rest);
        } catch (err) {
          if (file === out && !linked && err.code === "ENOENT") {
            await fsp.link(take, out);
            linked = true;
          }
          throw err;
        }
      });
      await assert.rejects(renderScreenplay(plan(take), out), refused);
      assert.ok(linked);
      assert.deepEqual(await fsp.readFile(take), original);
      assert.deepEqual(await fsp.readFile(out), original);
      assert.deepEqual(partials(dir), []);
    });

    it("preserves existing output when encoding fails", { skip: process.platform === "win32" }, async () => {
      const { dir, take, out } = await fixture();
      await fsp.writeFile(out, "previous");
      // Decode normally but fail after writing a few bytes from the encoder.
      const fake = path.join(dir, "ffmpeg-fails");
      await fsp.writeFile(fake, `#!/bin/sh
for a in "$@"; do last="$a"; [ "$a" = "pipe:0" ] && enc=1; done
if [ -n "$enc" ]; then printf junk > "$last"; echo "No space left on device" >&2; exit 1; fi
exec "${getFfmpegPath()}" "$@"
`, { mode: 0o755 });
      const saved = process.env.FFMPEG_PATH;
      process.env.FFMPEG_PATH = fake;
      try {
        await assert.rejects(renderScreenplay(plan(take), out), /FFmpeg encoder|EPIPE|No space left/i);
      } finally {
        if (saved === undefined) delete process.env.FFMPEG_PATH;
        else process.env.FFMPEG_PATH = saved;
      }
      assert.equal(await fsp.readFile(out, "utf8"), "previous");
      assert.deepEqual(partials(dir), []);
    });

    it("does not replace previous output or leak a partial file when publication fails", async (t) => {
      const { dir, take, out } = await fixture();
      await fsp.writeFile(out, "previous");
      const rename = t.mock.method(fsp, "rename", async (file, dest) => {
        assert.equal(dest, out);
        assert.equal(path.dirname(file), dir);
        assert.match(path.basename(file), /^\.open-capture-\d+-[a-f0-9]{12}\.partial\.webm$/);
        assert.equal(await fsp.readFile(out, "utf8"), "previous");
        throw Object.assign(new Error("injected failure"), { code: "EXDEV" });
      });
      await assert.rejects(renderScreenplay(plan(take), out), { code: "EXDEV" });
      assert.equal(rename.mock.callCount(), 1);
      assert.equal(await fsp.readFile(out, "utf8"), "previous");
      assert.deepEqual(partials(dir), []);
    });

    it("publishes complete videos in the chosen format and preserves existing permissions", async () => {
      const { dir, take, out } = await fixture();
      await fsp.writeFile(out, "previous", { mode: 0o600 });
      for (const [name, format, codec] of [
        ["out.webm", undefined, "vp9"],
        ["out.mp4", undefined, "h264"],
        ["out.gif", undefined, "gif"],
        ["out.m4v", undefined, "h264"],
        ["clip.bin", "gif", "gif"],
        ["noext", "mp4", "h264"],
        ["nested/deeper/out.webm", undefined, "vp9"],
      ]) {
        const output = path.join(dir, name);
        const report = await renderScreenplay(plan(take), output, { format });
        assert.equal(report.output, output);
        assert.equal(report.source, take);
        assert.equal(report.bytes, (await fsp.stat(output)).size);
        const meta = await inspectVideo(output);
        assert.ok(meta.duration_ms > 0);
        assert.equal(meta.codec, codec);
        assert.deepEqual(partials(path.dirname(output)), []);
      }
      if (process.platform !== "win32") assert.equal((await fsp.stat(out)).mode & 0o777, 0o600);
    });

    it("refuses read-only files, directories and symlinks", async () => {
      const { dir, take, out } = await fixture();
      await assert.rejects(renderScreenplay(plan(take), dir), /directory/i);
      if (process.platform !== "win32") {
        await fsp.symlink(take, out);
        await assert.rejects(renderScreenplay(plan(take), out), /symbolic link/i);
        if (process.getuid() !== 0) {
          const locked = path.join(dir, "locked.webm");
          await fsp.writeFile(locked, "previous", { mode: 0o444 });
          await assert.rejects(renderScreenplay(plan(take), locked), { code: "EACCES" });
          assert.equal(await fsp.readFile(locked, "utf8"), "previous");
        }
      }
      assert.deepEqual(partials(dir), []);
    });
  });
});
