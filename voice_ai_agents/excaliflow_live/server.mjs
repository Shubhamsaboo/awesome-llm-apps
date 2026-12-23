import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { GoogleGenAI } from '@google/genai';
import {
  LIVE_MODEL as DEFAULT_LIVE_MODEL,
  DEFAULT_VOICE,
  DEFAULT_LANGUAGE,
  LIVE_TOOLS,
  buildSystemInstruction,
  normalizeThinkingLevel
} from './src/prompts.mjs';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PUBLIC_DIR = path.join(__dirname, 'public');
const EXCALIFLOW_HTML_PATH = path.resolve(
  __dirname,
  '..',
  '..',
  'advanced_llm_apps',
  'excaliflow',
  'index.html'
);
const ENV_PATH = path.join(__dirname, '.env');
const CLIENT_BUNDLE_PATH = path.join(PUBLIC_DIR, 'dist', 'live-client.bundle.js');
const PLACEHOLDER_KEYS = new Set(['your-gemini-api-key', 'your_gemini_api_key', 'your-api-key', 'changeme']);

function loadDotEnv(filePath) {
  if (!fs.existsSync(filePath)) return;
  const raw = fs.readFileSync(filePath, 'utf8');
  for (const line of raw.split(/\r?\n/)) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith('#')) continue;
    const eq = trimmed.indexOf('=');
    if (eq <= 0) continue;
    const key = trimmed.slice(0, eq).trim();
    let val = trimmed.slice(eq + 1).trim();
    if ((val.startsWith('"') && val.endsWith('"')) || (val.startsWith("'") && val.endsWith("'"))) {
      val = val.slice(1, -1);
    }
    if (process.env[key] === undefined) {
      process.env[key] = val;
    }
  }
}

loadDotEnv(ENV_PATH);

const PORT = Number(process.env.PORT) || 4188;
const LIVE_MODEL = String(process.env.EXCALIFLOW_LIVE_MODEL || '').trim() || DEFAULT_LIVE_MODEL;
const MAX_LIVE_BODY_BYTES = 64 * 1024;
const LIVE_RATE_WINDOW_MS = 60_000;
const LIVE_RATE_MAX_REQS = 60;
const MAX_TRACKED_INTERACTIONS = 200;

const MIME_TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.mjs': 'application/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.map': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.ico': 'image/x-icon'
};

const SECURITY_HEADERS = {
  'X-Content-Type-Options': 'nosniff',
  'Content-Security-Policy': "frame-ancestors 'self'"
};

function getApiKey() {
  const candidates = [process.env.GEMINI_API_KEY, process.env.GOOGLE_API_KEY];
  for (const raw of candidates) {
    const val = String(raw || '').trim();
    if (val && !PLACEHOLDER_KEYS.has(val.toLowerCase())) {
      return val;
    }
  }
  return '';
}

function getClient() {
  const apiKey = getApiKey();
  if (!apiKey) {
    const err = new Error('GEMINI_API_KEY is not configured. Add it to .env or your environment.');
    err.statusCode = 503;
    throw err;
  }
  return new GoogleGenAI({ apiKey, apiVersion: 'v1beta' });
}

function sendJson(res, statusCode, payload) {
  const body = JSON.stringify(payload);
  res.writeHead(statusCode, {
    ...SECURITY_HEADERS,
    'Content-Type': 'application/json; charset=utf-8',
    'Cache-Control': 'no-store'
  });
  res.end(body);
}

function isLocalHostname(hostname) {
  const h = String(hostname || '').trim().toLowerCase();
  return h === '127.0.0.1' || h === 'localhost' || h === '[::1]';
}

function isAllowedHostHeader(hostHeader) {
  if (!hostHeader) return true;
  try {
    const parsed = new URL(`http://${hostHeader}`);
    return isLocalHostname(parsed.hostname);
  } catch {
    return false;
  }
}

function isAllowedOriginHeader(originHeader) {
  if (!originHeader) return true;
  try {
    const parsed = new URL(originHeader);
    return (parsed.protocol === 'http:' || parsed.protocol === 'https:') && isLocalHostname(parsed.hostname);
  } catch {
    return false;
  }
}

function readJsonBody(req, maxBytes = MAX_LIVE_BODY_BYTES) {
  return new Promise((resolve, reject) => {
    const contentLen = Number(req.headers['content-length']);
    if (Number.isFinite(contentLen) && contentLen > maxBytes) {
      req.resume();
      const err = new Error('Request payload too large');
      err.statusCode = 413;
      reject(err);
      return;
    }
    let total = 0;
    let settled = false;
    const chunks = [];
    req.on('data', chunk => {
      if (settled) return;
      total += chunk.length;
      if (total > maxBytes) {
        settled = true;
        req.resume();
        const err = new Error('Request payload too large');
        err.statusCode = 413;
        reject(err);
        return;
      }
      chunks.push(chunk);
    });
    req.on('end', () => {
      if (settled) return;
      settled = true;
      try {
        const raw = Buffer.concat(chunks).toString('utf8');
        const parsed = raw ? JSON.parse(raw) : {};
        if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
          const err = new Error('JSON body must be an object');
          err.statusCode = 400;
          reject(err);
          return;
        }
        resolve(parsed);
      } catch {
        const err = new Error('Invalid JSON body');
        err.statusCode = 400;
        reject(err);
      }
    });
    req.on('error', () => {
      if (settled) return;
      settled = true;
      const err = new Error('Failed reading request body');
      err.statusCode = 400;
      reject(err);
    });
  });
}

function injectBeforeLastTag(html, tag, snippet, fallbackPrepend = false) {
  const idx = html.lastIndexOf(tag);
  if (idx >= 0) {
    return html.slice(0, idx) + snippet + html.slice(idx);
  }
  return fallbackPrepend ? snippet + html : html + snippet;
}

function getInjectedCanvasHtml() {
  let html = fs.readFileSync(EXCALIFLOW_HTML_PATH, 'utf8');

  // Keep the original studio controls in place when the voice dock is closed.
  const iframeStyle = `
<style id="excaliflow-live-iframe-style">
  .voice-enabled :is(#btnAiSettings, #btnAiSettings + .menu-sep, #bottomCanvasDock) { display: none; }
  #voiceToggle { min-width: 84px; }
  @media (max-width: 1400px) {
    #flowBadgeText { display: none; }
  }
  @media (max-width: 1210px) {
    #voiceToggle { min-width: 74px; padding: 0 6px; }
    .brand-badge > span:last-child, #btnSavePng .btn-label-full { display: none; }
    .brand-badge { padding: 2px; }
    #canvasSwitcherBtn { max-width: 128px; }
  }
  @media (max-width: 1060px) {
    #topHeaderBar { flex-wrap: wrap; }
    #topHeaderBar > .header-group:last-child { margin-left: auto; }
    #bottomToolDock { order: 3; margin: 0 auto; }
    #leftSidebar { top: 104px; max-height: calc(100vh - 168px); }
  }
  @media (max-width: 590px) {
    #leftSidebar { top: 150px; max-height: calc(100vh - 214px); }
  }
  @media (max-width: 370px) {
    #topHeaderBar > .header-group:last-child { gap: 1px; padding-inline: 2px; }
    #masterFlowPill { padding: 0; gap: 2px; }
    #topHeaderBar .v-divider, #flowStatusDot { display: none; }
    #masterFlowBtn, #voiceToggle { padding-inline: 3px; min-width: 0; }
  }
  #geminiPen { --pen: #6965db; position: fixed; left: 0; top: 0; z-index: 15; pointer-events: none; opacity: 0; transition: opacity 180ms ease; will-change: transform; }
  #geminiPen.visible { opacity: 1; }
  #geminiPen.dark { --pen: #a5a2ff; }
  #geminiPen svg { display: block; filter: drop-shadow(0 2px 3px rgba(0, 0, 0, 0.28)); transform-origin: 2px 28px; transition: transform 120ms ease; }
  #geminiPen.lifted svg { transform: rotate(-9deg); }
  #geminiPen .body { fill: var(--pen); stroke: #fff; stroke-width: 1.4; stroke-linejoin: round; }
  #geminiPen .tip { fill: #1b1b1f; }
  #geminiPen .band { stroke: rgba(255, 255, 255, 0.75); stroke-width: 1.6; }
  #geminiPen span { position: absolute; left: 31px; top: 12px; padding: 2px 7px; border-radius: 8px; background: var(--pen); color: #fff; font: 600 11px/1.35 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }
  #geminiPen.dark span { color: #16151f; }
</style>
`;
  const bridgeTag = `<script src="/dist/canvas-router.bundle.js"></script>\n<script src="/canvas-bridge.js"></script>\n`;

  html = injectBeforeLastTag(html, '</head>', iframeStyle, true);
  html = injectBeforeLastTag(html, '</body>', bridgeTag, false);
  return html;
}

/** These files are read once at start. If one changed since, the page and this server no longer match. */
const STARTED_AT = Date.now();
const LOADED_ONCE = ['server.mjs', 'src/prompts.mjs'].map(f => path.join(__dirname, f));
export function restartNeeded(since = STARTED_AT) {
  return LOADED_ONCE.some(f => {
    try {
      return fs.statSync(f).mtimeMs > since;
    } catch {
      return false;
    }
  });
}

export function createServer() {
  const mintedInteractions = new Set();
  const rateTimestamps = [];

  function trackInteraction(id) {
    mintedInteractions.add(id);
    if (mintedInteractions.size > MAX_TRACKED_INTERACTIONS) {
      const oldest = mintedInteractions.values().next().value;
      if (oldest) mintedInteractions.delete(oldest);
    }
  }

  function enforceLivePostSecurity(req) {
    const fetchSite = String(req.headers['sec-fetch-site'] || '').trim().toLowerCase();
    if (fetchSite === 'cross-site') {
      const err = new Error('Cross-site requests are forbidden');
      err.statusCode = 403;
      throw err;
    }
    if (!isAllowedOriginHeader(req.headers.origin)) {
      const err = new Error('Forbidden origin');
      err.statusCode = 403;
      throw err;
    }
    const ct = String(req.headers['content-type'] || '').trim().toLowerCase();
    if (!ct.startsWith('application/json')) {
      const err = new Error('Content-Type must be application/json');
      err.statusCode = 415;
      throw err;
    }
    const now = Date.now();
    while (rateTimestamps.length > 0 && now - rateTimestamps[0] > LIVE_RATE_WINDOW_MS) {
      rateTimestamps.shift();
    }
    if (rateTimestamps.length >= LIVE_RATE_MAX_REQS) {
      const err = new Error('Rate limit exceeded. Please wait a moment and try again.');
      err.statusCode = 429;
      throw err;
    }
    rateTimestamps.push(now);
  }

  return http.createServer(async (req, res) => {
    if (!isAllowedHostHeader(req.headers.host)) {
      return sendJson(res, 403, { error: 'Forbidden host' });
    }

    let pathname = '/';
    try {
      const reqUrl = new URL(req.url || '/', 'http://127.0.0.1');
      pathname = reqUrl.pathname;
    } catch {
      return sendJson(res, 400, { error: 'Malformed request URL' });
    }

    try {
      if (pathname === '/api/health' && req.method === 'GET') {
        return sendJson(res, 200, {
          ok: true,
          hasApiKey: Boolean(getApiKey()),
          excaliflowFound: fs.existsSync(EXCALIFLOW_HTML_PATH),
          port: PORT
        });
      }

      if (pathname === '/api/config' && req.method === 'GET') {
        return sendJson(res, 200, {
          hasApiKey: Boolean(getApiKey()),
          excaliflowFound: fs.existsSync(EXCALIFLOW_HTML_PATH),
          model: LIVE_MODEL,
          restartNeeded: restartNeeded()
        });
      }

      // Mint a Gemini Live 1 session + interaction-scoped ephemeral token
      if (pathname === '/api/live/session' && req.method === 'POST') {
        enforceLivePostSecurity(req);
        const body = await readJsonBody(req, MAX_LIVE_BODY_BYTES);
        const ai = getClient();
        const thinkingLevel = normalizeThinkingLevel(body.thinkingLevel);
        const systemInstruction = buildSystemInstruction({
          initialDiagramSummary: body.initialDiagramSummary || null,
          studioState: body.studioState || null
        });

        const interaction = await ai.interactions.create({
          model: LIVE_MODEL,
          store: false,
          system_instruction: systemInstruction,
          tools: LIVE_TOOLS,
          generation_config: {
            thinking_level: thinkingLevel,
            speech_config: [{ voice: DEFAULT_VOICE, language: DEFAULT_LANGUAGE }]
          },
          api_version: 'v1beta'
        });

        try {
          const tokenResp = await ai.interactions.authTokens.create(interaction.id, {
            api_version: 'v1beta'
          });
          trackInteraction(interaction.id);
          return sendJson(res, 200, {
            interactionId: interaction.id,
            authToken: tokenResp.auth_token,
            model: LIVE_MODEL,
            thinkingLevel
          });
        } catch (tokenErr) {
          await ai.interactions
            .cancel(interaction.id, { api_version: 'v1beta' })
            .catch(() => {});
          throw tokenErr;
        }
      }

      // Refresh an ephemeral token for an existing server-minted interaction (reconnect)
      if (pathname === '/api/live/token' && req.method === 'POST') {
        enforceLivePostSecurity(req);
        const body = await readJsonBody(req, MAX_LIVE_BODY_BYTES);
        const interactionId = String(body.interactionId || '').trim();
        if (!interactionId) {
          return sendJson(res, 400, { error: 'interactionId is required' });
        }
        if (!mintedInteractions.has(interactionId)) {
          return sendJson(res, 403, { error: 'Unknown or expired interactionId' });
        }
        const ai = getClient();
        const tokenResp = await ai.interactions.authTokens.create(interactionId, {
          api_version: 'v1beta'
        });
        return sendJson(res, 200, {
          interactionId,
          authToken: tokenResp.auth_token
        });
      }

      // Cancel an orphaned server-minted interaction (e.g., if mic permission fails)
      if (pathname === '/api/live/cancel' && req.method === 'POST') {
        enforceLivePostSecurity(req);
        const body = await readJsonBody(req, MAX_LIVE_BODY_BYTES);
        const interactionId = String(body.interactionId || '').trim();
        if (!interactionId || !mintedInteractions.has(interactionId)) {
          return sendJson(res, 200, { ok: true, canceled: false });
        }
        mintedInteractions.delete(interactionId);
        const ai = getClient();
        await ai.interactions.cancel(interactionId, { api_version: 'v1beta' }).catch(() => {});
        return sendJson(res, 200, { ok: true, canceled: true });
      }

      // Unmodified ExcaliFlow canvas with lightweight live bridge injected
      if (pathname === '/canvas.html' && req.method === 'GET') {
        if (!fs.existsSync(EXCALIFLOW_HTML_PATH)) {
          res.writeHead(404, { ...SECURITY_HEADERS, 'Content-Type': 'text/plain; charset=utf-8' });
          res.end('ExcaliFlow index.html not found at ../../advanced_llm_apps/excaliflow/index.html');
          return;
        }
        res.writeHead(200, {
          ...SECURITY_HEADERS,
          'Content-Type': 'text/html; charset=utf-8',
          'Cache-Control': 'no-store'
        });
        res.end(getInjectedCanvasHtml());
        return;
      }

      // Static assets from public/
      if (req.method === 'GET' || req.method === 'HEAD') {
        let decodedPath;
        try {
          decodedPath = pathname === '/' ? 'index.html' : decodeURIComponent(pathname).replace(/^\/+/, '');
        } catch {
          return sendJson(res, 400, { error: 'Malformed URI encoding' });
        }
        const resolved = path.resolve(PUBLIC_DIR, decodedPath);
        if (
          !resolved.startsWith(PUBLIC_DIR + path.sep) &&
          resolved !== path.join(PUBLIC_DIR, 'index.html')
        ) {
          res.writeHead(403, { ...SECURITY_HEADERS, 'Content-Type': 'text/plain; charset=utf-8' });
          res.end('Forbidden');
          return;
        }
        if (fs.existsSync(resolved) && fs.statSync(resolved).isFile()) {
          const ext = path.extname(resolved).toLowerCase();
          res.writeHead(200, {
            ...SECURITY_HEADERS,
            'Content-Type': MIME_TYPES[ext] || 'application/octet-stream',
            'Cache-Control': ext === '.html' ? 'no-store' : 'no-cache'
          });
          if (req.method === 'HEAD') {
            res.end();
            return;
          }
          const stream = fs.createReadStream(resolved);
          stream.on('error', err => {
            console.error(`[server] Stream error for ${decodedPath}: ${err.message}`);
            if (!res.headersSent) {
              sendJson(res, 500, { error: 'Failed to read static asset' });
            } else {
              res.destroy();
            }
          });
          stream.pipe(res);
          return;
        }
      }

      sendJson(res, 404, { error: `Not found: ${pathname}` });
    } catch (err) {
      const status = Number(err?.statusCode || err?.status) || 500;
      const message = err?.message || 'Internal server error';
      console.error(`[server] ${req.method} ${pathname} -> ${status}: ${message}`);
      if (!res.headersSent) {
        sendJson(res, status, { error: message });
      }
    }
  });
}

const isMain = process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url);
if (isMain) {
  const server = createServer();
  server.on('error', err => {
    if (err.code !== 'EADDRINUSE') throw err;
    console.error(`\n  Port ${PORT} is already in use, probably by an ExcaliFlow Live you started earlier.`);
    console.error(`  Stop that one first (Ctrl+C in its terminal), or find it with: lsof -i tcp:${PORT}`);
    console.error(`  To run a second one next to it: PORT=${PORT + 1} npm start\n`);
    process.exit(1);
  });
  server.listen(PORT, '127.0.0.1', () => {
    const hasCanvas = fs.existsSync(EXCALIFLOW_HTML_PATH);
    const hasBundle = fs.existsSync(CLIENT_BUNDLE_PATH);
    console.log(`\n  ExcaliFlow Live (Talk & Sketch) running at http://127.0.0.1:${PORT}`);
    console.log(`  Model:      ${LIVE_MODEL}`);
    console.log(`  Voice:      ${getApiKey() ? 'configured' : 'optional (add GEMINI_API_KEY to .env to enable)'}`);
    console.log(`  Bundle:     ${hasBundle ? 'built' : 'MISSING (run "npm run build" first)'}`);
    console.log(
      `  ExcaliFlow: ${hasCanvas ? 'found' : `MISSING (${EXCALIFLOW_HTML_PATH} — clone full awesome-llm-apps repo)`}\n`
    );
  });
}
