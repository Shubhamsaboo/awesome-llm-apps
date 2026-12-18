import { RestClient } from '@siebly/hyperliquid-api';
import { createHyperliquidTools } from './tools.js';

// Runs every tool directly against Hyperliquid, with no language model and no API key.
// Pass an address as the first argument to include the positions tool.
const address = process.argv[2];
const tools = createHyperliquidTools(new RestClient());
const options = { toolCallId: 'demo', messages: [], context: {} };

const show = async (name: string, input: unknown, run: () => Promise<unknown>) => {
  const output = await run();
  console.log(`\n## ${name} ${JSON.stringify(input)}\n${JSON.stringify(output, null, 2)}`);
};

const mids = { coins: ['BTC', 'ETH', 'SOL'], limit: 50 };
await show('getMids', mids, () => tools.getMids.execute!(mids, options) as Promise<unknown>);

const book = { coin: 'BTC', levels: 3 };
await show('getOrderBook', book, () => tools.getOrderBook.execute!(book, options) as Promise<unknown>);

const rates = { coins: ['BTC', 'ETH', 'SOL'], limit: 20 };
await show('getFundingRates', rates, () => tools.getFundingRates.execute!(rates, options) as Promise<unknown>);

const history = { coin: 'BTC', lookbackHours: 6, limit: 3 };
await show('getFundingHistory', history, () => tools.getFundingHistory.execute!(history, options) as Promise<unknown>);

const candles = { coin: 'BTC', interval: '1h' as const, lookbackHours: 6, limit: 3 };
await show('getCandles', candles, () => tools.getCandles.execute!(candles, options) as Promise<unknown>);

if (address) {
  const positions = { address };
  await show('getPositions', positions, () => tools.getPositions.execute!(positions, options) as Promise<unknown>);
}
