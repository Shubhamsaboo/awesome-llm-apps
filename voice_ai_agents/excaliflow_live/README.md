# ExcaliFlow Live — Talk & Sketch

A voice-controlled [ExcaliFlow](../../advanced_llm_apps/excaliflow/) whiteboard powered by Gemini Live 1 (`gemini-live-1` over WebRTC via the [Gemini Interactions API](https://ai.google.dev/gemini-api/docs/interactions)). Click **Talk & Sketch** and talk through architecture ideas while Gemini sees your live canvas, sketches diagrams, edits them on the fly, and walks you through the result.

## Features

- **Voice sketching & editing:** Draw horizontal or vertical flows, insert boxes into existing arrows, move, align, restyle, group into zones, or point at an element and say *"fix this"*.
- **Collision-free layout & arrow routing:** Automatically routes arrows around boxes, avoids crossings, re-routes live while you drag, and tidies messy boards with one command or click.
- **Guided walkthroughs & video export:** Say *"Walk me through it"* for a narrated box-by-box camera tour (interruptible anytime), or *"Save that as a video"* to download the tour with voice and captions (`.mp4` / `.webm`).
- **Animated flows & studio controls:** Control flow animation speed/style, pulse paths, dark/light theme, grid, zoom, undo/redo, and export to PNG, animated SVG, WebM, or JSON by voice.

## Quick Start

**Requirements:** Node.js 22+, a [Gemini API key](https://aistudio.google.com/) with `gemini-live-1` access, and a full checkout of this repo (the app embeds [`../../advanced_llm_apps/excaliflow/index.html`](../../advanced_llm_apps/excaliflow/index.html)).

```sh
cd voice_ai_agents/excaliflow_live
npm install
cp .env.example .env   # add GEMINI_API_KEY=<your-key>
npm start
```

Open [http://127.0.0.1:4188](http://127.0.0.1:4188) (use `127.0.0.1` or `localhost` so the browser allows mic access, and wear headphones to prevent echo), then click **Talk & Sketch**.

## Environment Variables

| Variable | Default | Description |
| --- | --- | --- |
| `GEMINI_API_KEY` *(or `GOOGLE_API_KEY`)* | *(required)* | Server-side API key used to mint ephemeral Live session tokens. |
| `PORT` | `4188` | Localhost HTTP port. |
| `EXCALIFLOW_LIVE_MODEL` | `gemini-live-1` | Gemini Live Interactions model ID. |

## Project Structure

- [`server.mjs`](./server.mjs) — Localhost HTTP server serving the app, `/canvas.html` (ExcaliFlow + bridge), and ephemeral token endpoints (`/api/live/*`).
- [`client/`](./client/) — Browser WebRTC client, tool runner, voice meter, canvas animations, iframe arrow router, and walkthrough recorder (bundled to `public/dist/` by [`scripts/build-client.mjs`](./scripts/build-client.mjs)).
- [`src/`](./src/) — Prompts and 5-tool schema (`sketch_diagram`, `update_diagram`, `control_canvas`, `pulse_flow`, `walk_through`), graph layout, arrow routing, incremental editing, captions, and tour planner.
- [`public/canvas-bridge.js`](./public/canvas-bridge.js) — Same-origin iframe bridge over ExcaliFlow without modifying `advanced_llm_apps/excaliflow/`.

## Development

```sh
npm run build      # rebuild browser bundles after editing client/ or src/
```

Restart `npm start` after changing `server.mjs` or `src/prompts.mjs`.
