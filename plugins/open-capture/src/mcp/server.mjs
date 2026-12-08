#!/usr/bin/env node
import { realpathSync } from "node:fs";
import { lstat, mkdir, open, readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { getAutoCapture, setAutoCapture } from "./prefs.mjs";
import { assessPrVisualChange } from "./pr-heuristics.mjs";

export const SERVER_INFO = Object.freeze({
  name: "open-capture",
  version: "0.1.0",
});

export const MAX_MCP_MESSAGE_BYTES = 16 * 1024 * 1024;

const SUPPORTED_PROTOCOL_VERSIONS = new Set(["2024-11-05", "2025-03-26", "2025-06-18"]);
const PNG_MAGIC = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);

export const TOOL_DEFINITIONS = [
  {
    name: "capture_doctor",
    description:
      "Check local FFmpeg, ffprobe, Node.js, and OS capture readiness for open-capture.",
    inputSchema: {
      type: "object",
      properties: {},
      additionalProperties: false,
    },
  },
  {
    name: "capture_schema",
    description:
      "Return the Screenplay v1 JSON Schema (or the static screenshot Annotations JSON Schema).",
    inputSchema: {
      type: "object",
      properties: {
        target: {
          type: "string",
          enum: ["screenplay", "annotations"],
          default: "screenplay",
          description: "Which schema to return (defaults to 'screenplay').",
        },
      },
      additionalProperties: false,
    },
  },
  {
    name: "capture_list_sources",
    description:
      "List available native displays and windows for screen recording or screenshots.",
    inputSchema: {
      type: "object",
      properties: {
        request_permission: {
          type: "boolean",
          default: false,
          description: "If true on macOS, trigger the OS Screen Recording permission prompt.",
        },
      },
      additionalProperties: false,
    },
  },
  {
    name: "capture_screenshot",
    description: "Capture a native PNG screenshot of a screen or window.",
    inputSchema: {
      type: "object",
      properties: {
        output: {
          type: "string",
          description: "Output PNG file path.",
        },
        screen: {
          type: ["string", "integer"],
          description: "Optional display ID to capture.",
        },
        window: {
          type: ["string", "integer"],
          description: "Optional window ID to capture.",
        },
        cursor: {
          type: "string",
          enum: ["visible", "hidden"],
          default: "hidden",
          description: "Whether to include the system cursor in the screenshot.",
        },
      },
      required: ["output"],
      additionalProperties: false,
    },
  },
  {
    name: "capture_annotate",
    description:
      "Annotate a PNG screenshot with highlights, caption, accent color, and opaque privacy redactions.",
    inputSchema: {
      type: "object",
      properties: {
        input: {
          type: "string",
          description: "Input PNG file path.",
        },
        output: {
          type: "string",
          description: "Output annotated PNG file path.",
        },
        annotations: {
          type: "object",
          description: "Inline annotations object matching ANNOTATIONS_SCHEMA.",
        },
        annotations_path: {
          type: "string",
          description: "Path to a JSON file containing annotations.",
        },
      },
      required: ["input", "output"],
      additionalProperties: false,
    },
  },
  {
    name: "capture_record",
    description:
      "Record a screen or window to WebM with optional system audio, FPS, cursor mode, and duration.",
    inputSchema: {
      type: "object",
      properties: {
        output: {
          type: "string",
          description: "Output WebM file path.",
        },
        screen: {
          type: ["string", "integer"],
          description: "Display ID to record.",
        },
        window: {
          type: ["string", "integer"],
          description: "Window ID to record.",
        },
        fps: {
          type: "integer",
          minimum: 1,
          maximum: 120,
          default: 30,
          description: "Target recording frames per second.",
        },
        duration_ms: {
          type: "integer",
          minimum: 100,
          maximum: 300000,
          description: "Recording duration in milliseconds (100 to 300000).",
        },
        cursor: {
          type: "string",
          enum: ["visible", "hidden"],
          default: "visible",
          description: "Whether to capture the native cursor.",
        },
        system_audio: {
          type: "boolean",
          default: false,
          description: "Capture system audio when supported by the OS.",
        },
      },
      required: ["output", "duration_ms"],
      additionalProperties: false,
    },
  },
  {
    name: "capture_encode_cdp",
    description:
      "Encode a Playwright CDP capture manifest.json + PNG frames into a VP9 WebM and normalized recording.json.",
    inputSchema: {
      type: "object",
      properties: {
        manifest_path: {
          type: "string",
          description: "Path to manifest.json produced by src/helpers/cdp-recorder.mjs.",
        },
        output: {
          type: "string",
          description: "Output WebM file path.",
        },
        fps: {
          type: "integer",
          minimum: 1,
          maximum: 120,
          default: 30,
          description: "Target constant frame rate (default 30).",
        },
      },
      required: ["manifest_path", "output"],
      additionalProperties: false,
    },
  },
  {
    name: "capture_inspect_video",
    description:
      "Inspect a video file with ffprobe and return dimensions, duration, FPS, codec, pixel format, audio streams, and byte size.",
    inputSchema: {
      type: "object",
      properties: {
        path: {
          type: "string",
          description: "Path to the video file to inspect.",
        },
      },
      required: ["path"],
      additionalProperties: false,
    },
  },
  {
    name: "capture_validate_screenplay",
    description:
      "Validate a Screenplay v1 JSON file or object against schema and source video timeline rules, returning mapped story_ms event timestamps.",
    inputSchema: {
      type: "object",
      properties: {
        screenplay_path: {
          type: "string",
          description: "Path to a screenplay.json file.",
        },
        screenplay: {
          type: "object",
          description: "Inline Screenplay v1 JSON object.",
        },
      },
      additionalProperties: false,
    },
  },
  {
    name: "capture_render_demo",
    description:
      "Render a Screenplay v1 into a polished WebM (VP9), MP4 (H.264), or GIF demo video with cover frame, zoom, captions, cursor, and double-pass redactions.",
    inputSchema: {
      type: "object",
      properties: {
        screenplay_path: {
          type: "string",
          description: "Path to a screenplay.json file.",
        },
        screenplay: {
          type: "object",
          description: "Inline Screenplay v1 JSON object.",
        },
        output: {
          type: "string",
          description: "Output video file path (.webm, .mp4, or .gif).",
        },
        format: {
          type: "string",
          enum: ["webm", "mp4", "gif"],
          description: "Output container/codec format (defaults to output extension or 'webm').",
        },
      },
      required: ["output"],
      additionalProperties: false,
    },
  },
  {
    name: "capture_render_frame",
    description:
      "Render a single composed preview PNG frame from a Screenplay v1 at a specific story_ms timestamp.",
    inputSchema: {
      type: "object",
      properties: {
        screenplay_path: {
          type: "string",
          description: "Path to a screenplay.json file.",
        },
        screenplay: {
          type: "object",
          description: "Inline Screenplay v1 JSON object.",
        },
        at_ms: {
          type: "integer",
          minimum: 0,
          description: "Story timestamp in milliseconds to render.",
        },
        output: {
          type: "string",
          description: "Output preview PNG file path.",
        },
      },
      required: ["at_ms", "output"],
      additionalProperties: false,
    },
  },
  {
    name: "capture_stitch_comparison",
    description:
      "Stitch two PNG screenshots or two videos side-by-side with Before/After labels (auto-detects PNG vs video).",
    inputSchema: {
      type: "object",
      properties: {
        before: {
          type: "string",
          description: "Path to the 'before' PNG or video file.",
        },
        after: {
          type: "string",
          description: "Path to the 'after' PNG or video file.",
        },
        output: {
          type: "string",
          description: "Output stitched PNG or video file path.",
        },
        before_label: {
          type: "string",
          default: "Before",
          description: "Label for the left side (default 'Before').",
        },
        after_label: {
          type: "string",
          default: "After",
          description: "Label for the right side (default 'After').",
        },
      },
      required: ["before", "after", "output"],
      additionalProperties: false,
    },
  },
  {
    name: "capture_assess_pr",
    description:
      "Classify whether a pull request has user-visible UI changes and suggest video vs screenshot capture.",
    inputSchema: {
      type: "object",
      properties: {
        title: {
          type: "string",
          description: "Pull request title.",
        },
        body: {
          type: "string",
          description: "Pull request body / description Markdown.",
        },
        changed_files: {
          type: "array",
          items: { type: "string" },
          description: "List of changed file paths in the PR.",
        },
        diff_text: {
          type: "string",
          description: "Optional unified diff text.",
        },
      },
      additionalProperties: false,
    },
  },
  {
    name: "capture_get_auto_capture",
    description:
      "Get the local PR auto-capture preference ('ask', 'always', 'never', or null if unset).",
    inputSchema: {
      type: "object",
      properties: {},
      additionalProperties: false,
    },
  },
  {
    name: "capture_set_auto_capture",
    description:
      "Persist the local PR auto-capture preference ('ask', 'always', 'never', or null to reset).",
    inputSchema: {
      type: "object",
      properties: {
        mode: {
          type: ["string", "null"],
          enum: ["ask", "always", "never", null],
          description: "Desired auto-capture mode, or null to reset.",
        },
      },
      required: ["mode"],
      additionalProperties: false,
    },
  },
];

const TOOL_ALLOWED_ARGS = Object.fromEntries(
  TOOL_DEFINITIONS.map((t) => [t.name, new Set(Object.keys(t.inputSchema?.properties ?? {}))])
);

function assertNoExtraProperties(toolName, args) {
  const allowed = TOOL_ALLOWED_ARGS[toolName];
  if (!allowed) return;
  for (const key of Object.keys(args)) {
    if (!allowed.has(key)) {
      throw new Error(`Unknown parameter "${key}" for tool "${toolName}".`);
    }
  }
}

function validateCursorMode(cursor) {
  if (cursor === undefined) return;
  if (cursor !== "visible" && cursor !== "hidden") {
    throw new Error(`Invalid 'cursor' value "${String(cursor)}". Expected "visible" or "hidden".`);
  }
}

function validateFpsRange(fps, min, max, fieldName = "fps") {
  if (fps === undefined) return;
  if (typeof fps !== "number" || !Number.isInteger(fps) || fps < min || fps > max) {
    throw new Error(`Invalid '${fieldName}' value "${String(fps)}". Expected an integer between ${min} and ${max}.`);
  }
}

function validateOptionalBoolean(val, fieldName) {
  if (val === undefined) return;
  if (typeof val !== "boolean") {
    throw new Error(`Invalid '${fieldName}' value "${String(val)}". Expected a boolean.`);
  }
}

function validateOptionalSourceId(val, fieldName) {
  if (val === undefined) return;
  if (typeof val === "string") {
    if (val.trim().length === 0) {
      throw new Error(`Invalid '${fieldName}' value "${val}". Expected a non-empty string or integer.`);
    }
    return;
  }
  if (typeof val === "number" && Number.isInteger(val)) return;
  throw new Error(`Invalid '${fieldName}' value "${String(val)}". Expected a non-empty string or integer.`);
}

async function assertNotSymlinkPath(resolvedPath) {
  try {
    const st = await lstat(resolvedPath);
    if (st.isSymbolicLink()) {
      throw new Error(`Refusing to overwrite symlink output path: ${resolvedPath}`);
    }
  } catch (err) {
    if (!err || err.code !== "ENOENT") {
      throw err;
    }
  }
}

async function validateOutputFilePath(rawOutput, allowedExtensions) {
  if (!rawOutput || typeof rawOutput !== "string" || rawOutput.trim().length === 0) {
    throw new Error("Missing required string parameter 'output'.");
  }
  const resolved = path.resolve(rawOutput);
  const ext = path.extname(resolved).toLowerCase();
  if (!allowedExtensions.includes(ext)) {
    throw new Error(
      `Invalid output file extension "${ext || "(none)"}" for "${rawOutput}". Expected ${allowedExtensions.join(", ")}.`
    );
  }
  await assertNotSymlinkPath(resolved);
  return resolved;
}

async function isPngFile(filePath) {
  let fh;
  try {
    fh = await open(filePath, "r");
    const buf = Buffer.alloc(8);
    const { bytesRead } = await fh.read(buf, 0, 8, 0);
    return bytesRead === 8 && buf.equals(PNG_MAGIC);
  } catch (err) {
    if (err && err.code === "ENOENT") {
      return path.extname(filePath).toLowerCase() === ".png";
    }
    return false;
  } finally {
    await fh?.close();
  }
}

async function resolveScreenplayInput(args) {
  const spPath = args.screenplay_path;
  if (args.screenplay !== undefined) {
    if (!args.screenplay || typeof args.screenplay !== "object" || Array.isArray(args.screenplay)) {
      throw new Error("Parameter 'screenplay' must be a JSON object.");
    }
    const raw = args.screenplay;
    return {
      screenplay: raw,
      baseDir: process.cwd(),
      screenplayPath: null,
      explicitRenderFormat: raw?.render?.format || null,
    };
  }
  if (typeof spPath === "string" && spPath.trim().length > 0) {
    const resolved = path.resolve(spPath);
    const rawText = await readFile(resolved, "utf8");
    const raw = JSON.parse(rawText);
    return {
      screenplay: raw,
      baseDir: path.dirname(resolved),
      screenplayPath: resolved,
      explicitRenderFormat: raw?.render?.format || null,
    };
  }
  throw new Error("Provide either 'screenplay_path' (string) or 'screenplay' (object).");
}

function resolveOptionalPath(value, baseDir) {
  if (!value || typeof value !== "string") return value;
  return path.isAbsolute(value) ? value : path.resolve(baseDir, value);
}

/**
 * Shared validation helper used by both CLI and MCP server.
 */
export async function validateScreenplayEndToEnd(screenplayPathOrObj) {
  const { validateScreenplaySchema } = await import("../schema/screenplay.mjs");
  const { buildTimeline } = await import("../schema/timeline.mjs");
  const { inspectVideo } = await import("../media/ffmpeg.mjs");

  let plan;
  let baseDir = process.cwd();
  let screenplayPath = null;

  if (typeof screenplayPathOrObj === "string") {
    screenplayPath = path.resolve(screenplayPathOrObj);
    baseDir = path.dirname(screenplayPath);
    const raw = await readFile(screenplayPath, "utf8");
    plan = JSON.parse(raw);
  } else if (
    screenplayPathOrObj &&
    typeof screenplayPathOrObj === "object" &&
    !Array.isArray(screenplayPathOrObj) &&
    screenplayPathOrObj.screenplay &&
    typeof screenplayPathOrObj.screenplay === "object" &&
    !Array.isArray(screenplayPathOrObj.screenplay) &&
    !Object.prototype.hasOwnProperty.call(screenplayPathOrObj, "version")
  ) {
    plan = screenplayPathOrObj.screenplay;
    baseDir = screenplayPathOrObj.baseDir || process.cwd();
    screenplayPath = screenplayPathOrObj.screenplayPath ?? null;
  } else if (screenplayPathOrObj && typeof screenplayPathOrObj === "object") {
    plan = screenplayPathOrObj;
  } else {
    throw new Error("Screenplay must be a file path or JSON object.");
  }

  const schemaResult = validateScreenplaySchema(plan);
  if (!schemaResult.valid) {
    return {
      valid: false,
      stage: "schema",
      errors: schemaResult.errors,
      screenplay_path: screenplayPath,
    };
  }

  const normalized = schemaResult.normalized ?? plan;
  const recordingPath = resolveOptionalPath(normalized.recording.path, baseDir);
  let videoMeta;
  try {
    videoMeta = await inspectVideo(recordingPath);
  } catch (err) {
    return {
      valid: false,
      stage: "recording",
      screenplay_path: screenplayPath,
      errors: [
        {
          path: "/recording/path",
          message: err instanceof Error ? err.message : String(err),
        },
      ],
    };
  }

  try {
    const timeline = buildTimeline(normalized, videoMeta);
    return {
      valid: true,
      screenplay_path: screenplayPath,
      video: videoMeta,
      timeline: {
        story_duration_ms: timeline.storyDurationMs,
        story_frames: timeline.storyFrames,
        total_frames: timeline.totalFrames,
        fps: timeline.fps,
        cover_at_ms: timeline.coverAtMs,
        output_dimensions: timeline.outputDimensions,
        segments: timeline.segments,
        mapped_events: timeline.mappedEvents,
      },
      errors: [],
    };
  } catch (err) {
    const errors = Array.isArray(err?.errors)
      ? err.errors
      : [{ path: "/edit", message: err instanceof Error ? err.message : String(err) }];
    return {
      valid: false,
      stage: "timeline",
      screenplay_path: screenplayPath,
      video: videoMeta,
      errors,
    };
  }
}

/**
 * Shared annotation helper used by both CLI and MCP server.
 */
export async function runAnnotatePng(inputPath, annotationsInput, outputPath) {
  const { validateAnnotationsSchema } = await import("../schema/screenplay.mjs");
  const { annotatePngBuffer } = await import("../compositor/annotate.mjs");

  const absIn = path.resolve(inputPath);
  const absOut = path.resolve(outputPath);
  await assertNotSymlinkPath(absOut);

  let annotationsObj = annotationsInput;
  if (typeof annotationsInput === "string") {
    const raw = await readFile(path.resolve(annotationsInput), "utf8");
    annotationsObj = JSON.parse(raw);
  }

  const validation = validateAnnotationsSchema(annotationsObj);
  if (!validation.valid) {
    const msg = (validation.errors || [])
      .map((e) => (typeof e === "string" ? e : `${e.path || "/"}: ${e.message}`))
      .join("; ");
    throw new Error(`Invalid annotations JSON: ${msg || "validation failed"}`);
  }

  const pngBuf = await readFile(absIn);
  const annotated = annotatePngBuffer(pngBuf, validation.normalized ?? annotationsObj);
  const outBuf = annotated.pngBuffer;

  await mkdir(path.dirname(absOut), { recursive: true });
  await writeFile(absOut, outBuf);

  return {
    output: absOut,
    input: absIn,
    width: annotated.width,
    height: annotated.height,
    bytes: outBuf.length,
  };
}

/**
 * Shared side-by-side stitch helper (auto-detects PNG vs video) used by CLI and MCP server.
 */
export async function runStitchComparison(beforePath, afterPath, outputPath, options = {}) {
  const absBefore = path.resolve(beforePath);
  const absAfter = path.resolve(afterPath);
  const absOut = path.resolve(outputPath);
  await assertNotSymlinkPath(absOut);
  const beforeLabel = options.beforeLabel ?? options.before_label ?? "Before";
  const afterLabel = options.afterLabel ?? options.after_label ?? "After";

  const beforeIsPng = await isPngFile(absBefore);
  const afterIsPng = await isPngFile(absAfter);
  const outIsPng = path.extname(absOut).toLowerCase() === ".png";

  if (beforeIsPng && afterIsPng) {
    if (!outIsPng) {
      throw new Error("Image comparison output must use a .png extension when both inputs are PNGs.");
    }
    const { stitchComparisonPng } = await import("../compositor/annotate.mjs");
    const [beforeBuf, afterBuf] = await Promise.all([readFile(absBefore), readFile(absAfter)]);
    const stitched = stitchComparisonPng(beforeBuf, afterBuf, {
      beforeLabel,
      afterLabel,
    });
    const outBuf = stitched.pngBuffer;
    await mkdir(path.dirname(absOut), { recursive: true });
    await writeFile(absOut, outBuf);
    return {
      output: absOut,
      mode: "image",
      before: absBefore,
      after: absAfter,
      before_label: beforeLabel,
      after_label: afterLabel,
      width: stitched.width,
      height: stitched.height,
      bytes: outBuf.length,
    };
  }

  if (beforeIsPng !== afterIsPng || outIsPng) {
    throw new Error(
      "Cannot mix PNG image and video inputs in stitch. Provide two PNGs (for a PNG output) or two videos (for a video output)."
    );
  }

  const { stitchVideosSideBySide } = await import("../media/ffmpeg.mjs");
  await mkdir(path.dirname(absOut), { recursive: true });
  const result = await stitchVideosSideBySide(absBefore, absAfter, absOut, {
    beforeLabel,
    afterLabel,
  });
  return {
    mode: "video",
    before: absBefore,
    after: absAfter,
    before_label: beforeLabel,
    after_label: afterLabel,
    ...result,
    output: result?.output ?? absOut,
  };
}

/**
 * Execute a named open-capture MCP tool and return a plain JSON-serializable result object.
 */
export async function executeTool(name, rawArgs = {}, context = {}) {
  if (rawArgs !== undefined && rawArgs !== null && (typeof rawArgs !== "object" || Array.isArray(rawArgs))) {
    throw new Error(`Arguments for tool "${String(name)}" must be a JSON object.`);
  }
  const args = rawArgs ?? {};
  if (!Object.prototype.hasOwnProperty.call(TOOL_ALLOWED_ARGS, name)) {
    throw new Error(`Unknown tool: "${String(name)}"`);
  }
  assertNoExtraProperties(name, args);

  switch (name) {
    case "capture_doctor": {
      const { detectMediaToolchain } = await import("../media/ffmpeg.mjs");
      const report = await detectMediaToolchain();
      const ready = Boolean(report.ready ?? report.ok);
      return {
        version: SERVER_INFO.version,
        node_version: process.version,
        platform: process.platform,
        arch: process.arch,
        ...report,
        ok: ready,
        ready,
      };
    }

    case "capture_schema": {
      const { SCREENPLAY_SCHEMA, ANNOTATIONS_SCHEMA } = await import("../schema/screenplay.mjs");
      const target = args.target ?? "screenplay";
      if (target === "annotations") {
        return ANNOTATIONS_SCHEMA;
      }
      if (target === "screenplay") {
        return SCREENPLAY_SCHEMA;
      }
      throw new Error(`Unknown schema target "${String(target)}". Expected "screenplay" or "annotations".`);
    }

    case "capture_list_sources": {
      const rawReq = args.request_permission;
      validateOptionalBoolean(rawReq, "request_permission");
      const { listCaptureSources } = await import("../media/recorder.mjs");
      const requestPermission = Boolean(rawReq ?? false);
      return await listCaptureSources({ requestPermission });
    }

    case "capture_screenshot": {
      const outputPath = await validateOutputFilePath(args.output, [".png"]);
      validateOptionalSourceId(args.screen, "screen");
      validateOptionalSourceId(args.window, "window");
      validateCursorMode(args.cursor);
      const { takeScreenshot } = await import("../media/recorder.mjs");
      return await takeScreenshot({
        screen: args.screen,
        window: args.window,
        outputPath,
        cursor: args.cursor ?? "hidden",
      });
    }

    case "capture_annotate": {
      if (!args.input || typeof args.input !== "string" || args.input.trim().length === 0) {
        throw new Error("Missing required string parameter 'input'.");
      }
      const outputPath = await validateOutputFilePath(args.output, [".png"]);
      if (
        args.annotations !== undefined &&
        (!args.annotations || typeof args.annotations !== "object" || Array.isArray(args.annotations))
      ) {
        throw new Error("Parameter 'annotations' must be a JSON object.");
      }
      const annPath = args.annotations_path;
      if (annPath !== undefined && (typeof annPath !== "string" || annPath.trim().length === 0)) {
        throw new Error("Parameter 'annotations_path' must be a non-empty string.");
      }
      const annotationsSource = args.annotations ?? annPath;
      if (!annotationsSource) {
        throw new Error("Provide either 'annotations' (object) or 'annotations_path' (string).");
      }
      return await runAnnotatePng(args.input, annotationsSource, outputPath);
    }

    case "capture_record": {
      const outputPath = await validateOutputFilePath(args.output, [".webm"]);
      validateOptionalSourceId(args.screen, "screen");
      validateOptionalSourceId(args.window, "window");
      validateCursorMode(args.cursor);
      validateFpsRange(args.fps, 1, 120, "fps");
      const rawSysAudio = args.system_audio;
      validateOptionalBoolean(rawSysAudio, "system_audio");

      const durationMs = args.duration_ms;
      if (
        typeof durationMs !== "number" ||
        !Number.isInteger(durationMs) ||
        durationMs < 100 ||
        durationMs > 300_000
      ) {
        throw new Error(
          `Invalid or missing 'duration_ms' ("${String(durationMs)}"). Expected an integer between 100 and 300000.`
        );
      }

      const { recordScreen } = await import("../media/recorder.mjs");
      return await recordScreen({
        screen: args.screen,
        window: args.window,
        outputPath,
        durationMs,
        fps: args.fps ?? 30,
        cursor: args.cursor ?? "visible",
        systemAudio: Boolean(rawSysAudio ?? false),
        signal: context?.signal,
      });
    }

    case "capture_encode_cdp": {
      const manifestPath = args.manifest_path;
      if (!manifestPath || typeof manifestPath !== "string" || manifestPath.trim().length === 0) {
        throw new Error("Missing required string parameter 'manifest_path'.");
      }
      const outputPath = await validateOutputFilePath(args.output, [".webm"]);
      validateFpsRange(args.fps, 1, 120, "fps");
      const { encodeCdpCapture } = await import("../media/render.mjs");
      return await encodeCdpCapture(path.resolve(manifestPath), outputPath, {
        fps: args.fps ?? 30,
      });
    }

    case "capture_inspect_video": {
      if (!args.path || typeof args.path !== "string" || args.path.trim().length === 0) {
        throw new Error("Missing required string parameter 'path'.");
      }
      const { inspectVideo } = await import("../media/ffmpeg.mjs");
      return await inspectVideo(path.resolve(args.path));
    }

    case "capture_validate_screenplay": {
      const resolvedInput = await resolveScreenplayInput(args);
      return await validateScreenplayEndToEnd(resolvedInput);
    }

    case "capture_render_demo": {
      const outputPath = await validateOutputFilePath(args.output, [".webm", ".mp4", ".m4v", ".gif"]);
      if (args.format !== undefined && !["webm", "mp4", "gif"].includes(args.format)) {
        throw new Error(
          `Invalid 'format' value "${String(args.format)}". Expected "webm", "mp4", or "gif".`
        );
      }
      const {
        screenplay: raw,
        baseDir,
        screenplayPath: resolved,
        explicitRenderFormat,
      } = await resolveScreenplayInput(args);
      if (raw?.render && typeof raw.render === "object" && raw.render.fps !== undefined) {
        validateFpsRange(raw.render.fps, 1, 240, "render.fps");
      }
      const { renderScreenplay } = await import("../media/render.mjs");
      return await renderScreenplay(
        { screenplay: raw, baseDir, screenplayPath: resolved, explicitRenderFormat },
        outputPath,
        { format: args.format }
      );
    }

    case "capture_render_frame": {
      const atMs = args.at_ms;
      if (typeof atMs !== "number" || !Number.isSafeInteger(atMs) || atMs < 0) {
        throw new Error("Parameter 'at_ms' must be a non-negative integer.");
      }
      const outputPath = await validateOutputFilePath(args.output, [".png"]);
      const {
        screenplay: raw,
        baseDir,
        screenplayPath: resolved,
        explicitRenderFormat,
      } = await resolveScreenplayInput(args);
      const { renderPreviewFrame } = await import("../media/render.mjs");
      return await renderPreviewFrame(
        { screenplay: raw, baseDir, screenplayPath: resolved, explicitRenderFormat },
        atMs,
        outputPath
      );
    }

    case "capture_stitch_comparison": {
      if (!args.before || typeof args.before !== "string" || args.before.trim().length === 0) {
        throw new Error("Missing required string parameter 'before'.");
      }
      if (!args.after || typeof args.after !== "string" || args.after.trim().length === 0) {
        throw new Error("Missing required string parameter 'after'.");
      }
      const outputPath = await validateOutputFilePath(args.output, [
        ".png",
        ".webm",
        ".mp4",
        ".m4v",
        ".gif",
      ]);
      const beforeLabel = args.before_label ?? "Before";
      const afterLabel = args.after_label ?? "After";
      if (typeof beforeLabel !== "string") {
        throw new Error("Parameter 'before_label' must be a string.");
      }
      if (typeof afterLabel !== "string") {
        throw new Error("Parameter 'after_label' must be a string.");
      }
      return await runStitchComparison(args.before, args.after, outputPath, {
        beforeLabel,
        afterLabel,
      });
    }

    case "capture_assess_pr": {
      const changedFiles = Object.prototype.hasOwnProperty.call(args, "changed_files")
        ? args.changed_files
        : [];
      if (!Array.isArray(changedFiles) || !changedFiles.every((item) => typeof item === "string")) {
        throw new Error("Parameter 'changed_files' must be an array of file paths.");
      }
      if (args.title !== undefined && typeof args.title !== "string") {
        throw new Error("Parameter 'title' must be a string.");
      }
      if (args.body !== undefined && typeof args.body !== "string") {
        throw new Error("Parameter 'body' must be a string.");
      }
      const diffText = args.diff_text ?? "";
      if (typeof diffText !== "string") {
        throw new Error("Parameter 'diff_text' must be a string.");
      }
      const pref = getAutoCapture();
      return assessPrVisualChange({
        title: args.title ?? "",
        body: args.body ?? "",
        changedFiles,
        diffText,
        autoCapture: pref.auto_capture,
      });
    }

    case "capture_get_auto_capture": {
      return getAutoCapture();
    }

    case "capture_set_auto_capture": {
      if (!Object.prototype.hasOwnProperty.call(args, "mode")) {
        throw new Error("Missing required parameter 'mode' ('ask' | 'always' | 'never' | null).");
      }
      return setAutoCapture(args.mode);
    }

    default:
      throw new Error(`Unknown tool: "${String(name)}"`);
  }
}

/**
 * Handle a single parsed JSON-RPC 2.0 request object and return a response object (or null for notifications).
 */
export async function handleJsonRpcMessage(message, context = {}) {
  if (!message || typeof message !== "object" || Array.isArray(message)) {
    return {
      jsonrpc: "2.0",
      id: null,
      error: { code: -32600, message: "Invalid Request" },
    };
  }

  const hasId = Object.prototype.hasOwnProperty.call(message, "id");
  const id = hasId ? message.id : undefined;
  const method = message.method;
  const params = message.params && typeof message.params === "object" ? message.params : {};

  // JSON-RPC notifications (no id) do not receive a response.
  if (!hasId) {
    return null;
  }

  if (typeof method !== "string") {
    return {
      jsonrpc: "2.0",
      id,
      error: { code: -32600, message: "Invalid Request: missing method" },
    };
  }

  try {
    switch (method) {
      case "initialize": {
        const requested = typeof params.protocolVersion === "string" ? params.protocolVersion : "";
        const protocolVersion = SUPPORTED_PROTOCOL_VERSIONS.has(requested) ? requested : "2024-11-05";
        return {
          jsonrpc: "2.0",
          id,
          result: {
            protocolVersion,
            capabilities: {
              tools: { listChanged: false },
            },
            serverInfo: SERVER_INFO,
          },
        };
      }

      case "ping":
        return { jsonrpc: "2.0", id, result: {} };

      case "tools/list":
        return {
          jsonrpc: "2.0",
          id,
          result: {
            tools: TOOL_DEFINITIONS,
          },
        };

      case "tools/call": {
        if (typeof params.name !== "string" || params.name.trim().length === 0) {
          return {
            jsonrpc: "2.0",
            id,
            result: {
              isError: true,
              content: [
                {
                  type: "text",
                  text: JSON.stringify({ error: "Missing tool name in tools/call params." }),
                },
              ],
            },
          };
        }
        try {
          const toolResult = await executeTool(params.name, params.arguments ?? {}, context);
          return {
            jsonrpc: "2.0",
            id,
            result: {
              content: [
                {
                  type: "text",
                  text: JSON.stringify(toolResult),
                },
              ],
            },
          };
        } catch (err) {
          return {
            jsonrpc: "2.0",
            id,
            result: {
              isError: true,
              content: [
                {
                  type: "text",
                  text: JSON.stringify({
                    error: err instanceof Error ? err.message : String(err),
                    tool: params.name,
                  }),
                },
              ],
            },
          };
        }
      }

      default:
        return {
          jsonrpc: "2.0",
          id,
          error: {
            code: -32601,
            message: `Method not found: ${method}`,
          },
        };
    }
  } catch (err) {
    return {
      jsonrpc: "2.0",
      id,
      error: {
        code: -32603,
        message: err instanceof Error ? err.message : String(err),
      },
    };
  }
}

/**
 * Start the stdio MCP JSON-RPC 2.0 server.
 * Supports both newline-delimited JSON (standard MCP stdio) and Content-Length framing.
 */
export function startMcpServer({ input = process.stdin, output = process.stdout } = {}) {
  let buffer = Buffer.alloc(0);
  let useContentLength = false;
  let discardRemainingBytes = 0;
  let discardUntilNewline = false;
  let inputEnded = false;
  let queue = Promise.resolve();
  const sessionAbort = new AbortController();

  output.on?.("error", () => {
    sessionAbort.abort();
  });

  output.on?.("close", () => {
    sessionAbort.abort();
  });

  function writeResponse(payload) {
    if (!payload) return;
    if (output.writableEnded || output.destroyed) return;
    const json = JSON.stringify(payload);
    try {
      if (useContentLength) {
        const byteLen = Buffer.byteLength(json, "utf8");
        output.write(`Content-Length: ${byteLen}\r\n\r\n${json}`);
      } else {
        output.write(`${json}\n`);
      }
    } catch {
      sessionAbort.abort();
    }
  }

  function enqueueErrorResponse(code, message) {
    queue = queue
      .then(() => {
        writeResponse({
          jsonrpc: "2.0",
          id: null,
          error: { code, message },
        });
      })
      .catch(() => {});
  }

  function enqueueRawMessage(rawText) {
    const trimmed = rawText.trim();
    if (!trimmed) return;
    queue = queue
      .then(async () => {
        let parsed;
        try {
          parsed = JSON.parse(trimmed);
        } catch {
          writeResponse({
            jsonrpc: "2.0",
            id: null,
            error: { code: -32700, message: "Parse error" },
          });
          return;
        }
        const response = await handleJsonRpcMessage(parsed, {
          signal: sessionAbort.signal,
        });
        if (response) {
          writeResponse(response);
        }
      })
      .catch(() => {});
  }

  function drainBuffer(flushRemainder = false) {
    while (buffer.length > 0) {
      if (discardRemainingBytes > 0) {
        if (buffer.length <= discardRemainingBytes) {
          discardRemainingBytes -= buffer.length;
          buffer = Buffer.alloc(0);
          break;
        }
        buffer = buffer.subarray(discardRemainingBytes);
        discardRemainingBytes = 0;
        continue;
      }

      if (discardUntilNewline) {
        const nlIdx = buffer.indexOf(0x0a);
        if (nlIdx === -1) {
          buffer = Buffer.alloc(0);
          if (flushRemainder) {
            discardUntilNewline = false;
          }
          break;
        }
        buffer = buffer.subarray(nlIdx + 1);
        discardUntilNewline = false;
        continue;
      }

      // Skip leading blank CR/LF lines between frames
      let startOffset = 0;
      while (
        startOffset < buffer.length &&
        (buffer[startOffset] === 0x0d || buffer[startOffset] === 0x0a)
      ) {
        startOffset += 1;
      }
      if (startOffset > 0) {
        buffer = buffer.subarray(startOffset);
      }
      if (buffer.length === 0) break;

      // Detect MIME/LSP header framing (e.g., Content-Length or Content-Type before Content-Length)
      const headPreview = buffer.subarray(0, Math.min(buffer.length, 64)).toString("ascii");
      const isHeaderFrame = useContentLength
        ? /^[A-Za-z][A-Za-z0-9-]*\s*:/i.test(headPreview)
        : /^(?:content-length|content-type)\s*:/i.test(headPreview);
      if (isHeaderFrame) {
        const crlfIdx = buffer.indexOf("\r\n\r\n");
        const lfIdx = buffer.indexOf("\n\n");
        let sepIdx = -1;
        let sepLen = 0;
        if (crlfIdx !== -1 && (lfIdx === -1 || crlfIdx < lfIdx)) {
          sepIdx = crlfIdx;
          sepLen = 4;
        } else if (lfIdx !== -1) {
          sepIdx = lfIdx;
          sepLen = 2;
        }

        if (sepIdx === -1) {
          if (buffer.length > MAX_MCP_MESSAGE_BYTES) {
            buffer = Buffer.alloc(0);
            discardUntilNewline = !flushRemainder;
            enqueueErrorResponse(
              -32600,
              `Message header exceeds maximum allowed size of ${MAX_MCP_MESSAGE_BYTES} bytes.`
            );
          }
          break; // wait for complete headers
        }
        const headerText = buffer.subarray(0, sepIdx).toString("ascii");
        const match = headerText.match(/^content-length\s*:\s*(\d+)\s*$/im);
        if (!match) {
          // Malformed header block without a valid Content-Length: report -32600 and drop header block
          buffer = buffer.subarray(sepIdx + sepLen);
          enqueueErrorResponse(-32600, "Invalid or missing Content-Length header.");
          continue;
        }
        useContentLength = true;
        const contentLen = Number.parseInt(match[1], 10);
        if (!Number.isSafeInteger(contentLen) || contentLen > MAX_MCP_MESSAGE_BYTES) {
          enqueueErrorResponse(
            -32600,
            `Content-Length exceeds maximum allowed size of ${MAX_MCP_MESSAGE_BYTES} bytes.`
          );
          if (Number.isSafeInteger(contentLen) && contentLen > 0) {
            buffer = buffer.subarray(sepIdx + sepLen);
            discardRemainingBytes = contentLen;
            continue;
          }
          buffer = Buffer.alloc(0);
          break;
        }
        const bodyStart = sepIdx + sepLen;
        if (buffer.length < bodyStart + contentLen) {
          break; // wait for full body
        }
        const body = buffer.subarray(bodyStart, bodyStart + contentLen).toString("utf8");
        buffer = buffer.subarray(bodyStart + contentLen);
        enqueueRawMessage(body);
        continue;
      }

      // Standard MCP stdio newline-delimited JSON
      const nlIdx = buffer.indexOf(0x0a);
      if (nlIdx === -1) {
        if (buffer.length > MAX_MCP_MESSAGE_BYTES) {
          buffer = Buffer.alloc(0);
          discardUntilNewline = !flushRemainder;
          enqueueErrorResponse(
            -32600,
            `Message exceeds maximum allowed size of ${MAX_MCP_MESSAGE_BYTES} bytes.`
          );
          break;
        }
        if (flushRemainder) {
          const remainder = buffer.toString("utf8");
          buffer = Buffer.alloc(0);
          enqueueRawMessage(remainder);
        }
        break;
      }

      if (nlIdx > MAX_MCP_MESSAGE_BYTES) {
        buffer = buffer.subarray(nlIdx + 1);
        enqueueErrorResponse(
          -32600,
          `Message exceeds maximum allowed size of ${MAX_MCP_MESSAGE_BYTES} bytes.`
        );
        continue;
      }

      const line = buffer.subarray(0, nlIdx).toString("utf8");
      buffer = buffer.subarray(nlIdx + 1);
      enqueueRawMessage(line);
    }
  }

  input.on("data", (chunk) => {
    const buf = Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk, "utf8");
    buffer = buffer.length === 0 ? buf : Buffer.concat([buffer, buf]);
    drainBuffer(false);
  });

  input.on?.("error", () => {
    sessionAbort.abort();
  });

  input.on("end", () => {
    inputEnded = true;
    drainBuffer(true);
    queue.finally(() => {
      sessionAbort.abort();
    });
  });

  input.on("close", () => {
    if (!inputEnded) {
      sessionAbort.abort();
    }
  });

  input.resume?.();

  return {
    whenIdle: () => queue,
    signal: sessionAbort.signal,
  };
}

// Run directly if invoked as main script (`node src/mcp/server.mjs`), including via symlinks
export function isDirectExecution(metaUrl) {
  if (typeof process.argv[1] !== "string" || process.argv[1].length === 0) {
    return false;
  }
  const modulePath = fileURLToPath(metaUrl);
  try {
    return realpathSync(process.argv[1]) === realpathSync(modulePath);
  } catch {
    return path.resolve(process.argv[1]) === path.resolve(modulePath);
  }
}

if (isDirectExecution(import.meta.url)) {
  startMcpServer();
}
