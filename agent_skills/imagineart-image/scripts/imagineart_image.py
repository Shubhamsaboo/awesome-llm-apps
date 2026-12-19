#!/usr/bin/env python3
"""Generate, edit, and enhance images with the ImagineArt API.

Stdlib only. The API is asynchronous: submit a generation, then poll
GET /generations/{id}/status until it completes or fails. The key comes
from IMAGINE_API_KEY and is sent as a Bearer token; it is never printed.

Docs: https://platform.imagine.art/docs
"""

import argparse
import ipaddress
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API_BASE = "https://api.imagine.art/v1"
DEFAULT_MODEL = "imagineart-2.0"
EDIT_MODEL = "imagineart-2.0-edit"
ENHANCE_MODEL = "imagineart-image-enhance"
POLL_INTERVAL_SECONDS = 3
POLL_TIMEOUT_SECONDS = 600
MAX_DOWNLOAD_BYTES = 64 * 1024 * 1024

# Aspect ratios and styles per ImagineArt's own image models, from the
# public GET /models catalog. Other model IDs pass through unchecked so
# partner models keep working; the API rejects a bad field with a 400.
ASPECT_RATIOS = {
    "imagineart-2.0": ("1:1", "9:16", "16:9", "4:3", "3:4", "2:3", "3:2", "21:9", "4:5", "5:4"),
    "imagineart-2.0-edit": ("auto", "1:1", "9:16", "16:9", "4:3", "3:4", "2:3", "3:2", "21:9", "4:5", "5:4"),
    "imagineart-1.5": ("1:1", "9:16", "16:9", "4:3", "3:4", "1:3", "3:1", "2:3", "3:2"),
    "imagineart-1.5-pro": ("1:1", "9:16", "16:9", "4:3", "3:4", "1:3", "3:1", "2:3", "3:2"),
    "z-image-turbo": ("1:1", "16:9", "4:3", "3:4", "3:1", "1:3", "3:2", "2:3", "21:9", "9:16"),
}
STYLES = (
    "grain", "silver", "golden", "arctic", "vivid", "monochrome", "midnight",
    "symmetry", "sunbaked", "dust", "polished", "dread", "bleached",
    "graphic", "neon", "honey", "shadow", "crystal", "kodak", "mist",
)
STYLE_MODELS = ("imagineart-1.5", "imagineart-1.5-pro")
ENHANCE_SCALES = ("2", "4", "8", "16")


class ImagineArtError(RuntimeError):
    pass


def validate_prompt(prompt):
    prompt = (prompt or "").strip()
    if not prompt:
        raise ImagineArtError("prompt is empty")
    if len(prompt) > 2000:
        raise ImagineArtError("prompt is %d characters; the limit is 2000" % len(prompt))
    return prompt


def validate_image_url(url):
    """URL inputs must be https, credential-free, and on a public host."""
    if not url or len(url) > 2048:
        raise ImagineArtError("image URL must be 1 to 2048 characters")
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        raise ImagineArtError("image URL must be an https URL: %s" % url)
    if parts.username or parts.password:
        raise ImagineArtError("image URL must not contain credentials")
    host = parts.hostname.lower()
    if host in ("localhost",) or host.endswith(".local"):
        raise ImagineArtError("image URL must point to a public host, not %s" % host)
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    if address is not None and not address.is_global:
        raise ImagineArtError("image URL must point to a public host, not %s" % host)
    return url


def check_aspect_ratio(model, aspect_ratio):
    allowed = ASPECT_RATIOS.get(model)
    if aspect_ratio and allowed and aspect_ratio not in allowed:
        raise ImagineArtError(
            "%s does not accept aspect ratio %s; use one of: %s"
            % (model, aspect_ratio, ", ".join(allowed))
        )


def build_generate_payload(model, prompt, aspect_ratio=None, style=None):
    check_aspect_ratio(model, aspect_ratio)
    if style:
        if model not in STYLE_MODELS:
            raise ImagineArtError(
                "--style only works with %s, not %s" % (" and ".join(STYLE_MODELS), model)
            )
        if style not in STYLES:
            raise ImagineArtError("unknown style %s; use one of: %s" % (style, ", ".join(STYLES)))
    inputs = {"prompt": validate_prompt(prompt)}
    if aspect_ratio:
        inputs["aspect_ratio"] = aspect_ratio
    if style:
        inputs["style"] = style
    return {"model": model, "input": inputs}


def build_edit_payload(model, prompt, image_urls, aspect_ratio=None):
    check_aspect_ratio(model, aspect_ratio)
    urls = [validate_image_url(url) for url in image_urls or []]
    if not urls:
        raise ImagineArtError("edit needs at least one --image-url")
    if model == EDIT_MODEL and len(urls) > 3:
        raise ImagineArtError("%s takes at most 3 image URLs" % EDIT_MODEL)
    inputs = {"prompt": validate_prompt(prompt), "image_urls": urls}
    if aspect_ratio:
        inputs["aspect_ratio"] = aspect_ratio
    return {"model": model, "input": inputs}


def build_enhance_payload(model, image_url, scale="2"):
    if str(scale) not in ENHANCE_SCALES:
        raise ImagineArtError("scale must be one of: %s" % ", ".join(ENHANCE_SCALES))
    return {
        "model": model,
        "input": {"image_url": validate_image_url(image_url), "scale": str(scale)},
    }


def request_json(method, path, payload=None, api_key=None, opener=None, timeout=60):
    """One API call. Returns (http_status, headers, parsed_json)."""
    opener = opener or urllib.request.urlopen
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(API_BASE + path, data=data, method=method)
    request.add_header("Accept", "application/json")
    if data is not None:
        request.add_header("Content-Type", "application/json")
    if api_key:
        request.add_header("Authorization", "Bearer " + api_key)
    try:
        with opener(request, timeout=timeout) as response:
            body = response.read()
            return response.status, response.headers, json.loads(body.decode("utf-8"))
    except urllib.error.HTTPError as error:
        body = error.read()
        try:
            parsed = json.loads(body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            parsed = {"status": "error", "message": body.decode("utf-8", "replace")[:500]}
        return error.code, error.headers, parsed
    except urllib.error.URLError as error:
        raise ImagineArtError("could not reach %s: %s" % (API_BASE, error.reason))


def require_success(status, body, action):
    if status >= 400 or body.get("status") == "error":
        message = body.get("message") or body.get("error") or "request failed"
        raise ImagineArtError("%s failed (HTTP %d): %s" % (action, status, message))
    return body.get("data") or {}


def poll_generation(generation_id, api_key, opener=None, sleep=time.sleep,
                    interval=POLL_INTERVAL_SECONDS, timeout=POLL_TIMEOUT_SECONDS):
    """Poll until completed/failed. Honors Retry-After on a 429."""
    waited = 0
    while True:
        status, headers, body = request_json(
            "GET", "/generations/%s/status" % urllib.parse.quote(generation_id, safe=""),
            api_key=api_key, opener=opener,
        )
        if status == 429:
            retry_after = headers.get("Retry-After") if headers else None
            delay = int(retry_after) if str(retry_after).isdigit() else interval
        else:
            generation = require_success(status, body, "status check")
            state = generation.get("status")
            if state == "completed":
                return generation
            if state == "failed":
                raise ImagineArtError(
                    "generation %s failed; failed generations are refunded" % generation_id
                )
            delay = interval
        if waited + delay > timeout:
            raise ImagineArtError(
                "generation %s still running after %ds; check it later with "
                "the status command" % (generation_id, timeout)
            )
        sleep(delay)
        waited += delay


def submit_and_poll(payload, api_key, opener=None, sleep=time.sleep, wait=True):
    status, _headers, body = request_json(
        "POST", "/image/generate", payload=payload, api_key=api_key, opener=opener
    )
    generation = require_success(status, body, "generation submit")
    if not wait or generation.get("status") in ("completed", "failed"):
        if generation.get("status") == "failed":
            raise ImagineArtError("generation %s failed" % generation.get("id"))
        return generation
    if not generation.get("id"):
        raise ImagineArtError(
            "submit was accepted without a generation id; check the "
            "ImagineArt generation history before retrying"
        )
    return poll_generation(generation["id"], api_key, opener=opener, sleep=sleep)


def image_urls(generation):
    urls = []
    for image in generation.get("images") or []:
        if isinstance(image, str) and image:
            urls.append(image)
        elif isinstance(image, dict) and image.get("url"):
            urls.append(image["url"])
    return urls


def download(url, out_path, opener=None):
    validate_image_url(url)
    opener = opener or urllib.request.urlopen
    request = urllib.request.Request(url, headers={"User-Agent": "imagineart-image-skill"})
    with opener(request, timeout=120) as response:
        data = response.read(MAX_DOWNLOAD_BYTES + 1)
    if len(data) > MAX_DOWNLOAD_BYTES:
        raise ImagineArtError("download is larger than %d bytes; not saving it" % MAX_DOWNLOAD_BYTES)
    with open(out_path, "wb") as handle:
        handle.write(data)
    return len(data)


def api_key_or_exit():
    key = os.environ.get("IMAGINE_API_KEY", "").strip()
    if not key:
        raise ImagineArtError(
            "IMAGINE_API_KEY is not set. Create a key at platform.imagine.art "
            "and export it; never paste it into a prompt or a file you commit."
        )
    return key


def print_generation(generation, out_path=None, opener=None):
    urls = image_urls(generation)
    print(json.dumps({"id": generation.get("id"), "status": generation.get("status"),
                      "images": urls}, indent=2))
    if out_path:
        if not urls:
            raise ImagineArtError("generation completed without an image URL to download")
        size = download(urls[0], out_path, opener=opener)
        print("saved %s (%d bytes)" % (out_path, size), file=sys.stderr)
    if urls:
        print("output URLs are signed and expire; download what you want to keep",
              file=sys.stderr)


def add_common(parser):
    parser.add_argument("--model", default=None, help="model ID (see the models command)")
    parser.add_argument("--out", default=None, help="download the first image to this path")
    parser.add_argument("--no-wait", action="store_true",
                        help="submit and print the generation id without polling")
    parser.add_argument("--dry-run", action="store_true",
                        help="print the request payload and exit; no key, no network")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    gen = sub.add_parser("generate", help="text to image")
    gen.add_argument("--prompt", required=True)
    gen.add_argument("--aspect-ratio", default=None)
    gen.add_argument("--style", default=None, help="imagineart-1.5 / 1.5-pro only")
    add_common(gen)

    edit = sub.add_parser("edit", help="edit one or more images from a prompt")
    edit.add_argument("--prompt", required=True)
    edit.add_argument("--image-url", action="append", required=True,
                      help="https image URL; repeat for more (max 3 on the default model)")
    edit.add_argument("--aspect-ratio", default=None)
    add_common(edit)

    enh = sub.add_parser("enhance", help="upscale an image")
    enh.add_argument("--image-url", required=True)
    enh.add_argument("--scale", default="2", choices=ENHANCE_SCALES)
    add_common(enh)

    status = sub.add_parser("status", help="check one generation")
    status.add_argument("generation_id")
    status.add_argument("--out", default=None, help="download the first image to this path")

    models = sub.add_parser("models", help="list image models from the public catalog")
    models.add_argument("--all", action="store_true", help="include video models too")

    args = parser.parse_args(argv)
    try:
        if args.command == "models":
            key = os.environ.get("IMAGINE_API_KEY", "").strip() or None
            http_status, _h, body = request_json("GET", "/models?limit=100", api_key=key)
            catalog = require_success(http_status, body, "model list")
            for model in catalog:
                if args.all or model.get("type") == "image":
                    print("%s\t%s" % (model.get("id"), model.get("type")))
            return 0

        if args.command == "status":
            # One check, no polling loop: status is for looking, not waiting.
            http_status, _h, body = request_json(
                "GET",
                "/generations/%s/status" % urllib.parse.quote(args.generation_id, safe=""),
                api_key=api_key_or_exit(),
            )
            generation = require_success(http_status, body, "status check")
            print_generation(generation, out_path=args.out)
            return 0

        if args.command == "generate":
            model = args.model or os.environ.get("IMAGINE_MODEL", "").strip() or DEFAULT_MODEL
            payload = build_generate_payload(model, args.prompt, args.aspect_ratio, args.style)
        elif args.command == "edit":
            payload = build_edit_payload(
                args.model or EDIT_MODEL, args.prompt, args.image_url, args.aspect_ratio
            )
        else:
            payload = build_enhance_payload(args.model or ENHANCE_MODEL, args.image_url, args.scale)

        if args.dry_run:
            print(json.dumps({"POST": "/image/generate", "payload": payload}, indent=2))
            return 0

        generation = submit_and_poll(payload, api_key_or_exit(), wait=not args.no_wait)
        print_generation(generation, out_path=args.out)
        return 0
    except ImagineArtError as error:
        print("error: %s" % error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
