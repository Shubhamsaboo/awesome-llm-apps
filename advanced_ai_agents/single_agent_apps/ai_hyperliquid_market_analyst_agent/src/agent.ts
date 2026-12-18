import 'dotenv/config';
import { createInterface } from 'node:readline/promises';
import { stdin, stdout } from 'node:process';
import { createOpenAICompatible } from '@ai-sdk/openai-compatible';
import { RestClient } from '@siebly/hyperliquid-api';
import { generateText, stepCountIs, type LanguageModel } from 'ai';
import { createHyperliquidTools } from './tools.js';

export const SYSTEM_PROMPT = `You are a Hyperliquid market analyst. You only have read-only tools, so you can look at prices, order books, funding, candles and the public positions of an address, but you cannot place orders.
Rules:
- Call tools for every number you quote. Never guess a price, rate or balance.
- Say which coin, interval and time window each number comes from.
- Funding rates are hourly fractions: 0.0001 means 0.01% per hour.
- Keep answers short: a headline, three or four supporting points, then what you would check next.
- This is market data, not financial advice.`;

export interface AgentConfig {
  apiKey: string;
  baseURL: string;
  modelId: string;
  testnet: boolean;
  maxSteps: number;
  timeoutMs: number;
}

export function readConfig(env: NodeJS.ProcessEnv = process.env): AgentConfig {
  const apiKey = env.OPENAI_API_KEY;
  if (!apiKey) throw new Error('Set OPENAI_API_KEY in .env (see .env.example).');
  return {
    apiKey,
    baseURL: env.OPENAI_BASE_URL || 'https://api.openai.com/v1',
    modelId: env.OPENAI_MODEL || 'gpt-5.5',
    testnet: env.HYPERLIQUID_TESTNET === 'true',
    maxSteps: Number(env.MAX_STEPS) || 8,
    timeoutMs: Number(env.REQUEST_TIMEOUT_MS) || 120_000,
  };
}

export async function ask(
  question: string,
  model: LanguageModel,
  config: Pick<AgentConfig, 'testnet' | 'maxSteps' | 'timeoutMs'>,
  client: RestClient = new RestClient({ testnet: config.testnet }),
) {
  const result = await generateText({
    model,
    system: SYSTEM_PROMPT,
    prompt: question,
    tools: createHyperliquidTools(client),
    stopWhen: stepCountIs(config.maxSteps),
    abortSignal: AbortSignal.timeout(config.timeoutMs),
  });
  const calls = result.steps.flatMap((step) => step.toolCalls.map((call) => `${call.toolName}(${JSON.stringify(call.input)})`));
  return { text: result.text, calls };
}

async function main() {
  const config = readConfig();
  const provider = createOpenAICompatible({ name: 'llm', apiKey: config.apiKey, baseURL: config.baseURL });
  const model = provider.chatModel(config.modelId);

  const fromArgs = process.argv.slice(2).join(' ').trim();
  const questions: string[] = [];
  if (fromArgs) {
    questions.push(fromArgs);
  } else {
    const rl = createInterface({ input: stdin, output: stdout });
    console.log('Hyperliquid market analyst. Ask about prices, books, funding, candles or an address. Ctrl+C to quit.');
    for (;;) {
      const line = (await rl.question('> ')).trim();
      if (!line) continue;
      const { text, calls } = await ask(line, model, config);
      console.log(`\n[tools] ${calls.join(', ') || 'none'}\n\n${text}\n`);
    }
  }

  for (const question of questions) {
    const { text, calls } = await ask(question, model, config);
    console.log(`[tools] ${calls.join(', ') || 'none'}\n\n${text}`);
  }
}

if (import.meta.url === `file://${process.argv[1]}`) {
  main().catch((error) => {
    console.error(error instanceof Error ? error.message : error);
    process.exit(1);
  });
}
