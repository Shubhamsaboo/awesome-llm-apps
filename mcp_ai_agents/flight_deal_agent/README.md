# Flight deal agent

Ask for a one-way fare for one adult on flexible dates. A local Ollama model proposes
the route, date range and USD ceiling. Check all three before approving a search.
Only the approved parameters go to [Ignav](https://ignav.com/docs/mcp).
Your key goes directly to Ignav and stays out of the model prompt.

With Python 3.11+, uv and [Ollama](https://ollama.com/) running locally, run
these commands from this directory.

```sh
uv sync
uv run python -m unittest  # offline, no keys or model needed
ollama pull qwen2.5:3b
cp .env.example .env       # once, then fill in your local IGNAV_API_KEY
uv run --env-file .env agent.py
```

Try “SFO to JFK, 14 to 18 days from today, up to 350 USD.” Choose 1–31 consecutive
dates in the next 329 days (UTC). Adjust `OLLAMA_MODEL` to use another local, non-thinking model
with structured output. Get a key in the [Ignav dashboard](https://ignav.com/dashboard).

On approval the agent calls `search_cheapest_dates` once. If a date qualifies, it
calls `search_flights` for the lowest calendar quote and shows the cheapest matching
itinerary returned for that day. Both calls can [incur charges](https://ignav.com/pricing).
Calendar estimates may change. The agent stops after one exact search and never buys tickets.
