# 🔤 Arabic Text Doctor

Checks Arabic text in Markdown, text, and HTML files for the problems you
cannot see by reading: presentation-form characters from PDFs, Persian letters
that look like Arabic ones, tatweel, zero-width and bidi control characters,
mixed digit styles, Latin punctuation in Arabic sentences, and Arabic glued to
Latin words. It fixes only the mechanical ones and shows a diff first.

Not a translator and not a spell checker. Code blocks, inline code, URLs, and
link targets are never touched.

## Install

```bash
npx skills add https://github.com/Shubhamsaboo/awesome-llm-apps/tree/main/agent_skills/arabic-text-doctor
```

## Run

Ask the agent:

> Proofread the encoding of my Arabic README before I publish it.

Or run the deterministic core directly (Python 3.8+, standard library only):

```bash
python3 scripts/arabic_doctor.py check README.ar.md
python3 scripts/arabic_doctor.py check docs/ --json
python3 scripts/arabic_doctor.py fix README.ar.md --diff
python3 scripts/arabic_doctor.py fix README.ar.md --digits western --write
```

## Rules

Twelve rules, `AR001` to `AR012`, are described with rationale and known false
positives in [references/rules.md](references/rules.md). Use `--ignore` to turn
rules off, for example `--ignore AR002` for Persian or Urdu text.

## Test

```bash
python3 ../evals/arabic-text-doctor/test_arabic_doctor.py
```

## Privacy

Everything runs locally. No network calls, no model calls, no telemetry.
`fix` never writes a file unless `--write` is given.
