import fsp from "node:fs/promises";
import path from "node:path";
import { validateScreenplaySchema } from "../schema/screenplay.mjs";
import { buildTimeline, storyTimeToSource } from "../schema/timeline.mjs";
import { composeFrame } from "../compositor/overlay.mjs";
import { encodePng, decodePng } from "../compositor/png.mjs";
import {
  inspectVideo,
  extractFrameRgba,
  createVideoFrameReader,
  createVideoEncoder,
  inferVideoFormat,
} from "./ffmpeg.mjs";
import {
  getAdjacentMetadataPath,
  assertSafeSidecarWrite,
  assertNotSymlinkOutput,
} from "./recorder.mjs";
import {
  assertOutputIsNotSource,
  assertOutputWritable,
  partialOutputPath,
  publishOutput,
} from "./output-guard.mjs";

const VALID_BUTTONS = new Set(["left", "middle", "right", "back", "forward"]);
const MAX_CDP_ENCODED_FRAMES = 108_000;

function round2(n) {
  return Math.round(n * 100) / 100;
}

function clamp(v, min, max) {
  return Math.max(min, Math.min(max, v));
}

async function loadScreenplayInput(screenplayPathOrObj) {
  let rawPlan;
  let baseDir;
  let hasExplicitWrapperFormat = false;
  let wrapperExplicitFormat = null;

  if (typeof screenplayPathOrObj === "string") {
    const resolvedPlanPath = path.resolve(screenplayPathOrObj);
    const content = await fsp.readFile(resolvedPlanPath, "utf8");
    try {
      rawPlan = JSON.parse(content);
    } catch (err) {
      throw new Error(`Invalid JSON in screenplay file ${resolvedPlanPath}: ${err.message}`);
    }
    baseDir = path.dirname(resolvedPlanPath);
  } else if (
    screenplayPathOrObj &&
    typeof screenplayPathOrObj === "object" &&
    !Array.isArray(screenplayPathOrObj)
  ) {
    if (
      screenplayPathOrObj.screenplay &&
      typeof screenplayPathOrObj.screenplay === "object" &&
      !Array.isArray(screenplayPathOrObj.screenplay)
    ) {
      rawPlan = screenplayPathOrObj.screenplay;
      if (typeof screenplayPathOrObj.baseDir === "string" && screenplayPathOrObj.baseDir.length > 0) {
        baseDir = path.resolve(screenplayPathOrObj.baseDir);
      } else if (
        typeof screenplayPathOrObj.screenplayPath === "string" &&
        screenplayPathOrObj.screenplayPath.length > 0
      ) {
        baseDir = path.dirname(path.resolve(screenplayPathOrObj.screenplayPath));
      } else {
        baseDir = process.cwd();
      }
      if (Object.prototype.hasOwnProperty.call(screenplayPathOrObj, "explicitRenderFormat")) {
        hasExplicitWrapperFormat = true;
        wrapperExplicitFormat = screenplayPathOrObj.explicitRenderFormat || null;
      }
    } else {
      rawPlan = screenplayPathOrObj;
      baseDir = process.cwd();
    }
  } else {
    throw new Error("Screenplay must be a file path string or a screenplay object.");
  }

  const schemaRes = validateScreenplaySchema(rawPlan);
  if (!schemaRes.valid) {
    const details = schemaRes.errors.map((e) => `${e.path}: ${e.message}`).join("; ");
    throw new Error(`Screenplay schema validation failed: ${details}`);
  }

  const normalized = schemaRes.normalized;
  // Always normalized: the overwrite check and every ffmpeg call must mean the same file.
  const recordingPath = path.resolve(baseDir, normalized.recording.path);

  return {
    normalized,
    recordingPath,
    explicitRenderFormat: hasExplicitWrapperFormat
      ? wrapperExplicitFormat
      : rawPlan?.render?.format || null,
  };
}

function resolveRenderOutputFormat(resolvedOutput, optionsFormat, explicitRenderFormat) {
  if (optionsFormat !== undefined && optionsFormat !== null && optionsFormat !== "") {
    return inferVideoFormat(resolvedOutput, optionsFormat);
  }

  const ext = path.extname(resolvedOutput || "").toLowerCase();
  let extFormat = null;
  if (ext === ".webm") extFormat = "webm";
  else if (ext === ".mp4" || ext === ".m4v") extFormat = "mp4";
  else if (ext === ".gif") extFormat = "gif";

  const normalizedExplicit = explicitRenderFormat
    ? inferVideoFormat(resolvedOutput, explicitRenderFormat)
    : null;

  if (extFormat !== null) {
    if (normalizedExplicit !== null && normalizedExplicit !== extFormat) {
      throw new Error(
        `Output extension "${ext}" conflicts with screenplay render.format "${explicitRenderFormat}". Pass --format (or MCP format) to override, or omit render.format.`
      );
    }
    return extFormat;
  }

  return normalizedExplicit || "webm";
}

function resolveSegmentMinSourceMs(timeline, sourceState) {
  const seg =
    sourceState && Number.isInteger(sourceState.clipIndex)
      ? timeline?.segments?.[sourceState.clipIndex]
      : null;
  if (seg && typeof seg.sourceStartMs === "number" && Number.isFinite(seg.sourceStartMs)) {
    return Math.max(0, seg.sourceStartMs);
  }
  return 0;
}

/**
 * Renders a validated Screenplay v1 into WebM (VP9), MP4 (H.264), or 2-pass GIF,
 * prepending frame 0 cover (`edit.cover.at_ms`) and optional contiguous audio track.
 */
export async function renderScreenplay(screenplayPathOrObj, outputPath, options = {}) {
  if (!outputPath || typeof outputPath !== "string") {
    throw new Error("renderScreenplay requires an outputPath.");
  }

  const resolvedOutput = path.resolve(outputPath);
  await assertNotSymlinkOutput(resolvedOutput);

  const { normalized, recordingPath, explicitRenderFormat } = await loadScreenplayInput(
    screenplayPathOrObj
  );
  // Rendering over the recording destroys it, usually before it has been read.
  await assertOutputIsNotSource(recordingPath, resolvedOutput);
  await assertOutputWritable(resolvedOutput);
  const videoMeta = await inspectVideo(recordingPath);
  const timeline = buildTimeline(normalized, videoMeta);

  const format = resolveRenderOutputFormat(resolvedOutput, options.format, explicitRenderFormat);

  const { width: dstW, height: dstH } = timeline.outputDimensions;
  const { width: srcW, height: srcH, fps: srcFps, duration_ms: srcDurationMs } = videoMeta;
  const fps = timeline.fps;
  const storyFrames = timeline.storyFrames;

  // Frame 0: compose cover frame at edit.cover.at_ms
  const coverStoryMs = timeline.coverAtMs;
  const coverSourceState = storyTimeToSource(timeline, coverStoryMs);
  if (!coverSourceState) {
    throw new Error(`Cover timestamp ${coverStoryMs}ms could not be mapped to source video.`);
  }
  const coverMinSourceMs = resolveSegmentMinSourceMs(timeline, coverSourceState);
  const coverSrcRgba = await extractFrameRgba(
    recordingPath,
    coverSourceState.source_ms,
    srcW,
    srcH,
    { minSourceMs: coverMinSourceMs }
  );
  const coverRgba = composeFrame({
    srcRgba: coverSrcRgba,
    srcW,
    srcH,
    dstW,
    dstH,
    storyMs: coverStoryMs,
    storyDurationMs: timeline.storyDurationMs,
    sourceState: coverSourceState,
    screenplay: timeline.screenplay,
    timeline,
  });

  // Audio config when edit.audio is specified (timeline already enforced speed===1 & contiguity)
  let audioConfig = null;
  if (timeline.audio && format !== "gif") {
    const coverDelayMs = Math.round(1000 / fps);
    const totalDurationMs = Math.round((timeline.totalFrames * 1000) / fps);
    audioConfig = {
      sourcePath: recordingPath,
      sourceTrack: timeline.audio.source_track,
      startMs: timeline.audio.start_ms,
      endMs: timeline.audio.end_ms,
      coverDelayMs,
      totalDurationMs,
    };
  }

  // Encode beside the output and move the result into place once it is whole. A render that
  // fails leaves any file already at the output path as it was.
  const partialOutput = partialOutputPath(resolvedOutput, format);
  let published = false;
  try {
    const encoder = createVideoEncoder(partialOutput, {
      width: dstW,
      height: dstH,
      fps,
      format,
      audio: audioConfig,
    });

    let reader;
    try {
      reader = createVideoFrameReader(recordingPath, {
        width: srcW,
        height: srcH,
        fps: srcFps || 30,
        durationMs: srcDurationMs,
      });

      // Write frame 0 cover
      await encoder.writeFrame(coverRgba);

      // Stream every story frame 0 .. storyFrames - 1
      for (let frameIdx = 0; frameIdx < storyFrames; frameIdx++) {
        if (frameIdx % 8 === 0) {
          await new Promise((r) => setImmediate(r));
        }
        const storyMs = Math.min(timeline.storyDurationMs, (frameIdx * 1000) / fps);
        const sourceState = storyTimeToSource(timeline, storyMs);
        if (!sourceState) {
          throw new Error(`Story timestamp ${storyMs}ms fell outside timeline segments.`);
        }
        const segMinSourceMs = resolveSegmentMinSourceMs(timeline, sourceState);
        const srcRgba = await reader.getFrameAt(sourceState.source_ms, {
          minSourceMs: segMinSourceMs,
        });
        const outRgba = composeFrame({
          srcRgba,
          srcW,
          srcH,
          dstW,
          dstH,
          storyMs,
          storyDurationMs: timeline.storyDurationMs,
          sourceState,
          screenplay: timeline.screenplay,
          timeline,
        });
        await encoder.writeFrame(outRgba);
      }

      await encoder.finish();
    } catch (err) {
      await encoder.abort();
      throw err;
    } finally {
      await reader?.close();
    }

    // Post-render verification via ffprobe
    const outMeta = await inspectVideo(partialOutput).catch((err) => {
      const detail = err.message.replaceAll(partialOutput, () => resolvedOutput);
      throw new Error(`Post-render verification failed for ${resolvedOutput}: ${detail}`, { cause: err });
    });
    if (outMeta.bytes <= 0) {
      throw new Error(`Post-render verification failed: output file is empty (${resolvedOutput}).`);
    }
    if (outMeta.width !== dstW || outMeta.height !== dstH) {
      throw new Error(
        `Post-render verification failed: expected ${dstW}x${dstH}, got ${outMeta.width}x${outMeta.height}.`
      );
    }
    if (outMeta.duration_ms <= 0) {
      throw new Error(`Post-render verification failed: output duration is ${outMeta.duration_ms}ms.`);
    }
    if (format === "webm") {
      if (!String(outMeta.codec).toLowerCase().includes("vp9")) {
        throw new Error(`Post-render verification failed: expected vp9 codec, got ${outMeta.codec}.`);
      }
      if (outMeta.pixel_format !== "yuv420p") {
        throw new Error(
          `Post-render verification failed: expected yuv420p pixel format, got ${outMeta.pixel_format}.`
        );
      }
    } else if (format === "mp4") {
      if (!String(outMeta.codec).toLowerCase().includes("h264")) {
        throw new Error(`Post-render verification failed: expected h264 codec, got ${outMeta.codec}.`);
      }
      if (outMeta.pixel_format !== "yuv420p") {
        throw new Error(
          `Post-render verification failed: expected yuv420p pixel format, got ${outMeta.pixel_format}.`
        );
      }
    }
    if (audioConfig && outMeta.audio_streams < 1) {
      throw new Error("Post-render verification failed: expected audio stream in output video.");
    }

    // The output path may have changed while encoding: check again before anything is replaced.
    await assertNotSymlinkOutput(resolvedOutput);
    await assertOutputIsNotSource(recordingPath, resolvedOutput);
    await assertOutputWritable(resolvedOutput);
    await publishOutput(partialOutput, resolvedOutput);
    published = true;

    return {
      output: resolvedOutput,
      source: recordingPath,
      format,
      dimensions: [outMeta.width, outMeta.height],
      width: outMeta.width,
      height: outMeta.height,
      fps,
      duration_ms: outMeta.duration_ms,
      bytes: outMeta.bytes,
      codec: outMeta.codec,
      pixel_format: outMeta.pixel_format,
      audio_streams: outMeta.audio_streams,
      cover_at_ms: timeline.coverAtMs,
      frame_count: timeline.totalFrames,
    };
  } finally {
    if (!published) {
      await fsp.rm(partialOutput, { force: true }).catch(() => {});
    }
  }
}

/**
 * Composes a single story frame at `atMs` and writes a PNG to `outputPngPath`.
 */
export async function renderPreviewFrame(screenplayPathOrObj, atMs, outputPngPath) {
  if (!outputPngPath || typeof outputPngPath !== "string") {
    throw new Error("renderPreviewFrame requires outputPngPath.");
  }
  const resolvedOut = path.resolve(outputPngPath);
  await assertNotSymlinkOutput(resolvedOut);

  const numericAtMs = Number(atMs);
  if (!Number.isFinite(numericAtMs) || numericAtMs < 0) {
    throw new Error(`renderPreviewFrame requires a non-negative finite atMs (got ${atMs}).`);
  }

  const { normalized, recordingPath } = await loadScreenplayInput(screenplayPathOrObj);
  const videoMeta = await inspectVideo(recordingPath);
  const timeline = buildTimeline(normalized, videoMeta);

  if (numericAtMs > timeline.storyDurationMs + 1e-6) {
    throw new Error(
      `Requested preview timestamp ${numericAtMs}ms exceeds story duration (${timeline.storyDurationMs}ms).`
    );
  }
  const clampedAtMs = Math.min(numericAtMs, timeline.storyDurationMs);

  const sourceState = storyTimeToSource(timeline, clampedAtMs);
  if (!sourceState) {
    throw new Error(`Unable to map story timestamp ${clampedAtMs}ms to source recording.`);
  }

  const { width: srcW, height: srcH } = videoMeta;
  const { width: dstW, height: dstH } = timeline.outputDimensions;
  const minSourceMs = resolveSegmentMinSourceMs(timeline, sourceState);

  const srcRgba = await extractFrameRgba(recordingPath, sourceState.source_ms, srcW, srcH, {
    minSourceMs,
  });
  const outRgba = composeFrame({
    srcRgba,
    srcW,
    srcH,
    dstW,
    dstH,
    storyMs: clampedAtMs,
    storyDurationMs: timeline.storyDurationMs,
    sourceState,
    screenplay: timeline.screenplay,
    timeline,
  });

  const pngBuffer = encodePng(outRgba, dstW, dstH);
  await fsp.mkdir(path.dirname(resolvedOut), { recursive: true });
  await fsp.writeFile(resolvedOut, pngBuffer);

  return {
    output: resolvedOut,
    at_ms: clampedAtMs,
    source_ms: sourceState.source_ms,
    width: dstW,
    height: dstH,
    bytes: pngBuffer.length,
  };
}

function normalizeRgbaToDimensions(decoded, targetW, targetH) {
  if (decoded.width === targetW && decoded.height === targetH) {
    return decoded.rgba;
  }
  const out = new Uint8Array(targetW * targetH * 4);
  const srcW = decoded.width;
  const srcH = decoded.height;
  const src = decoded.rgba;

  for (let y = 0; y < targetH; y++) {
    const sy = Math.min(y, srcH - 1);
    for (let x = 0; x < targetW; x++) {
      const sx = Math.min(x, srcW - 1);
      const si = (sy * srcW + sx) * 4;
      const di = (y * targetW + x) * 4;
      out[di] = src[si];
      out[di + 1] = src[si + 1];
      out[di + 2] = src[si + 2];
      out[di + 3] = src[si + 3];
    }
  }
  return out;
}

function normalizeCdpEvents(
  rawEvents,
  manifestGeometry,
  firstFrameEpochSeconds,
  maxDurationMs,
  videoW,
  videoH,
  frameMetrics = []
) {
  const sorted = [...(rawEvents || [])]
    .filter((ev) => ev && typeof ev === "object" && typeof ev.type === "string")
    .sort((a, b) => (Number(a.epochSeconds) || 0) - (Number(b.epochSeconds) || 0));

  const findActiveFrameMetric = (evEpoch) => {
    if (!Array.isArray(frameMetrics) || frameMetrics.length === 0) return null;
    if (typeof evEpoch !== "number" || !Number.isFinite(evEpoch)) return frameMetrics[0];
    let chosen = frameMetrics[0];
    for (let i = 1; i < frameMetrics.length; i++) {
      if (frameMetrics[i].epochSeconds <= evEpoch) {
        chosen = frameMetrics[i];
      } else {
        break;
      }
    }
    return chosen;
  };

  const scalePoint = (x, y, geom, evEpoch) => {
    const fm = findActiveFrameMetric(evEpoch);
    const rawW = fm && fm.rawWidth > 0 ? fm.rawWidth : videoW;
    const rawH = fm && fm.rawHeight > 0 ? fm.rawHeight : videoH;
    const g = geom || manifestGeometry || null;
    let sx = 1;
    let sy = 1;
    if (fm && fm.deviceWidth > 0 && fm.deviceHeight > 0) {
      sx = rawW / fm.deviceWidth;
      sy = rawH / fm.deviceHeight;
    } else if (g && Number(g.viewportWidth) > 0 && Number(g.viewportHeight) > 0) {
      sx = rawW / Number(g.viewportWidth);
      sy = rawH / Number(g.viewportHeight);
    } else if (g && Number(g.devicePixelRatio) > 0) {
      sx = Number(g.devicePixelRatio);
      sy = Number(g.devicePixelRatio);
    }
    return {
      x: round2(clamp((Number(x) || 0) * sx, 0, videoW)),
      y: round2(clamp((Number(y) || 0) * sy, 0, videoH)),
    };
  };

  const toSourceMs = (ev) => {
    if (typeof ev.epochSeconds === "number" && Number.isFinite(ev.epochSeconds)) {
      return clamp(Math.round((ev.epochSeconds - firstFrameEpochSeconds) * 1000), 0, maxDurationMs);
    }
    if (typeof ev.source_ms === "number" && Number.isFinite(ev.source_ms)) {
      return clamp(Math.round(ev.source_ms), 0, maxDurationMs);
    }
    return 0;
  };

  const normalizeButton = (btn) => {
    const b = String(btn || "left").toLowerCase();
    return VALID_BUTTONS.has(b) ? b : "left";
  };

  const out = [];
  let activePointerDown = null;
  let bufferedMoves = [];
  let lastDragEnd = null;
  let lastMoveMs = -Infinity;
  let lastMovePos = null;

  const emitMove = (moveMs, pos) => {
    // Coalesce ultra-dense sub-16ms jitter moves
    if (
      lastMovePos &&
      moveMs - lastMoveMs < 16 &&
      Math.hypot(pos.x - lastMovePos.x, pos.y - lastMovePos.y) < 3
    ) {
      return;
    }
    out.push({
      type: "move",
      source_ms: moveMs,
      position: pos,
    });
    lastMoveMs = moveMs;
    lastMovePos = pos;
  };

  const flushBufferedMoves = () => {
    for (const m of bufferedMoves) {
      emitMove(m.source_ms, m.position);
    }
    bufferedMoves = [];
  };

  for (const ev of sorted) {
    const source_ms = toSourceMs(ev);
    const type = ev.type;

    if (type === "pointerdown") {
      if (activePointerDown !== null) {
        flushBufferedMoves();
      }
      const downPt =
        ev.position && typeof ev.position === "object"
          ? scalePoint(ev.position.x, ev.position.y, ev.geometry, ev.epochSeconds)
          : scalePoint(ev.x, ev.y, ev.geometry, ev.epochSeconds);
      activePointerDown = {
        source_ms,
        position: downPt,
        button: normalizeButton(ev.button),
      };
      bufferedMoves = [];
      continue;
    }

    if (type === "pointerup") {
      if (activePointerDown !== null) {
        const upPt =
          ev.position && typeof ev.position === "object"
            ? scalePoint(ev.position.x, ev.position.y, ev.geometry, ev.epochSeconds)
            : scalePoint(ev.x, ev.y, ev.geometry, ev.epochSeconds);
        const dist = Math.hypot(
          upPt.x - activePointerDown.position.x,
          upPt.y - activePointerDown.position.y
        );
        if (dist >= 6) {
          out.push({
            type: "drag",
            source_ms: activePointerDown.source_ms,
            button: activePointerDown.button,
            from: activePointerDown.position,
            to: upPt,
          });
          bufferedMoves = [];
          lastDragEnd = { source_ms, x: upPt.x, y: upPt.y };
          lastMoveMs = source_ms;
          lastMovePos = upPt;
        } else {
          flushBufferedMoves();
        }
        activePointerDown = null;
      }
      continue;
    }

    if (type === "pointermove" || type === "move") {
      const pos =
        ev.position && typeof ev.position === "object"
          ? scalePoint(ev.position.x, ev.position.y, ev.geometry, ev.epochSeconds)
          : scalePoint(ev.x, ev.y, ev.geometry, ev.epochSeconds);
      if (activePointerDown !== null) {
        bufferedMoves.push({ source_ms, position: pos });
      } else {
        emitMove(source_ms, pos);
      }
      continue;
    }

    if (type === "click") {
      const pos =
        ev.position && typeof ev.position === "object"
          ? scalePoint(ev.position.x, ev.position.y, ev.geometry, ev.epochSeconds)
          : scalePoint(ev.x, ev.y, ev.geometry, ev.epochSeconds);
      if (
        lastDragEnd !== null &&
        Math.abs(source_ms - lastDragEnd.source_ms) <= 80 &&
        Math.hypot(pos.x - lastDragEnd.x, pos.y - lastDragEnd.y) <= 6
      ) {
        continue;
      }
      out.push({
        type: "click",
        source_ms,
        position: pos,
        button: normalizeButton(ev.button),
      });
      continue;
    }

    if (type === "dblclick" || type === "double_click") {
      const pos =
        ev.position && typeof ev.position === "object"
          ? scalePoint(ev.position.x, ev.position.y, ev.geometry, ev.epochSeconds)
          : scalePoint(ev.x, ev.y, ev.geometry, ev.epochSeconds);
      let removedClicks = 0;
      for (let idx = out.length - 1; idx >= 0 && removedClicks < 2; idx--) {
        const prev = out[idx];
        if (source_ms - prev.source_ms > 400) break;
        if (prev.type === "click") {
          if (Math.hypot(prev.position.x - pos.x, prev.position.y - pos.y) <= 8) {
            out.splice(idx, 1);
            removedClicks += 1;
          } else {
            break;
          }
        } else if (prev.type !== "move") {
          break;
        }
      }
      out.push({
        type: "double_click",
        source_ms,
        position: pos,
        button: normalizeButton(ev.button),
      });
      continue;
    }

    if (type === "wheel" || type === "scroll") {
      const pos =
        ev.position && typeof ev.position === "object"
          ? scalePoint(ev.position.x, ev.position.y, ev.geometry, ev.epochSeconds)
          : scalePoint(ev.x, ev.y, ev.geometry, ev.epochSeconds);
      out.push({
        type: "scroll",
        source_ms,
        position: pos,
      });
      continue;
    }

    if (type === "drag" && ev.from && ev.to) {
      out.push({
        type: "drag",
        source_ms,
        from: scalePoint(ev.from.x, ev.from.y, ev.geometry, ev.epochSeconds),
        to: scalePoint(ev.to.x, ev.to.y, ev.geometry, ev.epochSeconds),
        button: normalizeButton(ev.button),
      });
      continue;
    }

    if (type === "shortcut" && typeof ev.key === "string" && ev.key.length > 0) {
      out.push({
        type: "shortcut",
        source_ms,
        key: ev.key,
        modifiers: Array.isArray(ev.modifiers) ? ev.modifiers.map(String) : [],
      });
      continue;
    }

    if (type === "typing" && ev.display && typeof ev.display === "object") {
      const mode = ev.display.mode;
      if (mode === "protected") {
        out.push({ type: "typing", source_ms, display: { mode: "protected" } });
      } else if (mode === "count" && Number.isInteger(ev.display.characters) && ev.display.characters >= 1) {
        out.push({
          type: "typing",
          source_ms,
          display: { mode: "count", characters: ev.display.characters },
        });
      } else if (mode === "text" && typeof ev.display.text === "string" && ev.display.text.length > 0) {
        out.push({
          type: "typing",
          source_ms,
          display: { mode: "text", text: ev.display.text },
        });
      }
    }
  }

  if (activePointerDown !== null) {
    flushBufferedMoves();
  }

  out.sort((a, b) => a.source_ms - b.source_ms);
  return out;
}

/**
 * Encodes a Playwright CDP capture directory (`manifest.json` + PNG frames)
 * into a constant-fps VP9 WebM video, holding frames across idle intervals,
 * and writes adjacent `<output>.json` with normalized screenplay-ready `recording` metadata.
 */
export async function encodeCdpCapture(manifestPath, outputWebmPath, options = { fps: 30 }) {
  if (!manifestPath || typeof manifestPath !== "string") {
    throw new Error("encodeCdpCapture requires manifestPath.");
  }
  if (!outputWebmPath || typeof outputWebmPath !== "string") {
    throw new Error("encodeCdpCapture requires outputWebmPath.");
  }

  const rawFps = options?.fps === undefined ? 30 : Number(options.fps);
  if (!Number.isFinite(rawFps) || rawFps < 1 || rawFps > 120) {
    throw new Error(
      `encodeCdpCapture requires a finite fps between 1 and 120 (got ${String(options?.fps)}).`
    );
  }
  const fps = Math.round(rawFps);

  const resolvedManifest = path.resolve(manifestPath);
  const manifestDir = path.dirname(resolvedManifest);
  const realManifestDir = await fsp.realpath(manifestDir);
  const realManifestPrefix = realManifestDir.endsWith(path.sep)
    ? realManifestDir
    : realManifestDir + path.sep;

  const manifestText = await fsp.readFile(resolvedManifest, "utf8");
  let manifest;
  try {
    manifest = JSON.parse(manifestText);
  } catch (err) {
    throw new Error(`Invalid JSON in CDP manifest ${resolvedManifest}: ${err.message}`);
  }

  const rawFrames = Array.isArray(manifest.frames) ? manifest.frames : [];
  if (rawFrames.length === 0) {
    throw new Error(`CDP manifest ${resolvedManifest} contains no frames.`);
  }

  const frames = [...rawFrames].sort(
    (a, b) => (Number(a.epochSeconds) || 0) - (Number(b.epochSeconds) || 0)
  );

  const resolvedFramePaths = [];
  for (let i = 0; i < frames.length; i++) {
    const rawFile = frames[i]?.file;
    if (typeof rawFile !== "string" || rawFile.trim().length === 0 || path.isAbsolute(rawFile)) {
      throw new Error("Frame path must be relative to manifest directory");
    }
    const rawExt = path.extname(rawFile).toLowerCase();
    if (rawExt === ".jpg" || rawExt === ".jpeg") {
      throw new Error("CDP frame format must be PNG");
    }
    const candidate = path.resolve(realManifestDir, rawFile);
    if (!candidate.startsWith(realManifestPrefix)) {
      throw new Error(`Frame path escapes manifest directory: ${rawFile}`);
    }
    let realFrame;
    try {
      realFrame = await fsp.realpath(candidate);
    } catch (err) {
      throw new Error(`CDP frame file not found (${rawFile}): ${err.message}`);
    }
    if (!realFrame.startsWith(realManifestPrefix)) {
      throw new Error(`Frame path escapes manifest directory via symlink: ${rawFile}`);
    }
    const realExt = path.extname(realFrame).toLowerCase();
    if (realExt === ".jpg" || realExt === ".jpeg") {
      throw new Error("CDP frame format must be PNG");
    }
    resolvedFramePaths.push(realFrame);
  }

  const firstFrameEpochSeconds =
    typeof manifest.firstFrameEpochSeconds === "number" &&
    Number.isFinite(manifest.firstFrameEpochSeconds)
      ? manifest.firstFrameEpochSeconds
      : Number(frames[0].epochSeconds) || 0;

  const lastFrameEpoch = Number(frames[frames.length - 1].epochSeconds) || firstFrameEpochSeconds;
  const stopEpochSeconds =
    typeof manifest.stopEpochSeconds === "number" &&
    Number.isFinite(manifest.stopEpochSeconds) &&
    manifest.stopEpochSeconds > lastFrameEpoch
      ? manifest.stopEpochSeconds
      : lastFrameEpoch + 1 / fps;

  const estimatedTotalFrames = Math.max(
    frames.length,
    Math.round(Math.max(0, stopEpochSeconds - firstFrameEpochSeconds) * fps)
  );
  if (estimatedTotalFrames > MAX_CDP_ENCODED_FRAMES) {
    throw new Error(
      `CDP capture exceeds maximum encoded frame limit (${estimatedTotalFrames} > ${MAX_CDP_ENCODED_FRAMES}).`
    );
  }

  const resolvedOutput = path.resolve(outputWebmPath);
  const metadataPath = getAdjacentMetadataPath(resolvedOutput);
  await assertSafeSidecarWrite(metadataPath, resolvedOutput, {
    allowSourceManifestPath: resolvedManifest,
  });

  // Decode first frame to determine video dimensions (rounded up to even for yuv420p)
  const firstDecoded = decodePng(await fsp.readFile(resolvedFramePaths[0]));
  const videoW = firstDecoded.width % 2 === 0 ? firstDecoded.width : firstDecoded.width + 1;
  const videoH = firstDecoded.height % 2 === 0 ? firstDecoded.height : firstDecoded.height + 1;

  const format = inferVideoFormat(resolvedOutput, options?.format || "webm");

  const encoder = createVideoEncoder(resolvedOutput, {
    width: videoW,
    height: videoH,
    fps,
    format,
  });

  let emittedFrames = 0;
  const frameMetrics = [];
  try {
    for (let i = 0; i < frames.length; i++) {
      const decoded =
        i === 0 ? firstDecoded : decodePng(await fsp.readFile(resolvedFramePaths[i]));
      frameMetrics.push({
        epochSeconds: Number(frames[i].epochSeconds) || firstFrameEpochSeconds,
        rawWidth: decoded.width,
        rawHeight: decoded.height,
        deviceWidth: Number(frames[i].metadata?.deviceWidth) || 0,
        deviceHeight: Number(frames[i].metadata?.deviceHeight) || 0,
        pageScaleFactor: Number(frames[i].metadata?.pageScaleFactor) || 0,
      });
      const rgba = normalizeRgbaToDimensions(decoded, videoW, videoH);

      const nextEpoch =
        i + 1 < frames.length
          ? Number(frames[i + 1].epochSeconds) || firstFrameEpochSeconds
          : stopEpochSeconds;
      const endRelSec = Math.max(0, nextEpoch - firstFrameEpochSeconds);
      let targetFrameCount = Math.round(endRelSec * fps);

      // Guarantee at least 1 frame at the very beginning and end
      if (i === 0 && targetFrameCount < 1) {
        targetFrameCount = 1;
      }
      if (i === frames.length - 1 && targetFrameCount <= emittedFrames) {
        targetFrameCount = emittedFrames + 1;
      }

      const holdCount = Math.max(0, targetFrameCount - emittedFrames);
      if (emittedFrames + holdCount > MAX_CDP_ENCODED_FRAMES) {
        throw new Error(
          `CDP capture exceeds maximum encoded frame limit (${emittedFrames + holdCount} > ${MAX_CDP_ENCODED_FRAMES}).`
        );
      }
      for (let h = 0; h < holdCount; h++) {
        await encoder.writeFrame(rgba);
        emittedFrames += 1;
      }
    }

    await encoder.finish();
  } catch (err) {
    await encoder.abort();
    await fsp.rm(resolvedOutput, { force: true }).catch(() => {});
    throw err;
  }

  const outMeta = await inspectVideo(resolvedOutput);
  const normalizedDurationMs =
    outMeta.duration_ms > 0
      ? outMeta.duration_ms
      : Math.round((emittedFrames * 1000) / fps);
  const normalizedEvents = normalizeCdpEvents(
    manifest.events,
    manifest.geometry,
    firstFrameEpochSeconds,
    normalizedDurationMs,
    outMeta.width,
    outMeta.height,
    frameMetrics
  );

  const detectedPlatform =
    manifest.platform === "macos" ||
    manifest.platform === "windows" ||
    manifest.platform === "linux"
      ? manifest.platform
      : process.platform === "darwin"
        ? "macos"
        : process.platform === "win32"
          ? "windows"
          : "linux";

  const recordingSection = {
    path: path.basename(resolvedOutput),
    platform: detectedPlatform,
    dimensions: {
      width: outMeta.width,
      height: outMeta.height,
    },
    events: normalizedEvents,
  };

  await assertSafeSidecarWrite(metadataPath, resolvedOutput, {
    allowSourceManifestPath: resolvedManifest,
  });
  const metadataPayload = {
    recording: recordingSection,
    capture: {
      source_manifest: resolvedManifest,
      input_frames: frames.length,
      encoded_frames: emittedFrames,
      fps,
      duration_ms: outMeta.duration_ms,
      codec: outMeta.codec,
      pixel_format: outMeta.pixel_format,
      bytes: outMeta.bytes,
      task: manifest.task || "",
      outcome: manifest.outcome || "ok",
    },
  };

  await fsp.writeFile(metadataPath, JSON.stringify(metadataPayload, null, 2) + "\n", "utf8");

  return {
    output: resolvedOutput,
    metadata_path: metadataPath,
    width: outMeta.width,
    height: outMeta.height,
    fps,
    duration_ms: outMeta.duration_ms,
    bytes: outMeta.bytes,
    codec: outMeta.codec,
    pixel_format: outMeta.pixel_format,
    input_frames: frames.length,
    encoded_frames: emittedFrames,
    event_count: normalizedEvents.length,
    recording: recordingSection,
  };
}
