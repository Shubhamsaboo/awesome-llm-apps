# ✏️ ExcaliFlow — Hand-Drawn Animated Diagrams & MCP App

**Hand-drawn system diagrams with live animated data flows** — available both as a **zero-dependency standalone web studio** and as an **interactive MCP App** for hosts that support the [MCP Apps](https://github.com/modelcontextprotocol/ext-apps) UI spec (such as **Antigravity**, **Claude**, and **VS Code**).

Sketch AI agents, RAG pipelines, and microservices with Excalidraw-style hand-drawn shapes, smooth S-curve routing, and live animated arrows — then edit diagrams directly in chat with automatic sync, or export crisp 2x PNGs, Animated SVGs, and 60fps WebM videos.

---

## Quick Start (Pick How You Want to Use It)

Requires **Node.js 18+**.

### Option 1: Interactive MCP App in Antigravity (Recommended — ~30s)

```sh
git clone --depth 1 https://github.com/Shubhamsaboo/awesome-llm-apps.git
cd awesome-llm-apps/advanced_llm_apps/excaliflow/mcp-app
npm install
npm run install-antigravity
```

- `npm install` automatically builds the self-contained offline MCP App bundle (`dist/excaliflow-mcp-app.html`).
- `npm run install-antigravity` installs the plugin into `~/.gemini/config/plugins/excaliflow/` using your exact Node runtime path (works on macOS, Linux, Windows, and with `nvm` / `fnm` / `volta`).
- **No restart needed** — Antigravity discovers the plugin automatically.
- **Keep this cloned folder in place** — the installed plugin runs `mcp-app/server.mjs` directly from it. If you move the folder later, re-run `npm run install-antigravity`.

**Try it right away in Antigravity:**
- Ask in chat: *"Draw an animated RAG pipeline in ExcaliFlow and pulse a query from User."*
- Follow up: *"Patch the diagram to add a Redis cache and a reranker."*
- Or open **ExcaliFlow** directly from the side pane **`+`** menu or left sidebar.

To remove the plugin later (your saved diagrams stay safe):
```sh
npm run uninstall-antigravity
```

---

### Option 2: Other MCP Apps Hosts (Claude, VS Code, etc.)

Requires an MCP host that supports the [MCP Apps](https://github.com/modelcontextprotocol/ext-apps) (`ui://`) UI spec.

```sh
git clone --depth 1 https://github.com/Shubhamsaboo/awesome-llm-apps.git
cd awesome-llm-apps/advanced_llm_apps/excaliflow/mcp-app
npm install
npm run print-config
```

`npm run print-config` prints a ready-to-paste JSON snippet with your exact local paths:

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

Merge the `"excaliflow"` entry into your host's existing `"mcpServers"` object (e.g. `claude_desktop_config.json` or `.vscode/mcp.json`) — or paste the whole block if the file is empty — then restart the host. Keep the cloned folder in place (or re-run `npm run print-config` if you move it).

> **Surface note:** Every MCP Apps host renders the full interactive ExcaliFlow canvas inline in chat. Antigravity additionally supports opening it in the live **side pane** and **left sidebar**.

---

### Option 3: Standalone Web Studio (Zero Dependencies)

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

---

## Using the MCP App

Once connected, your AI agent gets four diagramming tools:

| Tool | What it does |
| --- | --- |
| `draw_diagram` | Creates a complete diagram from nodes, edges, and optional group zones with automatic layout, collision-free routing, and centered framing. |
| `patch_diagram` | Incrementally adds, updates, or removes nodes, edges, and zones on an existing diagram without redrawing from scratch. |
| `pulse_flow` | Fires a live causal data pulse starting from any node so you can watch how a request or event propagates through the system. |
| `open_excaliflow` | Opens the interactive studio in the side pane (`aux_pane`) or full-page sidebar (`global`), or reloads any saved diagram. |

### Always Editable, Auto-Synced
- **Edit directly in chat:** Drag shapes, double-click any label to rename it, or sketch new nodes right inside the inline card or side pane — no manual "Edit" or "Sync" button needed.
- **Automatic chat sync:** Your canvas edits auto-save and attach back to the conversation context so your next message (*"refactor the two boxes I just moved"*) immediately knows what you changed.
- **1-click full studio:** Click **Open in ExcaliFlow** on any diagram card to pop it out into a full browser tab with live two-way sync.

### Where Are Diagrams Saved?
- **Antigravity MCP App:** Saved in Antigravity's managed plugin data directory (`--data_dir=${PLUGIN_DATA}`), preserved across updates and uninstalls.
- **Other MCP Apps hosts:** Saved in `mcp-app/.data/diagrams` by default (gitignored). Pass `"--data_dir=/your/path"` in `args` or set `EXCALIFLOW_DATA_DIR` to store them elsewhere.
- **Standalone Web Studio:** Stored in browser `localStorage` (independent from MCP storage); use **Export** to save `.excaliflow` / `.excalidraw` files to disk.

---

## Features

- **Excalidraw-grade hand-drawn look (100% offline):** Embedded `Excalifont` typography, crisp neutral ink labels, soft pastel fills, hachure textures, and smooth cubic S-curve connectors.
- **Smart auto-layout & collision-free routing:** Automatically picks horizontal (`LR`) or vertical (`TB`) orientation to fit the viewport, prevents overlapping zones, and routes feedback/skip arrows cleanly around nodes.
- **Live animated arrows:** Watch comets, pulses, neon streaks, or dashed streams travel along arrows in causal order.
- **Fast diagram building:** Press `Tab` or click a `+` port on any selected shape to add and connect the next step, or drop a shape onto an existing arrow to split it.
- **Multi-canvas tabs & templates:** Work across multiple tabs in the standalone studio, fork diagrams side-by-side, or start from built-in templates (**AI Agent Swarm**, **RAG Pipeline**, **How Browsers Work**, **Microservices**).
- **Light & dark canvas + rich export:** Switch between white, warm paper, dark slate, and OLED black canvases; export **2x PNG**, **Animated SVG**, **60fps WebM video**, or `.excaliflow` / `.excalidraw` JSON.

---

## Keyboard Shortcuts (Standalone & Side Pane)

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
| `Double-click` | Add a node on empty canvas, edit text, or straighten an arrow |
| `Alt / Option + Drag` | Duplicate selection while dragging |
| `⌥T` (`Alt + T`) | Create a new blank canvas tab (standalone) |
| `⌥[` / `⌥]` (`Alt + [` / `]`) | Step to previous / next canvas tab (standalone) |
| `⌥1` – `⌥9` (`Alt + 1..9`) | Switch directly to canvas tab 1–9 (standalone) |
| `Ctrl/⌘ + Z` / `Ctrl/⌘ + Shift + Z` | Undo / Redo |
| `Ctrl/⌘ + D` | Duplicate selection |
| `Ctrl/⌘ + \` | Show or hide the left style panel |

---

## Project Structure

```text
excaliflow/
├── index.html                        Single-file ExcaliFlow engine (shared by standalone + MCP App)
├── server.js                         Zero-dependency local server + optional Gemini /api/suggest-next
├── verify.js                         Standalone automated verification suite (12/12 checks)
├── package.json                      Standalone scripts (`npm start`, `npm test`)
├── README.md
└── mcp-app/
    ├── server.mjs                    Stdio MCP server + localhost two-way studio bridge
    ├── mcp-bridge.mjs                MCP Apps UI bridge (auto-sync, inline/side-pane/global modes)
    ├── build-app.mjs                 Single-file bundler (inlines ../index.html + bridge + Excalifont)
    ├── verify-mcp.mjs                MCP protocol, layout geometry & regression test suite
    ├── package.json                  MCP scripts (`build`, `verify`, `install-antigravity`, `print-config`)
    ├── assets/
    │   └── Excalifont-Regular.woff2  Offline hand-drawn font embedded into the MCP bundle
    └── plugin/
        ├── plugin.json               Antigravity plugin manifest & suggested prompts
        ├── assets/logo.svg           Plugin & sidebar icon
        └── install-antigravity.mjs   Cross-platform 1-command installer & config printer
```

---

## Troubleshooting

- **"MCP App bundle not found":** Run `npm run build` inside `mcp-app/` (this also runs automatically during `npm install` and `npm run install-antigravity`).
- **Updated the repo with `git pull`?** Run `cd mcp-app && npm install` (updates dependencies and rebuilds the bundle). For Antigravity, also run `npm run install-antigravity` and restart `excaliflow_excaliflow` in **MCP Servers** settings; for other MCP Apps hosts, restart the host.
- **Using `nvm` / `fnm` / Windows?** Always use `npm run install-antigravity` or `npm run print-config` — it writes the absolute path to your active Node binary so GUI apps never fail with `node: command not found`.

---

## Development & Verification

Run both verification suites after making changes:

```sh
# From advanced_llm_apps/excaliflow/ — standalone studio checks (12 suites)
npm test

# Rebuild MCP bundle + run MCP protocol, layout geometry & regression checks
cd mcp-app
npm run build && npm run verify
```

Licensed under the repository's [Apache-2.0 license](../../LICENSE).
