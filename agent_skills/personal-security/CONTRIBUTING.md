# Contributing

First of all — thank you. 💖 This skill exists because people like you
read it, used it, and wanted it better. Every fix, guide addition and
script improvement makes someone's security audit a little safer.

## Three ways to help

1. **Fix something** — broken link, outdated step, unclear wording
2. **Add coverage** — a domain we haven't covered yet (see below)
3. **Improve the machinery** — scripts, validators, templates

## Before you start

- Read [SKILL.md](SKILL.md) — it's the entry point and explains the flow.

## What you need

- **Small fix?** Edit the file directly on GitHub — no install needed.
- **Bigger change?** Clone the repo; you'll want git and Python 3
  (for running the checks locally — optional but handy).

## What happens when you open a PR

An automated check runs on GitHub as soon as you submit:

- ✅ **All good** — a maintainer reviews it
- ❌ **Needs changes** — a comment lists exactly which file/rule failed
  and how to fix it. Fix, push again, it re-runs automatically.

No setup, no installs — just write your change and open the PR.

## The rules that matter (that's all of them)

- **No secrets, ever.** No passwords, PII, account details — in code,
  docs, examples or commit messages. Use generic labels (Bank A, A-001).
- **Provider-neutral.** Describe the control, not one vendor's menu —
  menus change, principles don't.
- **Link, don't duplicate.** One canonical home per rule; other files
  link to it. This keeps the skill small enough to actually maintain.
- **Cite sources** for non-obvious security claims.
- **Plain language.** Our readers are non-technical — if they can't
  check it, it doesn't belong.

## Adding a new guide? Where it goes

Guides are organized by **audit target** — what the checklist operates
on, not what the thing physically is. To place a guide, ask what its
checklist actually audits, then pick the `guides/` subdirectory whose
name describes that target:

- Incident response → the incidents area
- Recurring schedule → the routine/review area
- A person or household (not a device or account) → the home/family area
- A sensitive data domain (e.g. health) → its dedicated area
- The network itself (router, WiFi, traffic) → the network area
- An endpoint you operate (config, firmware, permissions) → the devices area
- Otherwise — identity, account, service relationship → the accounts area

Two tiebreakers:

- **"Who can access" beats "what it is"** — a household access-governance
  checklist belongs with the people/home guides even if the objects are devices.
- **Sensitivity domain overrides object type** — a dedicated sensitive-data
  area wins over the generic device/account area.

When a topic spans layers, place it by its *primary* checklist and
cross-link the rest — don't duplicate. If no existing area fits, open an
issue to discuss a new one rather than creating a dir casually.

## What fits / what doesn't

✅ Guide additions for uncovered domains · clearer wording · new
   checkable controls · script fixes · validator improvements

❌ Vendor-specific tutorials · fear-based warnings without a checkable
   action · theoretical attacks a normal user can't act on · runtime
   audit data (that lives in each user's private dir, never here)

## Your PR

- Branch from `main`, keep the PR focused on one fix or topic
- Small is beautiful — one fix or one topic per PR
- First PR? Say hi — reviewers are friendly, feedback is about the
  content not the person

Questions or ideas? Open an issue first for anything big — we'd rather
talk before you write 500 lines.
