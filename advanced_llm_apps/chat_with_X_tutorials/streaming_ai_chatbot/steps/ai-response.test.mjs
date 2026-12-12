import assert from 'node:assert/strict'
import { registerHooks } from 'node:module'
import test from 'node:test'

const boundary = {
  createClient() { throw new Error('Missing test client') },
  OpenAI: class { constructor(options) { return boundary.createClient(options) } },
  z: { object: (value) => value, string: () => ({}) },
}
globalThis.__chatResponseTestBoundary = boundary
const hooks = registerHooks({
  resolve(specifier, context, nextResolve) {
    if (specifier === 'openai' || specifier === 'zod') {
      const name = specifier === 'openai' ? 'OpenAI' : 'z'
      return { url: `data:text/javascript,export const ${name} = globalThis.__chatResponseTestBoundary.${name};`, shortCircuit: true }
    }
    return nextResolve(specifier, context)
  },
})
const { handler } = await import('./ai-response.step.ts')
hooks.deregister()
delete globalThis.__chatResponseTestBoundary

function context() {
  const updates = []
  const errors = []
  return {
    updates,
    errors,
    logger: { info() {}, error: (...args) => errors.push(args) },
    streams: { conversation: { async set(conversation, message, data) {
      assert.equal(conversation, 'conversation-1')
      assert.equal(message, 'assistant-1')
      updates.push(data)
    } } },
  }
}
const input = { message: 'Hello', conversationId: 'conversation-1', assistantMessageId: 'assistant-1' }

test('client initialization failure completes the pending response with an error', async (t) => {
  const failure = new Error('Missing API key')
  t.mock.method(boundary, 'createClient', () => { throw failure })
  const state = context()
  await handler(input, state)
  assert.equal(state.updates.length, 1)
  assert.equal(state.updates[0].status, 'completed')
  assert.match(state.updates[0].message, /encountered an error/)
  assert.equal(state.errors[0][1].error, failure)
})

test('provider request failures still finish the response', async (t) => {
  t.mock.method(boundary, 'createClient', () => ({ chat: { completions: {
    async create() { throw new Error('Provider unavailable') },
  } } }))
  const state = context()
  await handler(input, state)
  assert.deepEqual(state.updates.map((item) => item.status), ['streaming', 'completed'])
  assert.match(state.updates.at(-1).message, /encountered an error/)
})

test('successful streaming keeps the complete text and ignores empty chunks', async (t) => {
  t.mock.method(boundary, 'createClient', () => ({ chat: { completions: {
    async *create() {
      yield { choices: [{ delta: { content: 'Hello' } }] }
      yield { choices: [] }
      yield { choices: [{ delta: { content: ' there' } }] }
    },
  } } }))
  const state = context()
  await handler(input, state)
  assert.equal(state.updates.at(-1).status, 'completed')
  assert.equal(state.updates.at(-1).message, 'Hello there')
  assert.equal(state.errors.length, 0)
})
