import { spawn, execFile } from "node:child_process";
import fs from "node:fs";
import fsp from "node:fs/promises";
import path from "node:path";
import crypto from "node:crypto";
import { promisify } from "node:util";
import { getFfmpegPath, inspectVideo } from "./ffmpeg.mjs";
import { getConfigDir } from "../mcp/prefs.mjs";

const execFileAsync = promisify(execFile);
const MAX_STDERR_CHARS = 65536;
const PNG_SIGNATURE = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);

function appendStderr(current, chunk) {
  const next = current + chunk.toString();
  return next.length > MAX_STDERR_CHARS ? next.slice(-MAX_STDERR_CHARS) : next;
}

const MACOS_PERMISSION_REMEDIATION =
  "Grant Screen Recording permission in System Settings > Privacy & Security > Screen & System Audio Recording for your terminal or host app, then restart the app.";

const SWIFT_SOURCES_HELPER_CODE = `import Foundation
import CoreGraphics
import AppKit

let args = CommandLine.arguments
let shouldRequest = args.contains("--request-permission")

var granted = CGPreflightScreenCaptureAccess()
if shouldRequest && !granted {
    granted = CGRequestScreenCaptureAccess()
}

// Map CGDirectDisplayID -> NSScreen localizedName when available
var screenNames: [CGDirectDisplayID: String] = [:]
for screen in NSScreen.screens {
    if let num = screen.deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")] as? NSNumber {
        let did = CGDirectDisplayID(num.uint32Value)
        if #available(macOS 10.15, *) {
            screenNames[did] = screen.localizedName
        }
    }
}

var maxDisplays: UInt32 = 16
var displayIds = [CGDirectDisplayID](repeating: 0, count: Int(maxDisplays))
var displayCount: UInt32 = 0
CGGetActiveDisplayList(maxDisplays, &displayIds, &displayCount)

var screensOut: [[String: Any]] = []
for i in 0..<Int(displayCount) {
    let did = displayIds[i]
    let bounds = CGDisplayBounds(did)
    var scale: Double = 1.0
    var pixelW = Int(bounds.width)
    var pixelH = Int(bounds.height)
    if let mode = CGDisplayCopyDisplayMode(did) {
        pixelW = mode.pixelWidth
        pixelH = mode.pixelHeight
        if bounds.width > 0 {
            scale = (Double(pixelW) / Double(bounds.width) * 100.0).rounded() / 100.0
        }
    }
    let isMain = CGDisplayIsMain(did) != 0
    let defaultName = isMain ? "Display \\(i + 1) (Main)" : "Display \\(i + 1)"
    let name = screenNames[did] ?? defaultName
    screensOut.append([
        "id": Int(did),
        "index": i + 1,
        "name": name,
        "is_main": isMain,
        "x": Int(bounds.origin.x),
        "y": Int(bounds.origin.y),
        "width": Int(bounds.width),
        "height": Int(bounds.height),
        "pixel_width": pixelW,
        "pixel_height": pixelH,
        "scale": scale
    ])
}

var windowsOut: [[String: Any]] = []
let opts: CGWindowListOption = [.optionOnScreenOnly, .excludeDesktopElements]
if let infoList = CGWindowListCopyWindowInfo(opts, kCGNullWindowID) as? [[String: Any]] {
    for item in infoList {
        let layer = (item[kCGWindowLayer as String] as? Int) ?? -1
        if layer != 0 { continue }
        guard let winId = item[kCGWindowNumber as String] as? Int else { continue }
        guard let boundsDict = item[kCGWindowBounds as String] as? [String: Any] else { continue }
        let x = (boundsDict["X"] as? Double) ?? 0
        let y = (boundsDict["Y"] as? Double) ?? 0
        let w = (boundsDict["Width"] as? Double) ?? 0
        let h = (boundsDict["Height"] as? Double) ?? 0
        if w < 10 || h < 10 { continue }
        let app = (item[kCGWindowOwnerName as String] as? String) ?? ""
        let title = (item[kCGWindowName as String] as? String) ?? ""
        windowsOut.append([
            "id": winId,
            "app": app,
            "title": title,
            "x": Int(x),
            "y": Int(y),
            "width": Int(w),
            "height": Int(h)
        ])
    }
}

let payload: [String: Any] = [
    "permission_granted": granted,
    "screens": screensOut,
    "windows": windowsOut
]

if let data = try? JSONSerialization.data(withJSONObject: payload, options: []),
   let str = String(data: data, encoding: .utf8) {
    print(str)
} else {
    fputs("Failed to serialize JSON\\n", stderr)
    exit(1)
}
`;

export function getAdjacentMetadataPath(videoPath) {
  const resolved = path.resolve(videoPath);
  const ext = path.extname(resolved);
  if (ext && /^\.(webm|mp4|mkv|mov|m4v|gif)$/i.test(ext)) {
    return resolved.slice(0, -ext.length) + ".json";
  }
  return `${resolved}.json`;
}

/**
 * Verifies that `outputPath` is not a symbolic link before writing/encoding output.
 */
export async function assertNotSymlinkOutput(outputPath) {
  if (!outputPath || typeof outputPath !== "string") {
    return;
  }
  const resolved = path.resolve(outputPath);
  const outStat = await fsp.lstat(resolved).catch((err) => {
    if (err && err.code === "ENOENT") return null;
    throw err;
  });
  if (outStat && outStat.isSymbolicLink()) {
    throw new Error(`Refusing to write output through symbolic link: ${resolved}`);
  }
}

/**
 * Verifies that neither `outputPath` (when provided) nor `metadataPath` is a symlink,
 * and refuses to overwrite an existing `metadataPath` unless it is already a valid
 * `open-capture` recording metadata sidecar (`{ recording, capture }`).
 */
export async function assertSafeSidecarWrite(metadataPath, outputPath = null, options = {}) {
  if (!metadataPath || typeof metadataPath !== "string") {
    throw new Error("assertSafeSidecarWrite requires a valid metadataPath string.");
  }
  const resolvedMeta = path.resolve(metadataPath);

  await assertNotSymlinkOutput(outputPath);

  const metaStat = await fsp.lstat(resolvedMeta).catch((err) => {
    if (err && err.code === "ENOENT") return null;
    throw err;
  });
  if (!metaStat) {
    return;
  }
  if (metaStat.isSymbolicLink()) {
    throw new Error(`Refusing to write metadata sidecar through symbolic link: ${resolvedMeta}`);
  }
  if (!metaStat.isFile()) {
    throw new Error(`Refusing to overwrite non-file path with metadata sidecar: ${resolvedMeta}`);
  }

  let raw;
  try {
    raw = await fsp.readFile(resolvedMeta, "utf8");
  } catch (err) {
    throw new Error(`Unable to inspect existing file at metadata sidecar path ${resolvedMeta}: ${err.message}`);
  }

  let parsed = null;
  try {
    parsed = JSON.parse(raw);
  } catch {
    throw new Error(
      `Refusing to overwrite existing non-open-capture file at ${resolvedMeta}. Choose a different output filename.`
    );
  }

  const isOpenCaptureSidecar = Boolean(
    parsed &&
      typeof parsed === "object" &&
      !Array.isArray(parsed) &&
      parsed.recording &&
      typeof parsed.recording === "object" &&
      parsed.capture &&
      typeof parsed.capture === "object"
  );
  const isSameSourceCdpManifest = Boolean(
    options?.allowSourceManifestPath &&
      path.resolve(options.allowSourceManifestPath) === resolvedMeta &&
      parsed &&
      typeof parsed === "object" &&
      !Array.isArray(parsed) &&
      Array.isArray(parsed.frames)
  );
  if (!isOpenCaptureSidecar && !isSameSourceCdpManifest) {
    throw new Error(
      `Refusing to overwrite existing JSON file ${resolvedMeta} because it is not an open-capture recording sidecar.`
    );
  }
}

/**
 * Parses `ffmpeg -f avfoundation -list_devices true -i ""` stderr output.
 */
export function parseAvfoundationDevices(stderrText) {
  const video = [];
  const audio = [];
  let section = null;

  for (const rawLine of String(stderrText || "").split(/\r?\n/)) {
    if (/AVFoundation video devices:/i.test(rawLine)) {
      section = "video";
      continue;
    }
    if (/AVFoundation audio devices:/i.test(rawLine)) {
      section = "audio";
      continue;
    }
    const m = rawLine.match(/\[(\d+)\]\s+(.+)$/);
    if (m && section) {
      const entry = { index: Number(m[1]), name: m[2].trim() };
      if (section === "video") video.push(entry);
      else audio.push(entry);
    }
  }
  return { video, audio };
}

async function listAvfoundationDevices() {
  const ffmpegPath = getFfmpegPath();
  try {
    await execFileAsync(ffmpegPath, ["-f", "avfoundation", "-list_devices", "true", "-i", ""], {
      timeout: 10000,
    });
    return { video: [], audio: [] };
  } catch (err) {
    // ffmpeg always exits non-zero when listing avfoundation devices with empty input
    return parseAvfoundationDevices(err.stderr || err.message || "");
  }
}

function assertSecureOwnerOnlyStat(st, targetPath) {
  if (st.isSymbolicLink()) {
    throw new Error(`Refusing to use symlinked helper path: ${targetPath}`);
  }
  if (typeof process.getuid === "function" && st.uid !== process.getuid()) {
    throw new Error(`Helper path ${targetPath} is not owned by current user (uid=${st.uid}).`);
  }
  if ((st.mode & 0o077) !== 0) {
    throw new Error(
      `Helper path ${targetPath} has insecure group/other permissions (${(st.mode & 0o777).toString(8)}).`
    );
  }
}

async function ensureSecureHelperDir(helperDir) {
  await fsp.mkdir(helperDir, { recursive: true, mode: 0o700 });
  const dirStat = await fsp.lstat(helperDir);
  if (dirStat.isSymbolicLink()) {
    throw new Error(`Refusing to use symlinked helper cache directory: ${helperDir}`);
  }
  if (typeof process.getuid === "function" && dirStat.uid !== process.getuid()) {
    throw new Error(`Helper cache directory ${helperDir} is not owned by current user.`);
  }
  if ((dirStat.mode & 0o077) !== 0) {
    await fsp.chmod(helperDir, 0o700);
  }
  const verifiedStat = await fsp.lstat(helperDir);
  assertSecureOwnerOnlyStat(verifiedStat, helperDir);
}

async function ensureMacOsSourcesHelper() {
  const hash = crypto
    .createHash("sha256")
    .update(SWIFT_SOURCES_HELPER_CODE)
    .digest("hex")
    .slice(0, 12);
  const helperDir = path.join(getConfigDir(), "cache", "helpers");
  await ensureSecureHelperDir(helperDir);

  const binPath = path.join(helperDir, `macos-sources-${hash}`);
  const existingStat = await fsp.lstat(binPath).catch((err) => {
    if (err && err.code === "ENOENT") return null;
    throw err;
  });

  if (existingStat) {
    if (
      existingStat.isSymbolicLink() ||
      !existingStat.isFile() ||
      (typeof process.getuid === "function" && existingStat.uid !== process.getuid())
    ) {
      throw new Error(`Refusing to trust insecure helper binary at ${binPath}.`);
    }
    if ((existingStat.mode & 0o077) === 0) {
      return binPath;
    }
    // Untrusted group/world permissions on existing binary: remove and recompile cleanly.
    await fsp.unlink(binPath);
  }

  const buildDir = await fsp.mkdtemp(path.join(helperDir, ".build-"));
  try {
    await fsp.chmod(buildDir, 0o700);
    const srcPath = path.join(buildDir, "helper.swift");
    const modCache = path.join(buildDir, "module-cache");
    const tmpBin = path.join(buildDir, `macos-sources-${hash}.tmp`);

    await fsp.mkdir(modCache, { recursive: true, mode: 0o700 });
    await fsp.writeFile(srcPath, SWIFT_SOURCES_HELPER_CODE, { encoding: "utf8", mode: 0o600 });

    await execFileAsync(
      "/usr/bin/swiftc",
      [
        "-O",
        "-module-cache-path",
        modCache,
        "-framework",
        "CoreGraphics",
        "-framework",
        "AppKit",
        srcPath,
        "-o",
        tmpBin,
      ],
      { timeout: 60000 }
    );

    await fsp.chmod(tmpBin, 0o700);
    const builtStat = await fsp.lstat(tmpBin);
    assertSecureOwnerOnlyStat(builtStat, tmpBin);
    await fsp.rename(tmpBin, binPath);
    return binPath;
  } finally {
    await fsp.rm(buildDir, { recursive: true, force: true }).catch(() => {});
  }
}

async function listMacOsSourcesFallback(helperReason = "macOS sources helper unavailable") {
  const screens = [];
  try {
    const { stdout } = await execFileAsync(
      "/usr/sbin/system_profiler",
      ["SPDisplaysDataType", "-json"],
      { timeout: 15000 }
    );
    const data = JSON.parse(stdout);
    let idx = 0;
    for (const gpu of data.SPDisplaysDataType || []) {
      for (const disp of gpu.spdisplays_ndrvs || []) {
        idx += 1;
        const resStr = disp._spdisplays_pixels || disp._spdisplays_resolution || "";
        const m = resStr.match(/(\d+)\s*x\s*(\d+)/);
        const w = m ? Number(m[1]) : 1920;
        const h = m ? Number(m[2]) : 1080;
        const isRetina = /retina/i.test(disp.spdisplays_display_type || resStr);
        const scale = isRetina ? 2 : 1;
        screens.push({
          id: idx,
          index: idx,
          name: disp._name || `Display ${idx}`,
          x: 0,
          y: 0,
          width: Math.round(w / scale),
          height: Math.round(h / scale),
          pixel_width: w,
          pixel_height: h,
          scale,
        });
      }
    }
  } catch {
    // Fallback to avfoundation screen devices
    const av = await listAvfoundationDevices();
    let idx = 0;
    for (const dev of av.video) {
      if (/capture screen/i.test(dev.name)) {
        idx += 1;
        screens.push({
          id: idx,
          index: idx,
          name: dev.name,
          x: 0,
          y: 0,
          width: 1920,
          height: 1080,
          pixel_width: 1920,
          pixel_height: 1080,
          scale: 1,
        });
      }
    }
  }

  const swiftcAvailable = fs.existsSync("/usr/bin/swiftc");
  const remediation = !swiftcAvailable
    ? "Install Xcode Command Line Tools (`xcode-select --install`) so open-capture can compile the macOS window/display helper."
    : `macOS sources helper failed: ${helperReason}`;

  return {
    backend: "macos",
    status: "helper_unavailable",
    permission_granted: false,
    remediation,
    diagnostics: {
      swiftc_available: swiftcAvailable,
      reason: helperReason,
    },
    screens,
    windows: [],
  };
}

async function listMacOsSources({ requestPermission = false } = {}) {
  if (!fs.existsSync("/usr/bin/swiftc")) {
    return listMacOsSourcesFallback(
      "Swift compiler (/usr/bin/swiftc) is missing; Xcode Command Line Tools are not installed."
    );
  }

  try {
    const binPath = await ensureMacOsSourcesHelper();
    const args = requestPermission ? ["--request-permission"] : [];
    const { stdout } = await execFileAsync(binPath, args, {
      timeout: 15000,
      maxBuffer: 4 * 1024 * 1024,
    });
    const parsed = JSON.parse(stdout);
    const granted = Boolean(parsed.permission_granted);
    const result = {
      backend: "macos",
      status: granted ? "ready" : "permission_required",
      permission_granted: granted,
      screens: (parsed.screens || []).map((s) => {
        const scale = Number(s.scale) > 0 ? Number(s.scale) : 1;
        const width = Number(s.width) || 0;
        const height = Number(s.height) || 0;
        return {
          id: s.id,
          index: s.index,
          name: s.name,
          x: s.x,
          y: s.y,
          width,
          height,
          pixel_width: Number(s.pixel_width) > 0 ? Number(s.pixel_width) : Math.round(width * scale),
          pixel_height:
            Number(s.pixel_height) > 0 ? Number(s.pixel_height) : Math.round(height * scale),
          scale,
        };
      }),
      windows: (parsed.windows || []).map((w) => ({
        id: w.id,
        app: w.app,
        title: w.title,
        x: w.x,
        y: w.y,
        width: w.width,
        height: w.height,
      })),
    };
    if (!granted) {
      result.remediation = MACOS_PERMISSION_REMEDIATION;
    }
    return result;
  } catch (err) {
    return listMacOsSourcesFallback(err instanceof Error ? err.message : String(err));
  }
}

async function listLinuxSources() {
  const screens = [];
  const windows = [];

  try {
    const { stdout } = await execFileAsync("xrandr", ["--query"], { timeout: 10000 });
    let idx = 0;
    for (const line of stdout.split(/\r?\n/)) {
      const m = line.match(
        /^([^\s]+)\s+connected(?:\s+primary)?\s+(\d+)x(\d+)\+(\d+)\+(\d+)/
      );
      if (m) {
        idx += 1;
        screens.push({
          id: idx,
          name: m[1],
          x: Number(m[4]),
          y: Number(m[5]),
          width: Number(m[2]),
          height: Number(m[3]),
          scale: 1,
        });
      }
    }
  } catch {
    // xrandr may not be installed or DISPLAY may be unset
  }

  try {
    const { stdout } = await execFileAsync("xwininfo", ["-root", "-tree"], {
      timeout: 10000,
      maxBuffer: 4 * 1024 * 1024,
    });
    for (const line of stdout.split(/\r?\n/)) {
      const m = line.match(
        /^\s*(0x[0-9a-f]+)\s+"([^"]+)":\s+\("([^"]*)"\s+"([^"]*)"\)\s+(\d+)x(\d+)\+(-?\d+)\+(-?\d+)/i
      );
      if (m) {
        const width = Number(m[5]);
        const height = Number(m[6]);
        if (width >= 20 && height >= 20) {
          windows.push({
            id: m[1],
            app: m[4] || m[3] || "",
            title: m[2],
            x: Number(m[7]),
            y: Number(m[8]),
            width,
            height,
          });
        }
      }
    }
  } catch {
    // Non-fatal
  }

  const hasDisplay = Boolean(process.env.DISPLAY);
  return {
    backend: "linux",
    status: hasDisplay ? "ready" : "display_unavailable",
    permission_granted: hasDisplay,
    screens,
    windows,
  };
}

async function listWindowsSources() {
  const psScript = `
Add-Type -AssemblyName System.Windows.Forms
$screens = [System.Windows.Forms.Screen]::AllScreens | ForEach-Object -Begin { $i = 0 } -Process {
  $i++
  @{
    id = $i
    name = $_.DeviceName
    x = $_.Bounds.X
    y = $_.Bounds.Y
    width = $_.Bounds.Width
    height = $_.Bounds.Height
    scale = 1
  }
}
$windows = Get-Process | Where-Object { $_.MainWindowHandle -ne 0 -and $_.MainWindowTitle } | ForEach-Object {
  @{
    id = [int64]$_.MainWindowHandle
    app = $_.ProcessName
    title = $_.MainWindowTitle
    x = 0
    y = 0
    width = 0
    height = 0
  }
}
@{ screens = @($screens); windows = @($windows) } | ConvertTo-Json -Depth 4
`;
  try {
    const { stdout } = await execFileAsync(
      "powershell",
      ["-NoProfile", "-Command", psScript],
      { timeout: 15000 }
    );
    const parsed = JSON.parse(stdout || "{}");
    return {
      backend: "windows",
      status: "ready",
      permission_granted: true,
      screens: Array.isArray(parsed.screens) ? parsed.screens : [],
      windows: Array.isArray(parsed.windows) ? parsed.windows : [],
    };
  } catch (err) {
    return {
      backend: "windows",
      status: "unavailable",
      permission_granted: false,
      error: err.message,
      screens: [],
      windows: [],
    };
  }
}

/**
 * Lists available screens and windows for native OS capture.
 * Never crashes on denied permissions; returns status: "permission_required" with instructions.
 */
export async function listCaptureSources({ requestPermission = false } = {}) {
  if (process.platform === "darwin") {
    return listMacOsSources({ requestPermission });
  }
  if (process.platform === "win32") {
    return listWindowsSources();
  }
  return listLinuxSources();
}

async function resolveWindowsWindowInput(windowId) {
  if (windowId === undefined || windowId === null) {
    return "desktop";
  }
  const sources = await listWindowsSources();
  const matched = (sources.windows || []).find(
    (w) => String(w.id) === String(windowId) || w.title === String(windowId)
  );
  if (!matched || !matched.title) {
    throw new Error(`Window "${windowId}" not found among visible Windows windows.`);
  }
  return `title=${matched.title}`;
}

function readPngDimensionsFromFile(filePath) {
  const fd = fs.openSync(filePath, "r");
  try {
    const header = Buffer.alloc(24);
    const bytesRead = fs.readSync(fd, header, 0, 24, 0);
    if (
      bytesRead < 24 ||
      !header.subarray(0, 8).equals(PNG_SIGNATURE) ||
      header.toString("ascii", 12, 16) !== "IHDR"
    ) {
      throw new Error(`File is not a valid PNG image: ${filePath}`);
    }
    const width = header.readUInt32BE(16);
    const height = header.readUInt32BE(20);
    if (width <= 0 || height <= 0) {
      throw new Error(`PNG image has invalid dimensions (${width}x${height}): ${filePath}`);
    }
    return { width, height };
  } finally {
    fs.closeSync(fd);
  }
}

/**
 * Captures a static PNG screenshot of a screen or window.
 */
export async function takeScreenshot({
  screen,
  window: windowId,
  outputPath,
  cursor = "hidden",
} = {}) {
  if (!outputPath || typeof outputPath !== "string") {
    throw new Error("takeScreenshot requires outputPath.");
  }
  const resolvedOut = path.resolve(outputPath);
  await assertNotSymlinkOutput(resolvedOut);
  await fsp.mkdir(path.dirname(resolvedOut), { recursive: true });

  if (process.platform === "darwin") {
    const args = ["-x", "-t", "png"];
    if (cursor === "visible") {
      args.push("-C");
    }
    if (windowId !== undefined && windowId !== null) {
      args.push("-l", String(windowId));
    } else if (screen !== undefined && screen !== null && String(screen).trim() !== "") {
      // screencapture -D expects 1-based display index; resolve active display by CGDirectDisplayID or 1-based index
      const screenStr = String(screen).trim();
      const sources = await listMacOsSources();
      const screens = Array.isArray(sources.screens) ? sources.screens : [];
      const foundById = screens.find((s) => String(s.id) === screenStr);
      let displayIdx = null;
      if (foundById) {
        const idxPos = screens.indexOf(foundById);
        displayIdx =
          Number.isInteger(foundById.index) && foundById.index >= 1 ? foundById.index : idxPos + 1;
      } else {
        const numeric = Number(screenStr);
        if (Number.isInteger(numeric) && numeric >= 1 && numeric <= screens.length) {
          const byIndex = screens.find((s) => Number(s.index) === numeric) || screens[numeric - 1];
          displayIdx =
            byIndex && Number.isInteger(byIndex.index) && byIndex.index >= 1
              ? byIndex.index
              : numeric;
        }
      }
      if (displayIdx === null) {
        throw new Error(`Display "${screen}" not found.`);
      }
      args.push("-D", String(displayIdx));
    }
    args.push(resolvedOut);

    try {
      await execFileAsync("/usr/sbin/screencapture", args, { timeout: 30000 });
    } catch (err) {
      throw new Error(
        `macOS screencapture failed: ${err.stderr || err.message}. ${MACOS_PERMISSION_REMEDIATION}`
      );
    }
  } else if (process.platform === "linux") {
    const display = process.env.DISPLAY || ":0.0";
    const ffmpegPath = getFfmpegPath();
    if (windowId !== undefined && windowId !== null) {
      try {
        await execFileAsync("import", ["-window", String(windowId), resolvedOut], {
          timeout: 30000,
        });
      } catch {
        throw new Error(
          "Window screenshot on Linux requires ImageMagick 'import' to be installed."
        );
      }
    } else {
      try {
        await execFileAsync("scrot", [resolvedOut], { timeout: 30000 });
      } catch {
        await execFileAsync(
          ffmpegPath,
          ["-y", "-v", "error", "-f", "x11grab", "-i", display, "-frames:v", "1", resolvedOut],
          { timeout: 30000 }
        );
      }
    }
  } else {
    // Windows fallback via ffmpeg gdigrab
    const ffmpegPath = getFfmpegPath();
    const input = await resolveWindowsWindowInput(windowId);
    await execFileAsync(
      ffmpegPath,
      [
        "-y",
        "-v",
        "error",
        "-f",
        "gdigrab",
        "-draw_mouse",
        cursor === "hidden" ? "0" : "1",
        "-i",
        input,
        "-frames:v",
        "1",
        resolvedOut,
      ],
      { timeout: 30000 }
    );
  }

  const stat = await fsp.stat(resolvedOut).catch(() => null);
  if (!stat || stat.size === 0) {
    throw new Error(
      `Screenshot produced an empty or missing file at ${resolvedOut}. ${
        process.platform === "darwin" ? MACOS_PERMISSION_REMEDIATION : ""
      }`
    );
  }

  const { width, height } = readPngDimensionsFromFile(resolvedOut);
  return {
    output: resolvedOut,
    width,
    height,
    bytes: stat.size,
  };
}

/**
 * Records a screen or window to VP9 WebM via FFmpeg native capture devices,
 * supporting graceful SIGINT/AbortSignal finalization and writing an adjacent
 * screenplay-ready `<output>.json` metadata file.
 */
export async function recordScreen({
  screen,
  window: windowId,
  outputPath,
  durationMs,
  fps = 30,
  cursor = "visible",
  systemAudio = false,
  audioDevice,
  signal,
} = {}) {
  if (!outputPath || typeof outputPath !== "string") {
    throw new Error("recordScreen requires outputPath.");
  }
  if (durationMs !== undefined && durationMs !== null) {
    const numericDuration = Number(durationMs);
    if (!Number.isFinite(numericDuration) || numericDuration < 100) {
      throw new Error(
        `recordScreen durationMs must be a finite number >= 100ms (got ${String(durationMs)}).`
      );
    }
  }

  const resolvedOut = path.resolve(outputPath);
  const metadataPath = getAdjacentMetadataPath(resolvedOut);
  await assertSafeSidecarWrite(metadataPath, resolvedOut);
  await fsp.mkdir(path.dirname(resolvedOut), { recursive: true });

  const targetFps = Math.max(1, Math.min(120, Math.round(Number(fps) || 30)));
  const ffmpegPath = getFfmpegPath();
  const diagnostics = {
    platform: process.platform,
    requested_fps: targetFps,
    cursor,
    system_audio: Boolean(systemAudio),
    warnings: [],
  };

  const args = ["-y", "-v", "error"];
  let platformLabel = "linux";
  let cropFilter = null;

  if (process.platform === "darwin") {
    platformLabel = "macos";
    const sources = await listMacOsSources();
    if (sources.status === "helper_unavailable") {
      const helperMsg =
        sources.diagnostics?.reason ||
        sources.remediation ||
        "macOS sources helper is unavailable.";
      diagnostics.helper_status = "helper_unavailable";
      diagnostics.helper_reason = helperMsg;
      if (windowId !== undefined && windowId !== null) {
        throw new Error(
          `Cannot record macOS window ${windowId} because the native sources helper is unavailable (${helperMsg}).`
        );
      }
      diagnostics.warnings.push(
        `macOS sources helper unavailable (${helperMsg}); proceeding with direct AVFoundation screen capture.`
      );
    } else if (!sources.permission_granted) {
      throw new Error(
        `Screen Recording permission is not granted. ${MACOS_PERMISSION_REMEDIATION}`
      );
    }

    const avDevices = await listAvfoundationDevices();
    const screenDevices = avDevices.video.filter((d) => /capture screen/i.test(d.name));

    let chosenScreenIdx = 0;
    let chosenScreen = sources.screens[0] || null;

    if (windowId !== undefined && windowId !== null) {
      const win = sources.windows.find((w) => String(w.id) === String(windowId));
      if (!win) {
        throw new Error(`Window ID ${windowId} not found among visible macOS windows.`);
      }
      // Choose screen with largest intersection with the window bounds (or containing its center)
      let bestIdx = -1;
      let bestOverlap = 0;
      for (let i = 0; i < sources.screens.length; i++) {
        const s = sources.screens[i];
        const ox = Math.max(0, Math.min(win.x + win.width, s.x + s.width) - Math.max(win.x, s.x));
        const oy = Math.max(0, Math.min(win.y + win.height, s.y + s.height) - Math.max(win.y, s.y));
        const area = ox * oy;
        if (area > bestOverlap) {
          bestOverlap = area;
          bestIdx = i;
        }
      }
      if (bestIdx >= 0) {
        chosenScreenIdx = bestIdx;
        chosenScreen = sources.screens[bestIdx];
      }

      const scale = Number(chosenScreen?.scale) > 0 ? Number(chosenScreen.scale) : 1;
      const screenX = Number(chosenScreen?.x) || 0;
      const screenY = Number(chosenScreen?.y) || 0;
      const screenPixelW =
        Number(chosenScreen?.pixel_width) > 0
          ? Number(chosenScreen.pixel_width)
          : Math.round((Number(chosenScreen?.width) || 0) * scale);
      const screenPixelH =
        Number(chosenScreen?.pixel_height) > 0
          ? Number(chosenScreen.pixel_height)
          : Math.round((Number(chosenScreen?.height) || 0) * scale);

      const rawLeft = Math.round((win.x - screenX) * scale);
      const rawTop = Math.round((win.y - screenY) * scale);
      const rawRight = Math.round((win.x + win.width - screenX) * scale);
      const rawBottom = Math.round((win.y + win.height - screenY) * scale);

      const winLeft = Math.max(0, Math.min(screenPixelW, rawLeft));
      const winTop = Math.max(0, Math.min(screenPixelH, rawTop));
      const winRight = Math.max(0, Math.min(screenPixelW, rawRight));
      const winBottom = Math.max(0, Math.min(screenPixelH, rawBottom));

      const cw = Math.floor((winRight - winLeft) / 2) * 2;
      const ch = Math.floor((winBottom - winTop) / 2) * 2;
      if (cw < 2 || ch < 2) {
        throw new Error(
          `Window ID ${windowId} is off-screen (visible intersection ${winRight - winLeft}x${winBottom - winTop}px).`
        );
      }

      cropFilter = `crop=${cw}:${ch}:${winLeft}:${winTop}`;
      diagnostics.window_id = win.id;
      diagnostics.window_crop = { x: winLeft, y: winTop, width: cw, height: ch };
    } else if (screen !== undefined && screen !== null && String(screen).trim() !== "") {
      const screenStr = String(screen).trim();
      const idxById = sources.screens.findIndex((s) => String(s.id) === screenStr);
      if (idxById >= 0) {
        chosenScreenIdx = idxById;
        chosenScreen = sources.screens[idxById];
      } else {
        const numeric = Number(screenStr);
        if (Number.isInteger(numeric) && numeric >= 1 && numeric <= sources.screens.length) {
          chosenScreenIdx = numeric - 1;
          chosenScreen = sources.screens[chosenScreenIdx];
        } else {
          throw new Error(`Display "${screen}" not found.`);
        }
      }
    }

    const avVideoDevice =
      screenDevices[chosenScreenIdx]?.index ?? screenDevices[0]?.index ?? 1;
    let avInputSpec = `${avVideoDevice}:none`;

    if (systemAudio || audioDevice !== undefined) {
      let avAudioIdx = null;
      if (audioDevice !== undefined && audioDevice !== null) {
        avAudioIdx = String(audioDevice);
      } else {
        // Look for virtual/system loopback audio device (BlackHole, ScreenCapture, Soundflower)
        const loopback = avDevices.audio.find((a) =>
          /blackhole|loopback|soundflower|system|virtual/i.test(a.name)
        );
        if (loopback) {
          avAudioIdx = String(loopback.index);
        } else {
          diagnostics.warnings.push(
            "No virtual system audio loopback device found (e.g. BlackHole); recording video without system audio."
          );
        }
      }
      if (avAudioIdx !== null) {
        avInputSpec = `${avVideoDevice}:${avAudioIdx}`;
        diagnostics.audio_device_index = avAudioIdx;
      }
    }

    diagnostics.avfoundation_input = avInputSpec;
    args.push(
      "-f",
      "avfoundation",
      "-framerate",
      String(targetFps),
      "-capture_cursor",
      cursor === "hidden" ? "0" : "1",
      "-i",
      avInputSpec
    );
  } else if (process.platform === "win32") {
    platformLabel = "windows";
    if (systemAudio) {
      diagnostics.warnings.push(
        "System audio capture is not automatically available with Windows gdigrab; recording video without system audio."
      );
    }
    const input = await resolveWindowsWindowInput(windowId);
    args.push(
      "-f",
      "gdigrab",
      "-framerate",
      String(targetFps),
      "-draw_mouse",
      cursor === "hidden" ? "0" : "1",
      "-i",
      input
    );
  } else {
    platformLabel = "linux";
    if (systemAudio) {
      diagnostics.warnings.push(
        "System audio capture is not automatically available with Linux x11grab; recording video without system audio."
      );
    }
    const display = process.env.DISPLAY || ":0.0";
    let x11VideoSize = null;
    let x11Input = display;

    if (windowId !== undefined && windowId !== null) {
      const sources = await listLinuxSources();
      const targetStr = String(windowId);
      const win = (sources.windows || []).find(
        (w) => String(w.id).toLowerCase() === targetStr.toLowerCase() || w.title === targetStr
      );
      if (!win) {
        throw new Error(`Window "${windowId}" not found among visible Linux X11 windows.`);
      }
      const rawX = Math.round(Number(win.x) || 0);
      const rawY = Math.round(Number(win.y) || 0);
      const grabX = Math.max(0, rawX);
      const grabY = Math.max(0, rawY);
      const visW = Math.round(Number(win.width) || 0) - (grabX - rawX);
      const visH = Math.round(Number(win.height) || 0) - (grabY - rawY);
      const w = Math.floor(visW / 2) * 2;
      const h = Math.floor(visH / 2) * 2;
      if (w < 2 || h < 2) {
        throw new Error(`Window "${windowId}" has invalid or off-screen geometry (${visW}x${visH}).`);
      }
      x11VideoSize = `${w}x${h}`;
      x11Input = `${display}+${grabX},${grabY}`;
      diagnostics.window_id = win.id;
    } else if (screen !== undefined && screen !== null) {
      const sources = await listLinuxSources();
      const targetStr = String(screen);
      const scr = (sources.screens || []).find(
        (s) => String(s.id) === targetStr || s.name === targetStr
      );
      if (!scr) {
        throw new Error(`Screen "${screen}" not found among connected Linux X11 displays.`);
      }
      const grabX = Math.max(0, Math.round(Number(scr.x) || 0));
      const grabY = Math.max(0, Math.round(Number(scr.y) || 0));
      const w = Math.max(2, Math.floor((Number(scr.width) || 0) / 2) * 2);
      const h = Math.max(2, Math.floor((Number(scr.height) || 0) / 2) * 2);
      x11VideoSize = `${w}x${h}`;
      x11Input = `${display}+${grabX},${grabY}`;
      diagnostics.screen_id = scr.id;
    }

    args.push(
      "-f",
      "x11grab",
      "-framerate",
      String(targetFps),
      "-draw_mouse",
      cursor === "hidden" ? "0" : "1"
    );
    if (x11VideoSize) {
      args.push("-video_size", x11VideoSize);
    }
    args.push("-i", x11Input);
  }

  if (durationMs !== undefined && durationMs !== null) {
    args.push("-t", (Number(durationMs) / 1000).toFixed(3));
  }

  // Ensure even dimensions for yuv420p VP9
  const vfParts = [];
  if (cropFilter) vfParts.push(cropFilter);
  vfParts.push("scale=trunc(iw/2)*2:trunc(ih/2)*2");
  args.push("-vf", vfParts.join(","));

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
    "5",
    "-deadline",
    "realtime",
    "-pix_fmt",
    "yuv420p"
  );

  if (diagnostics.audio_device_index !== undefined) {
    args.push("-c:a", "libopus", "-b:a", "128k", "-ar", "48000");
  } else {
    args.push("-an");
  }

  args.push(resolvedOut);

  const startedAt = new Date().toISOString();
  const proc = spawn(ffmpegPath, args, { stdio: ["pipe", "ignore", "pipe"] });
  proc.stdin.on("error", () => {});
  let stderr = "";
  proc.stderr.on("data", (d) => {
    stderr = appendStderr(stderr, d);
  });

  let stopping = false;
  let forceKillTimer = null;
  const requestGracefulStop = () => {
    if (stopping || proc.exitCode !== null) return;
    stopping = true;
    try {
      if (proc.stdin && !proc.stdin.destroyed && !proc.stdin.writableEnded) {
        proc.stdin.write("q\n");
        proc.stdin.end();
      }
    } catch {
      // Ignore write error
    }
    try {
      proc.kill("SIGINT");
    } catch {
      // Ignore signal error
    }
    forceKillTimer = setTimeout(() => {
      if (proc.exitCode === null) {
        try {
          proc.kill("SIGKILL");
        } catch {
          // Ignore signal error
        }
      }
    }, 5000);
    if (typeof forceKillTimer.unref === "function") {
      forceKillTimer.unref();
    }
  };

  const onSigInt = () => requestGracefulStop();
  const onSigTerm = () => requestGracefulStop();
  process.on("SIGINT", onSigInt);
  process.on("SIGTERM", onSigTerm);

  const onAbort = () => requestGracefulStop();
  if (signal) {
    if (signal.aborted) requestGracefulStop();
    else signal.addEventListener("abort", onAbort, { once: true });
  }

  const exitInfo = await new Promise((resolve, reject) => {
    proc.on("error", reject);
    proc.on("close", (code, sig) => resolve({ code, sig }));
  }).finally(() => {
    if (forceKillTimer) {
      clearTimeout(forceKillTimer);
      forceKillTimer = null;
    }
    process.off("SIGINT", onSigInt);
    process.off("SIGTERM", onSigTerm);
    if (signal) signal.removeEventListener("abort", onAbort);
  });

  // FFmpeg exits with 0 or 255 on graceful SIGINT/SIGTERM/'q' stop
  const okExit =
    exitInfo.code === 0 ||
    (stopping &&
      (exitInfo.code === 255 || exitInfo.sig === "SIGINT" || exitInfo.sig === "SIGTERM"));
  if (!okExit) {
    throw new Error(
      `FFmpeg screen recording failed (code ${exitInfo.code}, signal ${exitInfo.sig}): ${stderr.trim()}`
    );
  }

  const meta = await inspectVideo(resolvedOut);
  await assertSafeSidecarWrite(metadataPath, resolvedOut);
  const metadataPayload = {
    recording: {
      path: path.basename(resolvedOut),
      platform: platformLabel,
      dimensions: {
        width: meta.width,
        height: meta.height,
      },
      events: [],
    },
    capture: {
      started_at: startedAt,
      finished_at: new Date().toISOString(),
      duration_ms: meta.duration_ms,
      fps: meta.fps,
      codec: meta.codec,
      pixel_format: meta.pixel_format,
      audio_streams: meta.audio_streams,
      bytes: meta.bytes,
      diagnostics,
    },
  };

  await fsp.writeFile(metadataPath, JSON.stringify(metadataPayload, null, 2) + "\n", "utf8");

  return {
    output: resolvedOut,
    metadata_path: metadataPath,
    width: meta.width,
    height: meta.height,
    duration_ms: meta.duration_ms,
    fps: meta.fps,
    codec: meta.codec,
    pixel_format: meta.pixel_format,
    audio_streams: meta.audio_streams,
    bytes: meta.bytes,
    recording: metadataPayload.recording,
    diagnostics,
  };
}
