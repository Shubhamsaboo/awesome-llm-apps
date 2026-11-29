import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';
import * as esbuild from 'esbuild';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const rootHtmlPath = path.resolve(__dirname, '..', 'index.html');
const bridgeSrcPath = path.resolve(__dirname, 'mcp-bridge.mjs');
const outDir = path.resolve(__dirname, 'dist');
const outHtmlPath = path.resolve(outDir, 'excaliflow-mcp-app.html');

const MCP_EXTRA_CSS = `
    /* Antigravity MCP App Inline Auto-Sizing (prevents 150px fixed-canvas collapse) */
    html.mcp-inline-mode,
    body.mcp-inline-mode {
      height: auto !important;
      min-height: var(--mcp-inline-height, 560px);
      overflow: hidden;
    }
    body.mcp-inline-mode #canvasStage {
      position: relative;
      inset: auto;
      width: 100%;
      height: var(--mcp-inline-height, 560px);
    }

    /* Antigravity MCP App Adaptive Chrome */
    #mcpInlineHeader {
      display: none;
    }
    body.mcp-inline-compact #mcpInlineHeader {
      position: fixed;
      top: 12px;
      left: 12px;
      z-index: 30;
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 4px 7px;
    }
    .mcp-brand-dot {
      width: 22px;
      height: 22px;
      border-radius: 6px;
      background: #6965db;
      color: #ffffff;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      font-family: var(--font-hand);
      font-size: 13px;
      font-weight: 700;
      flex-shrink: 0;
    }
    body.mcp-app-mode #mcpActionBar {
      position: fixed;
      bottom: 12px;
      right: 12px;
      z-index: 32;
      display: flex;
      align-items: center;
      gap: 4px;
      padding: 4px 6px;
    }
    body.mcp-app-mode #zoomPill {
      bottom: 58px;
      right: 12px;
    }
    .mcp-sync-badge {
      display: inline-flex;
      align-items: center;
      gap: 5px;
      padding: 0 7px;
      height: 26px;
      border-radius: 6px;
      font-size: 11px;
      font-weight: 500;
      color: var(--text-secondary);
      background: var(--surface-subtle);
      border: 1px solid var(--divider);
      white-space: nowrap;
    }
    .mcp-sync-dot {
      width: 6px;
      height: 6px;
      border-radius: 50%;
      background: #10b981;
      flex-shrink: 0;
    }
    .mcp-sync-badge.pulse .mcp-sync-dot {
      box-shadow: 0 0 0 3px rgba(16, 185, 129, 0.28);
    }
    @media (max-width: 980px) {
      body.mcp-app-mode #bottomCanvasDock {
        display: none !important;
      }
    }
    @media (max-width: 780px) {
      body.mcp-app-mode #mcpAutoSyncBadge span:last-child {
        display: none;
      }
    }
    @media (max-width: 560px) {
      body.mcp-app-mode #bottomLeftBar {
        display: none !important;
      }
      body.mcp-app-mode #mcpOpenExternalBtn span {
        display: none;
      }
      body.mcp-app-mode #mcpOpenExternalBtn {
        padding: 0 7px;
      }
    }
    /* Hide CSP-blocked standalone Ghost Tab AI settings inside sandboxed MCP iframes */
    body.mcp-app-mode #btnAiSettings {
      display: none !important;
    }
    .mcp-title-badge {
      font-size: 12.5px;
      font-weight: 600;
      color: var(--text-primary);
      padding: 0 4px;
      max-width: min(360px, calc(100vw - 260px));
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    #mcpStatusPill {
      position: fixed;
      top: 56px;
      left: 50%;
      transform: translateX(-50%) translateY(-8px);
      z-index: 45;
      display: inline-flex;
      align-items: center;
      gap: 7px;
      padding: 5px 12px;
      font-size: 12px;
      font-weight: 500;
      opacity: 0;
      pointer-events: none;
      transition: opacity 0.16s ease, transform 0.16s ease;
    }
    #mcpStatusPill.visible {
      opacity: 1;
      transform: translateX(-50%) translateY(0);
    }
    #mcpErrorBanner {
      position: fixed;
      top: 50%;
      left: 50%;
      transform: translate(-50%, -50%);
      z-index: 60;
      display: none;
      flex-direction: column;
      align-items: center;
      gap: 8px;
      max-width: min(420px, calc(100vw - 40px));
      padding: 16px 20px;
      text-align: center;
      font-size: 13px;
      color: var(--text-primary);
    }
    #mcpErrorBanner.visible {
      display: flex;
    }
    #mcpDiagramSelect {
      max-width: 150px;
      height: 26px;
      padding: 0 6px;
      border-radius: 6px;
      border: 1px solid var(--divider);
      background: var(--surface-subtle);
      color: var(--text-primary);
      font-size: 11.5px;
      font-family: var(--font-sans);
      cursor: pointer;
    }
    body.mcp-inline-compact #mcpDiagramSelect {
      display: none !important;
    }
    .mcp-spinner {
      width: 11px;
      height: 11px;
      border-radius: 50%;
      border: 2px solid var(--divider);
      border-top-color: var(--accent);
      display: none;
      animation: mcpSpin 0.7s linear infinite;
    }
    #mcpStatusPill.spinning .mcp-spinner {
      display: inline-block;
    }
    @keyframes mcpSpin {
      to { transform: rotate(360deg); }
    }

    /* Gallery-Grade Always-Editable Inline Chat Card Mode */
    #mcpInlineToolDock {
      display: none;
    }
    body.mcp-inline-compact #mcpInlineToolDock {
      position: fixed;
      bottom: 12px;
      left: 12px;
      z-index: 32;
      display: inline-flex;
      align-items: center;
      gap: 2px;
      padding: 4px 5px;
      opacity: 0.84;
      transition: opacity 0.16s ease, transform 0.16s ease;
    }
    body.mcp-inline-compact #mcpInlineToolDock:hover,
    body.mcp-inline-compact #mcpInlineToolDock:focus-within {
      opacity: 1;
    }
    @media (max-width: 680px) {
      body.mcp-inline-compact #mcpInlineToolDock [data-mcp-tool="diamond"],
      body.mcp-inline-compact #mcpInlineToolDock [data-mcp-tool="ellipse"],
      body.mcp-inline-compact #mcpInlineToolDock #mcpInlineTidyBtn {
        display: none;
      }
    }
    @media (max-width: 480px) {
      body.mcp-inline-compact #mcpInlineToolDock [data-mcp-tool="text"],
      body.mcp-inline-compact #mcpInlineToolDock .v-divider {
        display: none;
      }
    }
    body.mcp-inline-compact #topHeaderBar,
    body.mcp-inline-compact #leftSidebar,
    body.mcp-inline-compact #bottomCanvasDock,
    body.mcp-inline-compact #bottomLeftBar {
      display: none !important;
    }
    body.mcp-inline-compact #zoomPill {
      top: 12px;
      right: 12px;
      bottom: auto;
      padding: 3px 4px;
    }
    body.mcp-inline-compact #mcpActionBar {
      bottom: 12px;
      right: 12px;
    }
    body.mcp-inline-compact #studioToast {
      top: 56px;
    }
`;

async function build() {
  const result = await esbuild.build({
    entryPoints: [bridgeSrcPath],
    bundle: true,
    format: 'iife',
    minify: true,
    write: false,
    platform: 'browser',
    target: ['es2022']
  });

  const bridgeJs = result.outputFiles[0].text.replace(/<\/script>/gi, '<\\/script>');
  let html = fs.readFileSync(rootHtmlPath, 'utf8');

  const styleCloseIdx = html.lastIndexOf('</style>');
  const bodyCloseIdx = html.lastIndexOf('</body>');
  if (styleCloseIdx === -1 || bodyCloseIdx === -1) {
    throw new Error('Unexpected index.html structure: missing </style> or </body>');
  }

  // Strip remote font CDN links & external @font-face blocks so the bundled MCP App has
  // zero external CDN dependency, zero FOUT, and zero permissive esm.sh/unpkg.com CSP rules
  html = html.replace(/^\s*<link[^>]+fonts\.g(?:oogleapis|static)\.com[^>]*>\r?\n?/gim, '');
  html = html.replace(/@font-face\s*\{[\s\S]*?https:\/\/(?:esm\.sh|unpkg\.com)[\s\S]*?\}\r?\n?/gi, '');

  // Inline official Excalifont WOFF2 directly as a data URI (guaranteed sole Excalifont rule — 0ms offline render)
  const fontPath = path.resolve(__dirname, 'assets', 'Excalifont-Regular.woff2');
  if (!fs.existsSync(fontPath)) {
    throw new Error(`Missing required embedded font asset: ${fontPath}`);
  }
  const fontB64 = fs.readFileSync(fontPath).toString('base64');
  const embeddedFontCss = `
    @font-face {
      font-family: 'Excalifont';
      src: url('data:font/woff2;base64,${fontB64}') format('woff2');
      font-weight: 400;
      font-style: normal;
      font-display: block;
    }
`;

  const sIdx = html.lastIndexOf('</style>');
  html = html.slice(0, sIdx) + embeddedFontCss + MCP_EXTRA_CSS + '\n  ' + html.slice(sIdx);
  const bIdx = html.lastIndexOf('</body>');
  html = html.slice(0, bIdx) + `  <script>${bridgeJs}</script>\n` + html.slice(bIdx);

  const byteLen = Buffer.byteLength(html, 'utf8');
  if (byteLen > 9.5 * 1024 * 1024) {
    throw new Error(`Bundled MCP App HTML (${(byteLen / 1024 / 1024).toFixed(2)} MiB) exceeds safe 9.5 MiB ceiling`);
  }

  fs.mkdirSync(outDir, { recursive: true });
  fs.writeFileSync(outHtmlPath, html, 'utf8');
  const kb = (byteLen / 1024).toFixed(1);
  console.log(`Built ${outHtmlPath} (${kb} KiB)`);
}

build().catch(err => {
  console.error(err);
  process.exit(1);
});
