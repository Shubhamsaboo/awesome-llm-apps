---
name: capture-video
description: >-
  Records raw demo footage from a desktop display/window or an automated
  Chromium browser session, capturing synchronized pointer and keyboard timing
  for screenplay editing. Use this skill when recording a feature walkthrough,
  bug reproduction, or interactive UI flow with open-capture.
---

# Record Raw Demo Footage

Choose between **browser Chrome DevTools Protocol (CDP) capture** (best for web apps — hidden OS cursor and
synchronized pointer/shortcut timing) and **native OS capture** (best for
desktop apps, simulators, terminals, or macOS system audio).

## 1. Check Toolchain Readiness

Run `capture_doctor` (or `open-capture doctor --json`) first:

- `capture_doctor` (`open-capture doctor`) reports `ready: true` when `ffmpeg`, `ffprobe`, `libvpx-vp9`, and `libopus` are available (Node.js `>= 22` is required by the package).
- `doctor` also reports optional `libx264` (used for `.mp4` encoding and for the intermediate `.mp4` written before 2-pass `.gif` palette conversion), `aac` (required for `.mp4` with audio), and OS native capture helpers.

## 2. Choose the Capture Path

### Path A: Automated Browser Capture (Playwright + CDP)

Preferred for local web servers and web apps because it runs without OS Screen
Recording prompts and captures exact pointer and keyboard coordinates:

1. Import `startCapture` from `<OPEN_CAPTURE_DIR>/src/helpers/cdp-recorder.mjs`
   (where `<OPEN_CAPTURE_DIR>` is the cloned or installed `open-capture`
   repository path) via `pathToFileURL` for zero-setup cross-repo imports, or
   use bare `import { startCapture } from "open-capture/cdp-recorder"` after
   running `npm link open-capture` in the target project. Write frames into a
   unique temporary directory:
   ```js
   import fs from "node:fs/promises";
   import os from "node:os";
   import path from "node:path";
   import { pathToFileURL } from "node:url";

   const { startCapture } = await import(
     pathToFileURL("<OPEN_CAPTURE_DIR>/src/helpers/cdp-recorder.mjs")
   );
   // Or, after `npm link open-capture` in the target project:
   // import { startCapture } from "open-capture/cdp-recorder";

   const captureDir = await fs.mkdtemp(path.join(os.tmpdir(), "open-capture-cdp-"));
   const session = await startCapture(page, captureDir, {
     protectAllTyping: false, // optional: set true to force {"mode":"protected"} on every input
   });

   // Drive interactions with trusted Playwright input (page.click, locator.click,
   // page.mouse, page.keyboard).
   const { manifestPath } = await session.stop("feature-demo", "passed");
   ```
   - **Defaults & optional parameters**: `startCapture` defaults to `hideCursor: true`, `captureKeyboard: true`, `maxWidth: 3200`, `maxHeight: 2000`, `everyNthFrame: 1`, and auto-detected `platform` (`"macos" | "windows" | "linux"`). `session.stop(task?, outcome?)` accepts optional `task` and `outcome` metadata strings stored in `manifest.json`.
   - **Trusted events only**: `cdp-recorder` ignores synthetic DOM events where `event.isTrusted !== true`. Always trigger actions via Playwright's `page.click()`, `locator.click()`, `page.mouse`, and `page.keyboard` APIs rather than `page.evaluate(() => el.click())`.
2. Encode the PNG frame sequence and `manifest.json` into a VP9 WebM video plus
   an adjacent `<output-stem>.json` metadata file (whose `.recording` object
   seeds `screenplay.json`) using `capture_encode_cdp`
   (`{ manifest_path, output, fps: 30 }`) or CLI
   `open-capture encode-capture <manifest.json> --fps 30 -o recording.webm --json`.

### Path B: Native OS Display or Window Capture

Use for native desktop apps, iOS/Android simulators, IDEs, or macOS audio-bearing demos:

1. Enumerate displays and windows with `capture_list_sources` (or
   `open-capture record --list --json`).
2. **OS-Specific Prerequisites & Caveats**:
   - **macOS**:
     - Requires Screen Recording permission and `/usr/bin/swiftc` (Xcode Command Line Tools) for window enumeration. If `status` is `"permission_required"` or `permission_granted` is `false`, call `capture_list_sources` with `request_permission: true` (or `open-capture record --list --request-permission`) once, then ask the user to enable **Screen & System Audio Recording** in **System Settings -> Privacy & Security** and restart the host app if prompted.
     - `--window` video capture crops the display (`avfoundation`) at the window's initial bounds — keep overlapping windows and notifications clear, and do not move or resize the window mid-take.
     - `--system-audio` (`system_audio: true`) requires a virtual audio loopback device (BlackHole, Loopback, or Soundflower); if none is installed, `open-capture` records video with `0` audio streams and emits a warning.
   - **Linux**: X11-only (`$DISPLAY` required; Wayland is not supported by `x11grab`). Uses `xrandr` and `xwininfo` to crop display or window regions; `--system-audio` is unsupported.
   - **Windows**: Uses FFmpeg `gdigrab` for desktop or window capture (`id` or window `title`); `--system-audio` is unsupported.
   - If running inside a sandboxed shell that blocks desktop capture, explain why unsandboxed execution is required and wait for user approval before retrying.
3. **Run a 1–2 Second Smoke Test First**:
   Record a short test clip (`duration_ms: 1500`) and inspect it with
   `capture_inspect_video` (or `open-capture inspect`) to confirm non-zero
   duration, expected dimensions, and non-blank frames before the full take.
4. **Record the Full Take (MCP vs. CLI Concurrency)**:
   - **MCP `capture_record`** (`{ output, screen | window, duration_ms, fps: 30, cursor: "visible" | "hidden", system_audio? }`) **requires** `duration_ms` (`100..300000`) and blocks until recording finishes. Use it when recording self-running animations or user-driven motion.
   - **Driving UI actions during native capture**: Because MCP tool calls block until completion, start the CLI in the background (`open-capture record --window <id> --fps 30 --duration-ms <ms> --cursor visible -o recording.webm --json`, or `node <OPEN_CAPTURE_DIR>/src/cli/index.mjs record ...`), execute the UI steps while it records, and wait for the background CLI process to exit. Interactive CLI users can omit `--duration-ms` (`>= 100` when set) and stop recording with `Ctrl+C` (`SIGINT`).
   - Each recording writes an adjacent `<output-stem>.json` metadata file (whose `.recording` object seeds `screenplay.json`).
   - Set `cursor: "hidden"` only when supplying pointer coordinates in `recording.events` for the synthetic cursor; otherwise keep `cursor: "visible"`.
   - Pass `system_audio: true` / `--system-audio` on macOS only when sound is part of the demo (audio edits require contiguous clips at `speed: 1`).

## 3. Align Event Coordinates & Timestamps

Every event in `recording.events` must use **full recording pixels** and integer
**`source_ms` anchored to frame 0** of the encoded video. Read
[action-timing.md](./references/action-timing.md) for clock anchoring, Retina/DPR
coordinate scaling, and privacy-safe input rules.

## 4. Hand Off to Editing

Verify the raw video with `capture_inspect_video`, then switch to
[`capture-edit`](../capture-edit/SKILL.md) to author `screenplay.json`, apply
zoom, captions, and two-pass redactions, and visually review preview frames. Keep
temporary raw unredacted frame directories (`open-capture-cdp-*`) intact while
iterating, and delete them once the user approves the final rendered output.
