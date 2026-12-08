<div align="center">

<img src="./assets/logo.png" alt="" width="96" height="96" />

# Open Capture

**Turn UI changes into review-ready PR demos.**  
Let your coding agent record what you built, edit it into a crisp demo video or Before/After comparison, and get it ready for your pull request — so reviewers see the change without pulling your branch.

</div>

`open-capture` is an open-source plugin for **Antigravity, Claude Code, Codex, Cursor, Gemini CLI, and Windsurf**. It records your desktop or browser, zooms into key interactions, speeds past waits, redacts sensitive data, and hands you a local draft to review before anything is posted to a PR.

## See It in Action

Record the app or UI feature you built and drop a polished demo or Before/After comparison straight into your PR — so reviewers see the change without checking out your branch.

Below is a real PR demo recorded on **ExcaliFlow** for [`Shubhamsaboo/awesome-llm-apps#1441`](https://github.com/Shubhamsaboo/awesome-llm-apps/pull/1441) (*optional `yes`/`no` arrow labels on decision branches*) and rendered by `open-capture`:

<video src="./assets/demo.mp4" controls muted playsinline width="100%">
  <a href="./assets/demo.mp4">Watch ExcaliFlow PR #1441 demo (MP4)</a>
</video>

### Before (`main`) vs. After (`PR #1441`)

![ExcaliFlow Before and After comparison stitched by open-capture](./assets/before-after.png)

## Highlights

- **Zero npm dependencies**: Pure Node.js (`>= 22`) ESM + system `ffmpeg`/`ffprobe`, with built-in PNG codec, vector font renderer, and 2D RGBA compositor.
- **Declarative Screenplay v1**: Reproducible JSON edits with smooth zoom, synthetic cursor & click ripples, keyboard badges, `>>` speedups, captions, highlights, and cover frames.
- **Two-pass privacy redaction**: Opaque `#111318` masks applied before resampling and again after overlays — zero pixel bleed across zooms.
- **Multi-format export**: Render VP9 `.webm`, H.264 `.mp4`, or `.gif`, plus stitch Before/After PNGs or videos side by side.

## Prerequisites

- **Node.js** `>= 22`
- **FFmpeg** and **ffprobe** on `PATH` (`brew install ffmpeg` on macOS, `sudo apt install ffmpeg` on Linux)
- **Screen Recording permission** on macOS (for desktop/window capture)

```bash
node src/cli/index.mjs doctor --json
```

## Quick Start

```bash
cd /path/to/open-capture && npm link
```

### Antigravity

```bash
mkdir -p ~/.gemini/config/plugins
ln -s /path/to/open-capture ~/.gemini/config/plugins/open-capture
```

### Claude Code

```bash
claude mcp add open-capture -- open-capture mcp
# or load as a plugin (includes skills/):
claude --plugin-dir /path/to/open-capture
```

### Codex

```bash
codex mcp add open-capture -- open-capture mcp
```

### Cursor, Gemini CLI, Windsurf, or Any MCP Client

```json
{
  "mcpServers": {
    "open-capture": {
      "command": "open-capture",
      "args": ["mcp"]
    }
  }
}
```

## Bundled Skills

| Skill | Purpose |
| :--- | :--- |
| [`capture-plan`](./skills/capture-plan/SKILL.md) | Drafts a 3-step shot list and checks for sensitive data. |
| [`capture-video`](./skills/capture-video/SKILL.md) | Native OS capture or Playwright CDP browser recording. |
| [`capture-edit`](./skills/capture-edit/SKILL.md) | `screenplay.json` authoring (zoom, speedups, captions, redactions) and frame review. |
| [`capture-screenshot`](./skills/capture-screenshot/SKILL.md) | Capture, annotate, redact, and stitch Before/After screenshots. |
| [`capture-share`](./skills/capture-share/SKILL.md) | Format and upload user-approved media to GitHub PRs and GitLab MRs. |
| [`capture-pr-offer`](./skills/capture-pr-offer/SKILL.md) | Local PR visual-change heuristics and `ask` / `always` / `never` preferences. |
