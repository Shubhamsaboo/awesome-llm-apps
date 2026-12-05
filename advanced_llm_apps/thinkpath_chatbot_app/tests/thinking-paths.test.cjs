const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const appDirectory = path.join(__dirname, '..');
const mainSource = fs.readFileSync(path.join(appDirectory, 'main.js'), 'utf8');
const rendererSource = fs.readFileSync(path.join(appDirectory, 'index.html'), 'utf8');
const rendererStart = rendererSource.indexOf('        function displayThinkingPaths(');
const rendererEnd = rendererSource.indexOf('        async function autoUpdateThinkingPaths(', rendererStart);
assert.ok(rendererStart >= 0 && rendererEnd > rendererStart);

function handlersFor(response, transportError) {
  const handlers = new Map();
  vm.runInNewContext(mainSource, {
    require(name) {
      if (name === 'electron') {
        return {
          app: { whenReady: () => ({ then() {} }), on() {} },
          BrowserWindow: class {},
          ipcMain: { handle: (channel, handler) => handlers.set(channel, handler) }
        };
      }
      if (name === 'axios') {
        return { post: async () => {
          if (transportError) throw transportError;
          return { data: { response } };
        } };
      }
      return require(name);
    },
    __dirname: appDirectory
  }, { filename: 'main.js' });
  return handlers;
}

function render(paths) {
  const element = { innerHTML: '' };
  const context = { document: { getElementById: () => element }, paths };
  vm.runInNewContext(
    rendererSource.slice(rendererStart, rendererEnd) + '\ndisplayThinkingPaths(paths);',
    context
  );
  return element.innerHTML;
}

function assertUsablePaths(result) {
  assert.ok(Array.isArray(result.paths), 'IPC paths must be an array');
  assert.ok(result.paths.length > 0, 'fallback must provide usable approaches');
  assert.match(render(result.paths), /class="path-step"/);
  for (const approach of result.paths) {
    assert.equal(typeof approach.name, 'string');
    assert.ok(approach.name.trim());
    assert.ok(Array.isArray(approach.steps));
    assert.equal(approach.steps.length, 3);
    assert.ok(approach.steps.every(step => typeof step === 'string' && step.trim()));
  }
}

const validPaths = [{ name: 'Explore Details', steps: ['Inspect inputs', 'Compare options', 'Verify results'] }];
const malformed = [
  ['missing paths', {}],
  ['non-array paths', { paths: {} }],
  ['empty paths', { paths: [] }],
  ['null approach', { paths: [null] }],
  ['blank name', { paths: [{ name: ' ', steps: validPaths[0].steps }] }],
  ['null steps', { paths: [{ name: 'Explore', steps: null }] }],
  ['missing step', { paths: [{ name: 'Explore', steps: ['First', 'Second'] }] }],
  ['non-string step', { paths: [{ name: 'Explore', steps: ['First', {}, 'Third'] }] }]
];

for (const [channel, input] of [
  ['generate-thinking-paths', 'Write a function'],
  ['generate-updated-paths', {
    originalQuery: 'Write a function', lastResponse: 'We have a first draft.',
    conversationContext: [], lastPathName: 'Step by Step', lastStepsExecuted: 1
  }]
]) {
  for (const decorated of [false, true]) {
    test(`${channel}: preserves valid ${decorated ? 'fenced' : 'plain'} model paths`, async () => {
      const json = JSON.stringify({ paths: validPaths });
      const response = decorated ? `Here are the approaches:\n\`\`\`json\n${json}\n\`\`\`` : json;
      const result = await handlersFor(response).get(channel)(null, input);
      assert.equal(result.success, true);
      assert.deepEqual(JSON.parse(JSON.stringify(result.paths)), validPaths);
      assertUsablePaths(result);
    });
  }

  for (const [label, payload] of malformed) {
    test(`${channel}: recovers from ${label}`, async () => {
      const result = await handlersFor(JSON.stringify(payload)).get(channel)(null, input);
      assert.equal(result.success, true);
      assertUsablePaths(result);
      assert.equal(result.paths[0].name, channel === 'generate-thinking-paths' ? 'Step by Step' : 'Continue Deep');
    });
  }

  test(`${channel}: retains fallback for unparseable output`, async () => {
    const result = await handlersFor('No JSON was returned').get(channel)(null, input);
    assert.equal(result.success, true);
    assertUsablePaths(result);
  });

  test(`${channel}: transport errors keep a consistent fallback shape`, async () => {
    const result = await handlersFor(undefined, new Error('Ollama unavailable')).get(channel)(null, input);
    assert.equal(result.success, false);
    assert.equal(result.error, 'Ollama unavailable');
    assertUsablePaths(result);
  });
}
