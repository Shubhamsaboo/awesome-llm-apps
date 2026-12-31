# Superseded Decision Checker

You ask your team's assistant when the app launches. It answers **April 7**, cites a real note and quotes it word for word. Would you accept the answer?

Here is what the team said about the launch.

| Date | Who | What they said |
| --- | --- | --- |
| Sep 14 | Priya | We launch the mobile app on March 3. |
| Oct 20 | Priya | The app launch moves to April 7, because store review takes longer than we planned. |
| Nov 30 | Sam | Security wants another month, so we are going with **May 12** instead. |

The last note never says "app" or "launch", so keyword search does not return it. The quote is genuine and the citation resolves, but the answer is out of date. RAG can fail this way: the source is real, but outdated. This tutorial adds a check for that case: after the model cites a note, look up the newest note on the same topic **by date instead of by relevance**, and reject the answer if there is a later one.

## Run it

From this directory, use Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync --frozen
export OPENAI_API_KEY=your-openai-key
uv run --frozen python app.py "When do we launch the app?"
```

An OpenAI model reads the retrieved notes and returns an answer, one note ref and an exact quote. The app checks that draft. If the source was replaced, the model gets the newer note and one more try. A question with no matching notes never reaches the model.

Set `OPENAI_MODEL` to use another model that supports structured outputs. Edit [decisions.json](decisions.json) to use your own log.

## See each rejection without a key

`--demo` runs five fixed drafts, the kind a model can plausibly write, through the same check.

```bash
uv run --frozen python app.py --demo
uv run --frozen python -m unittest -v
```

| Draft | Outcome | Why |
| --- | --- | --- |
| Launch is March 3 | REJECTED · SUPERSEDED | Two later notes changed it |
| Launch is April 7 | REJECTED · SUPERSEDED | Retrieval never returned the May 12 note |
| Refunds take 30 days "for paid plans" | REJECTED · QUOTE_NOT_FOUND | The note says every plan |
| Refund window is 30 days on every plan | ACCEPTED · CURRENT | Exact quote from the newest note |
| The database is MySQL | REJECTED · UNKNOWN_SOURCE | The cited note was not retrieved |

## How the check works

1. **Keep every version.** A new decision is a new note with its own date. Nothing overwrites the old one, so a rejection can show what changed and when.
2. **Tie the answer to one retrieved note.** In [checker.py](checker.py), the cited ref must be in the search results and the quote must appear in that note.
3. **Read again by time.** Search ranks by relevance, so it cannot show that nothing newer exists. `newest(topic)` ignores relevance and returns the last note on the topic.
4. **Compare dates in code.** A later note, or a different one with the same timestamp, rejects the draft. The model has no say in it.

## Use another store

Any store works if it can do two things: search, and return the newest note on a topic by date. Implement `search` and `newest` from `DecisionMemory` in [checker.py](checker.py).

[alexein_memory.py](alexein_memory.py) is a worked example. It keeps the log in [Alexein](https://docs.alexein.ai), a hosted memory API that searches by meaning. It is optional and needs its own key.

```bash
uv sync --frozen --extra alexein
export ALEXEIN_API_KEY=your-alexein-key
uv run --frozen --extra alexein python app.py --memory alexein --load
uv run --frozen --extra alexein python app.py --memory alexein "When do we launch the app?"
uv run --frozen --extra alexein python app.py --memory alexein --forget
```

`--load` sends the seven sample decisions to a memory named `decision-log-demo`, and `--forget` erases those seven. Your question goes to Alexein, and the notes it finds go to OpenAI.

## Limits

- **CURRENT** means the quoted note is the newest one *on its topic*. Topics are assigned when a note is saved, so a decision filed under the wrong topic is missed.
- The check compares the quote with the note. It does not judge whether the answer's wording follows from the quote, so show the source next to the answer, as this app does.
- A newer note always wins, even if it only comments on the decision. Save decisions, not discussion.
- The local search is plain keyword overlap in English.
