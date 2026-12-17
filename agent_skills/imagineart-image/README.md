# 🎨 imagineart-image

Ask your agent for a picture and get a file back. This skill generates,
edits, and upscales images through the ImagineArt API: a prompt in, a
downloaded PNG out, with the submit-and-poll dance handled by a small
stdlib-only script instead of the model improvising HTTP calls.

## Install

```bash
npx skills add https://github.com/Shubhamsaboo/awesome-llm-apps/tree/main/agent_skills/imagineart-image
```

## Setup

You need an ImagineArt API key from
[platform.imagine.art](https://platform.imagine.art). Export it in the
environment your agent runs in:

```bash
export IMAGINE_API_KEY=your-key-here
```

`.env.example` lists the variables. `IMAGINE_MODEL` is optional and
overrides the default generation model (`imagineart-2.0`). Keep the real
key out of your repo and out of the chat.

## Try it

No key needed to see exactly what would be sent:

```bash
python3 scripts/imagineart_image.py generate \
  --prompt "A lighthouse in a snowstorm, poster style" \
  --aspect-ratio 3:4 --dry-run
```

With a key, the same command without `--dry-run` submits the generation,
polls until it finishes, and prints the image URL. Add `--out poster.png`
to download it before the signed URL expires.

Editing and upscaling take a public https image URL:

```bash
python3 scripts/imagineart_image.py edit \
  --prompt "Make it night, keep the building unchanged" \
  --image-url https://example.com/building.png --out building-night.png

python3 scripts/imagineart_image.py enhance \
  --image-url https://example.com/building.png --scale 4 --out building-4x.png
```

## What it costs you

Generations are paid per image from your ImagineArt balance, and the
script says so before it spends anything: dry runs are free, invalid
payloads are rejected locally, and a failed generation is refunded by the
API. Current model prices are in [references/api.md](references/api.md),
with the caveat that the live catalog is the source of truth.

## Limits

- Image models only. Video generation is a different endpoint and a
  different skill's job.
- Edit and enhance inputs must already be reachable at a public https URL.
  Local files are not uploaded.
- One image per run. Batch work belongs in a loop the user can see and
  stop, not hidden inside the skill.
