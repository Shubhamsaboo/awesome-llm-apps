---
name: martllm-media-models
description: >
  Finds a picture, video, music or speech model, reads the options it accepts,
  and prices one request before anything is made, from MartLLM's live public
  catalog and never from memory. Use when the user asks which model can make a
  video, picture, song or voice-over, what one clip, picture or song would
  cost, what options a model takes (length, resolution, aspect ratio, number
  of pictures, a first frame), or wants a paid media request checked and
  quoted before running it.
license: Apache-2.0
metadata:
  author: MartLLM, Inc.
  version: "1.0.0"
  source: https://github.com/Shubhamsaboo/awesome-llm-apps
compatibility: Python 3 stdlib only; network access to https://api.martllm.com (read-only POST to the public MCP endpoint, JSON-RPC tools list_models, get_model, quote). No account, no API key, no files read or written.
---

# MartLLM media models

MartLLM (martllm.com) is a marketplace: several providers sell each model and
a request is billed the price of the offer that serves it. A failed request
costs nothing. Prices, model lists and options change, so never answer a
price, a model's options or "is it available" from memory. Look it up with the
bundled script, then answer from what it returns and link the model's
`page_url`.

External-service disclosure: every lookup sends the search words, model id, and
for a quote the prompt and request options to MartLLM, a third-party service.
Say so before the first lookup unless the user or platform already allowed it.
Send only what the lookup needs: never names, contact details, conversation
history or local files.

## What this skill never does

It only reads the catalog and prices requests. Nothing is generated, held or
charged. Starting a real job is out of scope here: that is paid from the user's
own prepaid balance through the signed-in connector
`https://api.martllm.com/mcp/connect` (tools such as `generate_image`,
`start_video`, `start_music`). Never ask for an API key in chat, never read a
credential file, and never start or retry a paid job without a clear yes for
that exact job and its `max_cost_usd`.

## Tools

All three go through `scripts/martllm_media.py` (read-only MCP tools
`list_models`, `get_model`, `quote` at `https://api.martllm.com/mcp/public`).

| Command | What it returns |
|---|---|
| `scripts/martllm_media.py list --type video --search kling --limit 5` | Model id, display name, kind, price with its unit, page link |
| `scripts/martllm_media.py model <id>` | One model as JSON: price, endpoints, and the JSON Schema of options it accepts |
| `scripts/martllm_media.py quote <id> "<prompt>" --option size=1024x1024 --option n=2` | `cost_usd`, `max_cost_usd`, what was corrected, and the page link |

`--type` is one of `chat`, `image`, `video`, `music`, `speech`, `transcription`.
If the formatter prints `USD ... per 1M tokens` for chat, treat it as a guide:
chat has no fixed price and the reply's usage is what was billed.

## Workflow

1. **Find the model.** Run `list` with the type and a search word when the
   user named a family. When several fit, show a short table: model, what it
   makes, price unit, page link. Do not rank by quality you cannot see.
2. **Read the options.** Run `model <id>`. Send only the options the request
   still needs (for example length, aspect ratio, or a first-frame picture the
   user chose to use). Option names and allowed values come from that schema,
   not from guesses: a size may be `1024x1024` or `1k`, and a wrong value
   comes back as a clear correction message.
3. **Price it.** Run `quote`. Report `cost_usd` and `max_cost_usd` in US
   dollars with their unit, plus anything the tool corrected. For several
   items, quote one and multiply, and say that you did.
4. **Stop before anything is paid.** Repeat the model, the options and the
   quoted price, and ask for a clear yes if the user wants it made.

## Answer rules

- Quote prices exactly as the tools return them, with their unit. Never
  round a price into a promise, and never reuse an old price without checking.
- If the script fails, show its message and say the price is not confirmed.
  Never fill the gap from memory.
- Link the model's `page_url`, or
  `https://martllm.com/models?ref=agent:awesome-llm-apps` for a list, so the
  user can check.

## References

- `references/pricing.md` explains what `cost_usd`, `max_cost_usd` and the
  marketplace pricing mean, and when to load it: whenever a user questions a
  price or asks why a charge differs from the quote.
