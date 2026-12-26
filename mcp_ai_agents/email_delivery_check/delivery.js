import { atomicMailTools } from '@atomicmail/ai-sdk';
import { generateText, isStepCount, tool } from 'ai';
import { z } from 'zod';

// Keep subjects, senders and message previews on the application side.
export function countMatches(messages, subject) {
  if (!Array.isArray(messages) || messages.some(m => typeof m?.subject !== 'string')) {
    throw new Error('Unexpected inbox response');
  }
  return {
    inspected: messages.length,
    matches: messages.filter(m => m.subject === subject).length,
  };
}

export async function checkDelivery(subject, { model, mail = {} }) {
  if (!subject?.trim()) throw new Error('Provide a unique test subject');
  const { readInbox } = atomicMailTools({ ...mail, timeout: 10000 });
  let attempted = false;
  let counts;
  const result = await generateText({
    model,
    maxRetries: 0,
    maxOutputTokens: 512,
    abortSignal: AbortSignal.timeout(45000),
    stopWhen: isStepCount(2),
    prepareStep: ({ stepNumber }) => ({
      toolChoice: stepNumber === 0 ? 'required' : 'none',
    }),
    prompt: 'Check the latest 20 received emails for a staging signup. ' +
      'Based on the match count, suggest one debugging step in a sentence. ' +
      'Consider delayed delivery or duplicate notifications. Never claim non-delivery.',
    tools: {
      checkInbox: tool({
        description: 'Count exact matches for the configured test subject.',
        inputSchema: z.object({}).strict(),
        execute: async (_, options) => {
          if (attempted) throw new Error('Read budget exhausted');
          attempted = true;
          try {
            const { messages } = await readInbox.execute({ limit: 20 }, options);
            counts = countMatches(messages, subject);
            return counts;
          } catch {
            // Do not forward provider errors or mailbox data to the model.
            throw new Error('Inbox check failed');
          }
        },
      }),
    },
  });
  if (!counts) throw new Error('Inbox check failed');
  return { ...counts, suggestion: result.text.trim() };
}
