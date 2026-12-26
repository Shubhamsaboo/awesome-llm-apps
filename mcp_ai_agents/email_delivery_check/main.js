import { checkDelivery, countMatches } from './delivery.js';

const [mode, subject] = process.argv.slice(2);
if (mode === undefined) {
  const sample = [{ subject: 'Welcome 4821' }, { subject: 'Welcome 48210' }];
  console.log('Offline fixture', countMatches(sample, 'Welcome 4821'));
} else if (mode !== '--live' || !subject?.trim()) {
  console.error('Usage: npm start -- --live "Welcome 4821"');
  process.exitCode = 1;
} else if (!process.env.ATOMIC_MAIL_API_KEY || !process.env.AI_GATEWAY_API_KEY) {
  console.error('Set ATOMIC_MAIL_API_KEY and AI_GATEWAY_API_KEY in .env');
  process.exitCode = 1;
} else {
  try {
    const result = await checkDelivery(subject, {
      model: process.env.AI_MODEL || 'openai/gpt-5-mini',
    });
    console.log(JSON.stringify(result, null, 2));
  } catch {
    console.error('Check failed. Verify the inbox key, model access and network.');
    process.exitCode = 1;
  }
}
