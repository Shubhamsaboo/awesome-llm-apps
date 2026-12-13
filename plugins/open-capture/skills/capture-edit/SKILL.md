---
name: capture-edit
description: >-
  Turns a raw screen or browser recording into a review-ready demo video using a
  declarative Screenplay v1 JSON file with smooth camera zoom, speedups,
  concise captions, highlights, two-pass privacy redactions, and cover frame
  selection. Use this skill after recording raw footage to inspect, edit,
  validate, render, and visually review a demo video.
---

# Edit & Render a Demo Video

Follow this repeatable workflow to transform raw footage into a review-ready
demo video.

## 1. Inspect the Source Recording & Metadata

1. Run `capture_inspect_video` (`{ path }`) or CLI
   `open-capture inspect recording.webm --json` to confirm exact `width`,
   `height`, `duration_ms`, `fps`, and `audio_streams`.
2. Read the adjacent `<recording-stem>.json` metadata sidecar emitted by
   `capture_encode_cdp` or `capture_record`, and copy its `.recording` object
   (`{ path, platform, dimensions, events }`) directly into `screenplay.json`
   as `"recording"`. Do **not** copy the sibling `"capture"` object into
   `screenplay.json` — Screenplay v1 rejects unknown keys at every level.
3. To verify exact field constraints, call `capture_schema`
   (`{ target: "screenplay" }`) or `open-capture schema --json`, or read
   [screenplay-contract.md](./references/screenplay-contract.md).

## 2. Author `screenplay.json` (Screenplay v1)

### Time Domains & Integer Timestamps

Keep the two time domains strictly separated:

- **`source_ms`** (raw recording clock, frame 0 = `0` ms): `recording.events`
  and `edit.clips`.
- **`story_ms`** (post-cut, post-speedup clock): `edit.cover`, `edit.camera`,
  `edit.captions`, `edit.highlights`, and `edit.redactions`.
- **Integer timestamps vs. `camera_response_ms`**: Every timeline timestamp
  (`source_ms`, `start_ms`, `end_ms`, `at_ms`) must be a non-negative
  **integer** (`Number.isSafeInteger`), while `edit.style.camera_response_ms`
  accepts any positive finite number (`> 0`, default `520`). When aligning
  `story_ms` keyframes or overlays to `timeline.mapped_events[].story_ms` after
  speedups, round fractional values with `Math.round()`.

### Editorial Guidelines

- **Trim & Speed Up Idle Spans (`edit.clips`)**: Cut dead setup/teardown time.
  Accelerate slow loading or build waits with `speed > 1` (e.g., `4.0`–`8.0`,
  allowed range `0.1..100`); `open-capture` draws a `>>` fast-forward indicator
  (plus elapsed source seconds when a contiguous accelerated span exceeds 10 s).
- **Camera Framing (`edit.camera`)**: Start a keyframe at `at_ms: 0` (usually
  `zoom: 1.0`), keep `at_ms` strictly increasing, zoom gently (recommended
  editorial range 1.2–2.2; schema range 1..1000) onto the active region during key
  interactions, then
  return to `zoom: 1.0` for context. Set `style.reduced_motion: true` when a
  static accessibility-friendly camera is requested.
- **Simplified Technical English (`ASD-STE100`) Captions (`edit.captions`)**:
  Write short, non-overlapping (`prev.end_ms <= next.start_ms`) captions (`<= 65`
  characters, active voice, present tense, one concrete action per caption). Use
  printable ASCII (`0x20–0x7E`) plus the 20 supported UI symbols
  (`⌘ ⇧ ⌥ ⌃ ⏎ ⌫ ⇥ ↑ ↓ ← → » • · — – … × ✓ ␣`). Example: `"Select the filter pill
  to clear active tags."`
- **Semantic Accent (`edit.style.accent`)**:
  - `#4a8fff` (Blue) — feature showcase (default)
  - `#ef6b73` (Red) — bug reproduction
  - `#58c98a` (Green) — verified fix
- **Highlights (`edit.highlights`)**: Frame the active UI element briefly
  (`1200`–`2500 ms`) with padding around the control, keeping `rect` clamped
  within `[0, recordingWidth] × [0, recordingHeight]` (full uncropped recording
  pixels, even when `edit.crop` is set).
- **Two-Pass Privacy Redactions (`edit.redactions`)**: Cover every email, token,
  secret, or personal detail across the full story interval where it appears.
  `open-capture` stamps opaque `#111318` masks onto source RGBA pixels **before**
  Catmull-Rom bicubic resampling and stamps them **again** onto viewport RGBA
  pixels **after** overlays are drawn. Add `>= 4 px` padding around redacted
  glyphs (to avoid `yuv420p` 2×2 chroma subsampling edge averaging), and clamp
  the padded `rect` inside `[0, recordingWidth] × [0, recordingHeight]`.
- **Privacy-Safe Typing Badges (`recording.events`)**: Use
  `{"mode": "protected"}` for passwords/secrets or `{"mode": "count",
  "characters": N}` for general typing. Only use `{"mode": "text", "text":
  "..."}` for explicitly non-sensitive synthetic text.
- **Cover Frame (`edit.cover.at_ms`)**: Pick an integer story timestamp strictly
  `< story_duration_ms` (for example,
  `Math.max(0, Math.floor(story_duration_ms) - 100)` for the final held state).
  It is prepended as frame 0 so GitHub/GitLab thumbnails show the outcome
  without shifting authored `story_ms` timestamps.
- **Optional Audio (`edit.audio`)**: Verify `audio_streams > 0` from
  `capture_inspect_video` before setting `{"source_track": 0}`. Audio requires
  **contiguous clips all at `speed: 1`**; the prepended cover frame is silent.

## 3. Validate Before Rendering

Call `capture_validate_screenplay` (`{ screenplay_path }` or `{ screenplay }`)
or CLI `open-capture validate screenplay.json --json`.

- When passing an inline `{ screenplay }` object instead of `{ screenplay_path }`,
  set `recording.path` to an **absolute path** (relative paths resolve against
  the MCP server's working directory when no screenplay file path is given).
- Fix every reported schema or timeline error before rendering.
- Read `timeline.mapped_events` and `timeline.segments` (`storyStartMs` /
  `storyEndMs`) to verify that `story_ms` captions, camera moves, highlights,
  and redactions align with recorded actions.

## 4. Render & Visually Review

1. Render the video with `capture_render_demo`
   (`{ screenplay_path | screenplay, output, format? }`) or CLI
   `open-capture render screenplay.json [--format webm|mp4|gif] -o demo.webm --json`.
   - Omit `render.format` in `screenplay.json` so the output file extension
     (`-o demo.webm`, `-o demo.mp4`, `-o demo.gif`) infers the container
     automatically without format conflicts.
   - Use `webm` (VP9 + Opus, default) for GitHub/GitLab PRs, `mp4` (H.264 + AAC)
     for Safari/Slack/Notion, or `gif` for short inline diffs.
2. Render 2–4 preview frames using `capture_render_frame`
   (`{ screenplay_path | screenplay, at_ms, output }`) or CLI
   `open-capture frame screenplay.json --at-ms <ms> -o preview.png --json`,
   including:
   - The cover timestamp (`edit.cover.at_ms`)
   - A zoomed-in interaction frame
   - Every frame containing a privacy redaction
3. Inspect each preview PNG with your agent's image-viewing tool (such as
   `read_file`) to verify framing, caption legibility,
   highlight alignment, and redaction margins. Iterate on `screenplay.json`
   until every check passes.
4. Present the local draft to the user, wait for explicit approval before
   running [`capture-share`](../capture-share/SKILL.md), and clean up any
   temporary raw unredacted frame directories (`open-capture-cdp-*`) once the
   final render is approved.
