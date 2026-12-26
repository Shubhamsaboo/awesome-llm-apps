# Check signup email delivery with MCP and the Vercel AI SDK

A staging test clicks **Sign up**. Did the welcome email arrive twice?
This example lets a model suggest a debugging step without giving it
the inbox, the expected subject or the ability to send email.

## Run offline

Use Node.js 22.9+ from this directory.

```sh
npm ci
npm start
npm test
```

The default demo compares two synthetic subjects and prints
`{ inspected: 2, matches: 1 }`. The tests run the full AI SDK tool loop
with a mock model and a simulated MCP response. No credentials are required.

## Try a staging inbox

1. Set up a dedicated test inbox in the [Atomic Mail dashboard](https://dashboard.atomicmail.ai).
   Get its API key from **Connect**. It has full access to that inbox.
2. Copy `.env.example` to `.env`. Set `ATOMIC_MAIL_API_KEY` and
   [AI_GATEWAY_API_KEY](https://vercel.com/docs/ai-gateway).
   Optionally set `AI_MODEL` to a tool-calling model available to your gateway.
   Live model calls can incur charges. Keep both keys out of version control.
3. Trigger a signup in your own test app. Use a unique subject for this run,
   then pass it exactly as sent:

```sh
npm start -- --live "Welcome 4821"
```

## What crosses the model boundary?

The model can request one operation, `checkInbox`, with no arguments.
The handler calls [readInbox](https://docs.atomicmail.ai/ai-sdk) over
hosted MCP and compares up to 20 recent subjects locally. The model
gets counts and can suggest a next step. It cannot change the filter
or select a write tool. A second request hits the local read limit.

Example output:

```json
{
  "inspected": 12,
  "matches": 2,
  "suggestion": "Check whether a retry queued the welcome notification twice."
}
```

Only the counts come from code. The suggestion is generated and may be
wrong. Matching subjects alone cannot identify a sender or prove the cause
of a duplicate. Zero matches can mean a delay or a message outside the
latest 20. A failed read exits with an error instead of reporting zero.
