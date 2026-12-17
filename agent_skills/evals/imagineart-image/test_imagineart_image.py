#!/usr/bin/env python3
"""Deterministic, offline eval for the imagineart-image skill.

Payload building and validation run directly against the skill module.
Submit, poll, 429, and failure paths run against a fake transport, so no
network and no API key are involved. The CLI checks use --dry-run and
locally rejected payloads only.
"""

# SPDX-License-Identifier: Apache-2.0

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

SCRIPT = (
    Path(__file__).resolve().parents[2]
    / "imagineart-image"
    / "scripts"
    / "imagineart_image.py"
)
CHECKS = []


def load_module():
    spec = importlib.util.spec_from_file_location("imagineart_image", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check(name, condition, detail=""):
    CHECKS.append(bool(condition))
    suffix = "" if condition or not detail else ": " + detail
    print("  %s %s%s" % ("PASS" if condition else "FAIL", name, suffix))


def expect_error(module, name, fn):
    try:
        fn()
    except module.ImagineArtError:
        check(name, True)
    else:
        check(name, False, "no ImagineArtError raised")


class FakeResponse:
    def __init__(self, status, body, headers=None):
        self.status = status
        self.headers = headers or {}
        self._body = json.dumps(body).encode("utf-8")

    def read(self, _size=-1):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


class FakeTransport:
    """Returns queued responses and records every request it saw."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def __call__(self, request, timeout=None):
        self.requests.append(request)
        return self.responses.pop(0)


def check_payloads(m):
    payload = m.build_generate_payload("imagineart-2.0", " a poster ", "16:9")
    check("generate payload shape",
          payload == {"model": "imagineart-2.0",
                      "input": {"prompt": "a poster", "aspect_ratio": "16:9"}})
    payload = m.build_generate_payload("imagineart-1.5-pro", "a street", "3:2", "kodak")
    check("style rides along on 1.5 models", payload["input"].get("style") == "kodak")
    expect_error(m, "empty prompt rejected",
                 lambda: m.build_generate_payload("imagineart-2.0", "  "))
    expect_error(m, "overlong prompt rejected",
                 lambda: m.build_generate_payload("imagineart-2.0", "x" * 2001))
    expect_error(m, "aspect ratio the model lacks is rejected",
                 lambda: m.build_generate_payload("imagineart-2.0", "a poster", "1:3"))
    expect_error(m, "style on a model without styles is rejected",
                 lambda: m.build_generate_payload("imagineart-2.0", "a poster", style="kodak"))
    expect_error(m, "unknown style is rejected",
                 lambda: m.build_generate_payload("imagineart-1.5", "a poster", style="sepia"))
    payload = m.build_generate_payload("some-partner-model", "a poster", "7:5")
    check("unknown model passes through unchecked",
          payload["input"]["aspect_ratio"] == "7:5")


def check_url_inputs(m):
    payload = m.build_edit_payload(
        m.EDIT_MODEL, "make it night",
        ["https://example.com/a.png", "https://example.com/b.png"], "auto")
    check("edit payload carries the url list",
          payload["input"]["image_urls"] == ["https://example.com/a.png",
                                              "https://example.com/b.png"])
    expect_error(m, "edit without an image is rejected",
                 lambda: m.build_edit_payload(m.EDIT_MODEL, "make it night", []))
    expect_error(m, "four edit images exceed the default model limit",
                 lambda: m.build_edit_payload(
                     m.EDIT_MODEL, "blend these",
                     ["https://example.com/%d.png" % i for i in range(4)]))
    expect_error(m, "http image url is rejected",
                 lambda: m.build_enhance_payload(m.ENHANCE_MODEL, "http://example.com/a.png"))
    expect_error(m, "localhost image url is rejected",
                 lambda: m.build_enhance_payload(m.ENHANCE_MODEL, "https://localhost/a.png"))
    expect_error(m, "private ip image url is rejected",
                 lambda: m.build_enhance_payload(m.ENHANCE_MODEL, "https://192.168.1.5/a.png"))
    expect_error(m, "credentialed image url is rejected",
                 lambda: m.build_enhance_payload(
                     m.ENHANCE_MODEL, "https://user:pass@example.com/a.png"))
    payload = m.build_enhance_payload(m.ENHANCE_MODEL, "https://example.com/a.png", 4)
    check("enhance scale is sent as a string", payload["input"]["scale"] == "4")
    expect_error(m, "enhance scale outside the enum is rejected",
                 lambda: m.build_enhance_payload(
                     m.ENHANCE_MODEL, "https://example.com/a.png", "3"))


def check_submit_and_poll(m):
    transport = FakeTransport([
        FakeResponse(202, {"status": "success",
                           "data": {"id": "gen-1", "status": "pending"}}),
        FakeResponse(200, {"status": "success",
                           "data": {"id": "gen-1", "status": "processing"}}),
        FakeResponse(200, {"status": "success",
                           "data": {"id": "gen-1", "status": "completed",
                                    "images": [{"url": "https://cdn.example.com/x.png"}]}}),
    ])
    sleeps = []
    generation = m.submit_and_poll(
        m.build_generate_payload("imagineart-2.0", "a poster"),
        "test-key", opener=transport, sleep=sleeps.append)
    check("submit then poll reaches completed", generation["status"] == "completed")
    check("poll waits between checks", sleeps == [3], repr(sleeps))
    submit = transport.requests[0]
    check("submit posts to the image endpoint",
          submit.full_url == "https://api.imagine.art/v1/image/generate"
          and submit.get_method() == "POST")
    check("key is sent as a bearer token",
          submit.get_header("Authorization") == "Bearer test-key")
    check("image urls are extracted",
          m.image_urls(generation) == ["https://cdn.example.com/x.png"])


def check_poll_edges(m):
    transport = FakeTransport([
        FakeResponse(429, {"status": "error", "message": "slow down"},
                     headers={"Retry-After": "7"}),
        FakeResponse(200, {"status": "success",
                           "data": {"id": "gen-2", "status": "completed", "images": []}}),
    ])
    sleeps = []
    m.poll_generation("gen-2", "test-key", opener=transport, sleep=sleeps.append)
    check("429 waits out Retry-After", sleeps == [7], repr(sleeps))

    transport = FakeTransport([
        FakeResponse(200, {"status": "success",
                           "data": {"id": "gen-3", "status": "failed"}}),
    ])
    expect_error(m, "failed generation raises instead of returning empty",
                 lambda: m.poll_generation("gen-3", "test-key", opener=transport,
                                           sleep=lambda _s: None))

    transport = FakeTransport([
        FakeResponse(200, {"status": "success",
                           "data": {"id": "gen-4", "status": "processing"}}),
    ])
    expect_error(m, "polling gives up at the timeout",
                 lambda: m.poll_generation("gen-4", "test-key", opener=transport,
                                           sleep=lambda _s: None, timeout=2))

    transport = FakeTransport([
        FakeResponse(402, {"status": "error", "message": "out of credits"}),
    ])
    try:
        m.submit_and_poll(m.build_generate_payload("imagineart-2.0", "a poster"),
                          "test-key", opener=transport, sleep=lambda _s: None)
        check("402 surfaces the api message", False, "no error raised")
    except m.ImagineArtError as error:
        check("402 surfaces the api message", "out of credits" in str(error), str(error))


def check_cli():
    env = {k: v for k, v in os.environ.items() if k != "IMAGINE_API_KEY"}
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "generate", "--prompt", "a poster",
         "--aspect-ratio", "16:9", "--dry-run"],
        capture_output=True, text=True, timeout=10, env=env)
    check("dry run needs no key and exits clean", result.returncode == 0, result.stderr)
    try:
        printed = json.loads(result.stdout)
    except json.JSONDecodeError:
        printed = {}
    check("dry run prints the payload",
          printed.get("payload", {}).get("model") == "imagineart-2.0")

    result = subprocess.run(
        [sys.executable, str(SCRIPT), "generate", "--prompt", "a poster",
         "--aspect-ratio", "1:3", "--dry-run"],
        capture_output=True, text=True, timeout=10, env=env)
    check("bad aspect ratio fails locally", result.returncode == 1
          and "aspect ratio" in result.stderr, result.stderr)

    result = subprocess.run(
        [sys.executable, str(SCRIPT), "generate", "--prompt", "a poster"],
        capture_output=True, text=True, timeout=10, env=env)
    check("missing key is a clear error, not a traceback",
          result.returncode == 1 and "IMAGINE_API_KEY" in result.stderr, result.stderr)


def main():
    print("imagineart-image eval:")
    module = load_module()
    check_payloads(module)
    check_url_inputs(module)
    check_submit_and_poll(module)
    check_poll_edges(module)
    check_cli()
    print()
    passed = sum(CHECKS)
    if passed == len(CHECKS):
        print("PASS: %d/%d checks" % (passed, len(CHECKS)))
        return 0
    print("FAIL: %d/%d checks passed" % (passed, len(CHECKS)))
    return 1


if __name__ == "__main__":
    sys.exit(main())


def test_imagineart_image_eval():
    """Expose the standalone eval harness to pytest."""
    assert main() == 0
