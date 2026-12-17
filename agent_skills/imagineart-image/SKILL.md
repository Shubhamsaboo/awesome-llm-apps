---
name: imagineart-image
description: >
  Generates, edits, and upscales images through the ImagineArt API from a
  text prompt or an existing image URL, then downloads the result. Use when
  the user asks to generate an image, make a poster or illustration, create
  text to image artwork, edit a photo from a prompt, swap a background or
  outfit in a picture, enhance or upscale an image, or mentions ImagineArt
  image models such as imagineart-2.0. Not for cropping, compressing, or
  resizing files locally, and not for video generation.
license: Apache-2.0
metadata:
  author: Saim Shafique
  version: "1.0.0"
  source: https://github.com/Shubhamsaboo/awesome-llm-apps
compatibility: Python 3 stdlib only. Network access to https://api.imagine.art when a command runs, using IMAGINE_API_KEY from the environment as a Bearer token. Dry runs and the eval tests work offline with no key.
---

# ImagineArt image

Most skills in this repo work on what is already on your machine. This one
asks a model for a picture that does not exist yet, so it spends real
credits. Treat a generation like a paid API call, because it is one:
confirm the prompt and model before a batch, and never retry a submit
blindly. A generation that fails is refunded, but a second submit is a
second charge.

## Before you run anything

The script reads `IMAGINE_API_KEY` from the environment. If it is missing,
stop and ask the user to export it. Do not ask them to paste the key into
the chat, and do not write it into a file in the project.

Check the request first with a dry run. It prints the exact payload and
touches no network:

```bash
python3 scripts/imagineart_image.py generate \
  --prompt "A red convertible above Cinque Terre at golden hour" \
  --aspect-ratio 16:9 --dry-run
```

## Commands

Generate from a prompt. The default model is `imagineart-2.0`, or whatever
`IMAGINE_MODEL` is set to:

```bash
python3 scripts/imagineart_image.py generate \
  --prompt "A small bakery storefront at dawn, warm light in the windows" \
  --aspect-ratio 4:3 --out bakery.png
```

Edit an image that already has a public https URL. Repeat `--image-url`
for up to three reference images on the default edit model:

```bash
python3 scripts/imagineart_image.py edit \
  --prompt "Change the sofa fabric to deep green velvet, keep everything else" \
  --image-url https://example.com/room.png --out room-green.png
```

Upscale an image. Scale is 2, 4, 8, or 16, and bigger scales cost more:

```bash
python3 scripts/imagineart_image.py enhance \
  --image-url https://example.com/portrait.png --scale 4 --out portrait-4x.png
```

List what the catalog currently offers, or check a generation that was
submitted earlier:

```bash
python3 scripts/imagineart_image.py models
python3 scripts/imagineart_image.py status <generation-id> --out result.png
```

## How a run behaves

Generation is asynchronous. The script submits, then polls every 3 seconds
for up to 10 minutes, waiting out a 429 using the `Retry-After` header. Use
`--no-wait` when the user wants the generation id now and the picture
later. Output URLs are signed and expire, so download with `--out` in the
same run whenever the user wants to keep the image.

The script validates what it can before spending anything: prompt length,
aspect ratio and style for ImagineArt's own models, https-only public image
URLs, and the edit model's three-image limit. An unknown model ID passes
through, since the catalog also carries partner models; run the `models`
command instead of guessing an ID.

## Picking a model

Default to `imagineart-2.0` for posters, product shots, and anything with
text in the image. Reach for `z-image-turbo` for cheap drafts the user
will throw away, and `imagineart-1.5` or `imagineart-1.5-pro` when they
want one of the built-in styles (`--style kodak`, `--style neon`, and 18
others). Prices move, so quote a price only after checking the catalog.
The model table, endpoints, and error codes are in
[references/api.md](references/api.md); read it before answering questions
about limits, prices, or a failed request.

## When it fails

Read the error before retrying. A 400 means the payload is wrong and a
retry will fail the same way. A 401 means the key is missing, revoked, or
expired. A 402 means the balance or the key's credit cap ran out; that is
the user's call to fix, not something to work around. A prompt rejected by
the content filter (422 or 451) needs a different prompt, agreed with the
user. Only a 500 or a network failure earns one retry, and only after
checking with the `status` command whether the first submit actually
landed.
