# Action Timing & Coordinate Normalization Reference

When `open-capture` composes synthetic cursors, click ripples, highlights,
redactions, and camera zooms, every point and rectangle in `screenplay.json`
must share **one coordinate space** (full decoded video pixels) and **one
integer source clock** (`source_ms`, anchored to frame 0 of the recording).

## Clock Anchoring (`source_ms`)

- `source_ms = 0` is the presentation timestamp of **frame 0** of the encoded
  recording (`recording.path`).
- Every `source_ms` must be a **non-negative integer** (`Number.isSafeInteger`),
  sorted in non-decreasing order within `[0, video.duration_ms]`.
- **CDP browser captures (`src/helpers/cdp-recorder.mjs`)**:
  - Browser DOM events record `epochSeconds = (performance.timeOrigin + event.timeStamp) / 1000`.
  - CDP screencast frames record `metadata.timestamp` (Unix epoch seconds).
  - `capture_encode_cdp` (`open-capture encode-capture`) anchors `firstFrameEpochSeconds` at frame 0 and computes:
    ```text
    source_ms = clamp(round((event.epochSeconds - firstFrameEpochSeconds) * 1000), 0, duration_ms)
    ```
  - Events preceding frame 0 are **clamped to `0`** (never dropped by timestamp). During normalization, sub-16 ms / `< 3 px` duplicate `move` jitter is coalesced, intermediate `pointermove` samples during a `drag` are folded into the `drag` event, a trailing `click` within `<= 80 ms` and `<= 6 px` of a completed `drag` is suppressed, and up to two preceding `click` events within `400 ms` and `<= 8 px` are coalesced on `double_click`.
- **Native recordings with external automation**:
  - Stamp `t0 = Date.now()` right as recording starts, or align against a visual cue in the raw video by extracting frames directly with `ffmpeg` (for example, `ffmpeg -ss 00:00:01.200 -i recording.webm -frames:v 1 cue.png` — note that `capture_render_frame` operates on an authored `screenplay.json` in `story_ms`, not raw unedited footage).
  - Round every manual `source_ms` to a non-negative **integer**, and clamp all event coordinates to `[0, videoWidth] × [0, videoHeight]`.

## Coordinate Scaling (CSS / Logical Points -> Video Pixels)

> [!NOTE]
> For Playwright CDP captures, `capture_encode_cdp` performs all CSS-to-video pixel scaling automatically from `manifest.json` geometry and writes the normalized `.recording` payload into the adjacent `<output-stem>.json` metadata file. Manual scaling below is only needed when authoring events for native recordings or custom scripts.

Never paste raw CSS `clientX`/`clientY` or logical desktop points into
`screenplay.json` without scaling them to the encoded `width × height` reported
by `capture_inspect_video`.

### Web / Browser Captures

Given viewport CSS dimensions `(viewportWidth, viewportHeight)` and decoded
video pixel dimensions `(videoWidth, videoHeight)`:

```text
scaleX = videoWidth / viewportWidth
scaleY = videoHeight / viewportHeight

pixelX = clamp(clientX * scaleX, 0, videoWidth)
pixelY = clamp(clientY * scaleY, 0, videoHeight)
```

### Native Display & Window Captures

Retrieve the source's logical bounds from `capture_list_sources`
(`open-capture record --list --json`), and inspect `(videoWidth, videoHeight)`
with `capture_inspect_video`. Note per-OS field availability: `scale` is
reported on `screens`, `pixel_width`/`pixel_height` are reported on macOS
`screens`, and Windows `windows` report `0×0` bounds (`Get-Process` does not
expose window geometry). Always guard `source.width > 0 && source.height > 0`
before dividing:

```text
if (source.width > 0 && source.height > 0) {
  pixelX = clamp((screenPointX - source.x) * (videoWidth / source.width), 0, videoWidth)
  pixelY = clamp((screenPointY - source.y) * (videoHeight / source.height), 0, videoHeight)
}
```

Record `recording.dimensions = { width: videoWidth, height: videoHeight }` in
`screenplay.json` so `capture_validate_screenplay` asserts that authored
coordinates match the actual video dimensions.

## Privacy-Safe Keyboard & Typing Rules

- **Trusted events required**: `cdp-recorder` only records events with
  `event.isTrusted === true`. Use Playwright's real input drivers (`page.click`,
  `locator.click`, `page.mouse`, `page.keyboard`), never synthetic DOM dispatch.
- **Automatic sensitive-field protection**: `cdp-recorder` automatically marks
  typing inside `input[type="password"]`, autocomplete password/credit-card/OTP
  fields, `input` or `<textarea>` elements matching secret/token/API-key/CVV/SSN
  hints, Shadow DOM sensitive inputs, and `[data-sensitive]` elements (or all
  inputs when `protectAllTyping: true`) as `{"mode": "protected"}`. It also
  suppresses chorded `Alt` / `Option` / `AltGr` character leaks inside sensitive
  fields so typed characters are not emitted as `shortcut` events.
- **Manual typing event modes**:
  - `{"mode": "protected"}` — renders `"Protected input"` (hides both characters and length; required for passwords, tokens, and secrets).
  - `{"mode": "count", "characters": 12}` — renders `"Typed 12 chars"` (safe default for general user text).
  - `{"mode": "text", "text": "status:open"}` — renders literal text; use **only** for verified, non-sensitive synthetic demo inputs.

## Event Schema & Shortcut Modifiers

For the full schema of all 7 supported `recording.events` types (`move`,
`click`, `double_click`, `scroll`, `drag`, `shortcut`, `typing`) and button
enums, see [screenplay-contract.md](../../capture-edit/references/screenplay-contract.md).

When authoring `shortcut` events, `recording.platform` (`"macos" | "windows" | "linux"`)
is required whenever the shortcut falls inside a kept clip. Use canonical
uppercase modifier tokens in `modifiers`:

- Canonical tokens: `CMD`, `CTRL`, `ALT`, `SHIFT`, `META`
- Accepted aliases (normalized by the renderer): `COMMAND` -> `CMD`, `CONTROL` -> `CTRL`, `OPT` / `OPTION` -> `ALT`, `SUPER` -> `META`
