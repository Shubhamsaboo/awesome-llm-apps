import test from 'node:test';
import assert from 'node:assert/strict';
import { MockLanguageModelV4 } from 'ai/test';
import { checkDelivery, countMatches } from './delivery.js';

function response(content, reason) {
  return {
    content, finishReason: { unified: reason, raw: reason },
    usage: { inputTokens: { total: 1 }, outputTokens: { total: 1 } },
    warnings: [],
  };
}

function fixture(fetch) {
  const calls = ['a', 'b'].map(toolCallId => ({
    type: 'tool-call', toolName: 'checkInbox', toolCallId, input: '{}',
  }));
  const model = new MockLanguageModelV4({
    doGenerate: [
      response(calls, 'tool-calls'),
      response([{ type: 'text', text: 'Inspect the staging log.' }], 'stop'),
    ],
  });
  return { model, mail: { apiKey: 'fixture-key', fetch } };
}

test('exact subjects distinguish duplicates from partial matches', () => {
  const messages = ['Hi', 'Hi', 'Hi!'].map(subject => ({ subject }));
  assert.deepEqual(countMatches(messages, 'Hi'), { inspected: 3, matches: 2 });
  assert.equal(countMatches([], 'Hi').matches, 0);
  assert.throws(() => countMatches([{}], 'Hi'));
});

test('two tool requests produce one MCP read and no message text in the model prompt', async () => {
  const requests = [];
  const options = fixture(async (url, init) => {
    requests.push(JSON.parse(init.body));
    const messages = [{ subject: 'private-test', preview: 'hostile-preview' }];
    return Response.json({ jsonrpc: '2.0', id: 1, result: { structuredContent: { messages } } });
  });
  const result = await checkDelivery('private-test', options);
  assert.deepEqual(result, { inspected: 1, matches: 1, suggestion: 'Inspect the staging log.' });
  assert.equal(requests.length, 1);
  assert.equal(requests[0].method, 'tools/call');
  assert.deepEqual(requests[0].params, { name: 'read_inbox', arguments: { limit: 20 } });
  assert.equal(options.model.doGenerateCalls.length, 2);
  assert.doesNotMatch(JSON.stringify(options.model.doGenerateCalls), /private-test|hostile-preview|fixture-key/);
});

test('a refused request never counts as zero matches', async () => {
  const options = fixture(async () => new Response('private-error', { status: 401 }));
  await assert.rejects(checkDelivery('test', options), /Inbox check failed/);
  assert.doesNotMatch(JSON.stringify(options.model.doGenerateCalls), /private-error/);
});
