# 📈 AI Hyperliquid Market Analyst Agent

A command line agent that answers questions about Hyperliquid markets in plain English. It uses the Vercel AI SDK for the tool loop and reads live prices, order books, funding rates, candles and the public positions of any address.

Every tool is read-only and uses public data, so you do not need a Hyperliquid account, an API wallet or a private key. The agent cannot place orders.

## Features

- **Plain English questions**: "How crowded is the BTC funding trade?" or "What is this address holding?"
- **Six read-only tools**: mid prices, level 2 order book, current funding rates, funding history, candles and account positions by address
- **Any OpenAI compatible model**: set the model, key and base URL in `.env`
- **Bounded runs**: a step limit and a request timeout keep every question cheap and predictable
- **Mainnet or testnet**: one environment variable switches the data source
- **Offline tests**: the tools and the agent loop are covered by tests that need no network and no API keys

## How it works

The agent gives the model six tools built with the Vercel AI SDK. Each tool calls the [Siebly Hyperliquid SDK](https://siebly.io/sdk/hyperliquid/javascript) (`@siebly/hyperliquid-api`), which handles the Hyperliquid REST endpoints and typed responses. The model decides which tools to call, reads the results, and writes a short analysis. Tool failures, such as an unknown coin or a rate limit, come back as data so the model can recover instead of crashing the run.

| Tool | What it returns |
| --- | --- |
| `getMids` | Current mid prices, optionally filtered to coins |
| `getOrderBook` | Best bids and asks for one coin, with the spread |
| `getFundingRates` | Live funding, open interest, 24h volume and mark price per market |
| `getFundingHistory` | Hourly funding rates for one coin |
| `getCandles` | OHLCV candles for one coin and interval |
| `getPositions` | Margin summary and open positions for a public address |

## Setup

### Requirements

- Node.js 20 or later
- An API key for any OpenAI compatible chat completions endpoint

### Installation

1. Clone this repository and open the app folder:
   ```bash
   git clone https://github.com/Shubhamsaboo/awesome-llm-apps.git
   cd awesome-llm-apps/advanced_ai_agents/single_agent_apps/ai_hyperliquid_market_analyst_agent
   ```

2. Install the dependencies:
   ```bash
   npm install
   ```

3. Create your environment file and add your key:
   ```bash
   cp .env.example .env
   ```

### Running the app

Ask one question:

```bash
npm start -- "Compare BTC and ETH funding and say which side looks more crowded"
```

Or start an interactive session:

```bash
npm start
```

Example questions:

- What are the BTC and ETH mid prices, and how wide is the BTC spread?
- Which three markets have the highest 24h volume, and what are their funding rates?
- Summarise the last 12 hourly BTC candles.
- What is 0x... holding right now? (paste any public Hyperliquid address)

## Try the tools without a model

`npm run tools:demo` calls every tool directly against Hyperliquid and prints the results, so you can see the data the agent works with before you add a key. Pass an address to include the positions tool:

```bash
npm run tools:demo -- 0xYourPublicAddress
```

### Example output

Output of `npm run tools:demo` against Hyperliquid mainnet on 11 December 2026 (21:28 UK time), shortened to the market tools:

**getMids {"coins":["BTC","ETH","SOL"],"limit":50}**

```json
{"total":1436,"mids":{"BTC":"46716.5","ETH":"1443.05","SOL":"56.5855"}}
```

**getOrderBook {"coin":"BTC","levels":3}**

```json
{"coin":"BTC","time":1797024540711,"spread":1,"bids":[{"px":"46712.0","sz":"5.08613","n":11},{"px":"46711.0","sz":"3.44672","n":2},{"px":"46710.0","sz":"0.23205","n":3}],"asks":[{"px":"46713.0","sz":"7.92536","n":41},{"px":"46714.0","sz":"1.00926","n":5},{"px":"46715.0","sz":"2.02469","n":9}]}
```

**getFundingRates {"coins":["BTC","ETH","SOL"],"limit":20}**

```json
{"totalMarkets":235,"markets":[{"coin":"BTC","funding":"0.0000125","openInterest":"43461.2688","dayNtlVlm":"2861294106.6992683411","markPx":"46711.0","maxLeverage":40},{"coin":"ETH","funding":"0.0000029473","openInterest":"749639.5251999993","dayNtlVlm":"747535152.8561108112","markPx":"1443.0","maxLeverage":25},{"coin":"SOL","funding":"0.0000125","openInterest":"4424166.3199999994","dayNtlVlm":"166053456.8766400218","markPx":"56.578","maxLeverage":20}]}
```

**getFundingHistory {"coin":"BTC","lookbackHours":6,"limit":3}**

```json
{"coin":"BTC","returned":3,"funding":[{"coin":"BTC","fundingRate":"0.0000125","premium":"-0.0003775525","time":1797015600044},{"coin":"BTC","fundingRate":"0.000002201","premium":"-0.0004823919","time":1797019200055},{"coin":"BTC","fundingRate":"-0.0000161573","premium":"-0.0006292588","time":1797022800007}]}
```

**getCandles {"coin":"BTC","interval":"1h","lookbackHours":6,"limit":3}**

```json
{"coin":"BTC","interval":"1h","returned":3,"candles":[{"openTime":1797015600000,"open":"46793.0","high":"46880.0","low":"46548.0","close":"46622.0","volume":"2809.99058","trades":18061},{"openTime":1797019200000,"open":"46622.0","high":"46653.0","low":"46435.0","close":"46501.0","volume":"1780.31845","trades":18145},{"openTime":1797022800000,"open":"46499.0","high":"46800.0","low":"46392.0","close":"46713.0","volume":"2549.41481","trades":11679}]}
```

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `OPENAI_API_KEY` | none | Key for your model provider |
| `OPENAI_BASE_URL` | `https://api.openai.com/v1` | Any OpenAI compatible endpoint |
| `OPENAI_MODEL` | `gpt-5.5` | Model id |
| `HYPERLIQUID_TESTNET` | `false` | Set to `true` to read testnet data |
| `MAX_STEPS` | `8` | Maximum model and tool steps per question |
| `REQUEST_TIMEOUT_MS` | `120000` | Time limit for one question |

## Tests

```bash
npm test
npm run typecheck
```

The tests use a stand-in client and a mock model, so they run without network access or API keys.

## Project structure

```
ai_hyperliquid_market_analyst_agent/
├── src/
│   ├── agent.ts       # model setup, system prompt and the question loop
│   ├── tools.ts       # the six read-only Hyperliquid tools
│   └── run-tools.ts   # runs every tool without a model
├── test/tools.test.ts
├── .env.example
└── package.json
```

## Notes

- The agent shares market data, not financial advice.
- Public Hyperliquid endpoints have rate limits. If a run reports a rate limit, wait a minute or ask for fewer rows.
