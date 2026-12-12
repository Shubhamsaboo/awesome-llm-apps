import { tool } from 'ai';
import { RestClient } from '@siebly/hyperliquid-api';
import { z } from 'zod';

const HOUR_MS = 60 * 60 * 1000;

const address = z
  .string()
  .regex(/^0x[0-9a-fA-F]{40}$/, 'Expected a 42 character 0x address')
  .describe('Public Hyperliquid account address (0x followed by 40 hex characters)');

const coin = z.string().min(1).describe('Coin name, for example BTC or ETH');

const limit = (def: number, max: number) =>
  z.number().int().min(1).max(max).default(def).describe(`Maximum rows to return (default ${def}, max ${max})`);

export type ToolError = { error: string };

/** Run a read. Errors come back as { error } so the model can read them and recover. */
async function run<T>(fn: () => Promise<T>): Promise<T | ToolError> {
  try {
    return await fn();
  } catch (error) {
    const e = error as { status?: number; response?: { status?: number }; message?: string };
    const rateLimited = e?.status === 429 || e?.response?.status === 429;
    return {
      error: rateLimited
        ? 'Hyperliquid rate limit reached (HTTP 429). Wait a minute, or ask for fewer rows.'
        : `Hyperliquid request failed: ${e?.message ?? String(error)}`,
    };
  }
}

export const getMidsInput = z.object({
  coins: z.array(z.string()).optional().describe('Only return these coins, for example ["BTC","ETH"]'),
  limit: limit(50, 500),
});

export const getOrderBookInput = z.object({
  coin,
  levels: z.number().int().min(1).max(20).default(5).describe('Levels per side to return (default 5, max 20)'),
});

export const getFundingRatesInput = z.object({
  coins: z.array(z.string()).optional().describe('Only return these coins'),
  limit: limit(20, 300),
});

export const getFundingHistoryInput = z.object({
  coin,
  lookbackHours: z.number().min(1).max(24 * 90).default(24).describe('How far back to start, in hours (default 24)'),
  limit: limit(24, 500),
});

export const getCandlesInput = z.object({
  coin,
  interval: z.enum(['1m', '5m', '15m', '1h', '4h', '1d']).default('1h'),
  lookbackHours: z.number().min(1).max(24 * 365).default(24).describe('How far back to start, in hours (default 24)'),
  limit: limit(24, 500),
});

export const getPositionsInput = z.object({ address });

const wanted = (coins?: string[]) => (coins?.length ? new Set(coins.map((c) => c.toUpperCase())) : null);

/** Build the read-only tools. Every tool reads public Hyperliquid data, so no key is needed. */
export function createHyperliquidTools(client: RestClient = new RestClient()) {
  return {
    getMids: tool({
      description: 'Get current mid prices for Hyperliquid markets. Optionally filter to coins such as BTC or ETH.',
      inputSchema: getMidsInput,
      execute: ({ coins, limit }) =>
        run(async () => {
          const mids = await client.getAllMids();
          const only = wanted(coins);
          const entries = Object.entries(mids).filter(([name]) => !only || only.has(name.toUpperCase()));
          return { total: Object.keys(mids).length, mids: Object.fromEntries(entries.slice(0, limit)) };
        }),
    }),

    getOrderBook: tool({
      description: 'Get the level 2 order book for one coin: best bids and asks plus the spread.',
      inputSchema: getOrderBookInput,
      execute: ({ coin, levels }) =>
        run(async () => {
          const book = await client.getOrderBook({ coin });
          if (!book) throw new Error(`No order book returned for ${coin}. Check the coin name, for example BTC.`);
          const [bids, asks] = book.levels;
          const bestBid = Number(bids[0]?.px);
          const bestAsk = Number(asks[0]?.px);
          return {
            coin: book.coin,
            time: book.time,
            spread: bestBid && bestAsk ? Number((bestAsk - bestBid).toPrecision(6)) : null,
            bids: bids.slice(0, levels),
            asks: asks.slice(0, levels),
          };
        }),
    }),

    getFundingRates: tool({
      description:
        'Get the perp universe with live funding rate, open interest, 24h volume, mark price and max leverage, sorted by 24h volume.',
      inputSchema: getFundingRatesInput,
      execute: ({ coins, limit }) =>
        run(async () => {
          const [meta, ctxs] = await client.getPerpAssetContexts();
          const only = wanted(coins);
          const markets = meta.universe
            .map((asset, i) => ({ asset, ctx: ctxs[i] }))
            .filter(({ asset }) => !only || only.has(asset.name.toUpperCase()))
            .sort((a, b) => Number(b.ctx.dayNtlVlm) - Number(a.ctx.dayNtlVlm))
            .slice(0, limit)
            .map(({ asset, ctx }) => ({
              coin: asset.name,
              funding: ctx.funding,
              openInterest: ctx.openInterest,
              dayNtlVlm: ctx.dayNtlVlm,
              markPx: ctx.markPx,
              maxLeverage: asset.maxLeverage,
            }));
          return { totalMarkets: meta.universe.length, markets };
        }),
    }),

    getFundingHistory: tool({
      description: 'Get historical hourly funding rates for one perp coin.',
      inputSchema: getFundingHistoryInput,
      execute: ({ coin, lookbackHours, limit }) =>
        run(async () => {
          const rows = await client.getFundingHistory({ coin, startTime: Date.now() - lookbackHours * HOUR_MS });
          return { coin, returned: Math.min(limit, rows.length), funding: rows.slice(-limit) };
        }),
    }),

    getCandles: tool({
      description: 'Get OHLCV candles for one coin at a chosen interval.',
      inputSchema: getCandlesInput,
      execute: ({ coin, interval, lookbackHours, limit }) =>
        run(async () => {
          const candles = await client.getCandles({ coin, interval, startTime: Date.now() - lookbackHours * HOUR_MS });
          const rows = candles.slice(-limit).map((c) => ({
            openTime: c.t,
            open: c.o,
            high: c.h,
            low: c.l,
            close: c.c,
            volume: c.v,
            trades: c.n,
          }));
          return { coin, interval, returned: rows.length, candles: rows };
        }),
    }),

    getPositions: tool({
      description:
        'Get the public perp account summary for a Hyperliquid address: margin summary, withdrawable balance and open positions. Read-only.',
      inputSchema: getPositionsInput,
      execute: ({ address }) => run(async () => client.getPerpAccountSummary({ user: address })),
    }),
  };
}

export type HyperliquidTools = ReturnType<typeof createHyperliquidTools>;
