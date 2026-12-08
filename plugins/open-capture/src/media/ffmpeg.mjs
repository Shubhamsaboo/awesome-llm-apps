import { spawn, execFile } from "node:child_process";
import fs from "node:fs";
import fsp from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { promisify } from "node:util";
import { drawText, measureText, truncateText } from "../compositor/font.mjs";
import { fillRoundedRect, strokeRoundedRect } from "../compositor/overlay.mjs";
import { assertNotSymlinkOutput } from "./recorder.mjs";

const execFileAsync = promisify(execFile);
const MAX_STDERR_CHARS = 65536;
const MAX_STITCH_DIMENSION = 16384;
const MAX_STITCH_PIXELS = 67_108_864;

function appendStderr(current, chunk) {
  const next = current + chunk.toString();
  return next.length > MAX_STDERR_CHARS ? next.slice(-MAX_STDERR_CHARS) : next;
}

const BINARY_SEARCH_PATHS = {
  ffmpeg: [
    () => process.env.FFMPEG_PATH,
    () => "/opt/homebrew/bin/ffmpeg",
    () => "/usr/local/bin/ffmpeg",
    () => "/usr/bin/ffmpeg",
  ],
  ffprobe: [
    () => process.env.FFPROBE_PATH,
    () => "/opt/homebrew/bin/ffprobe",
    () => "/usr/local/bin/ffprobe",
    () => "/usr/bin/ffprobe",
  ],
};

function resolveBinary(name) {
  const candidates = BINARY_SEARCH_PATHS[name] || [];
  for (const fn of candidates) {
    const p = fn();
    if (p && fs.existsSync(p)) {
      return p;
    }
  }
  return name;
}

export function getFfmpegPath() {
  return resolveBinary("ffmpeg");
}

export function getFfprobePath() {
  return resolveBinary("ffprobe");
}

function parseFraction(str, fallback = 30) {
  if (!str || typeof str !== "string") return fallback;
  const parts = str.split("/");
  if (parts.length === 2) {
    const num = Number(parts[0]);
    const den = Number(parts[1]);
    if (Number.isFinite(num) && Number.isFinite(den) && den > 0 && num > 0) {
      return num / den;
    }
    return fallback;
  }
  const n = Number(str);
  return Number.isFinite(n) && n > 0 ? n : fallback;
}

function parseDurationTag(str) {
  if (!str || typeof str !== "string") return NaN;
  // Format: HH:MM:SS.mmmmmmmmm
  const m = str.trim().match(/^(\d+):(\d+):(\d+(?:\.\d+)?)$/);
  if (!m) return NaN;
  const hours = Number(m[1]);
  const mins = Number(m[2]);
  const secs = Number(m[3]);
  return (hours * 3600 + mins * 60 + secs) * 1000;
}

function ensureEven(n, min = 2) {
  const rounded = Math.max(min, Math.round(n));
  return rounded % 2 === 0 ? rounded : rounded + 1;
}

export function inferVideoFormat(outputPath, explicitFormat) {
  if (explicitFormat) {
    const fmt = String(explicitFormat).toLowerCase().replace(/^\./, "");
    if (fmt === "webm" || fmt === "mp4" || fmt === "gif") return fmt;
    throw new Error(`Unsupported output video format "${explicitFormat}". Expected "webm", "mp4", or "gif".`);
  }
  const ext = path.extname(outputPath || "").toLowerCase().replace(/^\./, "");
  if (ext === "mp4" || ext === "m4v") return "mp4";
  if (ext === "gif") return "gif";
  return "webm";
}

/**
 * Checks FFmpeg & ffprobe availability, versions, encoders, filters, and OS readiness.
 */
export async function detectMediaToolchain() {
  const ffmpegPath = getFfmpegPath();
  const ffprobePath = getFfprobePath();
  const issues = [];

  const probeVersion = async (binPath) => {
    try {
      const { stdout } = await execFileAsync(binPath, ["-version"], { timeout: 10000 });
      const firstLine = (stdout || "").split(/\r?\n/)[0]?.trim() || "";
      const m = firstLine.match(/version\s+([^\s]+)/i);
      return { available: true, path: binPath, version: m ? m[1] : firstLine };
    } catch (err) {
      return { available: false, path: binPath, version: null, error: err.message };
    }
  };

  const [ffmpegInfo, ffprobeInfo] = await Promise.all([
    probeVersion(ffmpegPath),
    probeVersion(ffprobePath),
  ]);

  const encoders = {
    "libvpx-vp9": false,
    libopus: false,
    libx264: false,
    aac: false,
    gif: false,
  };

  const filters = {
    drawtext: false,
    hstack: false,
    palettegen: false,
    tpad: false,
  };

  const devices = {
    avfoundation: false,
    x11grab: false,
    gdigrab: false,
  };

  if (ffmpegInfo.available) {
    try {
      const { stdout } = await execFileAsync(ffmpegPath, ["-hide_banner", "-encoders"], {
        timeout: 10000,
        maxBuffer: 4 * 1024 * 1024,
      });
      for (const name of Object.keys(encoders)) {
        const re = new RegExp(`^\\s*[VASFXBD.]{6}\\s+${name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\b`, "m");
        encoders[name] = re.test(stdout);
      }
    } catch (err) {
      issues.push(`Failed to query ffmpeg encoders: ${err.message}`);
    }

    try {
      const { stdout } = await execFileAsync(ffmpegPath, ["-hide_banner", "-filters"], {
        timeout: 10000,
        maxBuffer: 4 * 1024 * 1024,
      });
      for (const name of Object.keys(filters)) {
        const re = new RegExp(`\\b${name}\\b`);
        filters[name] = re.test(stdout);
      }
    } catch {
      // Non-fatal
    }

    try {
      const { stdout } = await execFileAsync(ffmpegPath, ["-hide_banner", "-devices"], {
        timeout: 10000,
      });
      for (const name of Object.keys(devices)) {
        devices[name] = new RegExp(`\\b${name}\\b`).test(stdout);
      }
    } catch {
      // Non-fatal
    }
  } else {
    issues.push(`ffmpeg not found at "${ffmpegPath}". Install FFmpeg (e.g. brew install ffmpeg).`);
  }

  if (!ffprobeInfo.available) {
    issues.push(`ffprobe not found at "${ffprobePath}". Install FFmpeg (includes ffprobe).`);
  }
  if (ffmpegInfo.available && !encoders["libvpx-vp9"]) {
    issues.push("FFmpeg encoder 'libvpx-vp9' is missing (required for WebM output).");
  }
  if (ffmpegInfo.available && !encoders.libopus) {
    issues.push("FFmpeg encoder 'libopus' is missing (required for WebM audio).");
  }

  const backend =
    process.platform === "darwin" ? "macos" : process.platform === "win32" ? "windows" : "linux";

  const native_capture = {
    backend,
    screencapture_available: process.platform === "darwin" ? fs.existsSync("/usr/sbin/screencapture") : false,
    swiftc_available: process.platform === "darwin" ? fs.existsSync("/usr/bin/swiftc") : false,
  };

  const ok = Boolean(
    ffmpegInfo.available &&
      ffprobeInfo.available &&
      encoders["libvpx-vp9"] &&
      encoders.libopus
  );

  return {
    ok,
    platform: process.platform,
    arch: process.arch,
    node_version: process.version,
    ffmpeg: ffmpegInfo,
    ffprobe: ffprobeInfo,
    encoders,
    filters,
    devices,
    native_capture,
    issues,
  };
}

/**
 * Inspects a video file using ffprobe and returns normalized metadata.
 */
export async function inspectVideo(videoPath) {
  if (!videoPath || typeof videoPath !== "string") {
    throw new Error("inspectVideo requires a valid videoPath string.");
  }
  const resolvedPath = path.resolve(videoPath);
  const stat = await fsp.stat(resolvedPath).catch(() => {
    throw new Error(`Video file not found: ${resolvedPath}`);
  });

  const ffprobePath = getFfprobePath();
  const { stdout } = await execFileAsync(
    ffprobePath,
    [
      "-v",
      "quiet",
      "-print_format",
      "json",
      "-show_format",
      "-show_streams",
      "-protocol_whitelist",
      "file",
      "-i",
      resolvedPath,
    ],
    { timeout: 30000, maxBuffer: 8 * 1024 * 1024 }
  );

  let parsed;
  try {
    parsed = JSON.parse(stdout);
  } catch (err) {
    throw new Error(`Failed to parse ffprobe output for ${resolvedPath}: ${err.message}`);
  }

  const streams = Array.isArray(parsed.streams) ? parsed.streams : [];
  const videoStream = streams.find((s) => s.codec_type === "video");
  if (!videoStream) {
    throw new Error(`No video stream found in ${resolvedPath}`);
  }

  const audioStreams = streams.filter((s) => s.codec_type === "audio");
  const width = Number(videoStream.width);
  const height = Number(videoStream.height);
  if (!Number.isFinite(width) || !Number.isFinite(height) || width <= 0 || height <= 0) {
    throw new Error(`Invalid video dimensions (${videoStream.width}x${videoStream.height}) in ${resolvedPath}`);
  }

  const avgFps = parseFraction(videoStream.avg_frame_rate, 0);
  const rFps = parseFraction(videoStream.r_frame_rate, 0);
  const fps =
    avgFps > 0 && avgFps <= 240
      ? avgFps
      : rFps > 0 && rFps <= 240
        ? rFps
        : 30;

  let durationMs = NaN;
  const formatDur = Number(parsed.format?.duration);
  if (Number.isFinite(formatDur) && formatDur > 0) {
    durationMs = formatDur * 1000;
  }
  if (!Number.isFinite(durationMs)) {
    const streamDur = Number(videoStream.duration);
    if (Number.isFinite(streamDur) && streamDur > 0) {
      durationMs = streamDur * 1000;
    }
  }
  if (!Number.isFinite(durationMs)) {
    const tagDur = parseDurationTag(videoStream.tags?.DURATION || parsed.format?.tags?.DURATION);
    if (Number.isFinite(tagDur) && tagDur > 0) {
      durationMs = tagDur;
    }
  }
  if (!Number.isFinite(durationMs)) {
    const nbFrames = Number(videoStream.nb_frames);
    if (Number.isFinite(nbFrames) && nbFrames > 0 && fps > 0) {
      durationMs = (nbFrames / fps) * 1000;
    }
  }
  if (!Number.isFinite(durationMs)) {
    // Fallback for WebM files without container duration header: count packets.
    try {
      const { stdout: countOut } = await execFileAsync(
        ffprobePath,
        [
          "-v",
          "quiet",
          "-select_streams",
          "v:0",
          "-count_packets",
          "-show_entries",
          "stream=nb_read_packets",
          "-of",
          "csv=p=0",
          "-protocol_whitelist",
          "file",
          "-i",
          resolvedPath,
        ],
        { timeout: 30000 }
      );
      const packets = Number(countOut.trim());
      if (Number.isFinite(packets) && packets > 0 && fps > 0) {
        durationMs = (packets / fps) * 1000;
      }
    } catch {
      // Ignore fallback failure
    }
  }

  return {
    path: resolvedPath,
    width,
    height,
    duration_ms: Number.isFinite(durationMs) ? Math.round(durationMs) : 0,
    fps: Math.round(fps * 1000) / 1000,
    codec: videoStream.codec_name || "unknown",
    pixel_format: videoStream.pix_fmt || "unknown",
    audio_streams: audioStreams.length,
    bytes: stat.size,
  };
}

/**
 * Extracts a single frame at `sourceMs` as raw RGBA bytes (Uint8Array of length width*height*4).
 */
export async function extractFrameRgba(videoPath, sourceMs = 0, width, height, options = {}) {
  const resolvedPath = path.resolve(videoPath);
  let w = width;
  let h = height;
  if (!w || !h) {
    const meta = await inspectVideo(resolvedPath);
    w = meta.width;
    h = meta.height;
  }

  const expectedBytes = w * h * 4;
  const minSourceMs = Math.max(0, Number(options?.minSourceMs) || 0);
  const clampedMs = Math.max(minSourceMs, Math.max(0, Number(sourceMs) || 0));
  const ffmpegPath = getFfmpegPath();

  const runExtract = (seekArgs) =>
    new Promise((resolve, reject) => {
      const args = [
        "-v",
        "error",
        ...seekArgs,
        "-protocol_whitelist",
        "file",
        "-i",
        resolvedPath,
        "-frames:v",
        "1",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgba",
        "-s",
        `${w}x${h}`,
        "pipe:1",
      ];
      const proc = spawn(ffmpegPath, args, { stdio: ["ignore", "pipe", "pipe"] });
      const chunks = [];
      let total = 0;
      let stderr = "";

      proc.stdout.on("data", (chunk) => {
        chunks.push(chunk);
        total += chunk.length;
      });
      proc.stderr.on("data", (d) => {
        stderr = appendStderr(stderr, d);
      });
      proc.on("error", reject);
      proc.on("close", (code) => {
        if (code !== 0) {
          reject(new Error(`ffmpeg extractFrameRgba exited with code ${code}: ${stderr.trim()}`));
          return;
        }
        resolve(Buffer.concat(chunks, total));
      });
    });

  let buf = await runExtract(["-ss", (clampedMs / 1000).toFixed(6)]);
  if (buf.length < expectedBytes) {
    if (clampedMs === 0 && minSourceMs === 0) {
      buf = await runExtract([]);
    } else if (clampedMs > 0) {
      const rawCandidates = [
        clampedMs - 50,
        clampedMs - 200,
        clampedMs - 500,
        clampedMs - 1500,
        clampedMs - 3000,
        minSourceMs,
      ];
      const seen = new Set([clampedMs]);
      const candidates = [];
      for (const c of rawCandidates) {
        if (c >= minSourceMs && !seen.has(c)) {
          seen.add(c);
          candidates.push(c);
        }
      }
      for (const candidateMs of candidates) {
        if (candidateMs === 0 && minSourceMs > 0) continue;
        buf = await runExtract(["-ss", (candidateMs / 1000).toFixed(6)]);
        if (buf.length >= expectedBytes) break;
      }
    }
  }

  if (buf.length < expectedBytes) {
    throw new Error(
      `Failed to decode RGBA frame at ${clampedMs}ms (minSourceMs=${minSourceMs}ms) from ${resolvedPath}: got ${buf.length} bytes, expected ${expectedBytes}.`
    );
  }

  // Copy slice into an independent Uint8Array of exact frame size
  const out = new Uint8Array(expectedBytes);
  out.set(buf.subarray(0, expectedBytes));
  return out;
}

/**
 * Streams raw RGBA frames from a single FFmpeg decoder process.
 * Yields `{ index, ptsMs, rgba }` where `rgba` is a `Uint8Array(width * height * 4)`.
 */
export async function* decodeVideoFrames(videoPath, width, height, targetFps, options = {}) {
  const resolvedPath = path.resolve(videoPath);
  let w = width;
  let h = height;
  let fps = targetFps;

  if (!w || !h || !fps) {
    const meta = await inspectVideo(resolvedPath);
    w = w || meta.width;
    h = h || meta.height;
    fps = fps || meta.fps || 30;
  }

  const startMs = Math.max(0, Number(options.startMs) || 0);
  const frameBytes = w * h * 4;
  const ffmpegPath = getFfmpegPath();

  const args = ["-v", "error"];
  if (startMs > 0) {
    args.push("-ss", (startMs / 1000).toFixed(6));
  }
  args.push("-protocol_whitelist", "file", "-i", resolvedPath);
  if (targetFps && Number(targetFps) > 0) {
    args.push("-vf", `fps=${Number(targetFps)}`);
  }
  args.push("-f", "rawvideo", "-pix_fmt", "rgba", "-s", `${w}x${h}`, "pipe:1");

  const proc = spawn(ffmpegPath, args, { stdio: ["ignore", "pipe", "pipe"] });
  let stderr = "";
  proc.stderr.on("data", (d) => {
    stderr = appendStderr(stderr, d);
  });

  let procError = null;
  const exitPromise = new Promise((resolve, reject) => {
    proc.on("error", (err) => {
      procError = err;
      reject(err);
    });
    proc.on("close", (code, signal) => resolve({ code, signal }));
  });
  exitPromise.catch(() => {});

  let frameBuf = Buffer.allocUnsafe(frameBytes);
  let writeOffset = 0;
  let frameIndex = 0;
  let aborted = false;

  try {
    for await (const chunk of proc.stdout) {
      let readOffset = 0;
      while (readOffset < chunk.length) {
        const toCopy = Math.min(frameBytes - writeOffset, chunk.length - readOffset);
        chunk.copy(frameBuf, writeOffset, readOffset, readOffset + toCopy);
        writeOffset += toCopy;
        readOffset += toCopy;
        if (writeOffset === frameBytes) {
          const ptsMs = startMs + (frameIndex * 1000) / fps;
          const rgba = new Uint8Array(frameBuf.buffer, frameBuf.byteOffset, frameBytes);
          yield { index: frameIndex, ptsMs, rgba };
          frameIndex += 1;
          frameBuf = Buffer.allocUnsafe(frameBytes);
          writeOffset = 0;
        }
      }
    }
  } catch (err) {
    aborted = true;
    throw err;
  } finally {
    if (proc.exitCode === null && proc.signalCode === null && !proc.killed) {
      aborted = true;
      proc.kill("SIGKILL");
    }
    let exitResult = null;
    try {
      exitResult = await exitPromise;
    } catch (exitErr) {
      if (!aborted) {
        throw procError || exitErr;
      }
    }
    if (!aborted && procError) {
      throw procError;
    }
    if (!aborted && exitResult && exitResult.code !== 0 && exitResult.signal === null) {
      throw new Error(`ffmpeg decodeVideoFrames exited with code ${exitResult.code}: ${stderr.trim()}`);
    }
  }
}

/**
 * Streaming forward frame reader backed by a single FFmpeg decoder process.
 * Ideal for screenplay rendering where source timestamps advance monotonically
 * (with speedups, holds, or occasional clip jumps).
 */
export function createVideoFrameReader(videoPath, { width, height, fps, durationMs = 0 }) {
  const resolvedPath = path.resolve(videoPath);
  const sampleFps = Math.min(120, Math.max(1, Number(fps) || 30));
  const frameStepMs = 1000 / sampleFps;
  const maxSkipBeforeSeekMs = 8000;

  let iterator = null;
  let currentFrame = null; // { ptsMs, rgba }
  let nextFrame = null; // { ptsMs, rgba }
  let streamExhausted = false;

  const closeStream = async () => {
    if (iterator) {
      try {
        await iterator.return();
      } catch {
        // Ignore teardown errors
      }
      iterator = null;
    }
  };

  const openStreamAt = async (startMs) => {
    await closeStream();
    const clampedStart = Math.max(0, startMs);
    iterator = decodeVideoFrames(resolvedPath, width, height, sampleFps, {
      startMs: clampedStart,
    });
    currentFrame = null;
    nextFrame = null;
    streamExhausted = false;

    const first = await iterator.next();
    if (!first.done) {
      currentFrame = first.value;
    } else {
      streamExhausted = true;
    }
  };

  const pullNext = async () => {
    if (!iterator || streamExhausted) return null;
    const res = await iterator.next();
    if (res.done) {
      streamExhausted = true;
      return null;
    }
    return res.value;
  };

  return {
    async getFrameAt(sourceMs, frameOptions = {}) {
      const minSourceMs = Math.max(0, Number(frameOptions?.minSourceMs) || 0);
      const targetMs = Math.max(minSourceMs, Math.max(0, Number(sourceMs) || 0));

      // Open initial stream or re-seek if jumping backward or far forward
      if (
        !currentFrame ||
        targetMs < currentFrame.ptsMs - frameStepMs * 0.6 ||
        targetMs - currentFrame.ptsMs > maxSkipBeforeSeekMs
      ) {
        const seekTarget = Math.max(minSourceMs, Math.max(0, targetMs - frameStepMs));
        await openStreamAt(seekTarget);
        if (!currentFrame) {
          // Fallback to single-frame extraction (e.g. exact EOF)
          const fallbackMs =
            durationMs > 0
              ? Math.max(minSourceMs, Math.min(targetMs, Math.max(0, durationMs - 1)))
              : targetMs;
          const fallbackRgba = await extractFrameRgba(
            resolvedPath,
            fallbackMs,
            width,
            height,
            { minSourceMs }
          );
          currentFrame = { ptsMs: targetMs, rgba: fallbackRgba };
          return currentFrame.rgba;
        }
      }

      // Advance forward while the next frame is closer to or still <= targetMs
      while (!streamExhausted) {
        if (!nextFrame) {
          nextFrame = await pullNext();
        }
        if (!nextFrame) break;

        if (nextFrame.ptsMs <= targetMs + frameStepMs * 0.5) {
          currentFrame = nextFrame;
          nextFrame = null;
        } else {
          break;
        }
      }

      // Enforce minSourceMs invariant: never return a frame with ptsMs < minSourceMs - 1e-3
      if (currentFrame && currentFrame.ptsMs < minSourceMs - 1e-3) {
        while (!streamExhausted && currentFrame.ptsMs < minSourceMs - 1e-3) {
          if (!nextFrame) {
            nextFrame = await pullNext();
          }
          if (!nextFrame) break;
          currentFrame = nextFrame;
          nextFrame = null;
        }
      }

      if (!currentFrame || currentFrame.ptsMs < minSourceMs - 1e-3) {
        await openStreamAt(minSourceMs);
        while (!streamExhausted && currentFrame && currentFrame.ptsMs < minSourceMs - 1e-3) {
          if (!nextFrame) {
            nextFrame = await pullNext();
          }
          if (!nextFrame) break;
          currentFrame = nextFrame;
          nextFrame = null;
        }
        if (currentFrame && currentFrame.ptsMs >= minSourceMs - 1e-3) {
          while (!streamExhausted) {
            if (!nextFrame) {
              nextFrame = await pullNext();
            }
            if (!nextFrame) break;
            if (nextFrame.ptsMs <= targetMs + frameStepMs * 0.5) {
              currentFrame = nextFrame;
              nextFrame = null;
            } else {
              break;
            }
          }
        }
      }

      if (!currentFrame || currentFrame.ptsMs < minSourceMs - 1e-3) {
        const fallbackMs =
          durationMs > 0
            ? Math.max(minSourceMs, Math.min(targetMs, Math.max(0, durationMs - 1)))
            : targetMs;
        const fallbackRgba = await extractFrameRgba(
          resolvedPath,
          fallbackMs,
          width,
          height,
          { minSourceMs }
        );
        currentFrame = { ptsMs: Math.max(minSourceMs, targetMs), rgba: fallbackRgba };
      }

      return currentFrame.rgba;
    },

    async close() {
      await closeStream();
      currentFrame = null;
      nextFrame = null;
    },
  };
}

/**
 * Spawns a single FFmpeg encoder process accepting raw RGBA frames on stdin.
 * Supports WebM (VP9 + Opus), MP4 (H.264 + AAC), and 2-pass palette GIF.
 */
export function createVideoEncoder(outputPath, options) {
  const {
    width,
    height,
    fps = 30,
    format: explicitFormat,
    audio = null, // { sourcePath, sourceTrack, startMs, endMs, coverDelayMs, totalDurationMs }
  } = options;

  const resolvedOutput = path.resolve(outputPath);
  try {
    const st = fs.lstatSync(resolvedOutput);
    if (st.isSymbolicLink()) {
      throw new Error(`Refusing to write to symbolic link output path: ${resolvedOutput}`);
    }
  } catch (err) {
    if (err && err.code !== "ENOENT") {
      throw err;
    }
  }
  const format = inferVideoFormat(resolvedOutput, explicitFormat);
  const ffmpegPath = getFfmpegPath();
  const frameBytes = width * height * 4;

  // Ensure parent directory exists synchronously before spawning
  fs.mkdirSync(path.dirname(resolvedOutput), { recursive: true });

  const isGif = format === "gif";
  const tempDir = isGif
    ? fs.mkdtempSync(path.join(os.tmpdir(), "open-capture-gif-"))
    : null;
  const encodeTarget = isGif ? path.join(tempDir, "intermediate.mp4") : resolvedOutput;

  const args = [
    "-y",
    "-v",
    "error",
    "-protocol_whitelist",
    "file,pipe",
    "-f",
    "rawvideo",
    "-pix_fmt",
    "rgba",
    "-s",
    `${width}x${height}`,
    "-r",
    String(fps),
    "-i",
    "pipe:0",
  ];

  const hasAudio = Boolean(audio && !isGif);
  if (hasAudio) {
    args.push("-protocol_whitelist", "file", "-i", path.resolve(audio.sourcePath));
    const startSec = (Math.max(0, audio.startMs) / 1000).toFixed(6);
    const endSec = (Math.max(audio.startMs, audio.endMs) / 1000).toFixed(6);
    const delayMs = Math.max(0, Math.round(audio.coverDelayMs || 0));
    const totalDurSec = Math.max(0.05, (audio.totalDurationMs || 0) / 1000).toFixed(6);
    const trackIdx = Number.isInteger(audio.sourceTrack) ? audio.sourceTrack : 0;

    const filterGraph = [
      `[1:a:${trackIdx}]atrim=start=${startSec}:end=${endSec}`,
      `asetpts=PTS-STARTPTS`,
      `aresample=48000`,
      `aformat=sample_rates=48000:channel_layouts=stereo`,
      delayMs > 0 ? `adelay=${delayMs}|${delayMs}` : null,
      `apad=whole_dur=${totalDurSec}[aout]`,
    ]
      .filter(Boolean)
      .join(",");

    args.push("-filter_complex", filterGraph, "-map", "0:v:0", "-map", "[aout]");
  } else {
    args.push("-map", "0:v:0", "-an");
  }

  if (isGif) {
    args.push(
      "-c:v",
      "libx264",
      "-crf",
      "12",
      "-preset",
      "ultrafast",
      "-pix_fmt",
      "yuv420p",
      "-f",
      "mp4"
    );
  } else if (format === "mp4") {
    args.push(
      "-c:v",
      "libx264",
      "-crf",
      "20",
      "-pix_fmt",
      "yuv420p",
      "-movflags",
      "+faststart"
    );
    if (hasAudio) {
      args.push("-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-shortest");
    }
    args.push("-f", "mp4");
  } else {
    // Default: VP9 WebM
    args.push(
      "-c:v",
      "libvpx-vp9",
      "-crf",
      "24",
      "-b:v",
      "0",
      "-row-mt",
      "1",
      "-cpu-used",
      "4",
      "-pix_fmt",
      "yuv420p"
    );
    if (hasAudio) {
      args.push("-c:a", "libopus", "-b:a", "128k", "-ar", "48000", "-shortest");
    }
    args.push("-f", "webm");
  }

  args.push(encodeTarget);

  const proc = spawn(ffmpegPath, args, { stdio: ["pipe", "ignore", "pipe"] });
  let stderr = "";
  proc.stderr.on("data", (d) => {
    stderr = appendStderr(stderr, d);
  });

  // Prevent unhandled EPIPE error on stdin if ffmpeg exits early
  let procError = null;
  let stdinError = null;
  proc.stdin.on("error", (err) => {
    stdinError = err;
  });

  const closePromise = new Promise((resolve, reject) => {
    proc.on("error", (err) => {
      procError = err;
      reject(err);
    });
    proc.on("close", (code, signal) => resolve({ code, signal }));
  });
  closePromise.catch(() => {});

  let framesWritten = 0;

  const makeEarlyExitError = (reason) => {
    const detail = stderr.trim();
    return new Error(`FFmpeg encoder exited early (${reason})${detail ? `: ${detail}` : ""}`);
  };

  return {
    format,
    async writeFrame(rgba) {
      if (procError) {
        throw new Error(
          `FFmpeg encoder process error: ${procError.message}${stderr.trim() ? ` (${stderr.trim()})` : ""}`
        );
      }
      if (stdinError) {
        throw new Error(`FFmpeg encoder stdin error: ${stdinError.message} (${stderr.trim()})`);
      }
      if (proc.exitCode !== null || proc.signalCode !== null) {
        throw makeEarlyExitError(`code=${proc.exitCode}, signal=${proc.signalCode}`);
      }
      if (proc.stdin.destroyed || proc.stdin.writableEnded) {
        throw makeEarlyExitError("stdin closed");
      }
      if (!rgba || rgba.byteLength !== frameBytes) {
        throw new Error(
          `Expected RGBA frame of ${frameBytes} bytes (${width}x${height}), got ${rgba ? rgba.byteLength : 0}.`
        );
      }
      const buf = Buffer.isBuffer(rgba)
        ? rgba
        : Buffer.from(rgba.buffer, rgba.byteOffset, rgba.byteLength);
      framesWritten += 1;
      if (!proc.stdin.write(buf)) {
        await new Promise((resolve, reject) => {
          const onDrain = () => {
            cleanup();
            if (procError) {
              reject(procError);
            } else if (stdinError) {
              reject(new Error(`FFmpeg encoder stdin error: ${stdinError.message} (${stderr.trim()})`));
            } else if (proc.exitCode !== null || proc.signalCode !== null) {
              reject(makeEarlyExitError(`code=${proc.exitCode}, signal=${proc.signalCode}`));
            } else {
              resolve();
            }
          };
          const onErr = (err) => {
            cleanup();
            reject(new Error(`FFmpeg encoder stdin error: ${err.message} (${stderr.trim()})`));
          };
          const onClose = () => {
            cleanup();
            reject(
              stdinError
                ? new Error(`FFmpeg encoder stdin error: ${stdinError.message} (${stderr.trim()})`)
                : procError || makeEarlyExitError("stdin closed before drain")
            );
          };
          const onProcExit = () => {
            cleanup();
            reject(procError || makeEarlyExitError(`code=${proc.exitCode}, signal=${proc.signalCode}`));
          };
          const cleanup = () => {
            proc.stdin.off("drain", onDrain);
            proc.stdin.off("error", onErr);
            proc.stdin.off("close", onClose);
            proc.off("exit", onProcExit);
            proc.off("error", onErr);
          };
          proc.stdin.on("drain", onDrain);
          proc.stdin.on("error", onErr);
          proc.stdin.on("close", onClose);
          proc.on("exit", onProcExit);
          proc.on("error", onErr);
        });
      }
    },

    async finish() {
      try {
        if (procError) {
          throw procError;
        }
        if (!proc.stdin.destroyed && !proc.stdin.writableEnded) {
          proc.stdin.end();
        }
        const { code, signal } = await closePromise;
        if (procError) {
          throw procError;
        }
        if (code !== 0) {
          throw new Error(
            `FFmpeg encoder exited with code ${code} (signal ${signal}): ${stderr.trim()}`
          );
        }

        if (isGif) {
          await convertVideoToGifTwoPass(encodeTarget, resolvedOutput, { fps, width });
        }

        return { output: resolvedOutput, format, framesWritten };
      } finally {
        if (tempDir) {
          await fsp.rm(tempDir, { recursive: true, force: true }).catch(() => {});
        }
      }
    },

    async abort() {
      try {
        if (proc.exitCode === null && proc.signalCode === null && !proc.killed) {
          proc.kill("SIGKILL");
        }
        await closePromise.catch(() => {});
      } finally {
        if (tempDir) {
          await fsp.rm(tempDir, { recursive: true, force: true }).catch(() => {});
        }
      }
    },
  };
}

/**
 * 2-pass palettegen/paletteuse GIF encoder for crisp colors and small files.
 */
async function convertVideoToGifTwoPass(inputVideoPath, outputGifPath, { fps = 15, width } = {}) {
  const ffmpegPath = getFfmpegPath();
  const tmpDir = await fsp.mkdtemp(path.join(os.tmpdir(), "open-capture-pal-"));
  const palettePath = path.join(tmpDir, "palette.png");
  const gifFps = Math.min(30, Math.max(1, Number(fps) || 15));
  const scaleFilter = width ? `fps=${gifFps},scale=${width}:-1:flags=lanczos` : `fps=${gifFps}`;

  try {
    await execFileAsync(
      ffmpegPath,
      [
        "-y",
        "-v",
        "error",
        "-protocol_whitelist",
        "file",
        "-i",
        inputVideoPath,
        "-vf",
        `${scaleFilter},palettegen=stats_mode=diff`,
        palettePath,
      ],
      { timeout: 120000 }
    );
    await execFileAsync(
      ffmpegPath,
      [
        "-y",
        "-v",
        "error",
        "-protocol_whitelist",
        "file",
        "-i",
        inputVideoPath,
        "-protocol_whitelist",
        "file",
        "-i",
        palettePath,
        "-lavfi",
        `${scaleFilter} [x]; [x][1:v] paletteuse=dither=sierra2_4a`,
        outputGifPath,
      ],
      { timeout: 120000 }
    );
  } finally {
    await fsp.rm(tmpDir, { recursive: true, force: true }).catch(() => {});
  }
}

function renderHeaderBarRgba(leftW, rightW, dividerW, barH, beforeLabel, afterLabel) {
  const totalW = leftW + dividerW + rightW;
  const rgba = new Uint8Array(totalW * barH * 4);

  // Fill background #111318
  for (let i = 0; i < totalW * barH; i++) {
    const o = i * 4;
    rgba[o] = 0x11;
    rgba[o + 1] = 0x13;
    rgba[o + 2] = 0x18;
    rgba[o + 3] = 0xff;
  }

  // Draw divider line #2a2f3d
  for (let y = 0; y < barH; y++) {
    for (let x = leftW; x < leftW + dividerW; x++) {
      const o = (y * totalW + x) * 4;
      rgba[o] = 0x2a;
      rgba[o + 1] = 0x2f;
      rgba[o + 2] = 0x3d;
      rgba[o + 3] = 0xff;
    }
  }

  // Subtle bottom border #2a2f3d
  for (let x = 0; x < totalW; x++) {
    const o = ((barH - 1) * totalW + x) * 4;
    rgba[o] = 0x2a;
    rgba[o + 1] = 0x2f;
    rgba[o + 2] = 0x3d;
    rgba[o + 3] = 0xff;
  }

  const drawPill = (panelX, panelW, label, accentRgb) => {
    const rawText = String(label ?? "").trim();
    const maxPillW = Math.max(24, Math.floor(panelW - 16));
    const fontSize = Math.max(10, Math.min(15, Math.round(barH * 0.34)));
    const padX = Math.max(6, Math.min(14, Math.floor(maxPillW * 0.16)));
    const padY = Math.max(3, Math.min(6, Math.floor((barH - 10) * 0.2)));
    const maxTextW = Math.max(8, maxPillW - padX * 2);

    const displayText = truncateText(rawText, fontSize, maxTextW, {
      weight: "medium",
      maxChars: 256,
    });
    const textW = measureText(displayText, fontSize, { weight: "medium" }).width;

    const pillW = Math.min(maxPillW, Math.max(24, Math.ceil(textW) + padX * 2));
    const pillH = Math.max(16, Math.min(barH - 8, Math.round(fontSize * 1.28) + padY * 2));
    const centerX = panelX + panelW / 2;
    const minRx = panelX + Math.min(2, Math.max(0, Math.floor((panelW - pillW) / 2)));
    const maxRx = Math.max(minRx, panelX + panelW - pillW - 2);
    const rx = Math.max(minRx, Math.min(maxRx, Math.round(centerX - pillW / 2)));
    const ry = Math.round((barH - pillH) / 2);
    const radius = Math.floor(pillH / 2);

    // Draw pill background (dark translucent tinted with accent)
    const bgR = Math.round(0x1b * 0.72 + accentRgb[0] * 0.28);
    const bgG = Math.round(0x1f * 0.72 + accentRgb[1] * 0.28);
    const bgB = Math.round(0x2a * 0.72 + accentRgb[2] * 0.28);

    fillRoundedRect(rgba, totalW, barH, rx, ry, pillW, pillH, radius, [bgR, bgG, bgB, 0xff]);
    strokeRoundedRect(rgba, totalW, barH, rx, ry, pillW, pillH, radius, 1.2, [
      accentRgb[0],
      accentRgb[1],
      accentRgb[2],
      0xff,
    ]);

    if (displayText.length > 0) {
      drawText(
        rgba,
        totalW,
        barH,
        displayText,
        rx + pillW / 2,
        ry + pillH / 2,
        fontSize,
        [0xf4, 0xf7, 0xfc, 0xff],
        { align: "center", baseline: "middle", weight: "medium" }
      );
    }
  };

  drawPill(0, leftW, beforeLabel, [0xef, 0x6b, 0x73]); // semantic red accent for Before
  drawPill(leftW + dividerW, rightW, afterLabel, [0x58, 0xc9, 0x8a]); // semantic green accent for After

  return { rgba, width: totalW, height: barH };
}

/**
 * Stitches two videos side-by-side with labeled header bars into WebM, MP4, or GIF.
 */
export async function stitchVideosSideBySide(beforePath, afterPath, outputPath, options = {}) {
  const beforeResolved = path.resolve(beforePath);
  const afterResolved = path.resolve(afterPath);
  const outResolved = path.resolve(outputPath);

  await assertNotSymlinkOutput(outResolved);

  const [metaBefore, metaAfter] = await Promise.all([
    inspectVideo(beforeResolved),
    inspectVideo(afterResolved),
  ]);

  const format = inferVideoFormat(outResolved, options.format);
  const beforeLabel = options.beforeLabel || options.before_label || "Before";
  const afterLabel = options.afterLabel || options.after_label || "After";
  const barHeight = ensureEven(options.barHeight || 44, 24);
  const dividerW = 4;

  const computeVideoLayout = (videoH) => {
    const h = ensureEven(videoH, 2);
    const lW = ensureEven((metaBefore.width / metaBefore.height) * h, 2);
    const rW = ensureEven((metaAfter.width / metaAfter.height) * h, 2);
    const tW = ensureEven(lW + dividerW + rW, 2);
    const aDivW = tW - lW - rW;
    const tH = ensureEven(h + barHeight, 2);
    return {
      targetVideoH: h,
      leftW: lW,
      rightW: rW,
      totalW: tW,
      actualDividerW: aDivW,
      totalH: tH,
    };
  };

  let layout = computeVideoLayout(
    options.height || Math.min(metaBefore.height, metaAfter.height)
  );
  if (
    layout.totalW > MAX_STITCH_DIMENSION ||
    layout.totalH > MAX_STITCH_DIMENSION ||
    layout.totalW * layout.totalH > MAX_STITCH_PIXELS
  ) {
    const scaleW = MAX_STITCH_DIMENSION / layout.totalW;
    const scaleH = MAX_STITCH_DIMENSION / layout.totalH;
    const scalePx = Math.sqrt(MAX_STITCH_PIXELS / (layout.totalW * layout.totalH));
    let nextH = Math.max(
      2,
      Math.floor((layout.targetVideoH * Math.min(scaleW, scaleH, scalePx)) / 2) * 2
    );
    layout = computeVideoLayout(nextH);
    while (
      layout.targetVideoH > 2 &&
      (layout.totalW > MAX_STITCH_DIMENSION ||
        layout.totalH > MAX_STITCH_DIMENSION ||
        layout.totalW * layout.totalH > MAX_STITCH_PIXELS)
    ) {
      const adjW = MAX_STITCH_DIMENSION / layout.totalW;
      const adjH = MAX_STITCH_DIMENSION / layout.totalH;
      const adjPx = Math.sqrt(MAX_STITCH_PIXELS / (layout.totalW * layout.totalH));
      const candidateH = Math.max(
        2,
        Math.floor((layout.targetVideoH * Math.min(adjW, adjH, adjPx) * 0.99) / 2) * 2
      );
      nextH = candidateH < layout.targetVideoH ? candidateH : layout.targetVideoH - 2;
      layout = computeVideoLayout(nextH);
    }
  }

  if (
    layout.totalW > MAX_STITCH_DIMENSION ||
    layout.totalH > MAX_STITCH_DIMENSION ||
    layout.totalW * layout.totalH > MAX_STITCH_PIXELS
  ) {
    throw new Error(
      `Stitched comparison video dimensions ${layout.totalW}x${layout.totalH} (${layout.totalW * layout.totalH} px) exceed safety limits (max ${MAX_STITCH_DIMENSION}px per side, ${MAX_STITCH_PIXELS} total pixels).`
    );
  }

  const { targetVideoH, leftW, rightW, totalW, actualDividerW, totalH } = layout;

  const outFps = Math.max(
    1,
    Math.round(options.fps || Math.max(metaBefore.fps || 30, metaAfter.fps || 30))
  );
  const maxDurMs = Math.max(metaBefore.duration_ms || 0, metaAfter.duration_ms || 0);
  const padBeforeSec = Math.max(0, (maxDurMs - (metaBefore.duration_ms || 0)) / 1000);
  const padAfterSec = Math.max(0, (maxDurMs - (metaAfter.duration_ms || 0)) / 1000);

  await fsp.mkdir(path.dirname(outResolved), { recursive: true });

  const tmpDir = await fsp.mkdtemp(path.join(os.tmpdir(), "open-capture-stitch-"));
  const headerRawPath = path.join(tmpDir, "header.rgba");
  const isGif = format === "gif";
  const encodeTarget = isGif ? path.join(tmpDir, "stitched.mp4") : outResolved;

  try {
    const header = renderHeaderBarRgba(
      leftW,
      rightW,
      actualDividerW,
      barHeight,
      beforeLabel,
      afterLabel
    );
    await fsp.writeFile(headerRawPath, Buffer.from(header.rgba.buffer));

    const v0Chain = [
      `[0:v]fps=${outFps}`,
      `scale=${leftW}:${targetVideoH}:flags=lanczos`,
      padBeforeSec > 0.01 ? `tpad=stop_mode=clone:stop_duration=${padBeforeSec.toFixed(3)}` : null,
      `pad=${leftW + actualDividerW}:${targetVideoH}:0:0:color=0x2a2f3d`,
      `setsar=1[left]`,
    ]
      .filter(Boolean)
      .join(",");

    const v1Chain = [
      `[1:v]fps=${outFps}`,
      `scale=${rightW}:${targetVideoH}:flags=lanczos`,
      padAfterSec > 0.01 ? `tpad=stop_mode=clone:stop_duration=${padAfterSec.toFixed(3)}` : null,
      `setsar=1[right]`,
    ]
      .filter(Boolean)
      .join(",");

    const filterComplex = [
      v0Chain,
      v1Chain,
      `[left][right]hstack=inputs=2:shortest=1[stacked]`,
      `[stacked]pad=${totalW}:${totalH}:0:${barHeight}:color=0x111318[padded]`,
      `[padded][2:v]overlay=0:0[outv]`,
    ].join(";");

    const ffmpegPath = getFfmpegPath();
    const args = [
      "-y",
      "-v",
      "error",
      "-protocol_whitelist",
      "file",
      "-i",
      beforeResolved,
      "-protocol_whitelist",
      "file",
      "-i",
      afterResolved,
      "-f",
      "rawvideo",
      "-pix_fmt",
      "rgba",
      "-s",
      `${header.width}x${header.height}`,
      "-protocol_whitelist",
      "file",
      "-i",
      headerRawPath,
      "-filter_complex",
      filterComplex,
      "-map",
      "[outv]",
      "-an",
    ];

    if (isGif) {
      args.push(
        "-c:v",
        "libx264",
        "-crf",
        "12",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        "-f",
        "mp4"
      );
    } else if (format === "mp4") {
      args.push(
        "-c:v",
        "libx264",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        "-f",
        "mp4"
      );
    } else {
      args.push(
        "-c:v",
        "libvpx-vp9",
        "-crf",
        "24",
        "-b:v",
        "0",
        "-row-mt",
        "1",
        "-cpu-used",
        "4",
        "-pix_fmt",
        "yuv420p",
        "-f",
        "webm"
      );
    }

    args.push(encodeTarget);

    await execFileAsync(ffmpegPath, args, { timeout: 180000 });

    if (isGif) {
      await convertVideoToGifTwoPass(encodeTarget, outResolved, {
        fps: Math.min(outFps, 15),
        width: totalW,
      });
    }

    const outMeta = await inspectVideo(outResolved);
    return {
      output: outResolved,
      format,
      before: beforeResolved,
      after: afterResolved,
      before_label: beforeLabel,
      after_label: afterLabel,
      width: outMeta.width,
      height: outMeta.height,
      duration_ms: outMeta.duration_ms,
      fps: outMeta.fps,
      codec: outMeta.codec,
      pixel_format: outMeta.pixel_format,
      bytes: outMeta.bytes,
    };
  } finally {
    await fsp.rm(tmpDir, { recursive: true, force: true }).catch(() => {});
  }
}
