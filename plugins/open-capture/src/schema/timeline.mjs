/**
 * Screenplay timeline validator and dual-domain time mapper (source_ms <-> story_ms).
 */

import { validateScreenplaySchema } from "./screenplay.mjs";

export class TimelineValidationError extends Error {
  /**
   * @param {Array<{ path: string, message: string }>} errors
   */
  constructor(errors) {
    const summary = errors.map((e) => `${e.path}: ${e.message}`).join("; ");
    super(`Screenplay timeline validation failed: ${summary}`);
    this.name = "TimelineValidationError";
    this.errors = errors;
  }
}

const TIME_EPSILON_MS = 1e-6;
const MAX_RENDER_PIXELS = 33_177_600; // 8K (7680x4320) pixel budget
const MAX_STORY_FRAMES = 108_000; // 1 hour at 30fps

function isFinitePositive(val) {
  return typeof val === "number" && Number.isFinite(val) && val > 0;
}

function snapNearInteger(val) {
  const rounded = Math.round(val);
  return Math.abs(val - rounded) <= TIME_EPSILON_MS ? rounded : val;
}

function isPointInBounds(point, width, height) {
  return point.x >= 0 && point.y >= 0 && point.x <= width && point.y <= height;
}

function isRectInBounds(rect, width, height) {
  return (
    rect.x >= 0 &&
    rect.y >= 0 &&
    rect.width > 0 &&
    rect.height > 0 &&
    rect.x + rect.width <= width &&
    rect.y + rect.height <= height
  );
}

/**
 * Validate video metadata object.
 * @param {object} videoMeta
 * @param {Array<{ path: string, message: string }>} errors
 */
function normalizeVideoMeta(videoMeta, errors) {
  if (!videoMeta || typeof videoMeta !== "object" || Array.isArray(videoMeta)) {
    errors.push({ path: "/videoMeta", message: "Video metadata object is required." });
    return null;
  }

  const width = videoMeta.width;
  const height = videoMeta.height;
  const duration_ms = videoMeta.duration_ms;
  const fps = videoMeta.fps;
  const audio_streams = videoMeta.audio_streams ?? 0;

  if (!Number.isInteger(width) || width < 1) {
    errors.push({ path: "/videoMeta/width", message: "Must be a positive integer." });
  }
  if (!Number.isInteger(height) || height < 1) {
    errors.push({ path: "/videoMeta/height", message: "Must be a positive integer." });
  }
  if (!isFinitePositive(duration_ms)) {
    errors.push({ path: "/videoMeta/duration_ms", message: "Must be a positive finite number." });
  }
  if (!isFinitePositive(fps)) {
    errors.push({ path: "/videoMeta/fps", message: "Must be a positive finite number." });
  }
  if (!Number.isInteger(audio_streams) || audio_streams < 0) {
    errors.push({ path: "/videoMeta/audio_streams", message: "Must be an integer >= 0." });
  }

  return { width, height, duration_ms, fps, audio_streams };
}

/**
 * Validate a screenplay against video metadata and construct the timeline without throwing.
 * @param {object} screenplay
 * @param {{ width: number, height: number, duration_ms: number, fps: number, audio_streams?: number }} videoMeta
 * @returns {{ valid: boolean, errors: Array<{ path: string, message: string }>, normalized: object | null, timeline: object | null }}
 */
export function validateTimeline(screenplay, videoMeta) {
  const schemaResult = validateScreenplaySchema(screenplay);
  if (!schemaResult.valid) {
    return {
      valid: false,
      errors: schemaResult.errors,
      normalized: null,
      timeline: null,
    };
  }

  const normalized = schemaResult.normalized;
  const errors = [];
  const meta = normalizeVideoMeta(videoMeta, errors);
  if (errors.length > 0 || !meta) {
    return { valid: false, errors, normalized, timeline: null };
  }

  const { recording, edit, render } = normalized;

  // 1. Optional recording.dimensions assertion against actual video dimensions
  if (recording.dimensions !== null) {
    if (recording.dimensions.width !== meta.width) {
      errors.push({
        path: "/recording/dimensions/width",
        message: `Declared width (${recording.dimensions.width}) does not match video width (${meta.width}).`,
      });
    }
    if (recording.dimensions.height !== meta.height) {
      errors.push({
        path: "/recording/dimensions/height",
        message: `Declared height (${recording.dimensions.height}) does not match video height (${meta.height}).`,
      });
    }
  }

  // 2. Clips: ordered forward, non-overlapping, within duration_ms, positive finite speed
  const segments = [];
  let cursorStoryMs = 0;
  for (let i = 0; i < edit.clips.length; i++) {
    const clip = edit.clips[i];
    const cp = `/edit/clips/${i}`;

    if (clip.end_ms <= clip.start_ms) {
      errors.push({ path: `${cp}/end_ms`, message: "Clip end_ms must be greater than start_ms." });
    }
    if (clip.start_ms > meta.duration_ms) {
      errors.push({
        path: `${cp}/start_ms`,
        message: `Clip start_ms (${clip.start_ms}) exceeds video duration (${meta.duration_ms}).`,
      });
    }
    if (clip.end_ms > meta.duration_ms) {
      errors.push({
        path: `${cp}/end_ms`,
        message: `Clip end_ms (${clip.end_ms}) exceeds video duration (${meta.duration_ms}).`,
      });
    }
    if (i > 0 && clip.start_ms < edit.clips[i - 1].end_ms) {
      errors.push({
        path: `${cp}/start_ms`,
        message: `Clip start_ms (${clip.start_ms}) overlaps or precedes previous clip end_ms (${edit.clips[i - 1].end_ms}).`,
      });
    }
    if (!isFinitePositive(clip.speed)) {
      errors.push({ path: `${cp}/speed`, message: "Clip speed must be positive and finite." });
    }

    const sourceDurationMs = Math.max(0, clip.end_ms - clip.start_ms);
    const clipStoryDuration = isFinitePositive(clip.speed) ? sourceDurationMs / clip.speed : 0;
    const storyStartMs = cursorStoryMs;
    const storyEndMs = snapNearInteger(storyStartMs + clipStoryDuration);
    const segStoryDurationMs = storyEndMs - storyStartMs;

    segments.push({
      clipIndex: i,
      sourceStartMs: clip.start_ms,
      sourceEndMs: clip.end_ms,
      storyStartMs,
      storyEndMs,
      speed: clip.speed,
      sourceDurationMs,
      storyDurationMs: segStoryDurationMs,
      ffPrefixSourceMs: 0,
      ffSpanSourceMs: 0,
    });

    cursorStoryMs = storyEndMs;
  }

  // Precompute contiguous fast-forward span metadata (speed > 1) on segments
  let idx = 0;
  while (idx < segments.length) {
    if (segments[idx].speed > 1) {
      let spanEnd = idx;
      let totalSpanSourceMs = 0;
      while (spanEnd < segments.length && segments[spanEnd].speed > 1) {
        segments[spanEnd].ffPrefixSourceMs = totalSpanSourceMs;
        totalSpanSourceMs += segments[spanEnd].sourceDurationMs;
        spanEnd++;
      }
      for (let j = idx; j < spanEnd; j++) {
        segments[j].ffSpanSourceMs = totalSpanSourceMs;
      }
      idx = spanEnd;
    } else {
      idx++;
    }
  }

  const storyDurationMs = snapNearInteger(cursorStoryMs);
  const storyFrames = Math.round((storyDurationMs * render.fps) / 1000);
  if (storyFrames < 1) {
    errors.push({
      path: "/edit/clips",
      message: `Edited story duration (${storyDurationMs.toFixed(2)}ms at ${render.fps} fps) produces fewer than 1 story frame.`,
    });
  } else if (storyFrames > MAX_STORY_FRAMES) {
    errors.push({
      path: "/edit/clips",
      message: `Edited story frame count (${storyFrames} frames at ${render.fps} fps) exceeds maximum allowed (${MAX_STORY_FRAMES}).`,
    });
  }
  const totalFrames = storyFrames + 1; // frame 0 is cover frame

  // 3. Audio contiguity and track bounds
  let audio = null;
  if (edit.audio !== null) {
    if (edit.audio.source_track >= meta.audio_streams) {
      errors.push({
        path: "/edit/audio/source_track",
        message: `Audio track ${edit.audio.source_track} is out of bounds (recording has ${meta.audio_streams} audio stream(s)).`,
      });
    }
    for (let i = 0; i < edit.clips.length; i++) {
      if (edit.clips[i].speed !== 1) {
        errors.push({
          path: `/edit/clips/${i}/speed`,
          message: `Audio requires all clips to run at speed 1 (found ${edit.clips[i].speed}).`,
        });
      }
      if (i > 0 && edit.clips[i].start_ms !== edit.clips[i - 1].end_ms) {
        errors.push({
          path: `/edit/clips/${i}/start_ms`,
          message: `Audio requires contiguous clips (gap between ${edit.clips[i - 1].end_ms}ms and ${edit.clips[i].start_ms}ms).`,
        });
      }
    }
    audio = {
      source_track: edit.audio.source_track,
      start_ms: edit.clips[0].start_ms,
      end_ms: edit.clips[edit.clips.length - 1].end_ms,
    };
  }

  // 4. Crop bounds & output dimensions
  if (edit.crop !== null) {
    if (edit.crop.x + edit.crop.width > meta.width) {
      errors.push({
        path: "/edit/crop/width",
        message: `Crop right edge (${edit.crop.x + edit.crop.width}) exceeds recording width (${meta.width}).`,
      });
    }
    if (edit.crop.y + edit.crop.height > meta.height) {
      errors.push({
        path: "/edit/crop/height",
        message: `Crop bottom edge (${edit.crop.y + edit.crop.height}) exceeds recording height (${meta.height}).`,
      });
    }
  }
  const effectiveCrop = edit.crop
    ? { ...edit.crop }
    : { x: 0, y: 0, width: meta.width, height: meta.height };

  const outWidth = render.width;
  const outHeight =
    render.height !== null
      ? render.height
      : Math.max(
          2,
          Math.min(16384, Math.round(((outWidth * effectiveCrop.height) / effectiveCrop.width) / 2) * 2),
        );

  if (outWidth * outHeight > MAX_RENDER_PIXELS) {
    errors.push({
      path: "/render/width",
      message: `Output dimensions ${outWidth}x${outHeight} (${outWidth * outHeight} pixels) exceed maximum 8K pixel budget (${MAX_RENDER_PIXELS}).`,
    });
  }

  // 5. Cover timestamp bounds (half-open [0, storyDurationMs))
  if (storyDurationMs > 0 && edit.cover.at_ms >= storyDurationMs) {
    errors.push({
      path: "/edit/cover/at_ms",
      message: `Cover at_ms (${edit.cover.at_ms}) must be less than story duration (${storyDurationMs}).`,
    });
  }

  // 6. Camera keyframes: start at 0, strictly sorted, within story duration, center in recording bounds
  if (edit.camera.length > 0) {
    if (edit.camera[0].at_ms !== 0) {
      errors.push({
        path: "/edit/camera/0/at_ms",
        message: `First camera keyframe must start at 0ms (got ${edit.camera[0].at_ms}).`,
      });
    }
    for (let i = 0; i < edit.camera.length; i++) {
      const kf = edit.camera[i];
      const kp = `/edit/camera/${i}`;
      if (i > 0 && kf.at_ms <= edit.camera[i - 1].at_ms) {
        errors.push({
          path: `${kp}/at_ms`,
          message: `Camera keyframes must be strictly ordered by at_ms (${kf.at_ms} <= ${edit.camera[i - 1].at_ms}).`,
        });
      }
      if (kf.at_ms > storyDurationMs + TIME_EPSILON_MS) {
        errors.push({
          path: `${kp}/at_ms`,
          message: `Camera keyframe at_ms (${kf.at_ms}) exceeds story duration (${storyDurationMs}).`,
        });
      }
      if (!isPointInBounds(kf.center, meta.width, meta.height)) {
        errors.push({
          path: `${kp}/center`,
          message: `Camera center (${kf.center.x}, ${kf.center.y}) is outside recording bounds (${meta.width}x${meta.height}).`,
        });
      }
    }
  }

  // 7. Captions within story duration & non-overlapping [start_ms, end_ms) intervals
  const captionMaxEndMs = Math.ceil(storyDurationMs) + TIME_EPSILON_MS;
  for (let i = 0; i < edit.captions.length; i++) {
    const cap = edit.captions[i];
    const cp = `/edit/captions/${i}`;
    if (cap.end_ms > captionMaxEndMs) {
      errors.push({
        path: `${cp}/end_ms`,
        message: `Caption end_ms (${cap.end_ms}) exceeds story duration (${storyDurationMs}).`,
      });
    }
  }
  if (edit.captions.length > 1) {
    const sortedCaptions = edit.captions
      .map((cap, origIndex) => ({
        start_ms: cap.start_ms,
        end_ms: cap.end_ms,
        origIndex,
      }))
      .sort((a, b) => a.start_ms - b.start_ms || a.origIndex - b.origIndex);

    let prev = sortedCaptions[0];
    for (let i = 1; i < sortedCaptions.length; i++) {
      const curr = sortedCaptions[i];
      if (curr.start_ms < prev.end_ms) {
        errors.push({
          path: `/edit/captions/${curr.origIndex}/start_ms`,
          message: `Caption interval [${curr.start_ms}, ${curr.end_ms}) overlaps with caption ${prev.origIndex} [${prev.start_ms}, ${prev.end_ms}); caption intervals must not overlap.`,
        });
      }
      if (curr.end_ms > prev.end_ms) {
        prev = curr;
      }
    }
  }

  // 8. Highlights and Redactions within story duration & recording bounds
  const overlayMaxEndMs = Math.ceil(storyDurationMs) + TIME_EPSILON_MS;
  for (const [field, list] of [
    ["highlights", edit.highlights],
    ["redactions", edit.redactions],
  ]) {
    for (let i = 0; i < list.length; i++) {
      const ov = list[i];
      const op = `/edit/${field}/${i}`;
      if (ov.end_ms > overlayMaxEndMs) {
        errors.push({
          path: `${op}/end_ms`,
          message: `Overlay end_ms (${ov.end_ms}) exceeds story duration (${storyDurationMs}).`,
        });
      }
      if (!isRectInBounds(ov.rect, meta.width, meta.height)) {
        errors.push({
          path: `${op}/rect`,
          message: `Overlay rect (${ov.rect.x}, ${ov.rect.y}, ${ov.rect.width}x${ov.rect.height}) exceeds recording bounds (${meta.width}x${meta.height}).`,
        });
      }
    }
  }

  // 9. Events: ordered by source_ms, within video duration, coordinates within recording bounds
  const tempTimeline = { segments, storyDurationMs };
  const mappedEvents = [];
  let hasDisplayedShortcut = false;

  for (let i = 0; i < recording.events.length; i++) {
    const ev = recording.events[i];
    const ep = `/recording/events/${i}`;

    if (i > 0 && ev.source_ms < recording.events[i - 1].source_ms) {
      errors.push({
        path: `${ep}/source_ms`,
        message: `Events must be ordered by source_ms (${ev.source_ms} < ${recording.events[i - 1].source_ms}).`,
      });
    }
    if (ev.source_ms > meta.duration_ms) {
      errors.push({
        path: `${ep}/source_ms`,
        message: `Event source_ms (${ev.source_ms}) exceeds video duration (${meta.duration_ms}).`,
      });
    }

    if (ev.position && !isPointInBounds(ev.position, meta.width, meta.height)) {
      errors.push({
        path: `${ep}/position`,
        message: `Event position (${ev.position.x}, ${ev.position.y}) is outside recording bounds (${meta.width}x${meta.height}).`,
      });
    }
    if (ev.from && !isPointInBounds(ev.from, meta.width, meta.height)) {
      errors.push({
        path: `${ep}/from`,
        message: `Drag start (${ev.from.x}, ${ev.from.y}) is outside recording bounds (${meta.width}x${meta.height}).`,
      });
    }
    if (ev.to && !isPointInBounds(ev.to, meta.width, meta.height)) {
      errors.push({
        path: `${ep}/to`,
        message: `Drag end (${ev.to.x}, ${ev.to.y}) is outside recording bounds (${meta.width}x${meta.height}).`,
      });
    }

    const mapped = mapSourceToSegment(tempTimeline, ev.source_ms);
    if (mapped !== null) {
      if (ev.type === "shortcut") hasDisplayedShortcut = true;
      mappedEvents.push({
        ...ev,
        story_ms: mapped.story_ms,
        omitted: false,
        clipIndex: mapped.clipIndex,
        speed: mapped.speed,
      });
    } else {
      mappedEvents.push({
        ...ev,
        story_ms: null,
        omitted: true,
        clipIndex: null,
        speed: null,
      });
    }
  }

  if (hasDisplayedShortcut && recording.platform === null) {
    errors.push({
      path: "/recording/platform",
      message: "Platform ('macos', 'windows', or 'linux') is required when displaying shortcut events.",
    });
  }

  if (errors.length > 0) {
    return { valid: false, errors, normalized, timeline: null };
  }

  const timeline = {
    screenplay: normalized,
    videoMeta: meta,
    effectiveCrop,
    outputDimensions: { width: outWidth, height: outHeight },
    fps: render.fps,
    coverAtMs: edit.cover.at_ms,
    storyDurationMs,
    storyFrames,
    totalFrames,
    audio,
    segments,
    mappedEvents,
  };

  return { valid: true, errors: [], normalized, timeline };
}

/**
 * Validate and build a timeline from a screenplay and source video metadata.
 * Throws TimelineValidationError if any schema or timeline constraint fails.
 *
 * @param {object} screenplay
 * @param {{ width: number, height: number, duration_ms: number, fps: number, audio_streams?: number }} videoMeta
 */
export function buildTimeline(screenplay, videoMeta) {
  const result = validateTimeline(screenplay, videoMeta);
  if (!result.valid) {
    throw new TimelineValidationError(result.errors);
  }
  return result.timeline;
}

/**
 * Internal helper locating the clip segment containing sourceMs.
 */
function mapSourceToSegment(timeline, sourceMs) {
  if (typeof sourceMs !== "number" || !Number.isFinite(sourceMs) || sourceMs < 0) {
    return null;
  }
  // Validated clips are ordered and non-overlapping; skip unrelated clips in log time.
  let low = 0;
  let high = timeline.segments.length - 1;
  while (low <= high) {
    const mid = low + Math.floor((high - low) / 2);
    const seg = timeline.segments[mid];
    if (sourceMs < seg.sourceStartMs) {
      high = mid - 1;
    } else if (sourceMs >= seg.sourceEndMs) {
      low = mid + 1;
    } else {
      const story_ms = seg.storyStartMs + (sourceMs - seg.sourceStartMs) / seg.speed;
      return {
        story_ms,
        clipIndex: seg.clipIndex,
        speed: seg.speed,
      };
    }
  }
  return null;
}

/**
 * Map a source recording timestamp (ms) to story time (ms).
 * Returns null if the source timestamp falls outside all clips (i.e. omitted/trimmed).
 *
 * @param {object} timeline
 * @param {number} sourceMs
 * @returns {number | null}
 */
export function sourceTimeToStory(timeline, sourceMs) {
  const mapped = mapSourceToSegment(timeline, sourceMs);
  return mapped === null ? null : mapped.story_ms;
}

/**
 * Map a story timestamp (ms) to source recording time and playback state.
 * Returns null if storyMs is outside [0, timeline.storyDurationMs].
 *
 * @param {object} timeline
 * @param {number} storyMs
 * @returns {{ source_ms: number, clipIndex: number, speed: number, fastForwardElapsedSourceMs: number, fastForwardSpanSourceMs: number } | null}
 */
export function storyTimeToSource(timeline, storyMs) {
  if (
    typeof storyMs !== "number" ||
    !Number.isFinite(storyMs) ||
    storyMs < 0 ||
    storyMs > timeline.storyDurationMs + TIME_EPSILON_MS
  ) {
    return null;
  }

  const clampedStoryMs = Math.min(storyMs, timeline.storyDurationMs);
  const segments = timeline.segments;
  if (!segments || segments.length === 0) return null;

  let chosen = null;
  let low = 0;
  let high = segments.length - 1;
  while (low <= high) {
    const mid = low + Math.floor((high - low) / 2);
    const seg = segments[mid];
    const isLast = mid === segments.length - 1;
    if (clampedStoryMs < seg.storyStartMs) {
      high = mid - 1;
    } else if (clampedStoryMs >= seg.storyEndMs && !(isLast && clampedStoryMs === seg.storyEndMs)) {
      low = mid + 1;
    } else {
      chosen = seg;
      break;
    }
  }

  if (!chosen) return null;

  const rawSourceMs =
    chosen.sourceStartMs + (clampedStoryMs - chosen.storyStartMs) * chosen.speed;
  const source_ms = Math.min(chosen.sourceEndMs, Math.max(chosen.sourceStartMs, rawSourceMs));
  const fastForwardElapsedSourceMs =
    chosen.speed > 1 ? chosen.ffPrefixSourceMs + (source_ms - chosen.sourceStartMs) : 0;
  const fastForwardSpanSourceMs = chosen.speed > 1 ? chosen.ffSpanSourceMs : 0;

  return {
    source_ms,
    clipIndex: chosen.clipIndex,
    speed: chosen.speed,
    fastForwardElapsedSourceMs,
    fastForwardSpanSourceMs,
  };
}
