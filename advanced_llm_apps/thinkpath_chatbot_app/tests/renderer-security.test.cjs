const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const appDirectory = path.join(__dirname, '..');
const html = fs.readFileSync(path.join(appDirectory, 'index.html'), 'utf8');
const mainSource = fs.readFileSync(path.join(appDirectory, 'main.js'), 'utf8');
const preloadSource = fs.readFileSync(path.join(appDirectory, 'preload.js'), 'utf8');

const scriptStart = html.indexOf('<script>');
const scriptEnd = html.indexOf('</script>', scriptStart);
assert.ok(scriptStart >= 0 && scriptEnd > scriptStart, 'index.html must keep one inline <script>');
const script = html.slice(scriptStart + '<script>'.length, scriptEnd);

// Pull one top-level renderer function out of the inline script by name.
function extractFunction(name) {
  const start = script.search(new RegExp(`\\n        (async )?function ${name}\\(`));
  assert.ok(start >= 0, `index.html must define ${name}()`);
  const end = script.indexOf('\n        }\n', start);
  assert.ok(end > start, `could not find the end of ${name}()`);
  return script.slice(start, end + '\n        }\n'.length);
}

function rendererContext(names, globals = {}) {
  const context = vm.createContext({ ...globals });
  vm.runInContext(names.map(extractFunction).join('\n'), context);
  return context;
}

const PAYLOADS = [
  '<img src=x onerror="window.pwned=1">',
  '<script>window.pwned=1</script>',
  '<svg/onload=window.pwned=1>',
  '"><img src=x onerror=window.pwned=1>',
  "'><iframe src=javascript:window.pwned=1>",
  '<a href="javascript:window.pwned=1">click</a>',
  '</div></li></ul><img src=x onerror=1>',
  '&lt;img src=x onerror=1&gt;',
  '&#60;script&#62;window.pwned=1&#60;/script&#62;',
  '<<img src=x onerror=1>>',
  '<IMG SRC=x OnError=1>',
  '<img\nsrc=x\nonerror=1>'
];

// Wrap payloads in every shape formatThinkingResponse turns into markup, so each
// regex branch sees attacker text in its capture group.
const RESPONSE_SHAPES = [
  p => p,
  p => `**${p}**`,
  p => `*${p}*`,
  p => `**Step 1: ${p}**`,
  p => `Step 2: ${p}\nnext line`,
  p => `* ${p}\n* second item`,
  p => `• ${p}`,
  p => `1. ${p}\n2. done`,
  p => `**Following "${p}" Approach:**`,
  p => `**Optimistic Scenario ${p}**`,
  p => `**Summary:** ${p}`,
  p => `Summary: ${p}`,
  p => `Para one ${p}\n\nPara two ${p}`
];

const FORMATTER_TAGS = new Set([
  '<div class="thinking-step">', '</div>', '<h3>', '</h3>', '<h4>', '</h4>',
  '<strong>', '</strong>', '<em>', '</em>', '<ul>', '</ul>', '<li>', '</li>',
  '<p>', '</p>', '<br>'
]);
const ENTITY = /^&(amp|lt|gt|quot|#39);/;

// Every tag must be one the formatter writes itself, and the text between tags
// must hold no raw markup characters or entities other than the five escapeHtml emits.
function assertOnlyFormatterMarkup(output, input) {
  for (const tag of output.match(/<[^>]*>/g) || []) {
    assert.ok(FORMATTER_TAGS.has(tag), `unexpected tag ${tag} for input ${JSON.stringify(input)}`);
  }
  const text = output.replace(/<[^>]*>/g, '');
  assert.doesNotMatch(text, /[<>"']/, `raw markup character for input ${JSON.stringify(input)}`);
  for (let i = text.indexOf('&'); i >= 0; i = text.indexOf('&', i + 1)) {
    assert.match(text.slice(i), ENTITY, `unescaped & for input ${JSON.stringify(input)}`);
  }
}

test('escapeHtml escapes all five markup characters and tolerates non-strings', () => {
  const { escapeHtml } = rendererContext(['escapeHtml']);
  assert.equal(escapeHtml(`<a href="x" title='y'>&</a>`),
    '&lt;a href=&quot;x&quot; title=&#39;y&#39;&gt;&amp;&lt;/a&gt;');
  assert.equal(escapeHtml('&lt;'), '&amp;lt;', 'model text is literal, so entities are escaped again');
  assert.equal(escapeHtml(undefined), '');
  assert.equal(escapeHtml(null), '');
  assert.equal(escapeHtml(3), '3');
  assert.equal(escapeHtml(0), '0');
  assert.equal(escapeHtml(''), '');
  assert.equal(escapeHtml({ toString: () => '<b>' }), '&lt;b&gt;');
});

test('formatThinkingResponse never lets model text become markup', () => {
  const { formatThinkingResponse } = rendererContext(['formatThinkingResponse', 'escapeHtml']);
  for (const payload of PAYLOADS) {
    for (const shape of RESPONSE_SHAPES) {
      const input = shape(payload);
      assertOnlyFormatterMarkup(formatThinkingResponse(input), input);
    }
  }
});

test('formatThinkingResponse keeps its intended formatting', () => {
  const { formatThinkingResponse } = rendererContext(['formatThinkingResponse', 'escapeHtml']);
  const output = formatThinkingResponse([
    '**Following "Root Cause" Approach:**',
    '',
    '**Step 1: Identify the problem**',
    'The **main** issue is *latency* & cost.',
    '* first point',
    '* second point',
    '',
    '**Optimistic Scenario**'
  ].join('\n'));
  // The bold rule runs before the approach and scenario header rules, so those headers
  // come out bold (same as before escaping was added).
  assert.match(output, /<strong>Following &quot;Root Cause&quot; Approach:<\/strong>/);
  assert.match(output, /<div class="thinking-step"><h4>🔹 Step 1: Identify the problem/);
  assert.match(output, /<strong>main<\/strong>/);
  assert.match(output, /<em>latency<\/em> &amp; cost\./);
  assert.match(output, /<ul><li>first point<\/li><br><li>second point<\/li><\/ul>/);
  assert.match(output, /<strong>Optimistic Scenario<\/strong>/);
  assert.match(output, /<\/p><p>/);
  assertOnlyFormatterMarkup(output, 'formatting sample');
});

test('displayThinkingPaths renders path names and steps as text', () => {
  const element = { innerHTML: '' };
  const context = rendererContext(['displayThinkingPaths', 'escapeHtml'], {
    document: { getElementById: () => element }
  });
  const paths = PAYLOADS.map(payload => ({ name: payload, steps: [payload, `step ${payload}`, 'plain'] }));
  context.displayThinkingPaths(paths, true, true);

  const out = element.innerHTML;
  assert.doesNotMatch(out, /<(img|script|svg|iframe|a)\b/i);
  assert.match(out, /<div class="path-header">&lt;img src=x onerror=&quot;window\.pwned=1&quot;&gt;<\/div>/);
  const handlers = out.match(/on\w+="[^"]*"/g);
  const allowed = /^(onclick="(executeThinkingPath\(\d+, [123]\)|updateThinkingPaths\(\)|sendMessage\(\))"|onkeypress="handleKeyPress\(event\)")$/;
  for (const handler of handlers) assert.match(handler, allowed);
  assert.equal(handlers.filter(h => h.startsWith('onclick="executeThinkingPath')).length, PAYLOADS.length * 3);
});

test('addMessageWithPath escapes the path name and formats the reply safely', () => {
  const appended = [];
  const context = rendererContext(['addMessageWithPath', 'formatThinkingResponse', 'escapeHtml'], {
    document: {
      getElementById: () => ({ appendChild: el => appended.push(el), scrollTop: 0, scrollHeight: 0 }),
      createElement: () => ({ innerHTML: '', className: '' })
    }
  });
  const payload = '<img src=x onerror=window.pwned=1>';
  const el = context.addMessageWithPath(`**Step 1: ${payload}**\n${payload}`, `"${payload}`, '2<b>');
  assert.equal(appended.length, 1);
  assert.doesNotMatch(el.innerHTML, /<img|<b>/i);
  assert.match(el.innerHTML, /Following "&quot;&lt;img src=x onerror=window\.pwned=1&gt;" approach - Steps 1-2&lt;b&gt; executed/);
});

test('showThinkingIndicator escapes its message', () => {
  const element = { innerHTML: '' };
  const context = rendererContext(['showThinkingIndicator', 'escapeHtml'], {
    document: { getElementById: () => element }
  });
  context.showThinkingIndicator('<img src=x onerror=1>');
  assert.match(element.innerHTML, /<div class="thinking-indicator">&lt;img src=x onerror=1&gt;<\/div>/);
});

test('every template interpolation in the renderer is escaped or known safe', () => {
  // Values that reach the DOM through textContent (addMessage) or are numbers the
  // renderer computes itself. A new interpolation must be escaped or added here
  // after checking where it ends up.
  const knownSafe = new Set([
    'pathsResult.error || \'Unknown error\'', 'error.message', 'path.name', 'stepNumber',
    'result.error', 'pathIndex', 'stepIndex + 1', 'formattedContent'
  ]);
  const unchecked = [...script.matchAll(/\$\{([^}]*)\}/g)]
    .map(match => match[1].trim())
    .filter(expr => !expr.startsWith('escapeHtml(') && !knownSafe.has(expr));
  assert.deepEqual(unchecked, []);
  assert.match(extractFunction('addMessage'), /messageEl\.textContent = content;/);
});

test('the renderer does not depend on Node', () => {
  // With nodeIntegration off, a leftover require() would throw and blank the app.
  assert.doesNotMatch(script, /\brequire\s*\(|\bipcRenderer\b|\bprocess\.|\b__dirname\b|\bBuffer\b/);
  assert.match(script, /const api = window\.thinkpathApi;/);
});

function loadPreload() {
  const exposed = {};
  const calls = [];
  vm.runInNewContext(preloadSource, {
    require(name) {
      assert.equal(name, 'electron', 'preload may only require electron (sandboxed preloads cannot load files)');
      return {
        contextBridge: { exposeInMainWorld: (key, value) => { exposed[key] = value; } },
        ipcRenderer: { invoke: async (...args) => { calls.push(args); return { ok: args[0] }; } }
      };
    },
    Promise, Error, Object
  });
  return { exposed, calls };
}

const rendererChannels = [...new Set([...script.matchAll(/api\.invoke\('([^']+)'/g)].map(m => m[1]))];
const mainChannels = [...mainSource.matchAll(/ipcMain\.handle\('([^']+)'/g)].map(m => m[1]);

test('preload forwards every channel the renderer uses, with its payload', async () => {
  const { exposed, calls } = loadPreload();
  assert.deepEqual(Object.keys(exposed), ['thinkpathApi']);
  assert.deepEqual(Object.keys(exposed.thinkpathApi), ['invoke']);
  assert.ok(rendererChannels.length >= 7, 'renderer channel scan found too few channels');
  for (const channel of rendererChannels) {
    assert.ok(mainChannels.includes(channel), `${channel} has no ipcMain handler`);
    const payload = { query: '<img src=x>' };
    assert.deepEqual(await exposed.thinkpathApi.invoke(channel, payload), { ok: channel });
    assert.deepEqual(calls.at(-1), [channel, payload]);
  }
});

test('preload refuses channels outside the allowlist without calling IPC', async () => {
  const { exposed, calls } = loadPreload();
  const unused = mainChannels.filter(channel => !rendererChannels.includes(channel));
  assert.deepEqual(unused, ['window-is-maximized'], 'update this test if the renderer starts using more channels');
  const blocked = [
    ...unused, 'SEND-TO-LLM', ' send-to-llm', 'send-to-llm ', '', '__proto__', 'constructor',
    'toString', 'includes', 'length', '0', undefined, null, 7, ['send-to-llm'],
    { toString: () => 'send-to-llm' }, Symbol('send-to-llm')
  ];
  for (const channel of blocked) {
    await assert.rejects(exposed.thinkpathApi.invoke(channel, {}), /Blocked IPC channel/);
  }
  assert.equal(calls.length, 0);
});

test('main window runs the renderer isolated, sandboxed and without Node', () => {
  let options;
  let loaded;
  vm.runInNewContext(mainSource, {
    require(name) {
      if (name === 'electron') {
        return {
          app: { whenReady: () => ({ then: callback => callback() }), on() {} },
          BrowserWindow: class {
            constructor(opts) { options = opts; this.webContents = { openDevTools() {} }; }
            loadFile(file) { loaded = file; }
            static getAllWindows() { return []; }
          },
          ipcMain: { handle() {} }
        };
      }
      if (name === 'axios') return { post: async () => ({ data: {} }) };
      return require(name);
    },
    process: { env: {}, platform: 'linux' },
    __dirname: appDirectory
  }, { filename: 'main.js' });

  assert.equal(loaded, 'index.html');
  const prefs = options.webPreferences;
  assert.equal(prefs.nodeIntegration, false);
  assert.equal(prefs.contextIsolation, true);
  assert.equal(prefs.sandbox, true);
  assert.equal(prefs.preload, path.join(appDirectory, 'preload.js'));
  assert.ok(fs.existsSync(prefs.preload));
  assert.equal(prefs.nodeIntegrationInSubFrames, undefined);
  assert.equal(prefs.webviewTag, undefined);
});
