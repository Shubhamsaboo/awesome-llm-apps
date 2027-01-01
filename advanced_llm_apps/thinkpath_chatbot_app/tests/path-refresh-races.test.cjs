const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
const source = html.match(/<script>([\s\S]*?)<\/script>/)[1];
const paths = name => ({ success: true, paths: [{ name, steps: ['First', 'Second', 'Third'] }] });
const settle = () => new Promise(resolve => setImmediate(resolve));

function renderer(refresh) {
  const elements = new Map();
  const timers = [];
  const refreshCalls = [];
  const element = () => ({
    value: '', appendChild() {}, remove() {},
    get innerHTML() { return this.markup || ''; },
    set innerHTML(markup) {
      this.markup = markup;
      // Controls recreated by innerHTML get fresh nodes on the next lookup.
      for (const [, id] of markup.matchAll(/\bid="([^"]+)"/g)) elements.delete(id);
    }
  });
  const getElementById = id => {
    if (!elements.has(id)) elements.set(id, element());
    return elements.get(id);
  };
  const api = { async invoke(channel, input) {
    if (channel === 'generate-thinking-paths') return paths(input);
    if (channel === 'execute-thinking-path') return {
      success: true, response: `Answer for ${input.query}`,
      pathName: input.pathName, stepsExecuted: input.executeUpToStep
    };
    if (channel === 'generate-updated-paths') {
      refreshCalls.push(input);
      return refresh(input, refreshCalls.length);
    }
    return { success: true };
  } };
  const context = {
    require: () => ({ ipcRenderer: api }),
    window: { thinkpathApi: api, addEventListener() {} },
    document: {
      getElementById, createElement: element, addEventListener() {},
      querySelectorAll: selector => selector === '.thinking-path'
        ? [{ querySelectorAll: () => [] }] : []
    },
    setTimeout: callback => timers.push(callback), console
  };
  vm.runInNewContext(source, context, { filename: 'index.html' });
  return {
    context, timers, refreshCalls,
    html: () => getElementById('thinkingPaths').innerHTML,
    ask: async query => {
      getElementById('chatInput').value = query;
      await context.sendMessage();
    }
  };
}

test('a delayed refresh for an earlier question never starts after a new question', async () => {
  const app = renderer(() => paths('Old continuation'));
  await app.ask('First question');
  await app.context.executeThinkingPath(0, 1);
  await app.ask('Second question');
  app.timers.shift()();
  await settle();
  assert.equal(app.refreshCalls.length, 0);
  assert.match(app.html(), /Second question/);
});

test('an in-flight automatic refresh cannot replace a new question', async () => {
  let finish;
  const app = renderer(() => new Promise(resolve => { finish = resolve; }));
  await app.ask('First question');
  await app.context.executeThinkingPath(0, 1);
  app.timers.shift()();
  await app.ask('Second question');
  finish(paths('Old continuation'));
  await settle();
  assert.match(app.html(), /Second question/);
  assert.doesNotMatch(app.html(), /Old continuation/);
});

test('manual refresh takes precedence over an older automatic refresh', async () => {
  let finish;
  const app = renderer((input, call) => call === 1
    ? new Promise(resolve => { finish = resolve; }) : paths('Manual continuation'));
  await app.ask('First question');
  await app.context.executeThinkingPath(0, 1);
  app.timers.shift()();
  await app.context.updateThinkingPaths();
  finish(paths('Old continuation'));
  await settle();
  assert.match(app.html(), /Manual continuation/);
  assert.doesNotMatch(app.html(), /Old continuation/);
});

test('executing another step supersedes the previous automatic continuation', async () => {
  let finish;
  const app = renderer((input, call) => call === 1
    ? new Promise(resolve => { finish = resolve; }) : paths('Latest step continuation'));
  await app.ask('First question');
  await app.context.executeThinkingPath(0, 1);
  app.timers.shift()();
  await app.context.executeThinkingPath(0, 2);
  finish(paths('Old continuation'));
  await settle();
  assert.doesNotMatch(app.html(), /Old continuation/);
  app.timers.shift()();
  await settle();
  assert.match(app.html(), /Latest step continuation/);
});

test('a current automatic refresh still displays its continuation', async () => {
  const app = renderer(() => paths('Current continuation'));
  await app.ask('First question');
  await app.context.executeThinkingPath(0, 2);
  app.timers.shift()();
  await settle();
  assert.match(app.html(), /Current continuation/);
  assert.equal(app.refreshCalls[0].originalQuery, 'First question');
  assert.equal(app.refreshCalls[0].lastResponse, 'Answer for First question');
});

test('an automatic refresh keeps a typed follow-up ready to send', async () => {
  const app = renderer(() => paths('Current continuation'));
  await app.ask('First question');
  await app.context.executeThinkingPath(0, 1);

  const { document } = app.context;
  const input = document.getElementById('chatInput');
  input.value = 'Follow-up question';
  app.timers.shift()();
  await settle();

  assert.match(app.html(), /Current continuation/);
  assert.equal(document.getElementById('chatInput').value, 'Follow-up question');
  assert.equal(document.getElementById('chatInput'), input);
  await app.context.sendMessage();
  assert.match(app.html(), /Follow-up question/);
  assert.equal(input.value, '');
});
