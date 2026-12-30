<div align="center">

<img src="./assets/logo.png" alt="" width="96" height="96" />

# Open Capture

**Turn UI changes into review-ready PR demos.**

</div>

Let your coding agent record what you built, edit it into a crisp demo video or Before/After comparison, and get it ready for your pull request — so reviewers see the change without pulling your branch.

`open-capture` is an open-source plugin for **Antigravity, Claude Code, Codex, and Cursor** (plus any MCP-capable coding agent). It records your desktop or browser, zooms into key interactions, speeds past waits, redacts sensitive data, and hands you a local draft to review before anything is posted to a PR.

## See It in Action

Recorded live on **ExcaliFlow** for [PR #1441 (`feat(excaliflow): optional arrow labels`)](https://github.com/Shubhamsaboo/awesome-llm-apps/pull/1441) and posted as a [live PR demo comment](https://github.com/Shubhamsaboo/awesome-llm-apps/pull/1441#issuecomment-7521812718):

[![Watch ExcaliFlow PR #1441 demo video rendered by open-capture](./assets/demo-preview.png)](./assets/demo.mp4)

▶ **[Watch full demo video (`assets/demo.mp4`)](./assets/demo.mp4)**

### Before (`main`) vs. After ([PR #1441](https://github.com/Shubhamsaboo/awesome-llm-apps/pull/1441#issuecomment-7521812718))

![ExcaliFlow Before and After comparison stitched by open-capture](./assets/before-after.png)

When stitching PNGs, Open Capture blends transparent pixels with the comparison background before matching image heights to avoid colored fringes along edges.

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

Uses `plugin.json` + `mcp_config.json` directly:

```bash
mkdir -p ~/.gemini/config/plugins
ln -s /path/to/awesome-llm-apps/plugins/open-capture ~/.gemini/config/plugins/open-capture
```

### Claude Code

Install straight from GitHub (via `.claude-plugin/marketplace.json`):

```bash
claude plugin marketplace add Shubhamsaboo/awesome-llm-apps
claude plugin install open-capture@awesome-llm-apps
```

### Codex

Install straight from GitHub (via `.agents/plugins/marketplace.json`):

```bash
codex plugin marketplace add Shubhamsaboo/awesome-llm-apps
```

Or register the local MCP server directly:

```bash
codex mcp add open-capture -- open-capture mcp
```

### Cursor

Import `https://github.com/Shubhamsaboo/awesome-llm-apps` in **Cursor Dashboard → Settings → Plugins → Import** (uses `.cursor-plugin/marketplace.json`), or add to `.cursor/mcp.json`:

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
