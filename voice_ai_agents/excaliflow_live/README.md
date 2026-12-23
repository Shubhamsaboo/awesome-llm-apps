# ExcaliFlow Live

**You talk. It draws.** Describe a system and watch Gemini Live sketch it on the whiteboard. Drag a box by hand, point to it and say “Make this blue,” or ask for a narrated walkthrough.

## Quick Start

Use **Node.js 22+** and a full checkout of this repository. From the repository root, run the following commands.

```sh
cd voice_ai_agents/excaliflow_live
npm install
npm start
```

Open [http://127.0.0.1:4188](http://127.0.0.1:4188). You can draw, edit, animate and export diagrams without an API key.

## Turn on voice

Click **Voice** next to **Flow** in the top toolbar to show or hide the voice controls. This setting is saved in your browser. On your first visit the controls appear if a Gemini key is configured. Only **Talk & Sketch** starts a microphone session.

1. Get a [Gemini API key](https://aistudio.google.com/) with access to `gemini-live-1`. Copy [`.env.example`](.env.example) to `.env` in this directory if you don't already have one. Set `GEMINI_API_KEY` there. **Set up voice** shows this reminder on the whiteboard.
2. Restart the server with `npm start`, refresh the page and click **Talk & Sketch**. Allow microphone access.
3. Try “Draw a client connected to an API and a database.” Then say “Put Redis between the API and the database.”
4. Say “Walk me through it” to hear the explanation or “Save that as a video” for a narrated recording with captions.

Use **Mute** to pause your microphone or **End** to finish a session. Switching **Voice** off also ends the session and brings back the canvas tabs. Your diagram stays open.

The whiteboard routes arrows as you move shapes. Try “Group the API and database into a backend zone” or “Pulse the flow from the client.” Export a PNG, animated SVG or WebM, or download a narrated tour with captions as MP4 or WebM.

## Use your existing diagrams

- **Open a saved drawing.** Choose **More actions → Load Scene** and select your `.excaliflow` file. Use **Save Scene** to take it back to the [standalone canvas](../../advanced_llm_apps/excaliflow/#2-standalone-web-studio-zero-dependencies). Different browser addresses have separate local saves.
- **Connect AI agents via MCP.** Follow the [MCP setup guide](../../advanced_llm_apps/excaliflow/#1-interactive-mcp-app-any-mcp-apps-client) to let agents draw and edit diagrams in a compatible client. Voice runs in the browser whiteboard. To continue an MCP diagram by voice, click **Open in ExcaliFlow**, save the scene and load it here.

## Environment Variables

| Variable | Default | Description |
| --- | --- | --- |
| `GEMINI_API_KEY` *(or `GOOGLE_API_KEY`)* | *(optional)* | Required only for voice. The server uses it to mint temporary Gemini Live session tokens. |
| `PORT` | `4188` | Localhost HTTP port. |
| `EXCALIFLOW_LIVE_MODEL` | `gemini-live-1` | Gemini Live Interactions model ID. |

## Project Structure

Voice uses Gemini Live 1 over WebRTC through the [Gemini Interactions API](https://ai.google.dev/gemini-api/docs/interactions). The [shared canvas](../../advanced_llm_apps/excaliflow/index.html) handles drawing and scene files.

- [`server.mjs`](./server.mjs) — Localhost HTTP server serving the app, `/canvas.html` (ExcaliFlow + bridge), and ephemeral token endpoints (`/api/live/*`).
- [`client/`](./client/) — Browser WebRTC client, tool runner, voice meter, canvas animations, iframe arrow router, and walkthrough recorder (bundled to `public/dist/` by [`scripts/build-client.mjs`](./scripts/build-client.mjs)).
- [`src/`](./src/) — Prompts and 5-tool schema (`sketch_diagram`, `update_diagram`, `control_canvas`, `pulse_flow`, `walk_through`), graph layout, arrow routing, incremental editing, captions, and tour planner.
- [`public/canvas-bridge.js`](./public/canvas-bridge.js) — Same-origin iframe bridge over ExcaliFlow without modifying `advanced_llm_apps/excaliflow/`.

## Development

```sh
npm run build      # rebuild browser bundles after editing client/ or src/
```

Restart `npm start` after changing `server.mjs` or `src/prompts.mjs`.
