const http = require('http');
const fs = require('fs');
const path = require('path');

const PORT = Number(process.env.PORT) || 3000;
const ROOT = path.resolve(__dirname);

const MIME_TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.excaliflow': 'application/json; charset=utf-8',
  '.excalidraw': 'application/json; charset=utf-8',
  '.png': 'image/png',
  '.webp': 'image/webp',
  '.svg': 'image/svg+xml',
  '.ico': 'image/x-icon',
  '.woff2': 'font/woff2',
  '.woff': 'font/woff',
  '.ttf': 'font/ttf',
  '.webm': 'video/webm',
  '.mp4': 'video/mp4'
};

const MAX_API_BODY_BYTES = 65536;
const VALID_NODE_TYPES = new Set(['rectangle', 'ellipse', 'diamond', 'sticky']);
const VALID_COLORS = new Set(['#171717', '#0070f3', '#7928ca', '#10b981', '#f59e0b', '#ef4444', '#06b6d4']);

function detectEnvAiProvider() {
  if (process.env.GEMINI_API_KEY) {
    return {
      provider: 'gemini',
      apiKey: process.env.GEMINI_API_KEY,
      model: process.env.GEMINI_MODEL || 'gemini-2.5-flash'
    };
  }
  if (process.env.OPENAI_API_KEY) {
    return {
      provider: 'openai',
      apiKey: process.env.OPENAI_API_KEY,
      model: process.env.OPENAI_MODEL || 'gpt-4o-mini'
    };
  }
  if (process.env.ANTHROPIC_API_KEY) {
    return {
      provider: 'anthropic',
      apiKey: process.env.ANTHROPIC_API_KEY,
      model: process.env.ANTHROPIC_MODEL || 'claude-3-5-haiku-latest'
    };
  }
  if (process.env.OLLAMA_BASE_URL) {
    return {
      provider: 'ollama',
      baseUrl: process.env.OLLAMA_BASE_URL.replace(/\/+$/, ''),
      model: process.env.OLLAMA_MODEL || 'llama3.2'
    };
  }
  return null;
}

function sendJson(res, statusCode, payload) {
  const body = JSON.stringify(payload);
  res.writeHead(statusCode, {
    'Content-Type': 'application/json; charset=utf-8',
    'Cache-Control': 'no-store'
  });
  res.end(body);
}

function readJsonBody(req) {
  if (req.body !== undefined) {
    try {
      const raw = typeof req.body === 'string' ? req.body : JSON.stringify(req.body);
      if (Buffer.byteLength(raw, 'utf8') > MAX_API_BODY_BYTES) return Promise.reject({ code: 413 });
      return Promise.resolve(JSON.parse(raw));
    } catch {
      return Promise.reject({ code: 400 });
    }
  }
  return new Promise((resolve, reject) => {
    let total = 0;
    const chunks = [];
    req.on('data', chunk => {
      total += chunk.length;
      if (total > MAX_API_BODY_BYTES) {
        reject({ code: 413 });
        req.destroy?.();
        return;
      }
      chunks.push(chunk);
    });
    req.on('end', () => {
      try {
        const raw = Buffer.concat(chunks).toString('utf8');
        resolve(JSON.parse(raw || '{}'));
      } catch {
        reject({ code: 400 });
      }
    });
    req.on('error', () => reject({ code: 400 }));
  });
}

function sanitizeSuggestions(rawList) {
  if (!Array.isArray(rawList)) return [];
  const out = [];
  for (const item of rawList) {
    if (!item || typeof item !== 'object') continue;
    const text = String(item.text || item.label || '').trim().slice(0, 64);
    if (!text) continue;
    const type = VALID_NODE_TYPES.has(item.type) ? item.type : 'rectangle';
    const rawColor = String(item.color || '').toLowerCase();
    const color = VALID_COLORS.has(rawColor) ? rawColor : '#0070f3';
    out.push({ text, type, color });
    if (out.length >= 3) break;
  }
  return out;
}

function parseSuggestionsFromText(text) {
  const cleaned = String(text || '').trim().replace(/^```(?:json)?/i, '').replace(/```$/i, '').trim();
  const arrMatch = cleaned.match(/\[[\s\S]*\]/);
  const target = arrMatch ? arrMatch[0] : cleaned;
  try {
    const parsed = JSON.parse(target);
    return sanitizeSuggestions(Array.isArray(parsed) ? parsed : parsed?.suggestions);
  } catch {
    return [];
  }
}

async function fetchSuggestionsFromProvider(cfg, payload) {
  const sourceText = String(payload.sourceNode?.text || 'Node').slice(0, 120);
  const canvasName = String(payload.canvasName || 'Architecture Diagram').slice(0, 80);
  const existingNodes = (Array.isArray(payload.nodes) ? payload.nodes : [])
    .slice(0, 24)
    .map(n => `${n.type || 'rectangle'}: "${String(n.text || '').replace(/\n/g, ' / ').slice(0, 60)}"`)
    .join('; ');

  const systemPrompt = 'You are an expert systems architect autocompleting a hand-drawn flow diagram. Return ONLY a raw JSON array of 3 distinct, concrete next downstream components that logically follow the selected node. Each item MUST have: {"text":"Concise 2-4 word label (optional \\n short subtitle)","type":"rectangle"|"ellipse"|"diamond"|"sticky","color":"#171717"|"#0070f3"|"#7928ca"|"#10b981"|"#f59e0b"|"#ef4444"|"#06b6d4"}. No markdown, no prose.';
  const userPrompt = `Canvas: "${canvasName}"\nExisting nodes: ${existingNodes || 'none'}\nSelected node to continue from: "${sourceText.replace(/\n/g, ' / ')}" (${payload.sourceNode?.type || 'rectangle'})\nReturn 3 distinct next step candidates as a JSON array.`;

  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 8500);

  try {
    if (cfg.provider === 'gemini') {
      const url = `https://generativelanguage.googleapis.com/v1beta/models/${encodeURIComponent(cfg.model)}:generateContent?key=${encodeURIComponent(cfg.apiKey)}`;
      const r = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        signal: controller.signal,
        body: JSON.stringify({
          systemInstruction: { parts: [{ text: systemPrompt }] },
          contents: [{ role: 'user', parts: [{ text: userPrompt }] }],
          generationConfig: { temperature: 0.4, responseMimeType: 'application/json' }
        })
      });
      if (!r.ok) throw new Error(`Gemini HTTP ${r.status}`);
      const data = await r.json();
      const rawText = data?.candidates?.[0]?.content?.parts?.[0]?.text || '';
      return parseSuggestionsFromText(rawText);
    }

    if (cfg.provider === 'openai') {
      const r = await fetch('https://api.openai.com/v1/chat/completions', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${cfg.apiKey}`
        },
        signal: controller.signal,
        body: JSON.stringify({
          model: cfg.model,
          temperature: 0.4,
          messages: [
            { role: 'system', content: systemPrompt },
            { role: 'user', content: userPrompt }
          ]
        })
      });
      if (!r.ok) throw new Error(`OpenAI HTTP ${r.status}`);
      const data = await r.json();
      return parseSuggestionsFromText(data?.choices?.[0]?.message?.content || '');
    }

    if (cfg.provider === 'anthropic') {
      const r = await fetch('https://api.anthropic.com/v1/messages', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'x-api-key': cfg.apiKey,
          'anthropic-version': '2023-06-01'
        },
        signal: controller.signal,
        body: JSON.stringify({
          model: cfg.model,
          max_tokens: 320,
          system: systemPrompt,
          messages: [{ role: 'user', content: userPrompt }]
        })
      });
      if (!r.ok) throw new Error(`Anthropic HTTP ${r.status}`);
      const data = await r.json();
      const rawText = Array.isArray(data?.content) ? data.content.map(c => c.text || '').join('') : '';
      return parseSuggestionsFromText(rawText);
    }

    if (cfg.provider === 'ollama') {
      const rawBase = (cfg.baseUrl || 'http://localhost:11434').replace(/\/+$/, '');
      let parsedUrl;
      try {
        parsedUrl = new URL(rawBase);
      } catch {
        throw new Error('Invalid Ollama base URL');
      }
      const allowedHost = parsedUrl.hostname === 'localhost' || parsedUrl.hostname === '127.0.0.1' || parsedUrl.hostname === '::1';
      const envOllama = process.env.OLLAMA_BASE_URL ? process.env.OLLAMA_BASE_URL.replace(/\/+$/, '') : null;
      if ((parsedUrl.protocol !== 'http:' && parsedUrl.protocol !== 'https:') || (!allowedHost && rawBase !== envOllama)) {
        throw new Error('Blocked non-local Ollama base URL');
      }
      const base = rawBase;
      const r = await fetch(`${base}/api/chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        signal: controller.signal,
        body: JSON.stringify({
          model: cfg.model || 'llama3.2',
          stream: false,
          messages: [
            { role: 'system', content: systemPrompt },
            { role: 'user', content: userPrompt }
          ]
        })
      });
      if (!r.ok) throw new Error(`Ollama HTTP ${r.status}`);
      const data = await r.json();
      return parseSuggestionsFromText(data?.message?.content || '');
    }

    return [];
  } finally {
    clearTimeout(timeout);
  }
}

const server = http.createServer(async (req, res) => {
  const urlPath = (req.url || '/').split('?')[0];

  if (urlPath === '/api/ai-status' && req.method === 'GET') {
    const envCfg = detectEnvAiProvider();
    sendJson(res, 200, {
      available: Boolean(envCfg),
      provider: envCfg ? envCfg.provider : null,
      model: envCfg ? envCfg.model : null
    });
    return;
  }

  if (urlPath === '/api/suggest-next' && req.method === 'POST') {
    let payload;
    try {
      payload = await readJsonBody(req);
    } catch (err) {
      const code = err?.code === 413 ? 413 : 400;
      sendJson(res, code, { error: code === 413 ? 'Payload too large' : 'Invalid JSON payload' });
      return;
    }

    if (!payload || typeof payload !== 'object' || !payload.sourceNode) {
      sendJson(res, 400, { error: 'Missing sourceNode in request body' });
      return;
    }

    let cfg = detectEnvAiProvider();
    if (payload.byok && typeof payload.byok === 'object' && payload.byok.provider && payload.byok.provider !== 'none') {
      const p = String(payload.byok.provider).toLowerCase();
      if (p === 'gemini' || p === 'openai' || p === 'anthropic' || p === 'ollama') {
        const defaultModels = {
          gemini: 'gemini-2.5-flash',
          openai: 'gpt-4o-mini',
          anthropic: 'claude-3-5-haiku-latest',
          ollama: 'llama3.2'
        };
        if (p === 'ollama' || (payload.byok.apiKey && String(payload.byok.apiKey).trim())) {
          cfg = {
            provider: p,
            apiKey: String(payload.byok.apiKey || '').trim(),
            baseUrl: String(payload.byok.baseUrl || 'http://localhost:11434').trim(),
            model: String(payload.byok.model || '').trim() || defaultModels[p]
          };
        }
      }
    }

    if (!cfg) {
      sendJson(res, 503, { available: false, error: 'No AI provider configured on server or request' });
      return;
    }

    try {
      const suggestions = await fetchSuggestionsFromProvider(cfg, payload);
      sendJson(res, 200, { suggestions, provider: cfg.provider, model: cfg.model });
    } catch (err) {
      sendJson(res, 502, { error: 'Upstream AI request failed', suggestions: [] });
    }
    return;
  }

  if (req.method !== 'GET' && req.method !== 'HEAD') {
    res.writeHead(405, { 'Content-Type': 'text/plain; charset=utf-8' });
    res.end('405 Method Not Allowed');
    return;
  }

  let decodedUrl = '/';
  try {
    decodedUrl = decodeURIComponent((req.url || '/').split('?')[0]);
  } catch {
    res.writeHead(400, { 'Content-Type': 'text/plain; charset=utf-8' });
    res.end('400 Bad Request');
    return;
  }

  const relPath = decodedUrl === '/' ? 'index.html' : decodedUrl.replace(/^\/+/, '');
  const safePath = path.resolve(ROOT, relPath);

  if (safePath !== ROOT && !safePath.startsWith(ROOT + path.sep)) {
    res.writeHead(403, { 'Content-Type': 'text/plain; charset=utf-8' });
    res.end('403 Forbidden');
    return;
  }

  fs.stat(safePath, (statErr, stats) => {
    if (statErr || !stats.isFile()) {
      res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' });
      res.end('404 Not Found');
      return;
    }

    const ext = path.extname(safePath).toLowerCase();
    const contentType = MIME_TYPES[ext] || 'application/octet-stream';

    if (req.method === 'HEAD') {
      res.writeHead(200, {
        'Content-Type': contentType,
        'Content-Length': stats.size,
        'Cache-Control': 'no-cache'
      });
      res.end();
      return;
    }

    fs.readFile(safePath, (readErr, data) => {
      if (readErr) {
        res.writeHead(500, { 'Content-Type': 'text/plain; charset=utf-8' });
        res.end('500 Internal Server Error');
        return;
      }
      res.writeHead(200, {
        'Content-Type': contentType,
        'Cache-Control': 'no-cache'
      });
      res.end(data);
    });
  });
});

if (require.main === module) {
  const HOST = process.env.HOST || '127.0.0.1';
  server.listen(PORT, HOST, () => {
    console.log(`Excaliflow Studio running at http://${HOST === '0.0.0.0' ? 'localhost' : HOST}:${PORT}`);
  });
}

module.exports = server;
