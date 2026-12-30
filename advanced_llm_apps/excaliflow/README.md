# ✏️ ExcaliFlow canvas and MCP setup

**[Start with ExcaliFlow Live](../../voice_ai_agents/excaliflow_live/)** to draw by hand or turn on **Talk & Sketch** for voice editing and narrated walkthroughs. Both use the canvas in this folder.

Use this guide to connect AI agents to the canvas through a client that supports [MCP Apps](https://github.com/modelcontextprotocol/ext-apps) or run the canvas on its own without installing dependencies. To move a drawing between the studio and ExcaliFlow Live, use **More actions → Save Scene** and **Load Scene** with the same `.excaliflow` file.

## Quick Start

Requires **Node.js 18+**.

### 1. Interactive MCP App (Any MCP Apps Client)

Works with any client that supports the [MCP Apps](https://github.com/modelcontextprotocol/ext-apps) (`ui://`) spec — including **Claude**, **ChatGPT**, **Antigravity**, **VS Code**, and others.

```sh
git clone --depth 1 https://github.com/Shubhamsaboo/awesome-llm-apps.git
cd awesome-llm-apps/advanced_llm_apps/excaliflow/mcp-app
npm install
npm run print-config
```

- `npm install` automatically builds the self-contained offline MCP App bundle (`dist/excaliflow-mcp-app.html`).
- `npm run print-config` prints a ready-to-paste JSON snippet using your exact local paths and Node runtime (works on macOS, Linux, Windows, and with `nvm` / `fnm` / `volta`):

```json
{
  "mcpServers": {
    "excaliflow": {
      "command": "/path/to/node",
      "args": ["/path/to/awesome-llm-apps/advanced_llm_apps/excaliflow/mcp-app/server.mjs"]
    }
  }
}
```

Merge the `"excaliflow"` entry into your client's existing `"mcpServers"` config (or paste the whole block if empty), then restart your client. Keep the cloned folder in place (or re-run `npm run print-config` if you move it).

> **Antigravity shortcut:** Instead of editing JSON, run `npm run install-antigravity` to auto-install the plugin into `~/.gemini/config/plugins/excaliflow/` (no restart needed; also enables the live side pane and left sidebar). Remove anytime with `npm run uninstall-antigravity`.

**Try asking your agent:**
- *"Draw an animated RAG pipeline in ExcaliFlow and pulse a query from User."*
- *"Patch the diagram to add a Redis cache and a reranker."*
- *"Pulse the data flow starting from the API Gateway."*

---

### 2. Standalone Web Studio (Zero Dependencies)

No `npm install` required:

```sh
git clone --depth 1 https://github.com/Shubhamsaboo/awesome-llm-apps.git
cd awesome-llm-apps/advanced_llm_apps/excaliflow
npm start
```

Open **http://localhost:3000** in your browser (or open `index.html` directly if you don't need AI suggestions; set `PORT=3001` if port 3000 is busy).

*(Optional)* Set `GEMINI_API_KEY` before running `npm start` to enable AI next-step node suggestions in the standalone studio (requires `npm start`, not `file://`):
```sh
# macOS / Linux
GEMINI_API_KEY="your-key" npm start

# Windows PowerShell
$env:GEMINI_API_KEY="your-key"; npm start
```

Set `GEMINI_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, or `OLLAMA_BASE_URL` to choose a provider. If more than one is set, the server uses that order.
Use `GEMINI_MODEL`, `OPENAI_MODEL`, `ANTHROPIC_MODEL`, or `OLLAMA_MODEL` to override its model. The defaults are `gemini-helium`, `gpt-4o-mini`, `claude-haiku-5-5`, and `llama3.2`.

---

## Using the MCP App

Once connected, your AI agent gets four diagramming tools and renders an interactive canvas directly inside the conversation:

| Tool | What it does |
| --- | --- |
| `draw_diagram` | Creates a complete diagram from nodes, edges, and optional group zones with automatic layout, collision-free routing, and centered framing. |
| `patch_diagram` | Incrementally adds, updates, or removes nodes, edges, and zones. Omit `direction` to keep manual elbow bends. Setting `direction` to `LR` or `TB` rebuilds the layout and resets manual bends because their coordinates belong to the previous layout. |
| `pulse_flow` | Fires a live causal data pulse starting from any node so you can watch how a request or event propagates through the system. |
| `open_excaliflow` | Opens the interactive studio canvas (or reloads any saved diagram by ID). |

### Always Editable, Auto-Synced
- **Edit directly in chat:** Drag shapes, double-click any label to rename it, or sketch new nodes right inside the interactive card — no manual "Edit" or "Sync" button needed.
- **Automatic chat sync:** Canvas edits auto-save and attach back to the conversation context so your next message (*"refactor the two boxes I just moved"*) immediately knows what you changed.
- **Stable diagram elements:** Reused node, connector, or zone IDs receive an unused suffix, so adding and later removing an element preserves the existing diagram. Tool responses report the resulting IDs for follow-up edits.
- **1-click full studio:** Click **Open in ExcaliFlow** on any diagram card to pop it out into a full browser tab with live two-way sync.

### Where Are Diagrams Saved?
- **MCP App:** Saved in `mcp-app/.data/diagrams` by default (gitignored). Pass `"--data_dir=/your/path"` in `args` or set `EXCALIFLOW_DATA_DIR` to store them elsewhere (plugin installs such as Antigravity store them in managed plugin data, preserved across updates and uninstalls).
- **Standalone Web Studio:** Stored in browser `localStorage` (independent from MCP storage); use **Export** to save `.excaliflow` / `.excalidraw` files to disk.

---

## Features

- **Excalidraw-grade hand-drawn look (100% offline):** Embedded `Excalifont` typography, crisp neutral ink labels, soft pastel fills, hachure textures, and smooth cubic S-curve connectors.
- **Smart auto-layout & collision-free routing:** Automatically picks horizontal (`LR`) or vertical (`TB`) orientation to fit the viewport, prevents overlapping zones, and routes feedback/skip arrows cleanly around nodes.
- **Live animated arrows:** Watch comets, pulses, neon streaks, or dashed streams travel along arrows in causal order.
- **Elbow arrows that avoid blocks:** Elbow arrows add bends to route around rectangles, ellipses, diamonds, and sticky notes. Drag a segment handle to adjust the route. Use **Reset route** in the arrow toolbar or properties panel to restore automatic routing. Manual endpoint attachments stay fixed, and saved diagrams retain manual route adjustments.
- **Sequence diagrams:** Pass `participants` and `messages` to `draw_diagram` for "who calls whom, in what order": headers in a row, dashed lifelines, messages top to bottom, self-call loops, and dashed replies.
- **Black-and-white palette:** `palette: "mono"` inks every shape, line and zone in one color for black-and-white docs; export the PNG from the canvas.
- **Optional arrow labels:** Name a branch or loop ("yes", "no", "on failure") with a short label on the arrow's midpoint. Double-click an arrow to add or edit it; agents pass `label` on an edge. The arrow stays one unbroken stroke underneath.
- **Fast diagram building:** Press `Tab` or click a `+` port on any selected shape to add and connect the next step, or drop a shape onto an existing arrow to split it.
- **Multi-canvas tabs:** Work across multiple tabs in the standalone studio and fork diagrams side-by-side.
- **Warm white & dark black canvas + rich export:** Switch between warm white and dark black canvases; export **2x PNG**, **Animated SVG**, **60fps WebM video**, or `.excaliflow` / `.excalidraw` JSON.

---

## Keyboard Shortcuts (Standalone & Full Studio)

| Shortcut | Action |
| --- | --- |
| `V` or `1` | Select, move, resize shapes, or bend arrows |
| `H` or `Space + Drag` | Pan around the canvas |
| `R` or `2` | Rectangle |
| `D` or `3` | Diamond / Decision |
| `O` or `4` | Circle / Ellipse |
| `A` or `5` | Animated Arrow |
| `P` or `7` | Freehand Pen |
| `T` or `8` | Text |
| `N` or `9` | Sticky Note |
| `K` | Laser Pointer |
| `E` or `0` | Eraser |
| `Q` | Keep selected tool active (Tool Lock) |
| `Tab` | Add and connect the next shape |
| `Double-click` | Add a node on empty canvas, edit text, or label an arrow |
| `Alt/Option + Double-click` | Straighten an arrow |
| `Alt / Option + Drag` | Duplicate selection while dragging |
| `⌥T` (`Alt + T`) | Create a new blank canvas tab (standalone) |
| `⌥[` / `⌥]` (`Alt + [` / `]`) | Step to previous / next canvas tab (standalone) |
| `⌥1` – `⌥9` (`Alt + 1..9`) | Switch directly to canvas tab 1–9 (standalone) |
| `Ctrl/⌘ + Z` / `Ctrl/⌘ + Shift + Z` | Undo / Redo. Selecting a shape without moving it keeps Redo available. |
| `Ctrl/⌘ + D` | Duplicate selection |
| `Ctrl/⌘ + \` | Show or hide the left style panel |

---

## Project Structure

```text
excaliflow/
├── index.html                        Single-file ExcaliFlow engine (shared by standalone + MCP App)
├── server.js                         Zero-dependency local server + optional Gemini /api/suggest-next
├── verify.js                         Standalone automated verification suite (15 suites)
├── package.json                      Standalone scripts (`npm start`, `npm test`)
├── README.md
└── mcp-app/
    ├── server.mjs                    Stdio MCP server + localhost two-way studio bridge
    ├── mcp-bridge.mjs                MCP Apps UI bridge (auto-sync, inline/fullscreen/pane modes)
    ├── build-app.mjs                 Single-file bundler (inlines ../index.html + bridge + Excalifont)
    ├── verify-mcp.mjs                MCP protocol, layout geometry & regression test suite
    ├── package.json                  MCP scripts (`build`, `verify`, `print-config`, `install-antigravity`)
    ├── assets/
    │   └── Excalifont-Regular.woff2  Offline hand-drawn font embedded into the MCP bundle
    └── plugin/
        ├── plugin.json               Plugin manifest & suggested prompts
        ├── assets/logo.svg           App icon
        └── install-antigravity.mjs   Cross-platform config printer & Antigravity plugin installer
```

---

## Troubleshooting

- **"MCP App bundle not found":** Run `npm run build` inside `mcp-app/` (this also runs automatically during `npm install` and `npm run print-config`).
- **Updated the repo with `git pull`?** Run `cd mcp-app && npm install` (updates dependencies and rebuilds the bundle), then restart your MCP client (in Antigravity, re-run `npm run install-antigravity` and restart `excaliflow_excaliflow` in **MCP Servers** settings).
- **Using `nvm` / `fnm` / Windows?** Always use `npm run print-config` (or `npm run install-antigravity`) — it writes the absolute path to your active Node binary so GUI apps never fail with `node: command not found`.

---

## Development & Verification

Run both verification suites after making changes:

```sh
# From advanced_llm_apps/excaliflow/ — standalone studio checks (15 suites)
npm test

# Rebuild MCP bundle + run MCP protocol, layout geometry & regression checks
cd mcp-app
npm run build && npm run verify
```

Licensed under the repository's [Apache-2.0 license](../../LICENSE).
