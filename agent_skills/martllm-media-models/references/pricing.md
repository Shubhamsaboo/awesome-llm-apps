# Reading a MartLLM price

Load this when the user asks why a price is what it is, why a charge differs
from the quote, or whether a failed request is billed.

- **Marketplace, not a price list.** Several providers sell the same model. A
  request is billed the price of the offer that serves it. `quote` returns the
  price at the offer it would go to now.
- **`cost_usd`** is the price of that request. **`max_cost_usd`** is what is
  held while it runs. Send `max_cost_usd` as the request's `max_cost` so a job
  is never billed above it.
- **If the first offer cannot make the request**, the next offer makes it and
  bills that offer's price; `usage.cost_note` in the reply says so.
- **A request no offer made costs nothing.** Failed requests are not billed.
- **Chat is different.** There is no fixed per-token price. `input_usd` and
  `output_usd` are what buyers paid on average over 7 days (or the cheapest
  offer now); each reply's usage carries the real `cost_usd`.
- **No free tier.** Requests run on a prepaid balance with a $5 minimum
  top-up. The catalog and quote tools work without an account or key.
- **Prices are live.** Re-run `quote` before relying on a number; never repeat
  an earlier figure as current.
