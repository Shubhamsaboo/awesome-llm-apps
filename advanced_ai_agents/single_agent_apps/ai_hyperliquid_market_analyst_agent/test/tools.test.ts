import assert from 'node:assert/strict';
import { test } from 'node:test';
import type { RestClient } from '@siebly/hyperliquid-api';
import { MockLanguageModelV4 } from 'ai/test';
import { createHyperliquidTools, getPositionsInput } from '../src/tools.js';
import { ask, readConfig } from '../src/agent.js';

const options = { toolCallId: 't1', messages: [], context: {} };

// A small stand-in for the SDK client, so the tests run offline and need no API keys.
const fakeClient = {
  getAllMids: async () => ({ BTC: '100000.5', ETH: '3500.25', SOL: '210.1' }),
  getOrderBook: async ({ coin }: { coin: string }) =>
    coin === 'NOPE'
      ? null
      : {
          coin,
          time: 1,
          levels: [
            [{ px: '99999', sz: '1', n: 1 }, { px: '99998', sz: '2', n: 2 }],
            [{ px: '100001', sz: '1.5', n: 1 }, { px: '100002', sz: '3', n: 2 }],
          ],
        },
  getPerpAssetContexts: async () => [
    { universe: [{ name: 'BTC', maxLeverage: 40 }, { name: 'ETH', maxLeverage: 25 }] },
    [
      { funding: '0.0000125', openInterest: '100', dayNtlVlm: '5000', markPx: '100000' },
      { funding: '-0.00002', openInterest: '50', dayNtlVlm: '9000', markPx: '3500' },
    ],
  ],
  getFundingHistory: async () => [{ coin: 'BTC', fundingRate: '0.00001', premium: '0', time: 1 }],
  getCandles: async () => [{ t: 1, T: 2, o: '1', h: '2', l: '0.5', c: '1.5', v: '10', n: 3 }],
  getPerpAccountSummary: async ({ user }: { user: string }) => ({ user, assetPositions: [] }),
} as unknown as RestClient;

const tools = createHyperliquidTools(fakeClient);
const run = (t: { execute?: (input: never, options: never) => unknown }, input: unknown) =>
  Promise.resolve(t.execute!(input as never, options as never)) as Promise<any>;

test('getMids filters to the requested coins', async () => {
  const out = await run(tools.getMids, { coins: ['btc'], limit: 50 });
  assert.deepEqual(out.mids, { BTC: '100000.5' });
  assert.equal(out.total, 3);
});

test('getOrderBook returns the spread and trims the levels', async () => {
  const out = await run(tools.getOrderBook, { coin: 'BTC', levels: 1 });
  assert.equal(out.spread, 2);
  assert.equal(out.bids.length, 1);
  assert.equal(out.asks.length, 1);
});

test('getOrderBook explains an unknown coin instead of throwing', async () => {
  const out = await run(tools.getOrderBook, { coin: 'NOPE', levels: 5 });
  assert.match(out.error, /No order book returned for NOPE/);
});

test('getFundingRates sorts by 24h volume', async () => {
  const out = await run(tools.getFundingRates, { limit: 10 });
  assert.deepEqual(out.markets.map((m: { coin: string }) => m.coin), ['ETH', 'BTC']);
});

test('getCandles maps the candle fields', async () => {
  const out = await run(tools.getCandles, { coin: 'BTC', interval: '1h', lookbackHours: 6, limit: 5 });
  assert.equal(out.candles[0].close, '1.5');
});

test('getPositions only accepts a 0x address', () => {
  assert.equal(getPositionsInput.safeParse({ address: 'not-an-address' }).success, false);
  assert.equal(getPositionsInput.safeParse({ address: '0x' + 'a'.repeat(40) }).success, true);
});

test('SDK errors come back as data the model can read', async () => {
  const failing = createHyperliquidTools({
    getAllMids: async () => {
      throw Object.assign(new Error('boom'), { status: 429 });
    },
  } as unknown as RestClient);
  const out = await run(failing.getMids, { limit: 5 });
  assert.match(out.error, /rate limit/);
});

test('readConfig needs a key and applies defaults', () => {
  assert.throws(() => readConfig({}), /OPENAI_API_KEY/);
  const config = readConfig({ OPENAI_API_KEY: 'k' });
  assert.equal(config.baseURL, 'https://api.openai.com/v1');
  assert.equal(config.maxSteps, 8);
  assert.equal(config.testnet, false);
});

test('the agent loop calls a tool, then answers', async () => {
  let call = 0;
  const model = new MockLanguageModelV4({
    doGenerate: async () => {
      call += 1;
      const usage = {
        inputTokens: { total: 1, noCache: 1, cacheRead: 0, cacheWrite: 0 },
        outputTokens: { total: 1, text: 1, reasoning: 0 },
      };
      return call === 1
        ? {
            content: [{ type: 'tool-call' as const, toolCallId: 'c1', toolName: 'getMids', input: JSON.stringify({ coins: ['BTC'], limit: 5 }) }],
            finishReason: { unified: 'tool-calls' as const, raw: undefined },
            usage,
            warnings: [],
          }
        : {
            content: [{ type: 'text' as const, text: 'BTC looks steady.' }],
            finishReason: { unified: 'stop' as const, raw: undefined },
            usage,
            warnings: [],
          };
    },
  });
  const { text, calls } = await ask('How is BTC?', model, { testnet: false, maxSteps: 3, timeoutMs: 30_000 }, fakeClient);
  assert.equal(text, 'BTC looks steady.');
  assert.equal(calls.length, 1);
  assert.match(calls[0], /^getMids/);
});
