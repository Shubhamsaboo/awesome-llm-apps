# Screenplay v1 Contract Reference

`open-capture` uses a declarative JSON format (**Screenplay v1**, JSON Schema
Draft 2020-12) to describe reproducible, non-destructive video edits. Unknown
keys are rejected at every level (`additionalProperties: false`).

Run `open-capture schema --json` (or MCP tool `capture_schema`) at any time to
fetch the live schema enforced by `src/schema/screenplay.mjs` and
`src/schema/timeline.mjs`.

## Top-Level Structure

| Field | Required | Type | Description |
| :--- | :---: | :--- | :--- |
| `version` | Yes | integer (`1`) | Contract version (must be `1`). |
| `recording` | Yes | `Recording` | Source video path, optional platform, optional dimensions assertion, and recorded interaction events. |
| `edit` | Yes | `Edit` | Clips, cover timestamp, optional crop, camera keyframes, captions, highlights, redactions, optional audio, and visual style. |
| `render` | Yes | `Render` | Output `width`, optional `height`, `fps`, and optional `format` (`"webm"`, `"mp4"`, or `"gif"`). |

## Dual Time Domains & Integer Millisecond Rule

1. **`source_ms` (Raw Recording Clock)**: Milliseconds from frame 0 of
   `recording.path`. Used by `recording.events[]` and `edit.clips[]`.
2. **`story_ms` (Edited Story Clock)**: Milliseconds from the start of the
   assembled story (after trimming and speed multipliers, **before** the cover
   frame is prepended as frame 0). Used by `edit.cover`, `edit.camera`,
   `edit.captions`, `edit.highlights`, and `edit.redactions`.
3. **Integer constraint**: Every timeline timestamp (`source_ms`, `start_ms`,
   `end_ms`, `at_ms`) must satisfy `Number.isSafeInteger`. (By contrast,
   `edit.style.camera_response_ms` accepts any positive finite number `> 0`,
   default `520`, typical editorial range `80..2500`.)

For each clip `{ start_ms, end_ms, speed }`, its story duration is:

```text
clip_story_ms = (end_ms - start_ms) / speed
```

## Section Reference & Exact Validation Rules

### `recording`

- `path` (string, required): Non-empty path relative to `screenplay.json` (or
  relative to the server working directory when passing an inline `{ screenplay }`
  object — prefer absolute paths for inline payloads).
- `platform` (`"macos" | "windows" | "linux" | null`, optional): Required
  **only** when at least one `shortcut` event falls inside a kept `edit.clips`
  interval (`[clip.start_ms, clip.end_ms)`). Trimmed-out shortcuts outside all
  clips do not require `platform`.
- `dimensions` (`{ width, height } | null`, optional): Positive integer
  assertion matching the probed source video `width × height`.
- `events` (`Event[]`, optional): Sorted in non-decreasing integer `source_ms`
  order within `[0, video.duration_ms]`. All points (`position`, `from`, `to`)
  are finite floats inside full uncropped recording bounds
  `[0, video.width] × [0, video.height]`:
  - `move`: `{ type: "move", source_ms, position: { x, y } }`
  - `click`: `{ type: "click", source_ms, position: { x, y }, button?: Button }`
  - `double_click`: `{ type: "double_click", source_ms, position: { x, y }, button?: Button }`
  - `scroll`: `{ type: "scroll", source_ms, position: { x, y } }`
  - `drag`: `{ type: "drag", source_ms, from: { x, y }, to: { x, y }, button?: Button }`
  - `shortcut`: `{ type: "shortcut", source_ms, key: string, modifiers?: string[] }`
    - Canonical `modifiers`: `CMD`, `CTRL`, `ALT`, `SHIFT`, `META` (accepted aliases: `COMMAND`, `CONTROL`, `OPT` / `OPTION`, `SUPER`).
  - `typing`: `{ type: "typing", source_ms, display }` where `display` is one of:
    - `{ mode: "protected" }` -> `"Protected input"`
    - `{ mode: "count", characters: <int >= 1> }` -> `"Typed N chars"`
    - `{ mode: "text", text: "<non-empty>" }` -> literal text (non-sensitive values only)
  - `Button` enum (optional on `click`, `double_click`, `drag`; default `"left"`):
    `"left" | "middle" | "right" | "back" | "forward"`.

### `edit`

- `clips` (`Clip[]`, required, `minItems: 1`): Sorted, non-overlapping half-open
  source intervals `{ start_ms, end_ms, speed?: number }` with
  `0 <= start_ms < end_ms <= video.duration_ms`, `prev.end_ms <= next.start_ms`,
  and `speed` in `[0.1, 100]` (default `1.0`).
  - Total story duration must produce `>= 1` story frame
    (`Math.round((story_duration_ms * render.fps) / 1000) >= 1`) and
    `<= 108,000` **story frames** (`<= 108,001` total frames including frame 0
    cover, equivalent to 1 hour at 30 fps).
- `cover` (`{ at_ms }`, required): Integer timestamp in the half-open interval
  `[0, story_duration_ms)` (`0 <= at_ms < story_duration_ms`). Encoded as frame
  0 (silent when audio is enabled).
- `crop` (`{ x, y, width, height } | null`, optional): **Integer** rectangle
  (`x >= 0`, `y >= 0`, `width >= 1`, `height >= 1`) fitting inside
  `[0, video.width] × [0, video.height]`. When `render.height` is omitted or
  `null`, output aspect ratio is derived from `edit.crop` (or full recording
  dimensions when `crop` is `null`).
- `camera` (`Camera[]`, optional): Sorted keyframes `{ at_ms, center: { x, y }, zoom }`:
  - First keyframe must have `at_ms === 0`.
  - Subsequent keyframes must have **strictly increasing** integer `at_ms`
    (`prev.at_ms < next.at_ms <= story_duration_ms`; duplicate timestamps are
    rejected).
  - `zoom` must be in `[1, 1000]` (recommended editorial range `1.2..2.2`).
  - `center` (`{ x, y }` float) uses **full uncropped recording pixel bounds**
    `[0, video.width] × [0, video.height]`.
- `captions` (`Caption[]`, optional): `{ start_ms, end_ms, text }` with integer
  `0 <= start_ms < end_ms <= Math.ceil(story_duration_ms)`, **non-overlapping**
  intervals (`prev.end_ms <= next.start_ms`), and non-empty trimmed text
  (`text.trim().length >= 1`).
  - Glyph coverage: built-in capsule-SDF vector font supports printable ASCII
    (`0x20–0x7E`) plus 20 UI symbols
    (`⌘ ⇧ ⌥ ⌃ ⏎ ⌫ ⇥ ↑ ↓ ← → » • · — – … × ✓ ␣`); unsupported codepoints render
    as `□`.
- `highlights` (`Overlay[]`, optional): `{ start_ms, end_ms, rect: { x, y, width, height } }`
  with integer `0 <= start_ms < end_ms <= Math.ceil(story_duration_ms)` and
  float `rect` (`x >= 0`, `y >= 0`, `width > 0`, `height > 0`) fitting
  completely inside **full uncropped recording bounds**
  `[0, video.width] × [0, video.height]`.
- `redactions` (`Overlay[]`, optional): Same interval and full-recording bounds
  rules as `highlights`. Opaque `#111318` masks are stamped twice in RGBA space:
  first onto source pixels before Catmull-Rom bicubic resampling, and again onto
  viewport pixels after overlays are drawn. Pad `rect` by `>= 4 px` around
  sensitive text (clamped to recording bounds) to account for `yuv420p` 2×2
  chroma subsampling at mask edges.
- `audio` (`{ source_track: <int >= 0> } | null`, optional): Preserves one
  source audio stream (`source_track < video.audio_streams`). Requires
  contiguous clips (`clips[i].start_ms === clips[i - 1].end_ms`) all at
  `speed === 1`. Omit or set `null` for silent output.
- `style` (optional):
  - `accent`: Hex `#RRGGBB` (default `"#4a8fff"`)
  - `camera_response_ms`: Positive finite number `> 0` (default `520`; typical editorial range `80..2500`)
  - `cursor_size`: Finite number `> 0` and `<= 20` (default `1.0`)
  - `reduced_motion`: Boolean (default `false`)

### `render`

- `width` (integer, required): Even integer in `[2, 16384]`.
- `height` (integer or `null`, optional): Even integer in `[2, 16384]`. Omit or
  pass `null` to derive proportionally from `width` and `edit.crop` (rounded to
  an even integer).
- **Maximum pixel budget**: `outWidth * outHeight <= 33,177,600` pixels (8K UHD
  `7680 × 4320`).
- `fps` (integer, required): Output frame rate in `[1, 240]` (e.g., `24` or `30`).
- `format` (`"webm" | "mp4" | "gif"`, optional): Output container format.
  - **Format resolution precedence**:
    1. Explicit CLI `--format` / MCP `format` argument (overrides both
       `render.format` and the output file extension).
    2. Output file extension (`.webm`, `.mp4`/`.m4v`, `.gif`) and/or
       `render.format` in `screenplay.json` — if both are specified, they must
       agree (conflicting values throw a validation error).
    3. Default `"webm"` when neither `render.format` nor a recognized output
       extension is present.

## Complete Example

Omitting `render.format` lets `-o demo.webm`, `-o demo.mp4`, or `-o demo.gif`
infer the output container without editing `screenplay.json`:

```json
{
  "version": 1,
  "recording": {
    "path": "recording.webm",
    "platform": "macos",
    "dimensions": { "width": 1280, "height": 720 },
    "events": [
      { "type": "move", "source_ms": 0, "position": { "x": 220, "y": 140 } },
      { "type": "shortcut", "source_ms": 600, "modifiers": ["CMD"], "key": "K" },
      { "type": "typing", "source_ms": 1100, "display": { "mode": "count", "characters": 8 } },
      { "type": "click", "source_ms": 1800, "position": { "x": 640, "y": 320 }, "button": "left" }
    ]
  },
  "edit": {
    "clips": [
      { "start_ms": 0, "end_ms": 2600, "speed": 1.0 },
      { "start_ms": 2600, "end_ms": 8600, "speed": 4.0 },
      { "start_ms": 8600, "end_ms": 11000, "speed": 1.0 }
    ],
    "cover": { "at_ms": 5800 },
    "camera": [
      { "at_ms": 0, "center": { "x": 640, "y": 360 }, "zoom": 1.0 },
      { "at_ms": 800, "center": { "x": 640, "y": 300 }, "zoom": 1.45 },
      { "at_ms": 3800, "center": { "x": 640, "y": 360 }, "zoom": 1.0 }
    ],
    "captions": [
      { "start_ms": 0, "end_ms": 2600, "text": "Open the command palette and filter active issues." },
      { "start_ms": 4100, "end_ms": 6400, "text": "Filtered results update without reloading the page." }
    ],
    "highlights": [
      { "start_ms": 1200, "end_ms": 2500, "rect": { "x": 420, "y": 270, "width": 440, "height": 96 } }
    ],
    "redactions": [
      { "start_ms": 0, "end_ms": 6500, "rect": { "x": 1020, "y": 18, "width": 230, "height": 34 } }
    ],
    "style": {
      "accent": "#4a8fff",
      "camera_response_ms": 520,
      "cursor_size": 1.0,
      "reduced_motion": false
    }
  },
  "render": {
    "width": 1280,
    "height": 720,
    "fps": 30
  }
}
```
