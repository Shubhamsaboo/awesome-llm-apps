# Necromancer mode — check the graveyard before starting a new project

Trigger: the user announces a *new* project ("I want to build X", "let me start
X", "scaffold X for me"). Before any scaffolding, ask the graveyard whether a
prior attempt at the same idea already exists.

## The rule in one line

Mention a prior attempt **exactly once**, then get out of the way. The new
project is never blocked, never argued against, and never silently replaced.

## Why

`SKILL.md` already says: "The user proposes a new project — check the graveyard
first (see Necromancer mode). There's a decent chance they already built half of
it." A prior attempt is the cheapest possible resurrection: the repo, its
history and its half-done decisions already exist locally.

## Step 1 — resolve the idea to keywords, locally

Turn the project name into a small set of slug words: lowercase, split on
non-alphanumerics, drop a short stop-word list (`my`, `the`, `app`, `tool`,
`new`, `v2`, `build`, `project`, ...). Example: "a newsletter analytics
dashboard" -> `newsletter`, `analytics`, `dashboard`.

No network call, no embedding, no model. This is a keyword match over names
and paths already on disk, which is all "half of it is already built" needs.

## Step 2 — look in both places, in this order

| Source | How | What it tells you |
|---|---|---|
| Recorded state | `--state FILE` -> `last_scan.dead[]` / `last_scan.finished[]` | the project's own verdicts from the last scan, no rescan needed |
| Live scan | `graveyard.py <roots> --json report.json` | the same shape, freshly computed, for when no state file exists |

Match on the project `name`, on the repo directory name, and on the path
(`path` field). A hit is a corpse whose name or path contains one of the
keywords — `newsletter-dash`, `newsletter_analytics`, `dash/newsletter` all
match `newsletter` / `analytics`.

Helper: `scripts/graveyard.py --find-related <keyword> [--state FILE]`
prints the candidates found in the state file (or writes nothing and exits 0
when there is no state) as one JSON line, so the agent can read it without
loading a whole report.

## Step 3 — say it once, with the choice

Use the measured facts, not vibes: name, cause of death with its evidence,
lifespan, commit count, pulse.

> Before you scaffold this, the graveyard has `newsletter-dash` — died of
> `deploy_fear` 3 months ago, 41 commits, pulse 70 (README and tests present,
> no deploy config). Do you want to **resurrect** that (one path, its existing
> history) or **start fresh**? Either way I'll follow your call.

Then follow the user's answer:

- **resurrect** -> stay in the graveyard: `--mark-resurrected <path> --state
  FILE`, then the resurrection steps from `SKILL.md`.
- **start fresh** -> scaffold the new project. Mention the prior attempt once
  and never bring it up again in the session.
- **no hit** -> say nothing about the graveyard and scaffold. Absence of a
  corpse is the common case; it is not a finding worth a sentence.

## What this mode never does

- It never blocks, warns against, or re-orders the user's new project.
- It never scans a directory the user has not pointed at; the usual suspects
  apply when no root is given, same as a normal scan.
- It never writes inside a scanned repo, and never touches the network.
- It never names a prior attempt in a report the user might share without
  asking first: name it in the reply, not in a file.

## Acceptance (what a good run looks like)

1. The check ran before the first scaffold file was written.
2. A hit was mentioned exactly once, with cause of death and one
   resurrect-or-restart choice.
3. The user's choice was respected, whichever it was.
4. No hit -> the word "graveyard" does not appear in the reply.
