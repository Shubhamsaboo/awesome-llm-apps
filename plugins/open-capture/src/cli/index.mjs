#!/usr/bin/env node
import { readFile } from "node:fs/promises";
import path from "node:path";
import { getAutoCapture, setAutoCapture } from "../mcp/prefs.mjs";
import { assessPrVisualChange } from "../mcp/pr-heuristics.mjs";
import {
  SERVER_INFO,
  isDirectExecution,
  runAnnotatePng,
  runStitchComparison,
  startMcpServer,
  validateScreenplayEndToEnd,
} from "../mcp/server.mjs";

const VERSION = SERVER_INFO.version;

const HELP_TEXT = `open-capture v${VERSION} — Clean-room screen capture, screenplay editor, and PR demo CLI

Usage:
  open-capture <command> [options]

Commands:
  schema [--annotations] [--json]
      Print the Screenplay v1 (or Annotations) JSON Schema.

  doctor [--json]
      Check FFmpeg, ffprobe, Node.js, and OS capture readiness.

  record [--list] [--request-permission] [--screen ID | --window ID]
         [--system-audio] [--fps N] [--duration-ms N] [--cursor visible|hidden]
         -o <OUTPUT_WEBM> [--json]
      List capture sources or record a screen/window to WebM.

  screenshot [--screen ID | --window ID] [--cursor visible|hidden] -o <OUTPUT_PNG> [--json]
      Capture a PNG screenshot of a screen or window.

  annotate <INPUT_PNG> <ANNOTATIONS_JSON> -o <OUTPUT_PNG> [--json]
      Apply highlights, caption, and opaque redactions to a PNG screenshot.

  encode-capture <MANIFEST_JSON> [--fps 30] -o <OUTPUT_WEBM> [--json]
      Encode a Chromium CDP manifest.json + PNG frames into WebM + recording.json.

  inspect <VIDEO> [--json]
      Inspect a video file with ffprobe.

  validate <SCREENPLAY_JSON> [--json]
      Validate a Screenplay v1 against schema and source video timeline rules.

  render <SCREENPLAY_JSON> [--format webm|mp4|gif] -o <OUTPUT> [--json]
      Render a Screenplay v1 to WebM, MP4, or GIF.

  frame <SCREENPLAY_JSON> --at-ms <MS> -o <OUTPUT_PNG> [--json]
      Render a single composed preview PNG frame at story_ms.

  stitch <BEFORE> <AFTER> [--before-label Before] [--after-label After] -o <OUTPUT> [--json]
      Stitch two PNGs or two videos side-by-side (auto-detects PNG vs video).

  assess-pr [--title ...] [--body ...] [--files a,b,c] [--file PATH]
            [--diff TEXT] [--diff-file PATH] [--json]
      Assess whether a PR has user-visible UI changes.

  prefs [get | set <ask|always|never|null|reset|unset>] [--json]
      Read or update the local PR auto-capture preference.

  mcp
      Start the stdio MCP server (JSON-RPC 2.0).

Global Options:
  --json           Emit machine-readable JSON output
  -h, --help       Show this help message
  -v, --version    Show version
`;

const BOOLEAN_FLAGS = new Set([
  "json",
  "help",
  "version",
  "list",
  "request-permission",
  "system-audio",
  "annotations",
]);

const KNOWN_VALUE_FLAGS = new Set([
  "screen",
  "window",
  "fps",
  "duration-ms",
  "cursor",
  "format",
  "at-ms",
  "before-label",
  "after-label",
  "title",
  "body",
  "files",
  "file",
  "diff",
  "diff-file",
  "output",
]);

function parseBooleanFlagValue(key, val) {
  if (val === "true" || val === "1") return true;
  if (val === "false" || val === "0") return false;
  throw new Error(
    `Invalid boolean value "${val}" for flag "--${key}". Expected true, false, 1, or 0.`
  );
}

function parseArgs(argv) {
  const flags = {};
  const positionals = [];
  const multiFlags = { file: [], files: [] };

  for (let i = 0; i < argv.length; i += 1) {
    const token = argv[i];
    if (token === "--") {
      positionals.push(...argv.slice(i + 1));
      break;
    }

    if (token.startsWith("--")) {
      const eqIdx = token.indexOf("=");
      if (eqIdx !== -1) {
        const key = token.slice(2, eqIdx);
        const val = token.slice(eqIdx + 1);
        if (BOOLEAN_FLAGS.has(key)) {
          flags[key] = parseBooleanFlagValue(key, val);
        } else if (KNOWN_VALUE_FLAGS.has(key)) {
          if (key === "file" || key === "files") {
            multiFlags[key].push(val);
          } else {
            flags[key] = val;
          }
        } else {
          throw new Error(`Unknown flag "--${key}". Run "open-capture --help" for usage.`);
        }
      } else {
        const key = token.slice(2);
        if (BOOLEAN_FLAGS.has(key)) {
          flags[key] = true;
        } else if (KNOWN_VALUE_FLAGS.has(key)) {
          const next = argv[i + 1];
          if (next === undefined) {
            throw new Error(`Flag --${key} requires a value.`);
          }
          i += 1;
          if (key === "file" || key === "files") {
            multiFlags[key].push(next);
          } else {
            flags[key] = next;
          }
        } else {
          throw new Error(`Unknown flag "--${key}". Run "open-capture --help" for usage.`);
        }
      }
      continue;
    }

    if (token.startsWith("-") && token.length > 1) {
      const short = token.slice(1);
      if (short === "o") {
        const next = argv[i + 1];
        if (next === undefined) {
          throw new Error("Flag -o requires an output path.");
        }
        i += 1;
        flags.output = next;
      } else if (short === "h") {
        flags.help = true;
      } else if (short === "v") {
        flags.version = true;
      } else {
        throw new Error(`Unknown short flag "-${short}". Run "open-capture --help" for usage.`);
      }
      continue;
    }

    positionals.push(token);
  }

  return { flags, positionals, multiFlags };
}

function parseOptionalInt(val, name) {
  if (val === undefined || val === null || val === "") return undefined;
  const n = Number(val);
  if (!Number.isInteger(n)) {
    throw new Error(`Flag --${name} must be an integer, got "${val}".`);
  }
  return n;
}

function parseOptionalId(val) {
  if (val === undefined || val === null || val === "") return undefined;
  if (/^\d+$/.test(String(val))) {
    return Number.parseInt(String(val), 10);
  }
  return String(val);
}

function printOutput(data, asJson, humanLines) {
  if (asJson) {
    process.stdout.write(`${JSON.stringify(data, null, 2)}\n`);
    return;
  }
  if (typeof humanLines === "function") {
    process.stdout.write(`${humanLines(data)}\n`);
  } else {
    process.stdout.write(`${JSON.stringify(data, null, 2)}\n`);
  }
}

export async function runCli(argv = process.argv.slice(2)) {
  const { flags, positionals, multiFlags } = parseArgs(argv);
  const asJson = Boolean(flags.json);
  const command = positionals[0];
  const rest = positionals.slice(1);

  if (flags.version && !command) {
    if (asJson) {
      process.stdout.write(`${JSON.stringify({ name: SERVER_INFO.name, version: VERSION })}\n`);
    } else {
      process.stdout.write(`open-capture ${VERSION}\n`);
    }
    return 0;
  }

  if (!command || flags.help || command === "help") {
    if (asJson) {
      process.stdout.write(
        `${JSON.stringify({ name: SERVER_INFO.name, version: VERSION, usage: HELP_TEXT }, null, 2)}\n`
      );
    } else {
      process.stdout.write(HELP_TEXT);
    }
    return 0;
  }

  switch (command) {
    case "mcp": {
      startMcpServer();
      return null; // keeps event loop open until stdin closes
    }

    case "schema": {
      const { SCREENPLAY_SCHEMA, ANNOTATIONS_SCHEMA } = await import("../schema/screenplay.mjs");
      const schema = flags.annotations ? ANNOTATIONS_SCHEMA : SCREENPLAY_SCHEMA;
      process.stdout.write(`${JSON.stringify(schema, null, 2)}\n`);
      return 0;
    }

    case "doctor": {
      const { detectMediaToolchain } = await import("../media/ffmpeg.mjs");
      const report = await detectMediaToolchain();
      const ready = Boolean(report.ready ?? report.ok);
      const full = {
        version: VERSION,
        node_version: process.version,
        platform: process.platform,
        arch: process.arch,
        ...report,
        ok: ready,
        ready,
      };
      printOutput(full, asJson, (r) => {
        const lines = [
          `open-capture v${r.version} (${r.platform}/${r.arch}, Node ${r.node_version})`,
          `ffmpeg: ${r.ffmpeg?.available ? r.ffmpeg.version || "available" : "MISSING"}`,
          `ffprobe: ${r.ffprobe?.available ? r.ffprobe.version || "available" : "MISSING"}`,
          `ready: ${r.ready ? "yes" : "no"}`,
        ];
        return lines.join("\n");
      });
      return full.ready ? 0 : 1;
    }

    case "record": {
      const { listCaptureSources, recordScreen } = await import("../media/recorder.mjs");
      const output = flags.output;
      if (flags.list || (flags["request-permission"] && !output)) {
        const sources = await listCaptureSources({
          requestPermission: Boolean(flags["request-permission"]),
        });
        printOutput(sources, asJson, (s) => {
          const lines = [
            `Backend: ${s.backend || process.platform} (status: ${s.status || "ok"})`,
            `Screens (${(s.screens || []).length}):`,
            ...(s.screens || []).map((sc) => `  [${sc.id}] ${sc.name || "Display"} ${sc.width}x${sc.height}`),
            `Windows (${(s.windows || []).length}):`,
            ...(s.windows || [])
              .slice(0, 25)
              .map((w) => `  [${w.id}] ${w.app || ""}${w.title ? ` — ${w.title}` : ""} (${w.width}x${w.height})`),
          ];
          return lines.join("\n");
        });
        return 0;
      }

      if (!output) {
        throw new Error("record requires -o <OUTPUT_WEBM> (or pass --list to inspect sources).");
      }

      const fps = parseOptionalInt(flags.fps, "fps") ?? 30;
      if (fps < 1 || fps > 120) {
        throw new Error(`Flag --fps must be between 1 and 120, got ${fps}.`);
      }
      const durationMs = parseOptionalInt(flags["duration-ms"], "duration-ms");
      if (durationMs !== undefined && durationMs < 100) {
        throw new Error(`Flag --duration-ms must be an integer >= 100, got ${durationMs}.`);
      }
      const cursor = flags.cursor ?? "visible";
      if (cursor !== "visible" && cursor !== "hidden") {
        throw new Error(`Invalid --cursor value "${cursor}". Expected "visible" or "hidden".`);
      }

      const result = await recordScreen({
        screen: parseOptionalId(flags.screen),
        window: parseOptionalId(flags.window),
        outputPath: path.resolve(output),
        durationMs,
        fps,
        cursor,
        systemAudio: Boolean(flags["system-audio"]),
      });
      printOutput(result, asJson, (r) => `Recorded ${r.output || path.resolve(output)}`);
      return 0;
    }

    case "screenshot": {
      const output = flags.output;
      if (!output) {
        throw new Error("screenshot requires -o <OUTPUT_PNG>.");
      }
      const cursor = flags.cursor ?? "hidden";
      if (cursor !== "visible" && cursor !== "hidden") {
        throw new Error(`Invalid --cursor value "${cursor}". Expected "visible" or "hidden".`);
      }
      const { takeScreenshot } = await import("../media/recorder.mjs");
      const result = await takeScreenshot({
        screen: parseOptionalId(flags.screen),
        window: parseOptionalId(flags.window),
        outputPath: path.resolve(output),
        cursor,
      });
      printOutput(
        result,
        asJson,
        (r) => `Saved screenshot to ${r.output} (${r.width}x${r.height}, ${r.bytes} bytes)`
      );
      return 0;
    }

    case "annotate": {
      const [inputPng, annotationsJson] = rest;
      const output = flags.output;
      if (!inputPng || !annotationsJson || !output) {
        throw new Error("Usage: open-capture annotate <INPUT_PNG> <ANNOTATIONS_JSON> -o <OUTPUT_PNG>");
      }
      const result = await runAnnotatePng(inputPng, annotationsJson, output);
      printOutput(
        result,
        asJson,
        (r) => `Annotated ${r.output} (${r.width}x${r.height}, ${r.bytes} bytes)`
      );
      return 0;
    }

    case "encode-capture": {
      const [manifestJson] = rest;
      const output = flags.output;
      if (!manifestJson || !output) {
        throw new Error("Usage: open-capture encode-capture <MANIFEST_JSON> [--fps 30] -o <OUTPUT_WEBM>");
      }
      const fps = parseOptionalInt(flags.fps, "fps") ?? 30;
      if (fps < 1 || fps > 120) {
        throw new Error(`Flag --fps must be between 1 and 120, got ${fps}.`);
      }
      const { encodeCdpCapture } = await import("../media/render.mjs");
      const result = await encodeCdpCapture(path.resolve(manifestJson), path.resolve(output), { fps });
      printOutput(result, asJson, (r) => `Encoded CDP capture to ${r.output || path.resolve(output)}`);
      return 0;
    }

    case "inspect": {
      const [videoPath] = rest;
      if (!videoPath) {
        throw new Error("Usage: open-capture inspect <VIDEO>");
      }
      const { inspectVideo } = await import("../media/ffmpeg.mjs");
      const meta = await inspectVideo(path.resolve(videoPath));
      printOutput(
        meta,
        asJson,
        (m) =>
          `${m.path}: ${m.width}x${m.height} @ ${m.fps}fps, ${m.duration_ms}ms, codec=${m.codec}, pix_fmt=${m.pixel_format}, audio_streams=${m.audio_streams}, ${m.bytes} bytes`
      );
      return 0;
    }

    case "validate": {
      const [screenplayJson] = rest;
      if (!screenplayJson) {
        throw new Error("Usage: open-capture validate <SCREENPLAY_JSON>");
      }
      const result = await validateScreenplayEndToEnd(screenplayJson);
      printOutput(result, asJson, (r) => {
        if (r.valid) {
          return `Valid screenplay: story=${r.timeline.story_duration_ms}ms, frames=${r.timeline.total_frames}, events=${r.timeline.mapped_events.length}`;
        }
        const errs = (r.errors || [])
          .map((e) => (typeof e === "string" ? `  - ${e}` : `  - ${e.path || "/"}: ${e.message}`))
          .join("\n");
        return `Invalid screenplay (${r.stage}):\n${errs}`;
      });
      return result.valid ? 0 : 1;
    }

    case "render": {
      const [screenplayJson] = rest;
      const output = flags.output;
      if (!screenplayJson || !output) {
        throw new Error("Usage: open-capture render <SCREENPLAY_JSON> [--format webm|mp4|gif] -o <OUTPUT>");
      }
      if (flags.format && !["webm", "mp4", "gif"].includes(flags.format)) {
        throw new Error(`Invalid --format "${flags.format}". Expected webm, mp4, or gif.`);
      }
      const { renderScreenplay } = await import("../media/render.mjs");
      const result = await renderScreenplay(path.resolve(screenplayJson), path.resolve(output), {
        format: flags.format,
      });
      printOutput(
        result,
        asJson,
        (r) =>
          `Rendered ${r.output} (${r.dimensions?.join("x") || ""}, ${r.duration_ms}ms, ${r.bytes} bytes)`
      );
      return 0;
    }

    case "frame": {
      const [screenplayJson] = rest;
      const output = flags.output;
      const atMs = parseOptionalInt(flags["at-ms"], "at-ms");
      if (!screenplayJson || !output || atMs === undefined || atMs < 0) {
        throw new Error("Usage: open-capture frame <SCREENPLAY_JSON> --at-ms <MS> -o <OUTPUT_PNG>");
      }
      const { renderPreviewFrame } = await import("../media/render.mjs");
      const result = await renderPreviewFrame(path.resolve(screenplayJson), atMs, path.resolve(output));
      printOutput(
        result,
        asJson,
        (r) => `Rendered preview frame at ${r.at_ms}ms to ${r.output} (${r.width}x${r.height})`
      );
      return 0;
    }

    case "stitch": {
      const [beforePath, afterPath] = rest;
      const output = flags.output;
      if (!beforePath || !afterPath || !output) {
        throw new Error(
          "Usage: open-capture stitch <BEFORE> <AFTER> [--before-label Before] [--after-label After] -o <OUTPUT>"
        );
      }
      const result = await runStitchComparison(beforePath, afterPath, output, {
        beforeLabel: flags["before-label"] ?? "Before",
        afterLabel: flags["after-label"] ?? "After",
      });
      printOutput(
        result,
        asJson,
        (r) => `Stitched ${r.mode} comparison to ${r.output} (${r.before_label} | ${r.after_label})`
      );
      return 0;
    }

    case "assess-pr": {
      const changedFiles = [];
      for (const entry of multiFlags.files) {
        for (const item of entry.split(",")) {
          const trimmed = item.trim();
          if (trimmed) changedFiles.push(trimmed);
        }
      }
      for (const item of multiFlags.file) {
        const trimmed = item.trim();
        if (trimmed) changedFiles.push(trimmed);
      }

      let diffText = flags.diff ?? "";
      if (flags["diff-file"]) {
        diffText = await readFile(path.resolve(flags["diff-file"]), "utf8");
      }

      const pref = getAutoCapture();
      const result = assessPrVisualChange({
        title: flags.title ?? "",
        body: flags.body ?? "",
        changedFiles,
        diffText,
        autoCapture: pref.auto_capture,
      });
      printOutput(
        result,
        asJson,
        (r) =>
          `Eligibility: ${r.eligibility} (confidence=${r.confidence}, suggested_format=${r.suggested_format}, recommended_action=${r.recommended_action}, existing_media=${r.has_existing_media})\n` +
          r.reasons.map((reason) => `  - ${reason}`).join("\n")
      );
      return 0;
    }

    case "prefs": {
      const sub = rest[0] || "get";
      if (sub === "get") {
        const state = getAutoCapture();
        printOutput(
          state,
          asJson,
          (s) => `auto_capture: ${s.auto_capture ?? "null"} (${s.label})\nconfig: ${s.config_path}`
        );
        return 0;
      }
      if (sub === "set") {
        const rawMode = rest[1];
        if (rawMode === undefined) {
          throw new Error("Usage: open-capture prefs set <ask|always|never|null|reset|unset>");
        }
        const normalizedMode =
          rawMode === "null" || rawMode === "reset" || rawMode === "unset" ? null : rawMode;
        const state = setAutoCapture(normalizedMode);
        printOutput(
          state,
          asJson,
          (s) => `Updated auto_capture to ${s.auto_capture ?? "null"} (${s.label})\nconfig: ${s.config_path}`
        );
        return 0;
      }
      throw new Error(
        `Unknown prefs subcommand "${sub}". Use "get" or "set <ask|always|never|null|reset|unset>".`
      );
    }

    default:
      throw new Error(`Unknown command "${command}". Run "open-capture --help" for usage.`);
  }
}

function argvWantsJson(argv) {
  let wants = false;
  for (const arg of argv) {
    if (arg === "--") break;
    if (arg === "--json" || arg === "--json=true" || arg === "--json=1") {
      wants = true;
    } else if (arg === "--json=false" || arg === "--json=0") {
      wants = false;
    }
  }
  return wants;
}

if (isDirectExecution(import.meta.url)) {
  runCli()
    .then((code) => {
      if (typeof code === "number" && code !== 0) {
        process.exitCode = code;
      }
    })
    .catch((err) => {
      const wantsJson = argvWantsJson(process.argv.slice(2));
      const message = err instanceof Error ? err.message : String(err);
      if (wantsJson) {
        process.stdout.write(`${JSON.stringify({ ok: false, error: message })}\n`);
      } else {
        process.stderr.write(`Error: ${message}\n`);
      }
      process.exitCode = 1;
    });
}
