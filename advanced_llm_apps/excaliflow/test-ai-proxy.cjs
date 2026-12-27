const assert = require('node:assert/strict');
const { once } = require('node:events');
const fs = require('node:fs');
const path = require('node:path');
const { after, before, test } = require('node:test');
const server = require('./server.js');

const request = global.fetch;
let baseUrl;

before(async () => {
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  baseUrl = `http://127.0.0.1:${server.address().port}`;
});

after(async () => {
  server.closeAllConnections();
  await new Promise(resolve => server.close(resolve));
});

async function suggestWithOllama(base) {
  const previousBase = process.env.OLLAMA_BASE_URL;
  delete process.env.OLLAMA_BASE_URL;
  const calls = [];
  const suggestions = [{ text: 'Worker Queue', type: 'rectangle', color: '#0070f3' }];
  global.fetch = async url => {
    calls.push(url);
    return new Response(JSON.stringify({ message: { content: JSON.stringify(suggestions) } }));
  };
  try {
    const response = await request(`${baseUrl}/api/suggest-next`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        sourceNode: { text: 'API Gateway' },
        byok: { provider: 'ollama', baseUrl: base, model: 'local-model' }
      })
    });
    return { status: response.status, body: await response.json(), calls, suggestions };
  } finally {
    global.fetch = request;
    if (previousBase === undefined) delete process.env.OLLAMA_BASE_URL;
    else process.env.OLLAMA_BASE_URL = previousBase;
  }
}

test('Ollama suggestions work through the IPv6 loopback address', async () => {
  const result = await suggestWithOllama('http://[::1]:11434');
  assert.equal(result.status, 200);
  assert.deepEqual(result.calls, ['http://[::1]:11434/api/chat']);
  assert.deepEqual(result.body.suggestions, result.suggestions);
});

test('IPv4 loopback and localhost remain supported', async () => {
  for (const host of ['127.0.0.1', 'localhost']) {
    const result = await suggestWithOllama(`http://${host}:11434`);
    assert.equal(result.status, 200);
    assert.deepEqual(result.calls, [`http://${host}:11434/api/chat`]);
  }
});

test('other IPv6 addresses remain blocked before contacting the provider', async () => {
  for (const host of ['[::]', '[2001:db8::1]', '[::ffff:127.0.0.1]']) {
    const result = await suggestWithOllama(`http://${host}:11434`);
    assert.equal(result.status, 502);
    assert.deepEqual(result.calls, []);
  }
});

const PROVIDER_ENV = [
  'GEMINI_API_KEY', 'GEMINI_MODEL', 'OPENAI_API_KEY', 'OPENAI_MODEL',
  'ANTHROPIC_API_KEY', 'ANTHROPIC_MODEL', 'OLLAMA_BASE_URL', 'OLLAMA_MODEL'
];

// Returns the model id that reaches the mocked provider.
async function modelSentFor({ env = {}, byok }) {
  const saved = PROVIDER_ENV.map(name => [name, process.env[name]]);
  for (const name of PROVIDER_ENV) delete process.env[name];
  Object.assign(process.env, env);
  const calls = [];
  const text = JSON.stringify([{ text: 'Worker Queue', type: 'rectangle', color: '#0070f3' }]);
  global.fetch = async (url, options) => {
    calls.push({ url: new URL(url), body: JSON.parse(options.body) });
    return new Response(JSON.stringify({
      content: [{ type: 'text', text }],
      candidates: [{ content: { parts: [{ text }] } }]
    }));
  };
  try {
    const response = await request(`${baseUrl}/api/suggest-next`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ sourceNode: { text: 'API Gateway' }, byok })
    });
    const body = await response.json();
    assert.equal(response.status, 200);
    assert.equal(body.suggestions.length, 1);
    assert.equal(calls.length, 1);
    const [{ url, body: sent }] = calls;
    return url.hostname === 'api.anthropic.com'
      ? sent.model
      : url.pathname.match(/^\/v1beta\/models\/(.+):generateContent$/)[1];
  } finally {
    global.fetch = request;
    for (const [name, value] of saved) {
      if (value === undefined) delete process.env[name];
      else process.env[name] = value;
    }
  }
}

for (const [provider, keyVar, modelVar, defaultModel] of [
  ['anthropic', 'ANTHROPIC_API_KEY', 'ANTHROPIC_MODEL', 'claude-haiku-5-5'],
  ['gemini', 'GEMINI_API_KEY', 'GEMINI_MODEL', 'gemini-helium']
]) {
  test(`${provider} server key uses the current default model`, async () => {
    assert.equal(await modelSentFor({ env: { [keyVar]: 'test-key' } }), defaultModel);
  });

  test(`${provider} browser key uses the current default model`, async () => {
    assert.equal(await modelSentFor({ byok: { provider, apiKey: 'test-key' } }), defaultModel);
  });

  test(`${provider} model overrides are sent unchanged`, async () => {
    assert.equal(await modelSentFor({ env: { [keyVar]: 'test-key', [modelVar]: 'custom-model' } }), 'custom-model');
    assert.equal(await modelSentFor({ byok: { provider, apiKey: 'test-key', model: 'custom-model' } }), 'custom-model');
  });
}

test('index.html does not default to the shut-down Gemini 2.5 Flash', () => {
  const html = fs.readFileSync(path.join(__dirname, 'index.html'), 'utf8');
  assert.ok(html.includes("byokModel.trim() || 'gemini-helium'"));
  assert.ok(!html.includes('gemini-2.5-flash'));
});

// Returns the URL and JSON body that reach the mocked provider.
async function providerRequestFor({ env = {}, byok }) {
  const saved = PROVIDER_ENV.map(name => [name, process.env[name]]);
  for (const name of PROVIDER_ENV) delete process.env[name];
  Object.assign(process.env, env);
  const calls = [];
  const text = JSON.stringify([{ text: 'Worker Queue', type: 'rectangle', color: '#0070f3' }]);
  global.fetch = async (url, options) => {
    calls.push({ url: new URL(url), body: JSON.parse(options.body) });
    return new Response(JSON.stringify({
      choices: [{ message: { content: text } }],
      content: [{ type: 'text', text }],
      candidates: [{ content: { parts: [{ text }] } }],
      message: { content: text }
    }));
  };
  try {
    const response = await request(`${baseUrl}/api/suggest-next`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ sourceNode: { text: 'API Gateway' }, byok })
    });
    const body = await response.json();
    assert.equal(response.status, 200);
    assert.equal(body.suggestions.length, 1);
    assert.equal(calls.length, 1);
    return calls[0];
  } finally {
    global.fetch = request;
    for (const [name, value] of saved) {
      if (value === undefined) delete process.env[name];
      else process.env[name] = value;
    }
  }
}

const SAMPLING_PARAMETERS = ['temperature', 'top_p'];

test('OpenAI requests default to gpt-6-luna and send no sampling parameters', async () => {
  for (const options of [
    { env: { OPENAI_API_KEY: 'test-key' } },
    { byok: { provider: 'openai', apiKey: 'test-key' } }
  ]) {
    const { url, body } = await providerRequestFor(options);
    assert.equal(url.href, 'https://api.openai.com/v1/chat/completions');
    assert.equal(body.model, 'gpt-6-luna');
    assert.deepEqual(Object.keys(body).sort(), ['messages', 'model']);
    assert.deepEqual(body.messages.map(message => message.role), ['system', 'user']);
  }
});

test('OpenAI model overrides also omit sampling and reasoning parameters', async () => {
  // gpt-6.2-sol rejects both `temperature` and `reasoning_effort: "none"`.
  for (const options of [
    { env: { OPENAI_API_KEY: 'test-key', OPENAI_MODEL: 'gpt-6.2-sol' } },
    { byok: { provider: 'openai', apiKey: 'test-key', model: 'gpt-6.2-sol' } }
  ]) {
    const { body } = await providerRequestFor(options);
    assert.equal(body.model, 'gpt-6.2-sol');
    for (const name of [...SAMPLING_PARAMETERS, 'reasoning_effort']) assert.ok(!(name in body), name);
  }
});

test('other providers keep their request configuration', async () => {
  const gemini = await providerRequestFor({ byok: { provider: 'gemini', apiKey: 'test-key' } });
  assert.deepEqual(gemini.body.generationConfig, { temperature: 0.4, responseMimeType: 'application/json' });
  const anthropic = await providerRequestFor({ byok: { provider: 'anthropic', apiKey: 'test-key' } });
  assert.equal(anthropic.url.hostname, 'api.anthropic.com');
  assert.deepEqual(Object.keys(anthropic.body).sort(), ['max_tokens', 'messages', 'model', 'system']);
  const ollama = await providerRequestFor({
    byok: { provider: 'ollama', baseUrl: 'http://127.0.0.1:11434', model: 'local-model' }
  });
  assert.equal(ollama.url.href, 'http://127.0.0.1:11434/api/chat');
  assert.equal(ollama.body.model, 'local-model');
});

test('index.html sends OpenAI requests without sampling parameters', () => {
  const html = fs.readFileSync(path.join(__dirname, 'index.html'), 'utf8');
  const start = html.indexOf("if (p === 'openai') {\n        const model = state.ai.byokModel.trim() || 'gpt-6-luna';");
  const end = html.indexOf("return parseClientAiJson(data?.choices", start);
  assert.ok(start !== -1 && end > start, 'OpenAI browser request block not found');
  const block = html.slice(start, end);
  assert.ok(block.includes("fetch('https://api.openai.com/v1/chat/completions'"));
  assert.ok(block.includes('model,'));
  for (const name of SAMPLING_PARAMETERS) {
    assert.ok(!new RegExp(`\\b${name}\\s*:`).test(block), `${name} is still sent`);
  }
  // Gemini and Ollama keep their own temperature settings.
  assert.ok(html.includes("generationConfig: { temperature: 0.4, responseMimeType: 'application/json' }"));
});
