---
name: arabic-text-doctor
description: >-
  Checks and cleans Arabic text in Markdown, plain text, README and HTML files.
  Finds presentation-form characters copied from PDFs, Persian letters that
  look like Arabic ones, tatweel, zero-width and bidi control characters,
  mixed Western and Arabic-Indic digits, Latin commas and question marks inside
  Arabic sentences, misplaced spacing around Arabic punctuation, orphan
  diacritics, and Arabic glued to Latin words. Use when the user asks to proofread,
  clean, normalize, or fix Arabic text, a translated README, Arabic LLM output,
  RTL document encoding, or search that fails on Arabic words. Runs locally and
  offline; it does not translate or judge style.
license: Apache-2.0
compatibility: Python 3.8+ standard library only. No network access.
metadata:
  author: "Moamen Abdulraouf Mansour"
  version: "1.0.0"
  source: "https://github.com/Shubhamsaboo/awesome-llm-apps"
---

# Arabic Text Doctor

Arabic text that looks fine on screen can still be broken underneath: letters
pasted from a PDF are presentation forms that search cannot match, a Persian
`ی` stands in for an Arabic `ي`, and a stray `,` sits where the Arabic comma
`،` belongs. A model cannot see these by reading; code can. This skill runs a
deterministic scan, applies only the mechanical fixes, and leaves wording and
style to you and the user.

Everything runs locally. The script makes no network calls and never writes a
file unless `--write` is passed.

## When to use

- Proofreading or cleaning an Arabic README, document, or LLM-generated Arabic
- Arabic text copied from a PDF, a Word file, or a legacy font
- Arabic search, grep, deduplication, or embeddings that miss obvious matches
- A mixed Arabic/English document whose digits or punctuation look inconsistent
- Checking an Arabic translation file before a pull request

## When not to use

- Translating, rewriting, or judging the quality of the Arabic wording
- Persian, Urdu, or Pashto text, unless `--ignore AR002` is passed
- Adding diacritics (tashkeel) or correcting spelling
- Fixing right-to-left layout in CSS or UI code (this checks text, not styles)

## Run the check

```bash
python3 scripts/arabic_doctor.py check README.ar.md
python3 scripts/arabic_doctor.py check docs/ --json
cat draft.md | python3 scripts/arabic_doctor.py check -
```

Directories are scanned for `.md`, `.markdown`, `.txt`, `.rst`, `.html`, `.htm`.
Fenced code, inline code, URLs, e-mail addresses, HTML tags, and Markdown link
targets are skipped. Use `--ignore AR003,AR012` to silence rules the user does
not care about, and `--fail-on info` to exit non-zero on informational findings.

Read [references/rules.md](references/rules.md) before explaining a finding to
the user. Each rule lists why it matters and when it is a false positive.

## Apply the fixes

Fixes are mechanical only: NFKC for presentation forms, Persian to Arabic
letters, tatweel and zero-width removal, Arabic punctuation, punctuation
spacing, duplicate diacritics, and optional digit conversion.

```bash
python3 scripts/arabic_doctor.py fix README.ar.md --diff
python3 scripts/arabic_doctor.py fix README.ar.md --digits western --diff
python3 scripts/arabic_doctor.py fix README.ar.md --write
```

1. Show the `--diff` first and ask before `--write`.
2. Ask which digit style the document should use before passing `--digits`.
   Never pick one silently; both are correct Arabic.
3. Ask before removing tatweel from a title or logo text, where it may be
   deliberate.
4. Re-run `check` after `--write`. Remaining findings need a human decision.

## Report

1. Files scanned and Arabic-to-Latin letter ratio from `stats`
2. Findings grouped by rule, with line numbers and the offending characters
3. What was auto-fixable and what needs a decision (AR005, AR010, AR012, and
   AR006 digit style)
4. The diff, if fixes were proposed

Say plainly what was not checked: spelling, grammar, tone, and meaning.

## Files

- `scripts/arabic_doctor.py`: scanner and fixer, stdlib only
- `references/rules.md`: rule catalogue with rationale and false positives
