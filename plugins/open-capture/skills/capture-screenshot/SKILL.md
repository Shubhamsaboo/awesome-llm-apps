---
name: capture-screenshot
description: >-
  Captures desktop or browser screenshots, applies visual highlights, captions,
  and privacy redactions, and stitches matched Before/After side-by-side
  comparisons. Use this skill when a static image or comparison proves a UI
  change better than a video.
---

# Capture & Annotate Screenshots

Use this skill for static visual changes (layout, spacing, typography, themes,
badges, error banners) or matched Before/After visual diffs.

## 1. Check Toolchain Readiness

Run `capture_doctor` (or `open-capture doctor --json`) first to confirm Node.js
`>= 22`, `ffmpeg`/`ffprobe`, and OS screenshot helpers:

- **macOS**: Screen Recording permission + `screencapture` (and `/usr/bin/swiftc` for window enumeration).
- **Linux**: X11 session (`$DISPLAY`) + ImageMagick `import` (required for `--window` screenshots) or `scrot` (full-screen capture falls back to `ffmpeg -f x11grab` if `scrot` is absent).
- **Windows**: PowerShell + FFmpeg `gdigrab`.

## 2. Capture the Raw PNG

Choose the appropriate capture source:

- **Native display or window**:
  1. Call `capture_list_sources` (or `open-capture record --list --json`) to
     locate the target `screen` or `window` ID.
  2. On macOS, if `permission_granted` is `false`, call
     `capture_list_sources({ request_permission: true })` (or
     `open-capture record --list --request-permission`) once and ask the user to
     enable **Screen & System Audio Recording** in System Settings before retrying.
  3. Call `capture_screenshot` (`{ output, screen?, window?, cursor? }`) or CLI
     `open-capture screenshot [--screen <id> | --window <id>] --cursor hidden -o raw.png --json`
     (note: `--screen` is only honored on macOS; on Linux both `--screen` and
     `--cursor` are ignored, and on Windows `--screen` is ignored while
     `--cursor` is honored via `gdigrab -draw_mouse`).
- **Browser / Web app**:
  Use Playwright's `page.screenshot({ path: "raw.png" })` at a fixed viewport
  (e.g., `1280x720`) so Before and After frames align pixel-for-pixel.

## 3. Capture Matched Before/After Pairs (When Comparing)

When documenting a fix or redesign:

- Use identical viewport/window dimensions, device scale factor, scroll
  position, theme, and sample data in both `before.png` and `after.png`.
- Use `#ef6b73` (Red) as `accent` on the `before` annotation and `#58c98a`
  (Green) on the `after` annotation.

## 4. Annotate & Redact (`annotations.json`)

### Raw PNG Pixel & HiDPI / Window-Shadow Coordinates

Every `highlights` and `redactions` rectangle (`{ x, y, width, height }`) in
`annotations.json` is validated **strictly** against the decoded PNG's exact
pixel `width × height` — out-of-bounds rectangles (`x + width > pngWidth` or
`y + height > pngHeight`) throw a validation error rather than silently clipping:

- Always read the exact `width` and `height` returned by `capture_screenshot`
  (or inspect the saved PNG's pixel dimensions with Node/Python or `file raw.png`
  after `page.screenshot`) before authoring coordinates.
- **Retina / HiDPI scaling**: On a `2×` Retina display or Playwright
  `deviceScaleFactor: 2` context, physical PNG pixel coordinates are `2×` CSS
  logical coordinates.
- **macOS native window shadow padding**: `screencapture -l <windowId>` includes
  transparent drop-shadow padding around the logical window bounds, so a window
  reported as `800×600` logical points at `2×` scale produces a PNG larger than
  `1600×1200` (e.g., `~1828×1428`). Inspect the raw PNG with your agent's
  image-viewing tool (such as `read_file`) or account for the shadow border
  offset when placing boxes.

### Author & Apply `annotations.json`

Write `annotations.json` (or pass the object directly to `capture_annotate`):

```json
{
  "accent": "#4a8fff",
  "caption": "Filter pill aligns with the search bar",
  "highlights": [
    { "x": 120, "y": 84, "width": 260, "height": 44 }
  ],
  "redactions": [
    { "x": 980, "y": 16, "width": 240, "height": 36 }
  ]
}
```

Apply annotations via:

- **MCP**: `capture_annotate` with `{ input, output, annotations | annotations_path }`
- **CLI**: `open-capture annotate raw.png annotations.json -o annotated.png --json`

Use `capture_schema` with `{ target: "annotations" }` (or
`open-capture schema --annotations --json`) to inspect the annotations schema.

**Redaction ordering**: `open-capture` stamps opaque `#111318` redaction masks
**last**, on top of highlights and captions, so overlapping annotations sit
underneath the mask. Add `>= 4 px` padding around sensitive glyphs (clamped
within `[0, pngWidth] × [0, pngHeight]`).

## 5. Optional Side-by-Side Comparison Image

When sharing where two-column Markdown tables do not render side by side (or
when a single combined diff PNG is preferred), stitch both PNGs together:

- **MCP**: `capture_stitch_comparison` with `{ before, after, output, before_label: "Before", after_label: "After" }`
- **CLI**: `open-capture stitch before.png after.png --before-label Before --after-label After -o comparison.png --json`

## 6. Visually Verify Before Sharing

Inspect the final PNG with your agent's image-viewing tool (such as `read_file`) to confirm:

- Highlight boxes frame the intended controls without clipping adjacent labels
- Captions are legible and do not obscure the subject
- Every redaction covers sensitive text with `>= 4 px` padding on all sides

Once verified, show the local draft to the user and hand off to
[`capture-share`](../capture-share/SKILL.md) only after explicit user approval.
