# ImagineArt API notes

What the script relies on, checked against the public documentation at
https://platform.imagine.art/docs and the live `GET /models` catalog.
Prices and the catalog change; treat both as a snapshot and re-check
before quoting either.

## Shape of the API

- Base URL: `https://api.imagine.art/v1`
- Auth: `Authorization: Bearer <key>`, key from the `IMAGINE_API_KEY`
  environment variable. `GET /models` and `GET /cost` also work without a
  key, listing public models only.
- Generation is asynchronous. `POST /image/generate` answers `202` with a
  generation id and `data.status` of `pending`. Poll
  `GET /generations/{id}/status` every 3 seconds, for about 10 minutes at
  most. Statuses: `pending`, `processing`, `completed`, `failed`.
- Completed image results are in `data.images[].url`. The URLs are signed
  and valid for 166 hours, so download anything worth keeping.
- A generation that fails is refunded. One that fails upstream is retried
  by the API up to 3 times under the same id and charged once.
- Rate limits: 1,000 POST and 200 GET requests per minute per
  organization. Polls count as GETs. On `429`, wait `Retry-After` seconds.
- Request body is `{"model": ..., "input": {...}}`. Only the inputs the
  catalog lists for that model are accepted; any other field is a 400.

## Image models the skill knows by name

| Model | Job | Inputs that matter | Price at last check |
|---|---|---|---|
| `imagineart-2.0` | Text to image, strong in-image text, up to 2K | `prompt` (1-2000 chars), `aspect_ratio` | $0.045 / image |
| `imagineart-2.0-edit` | Edit existing images | `prompt`, `image_urls` (list, 1-3), `aspect_ratio` incl. `auto` | $0.075 / image |
| `imagineart-1.5-pro` | Text to image with built-in styles | `prompt`, `aspect_ratio`, `style` | $0.054 / image |
| `imagineart-1.5` | Text to image with built-in styles, cheaper | `prompt`, `aspect_ratio`, `style` | $0.03 / image |
| `z-image-turbo` | Fast drafts | `prompt`, `aspect_ratio` | $0.015 / image |
| `imagineart-image-enhance` | Upscale | `image_url`, `scale` as a string: `"2"`, `"4"`, `"8"`, `"16"` | from $0.03 / image at 2x |

The catalog also carries partner image models. The script passes an
unknown model ID through untouched, so those work too as long as their
inputs match the command being run. `python3 scripts/imagineart_image.py
models` prints the current image catalog.

Aspect ratios differ per model. `imagineart-2.0` takes 1:1, 9:16, 16:9,
4:3, 3:4, 2:3, 3:2, 21:9, 4:5, and 5:4. The 1.5 models swap 21:9, 4:5,
and 5:4 for 1:3 and 3:1, and accept a `style`: grain, silver, golden,
arctic, vivid, monochrome, midnight, symmetry, sunbaked, dust, polished,
dread, bleached, graphic, neon, honey, shadow, crystal, kodak, or mist.
The script checks both before submitting.

## URL inputs

`image_url` and `image_urls` take URLs, never file uploads. Each must be
https, at most 2,048 characters, without credentials, on a public host
(not localhost or a private IP), and still valid when the generation runs.
The script enforces the same rules locally so a bad URL fails before it
costs a submit.

## Errors worth handling differently

| HTTP | Meaning | What to do |
|---|---|---|
| 400 | Invalid body, unknown model or field | Fix the payload; do not retry as-is |
| 401 | Key invalid, revoked, or expired | Ask the user for a working key |
| 402 | Out of credits, or the key hit its credit cap | Stop; topping up is the user's decision |
| 404 | Generation not found in this organization | Check the id and which key submitted it |
| 410 | Model disabled | Pick another model from the catalog |
| 422 / 451 | Prompt rejected by the content filter | Agree a different prompt with the user |
| 429 | Rate limited | Wait `Retry-After` seconds |
| 500 | Server or upstream failure | Check status first, then retry once |

## Sources

- API documentation: https://platform.imagine.art/docs
- Model reference: https://docs.imagine.art/api/model-reference
- Live catalog: `GET https://api.imagine.art/v1/models`
