#!/usr/bin/env python3
"""Deterministic tests for martllm_media.py. No network, no model, no randomness.

A fake opener answers the JSON-RPC calls with the shapes the public endpoint
returns (JSON body and event-stream body), plus the failure shapes: HTTP
error, JSON-RPC error, isError result, empty body, malformed JSON. Run:
python3 agent_skills/evals/martllm-media-models/test_martllm_media.py
"""
import io
import json
import os
import sys
import urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT_DIR = os.path.join(HERE, "..", "..", "martllm-media-models", "scripts")
sys.path.insert(0, SCRIPT_DIR)
import martllm_media as M  # noqa: E402

CASES = []
case = lambda f: CASES.append(f) or f

MODELS = {"object": "list", "total": 2, "data": [
    {"id": "google/gemini-2.5-flash-image", "display_name": "Nano Banana", "type": "image",
     "pricing": {"unit": "image", "usd": 0.032099}, "page_url": "https://martllm.com/models/x"},
    {"id": "acme/silent-model", "type": "image", "page_url": "https://martllm.com/models/y"},
]}
MODEL = {"id": "google/gemini-2.5-flash-image", "display_name": "Nano Banana", "available": True,
         "parameters": {"type": "object", "required": ["model", "prompt"], "properties": {"size": {"enum": ["1024x1024"], "type": "string"}}}}
QUOTE = {"object": "quote", "cost_usd": 0.06419866, "max_cost_usd": 0.06419866, "unit": "job", "units": 2,
         "valid": True, "page_url": "https://martllm.com/models/x",
         "corrected_request": {"model": "google/gemini-2.5-flash-image", "prompt": "p", "size": "1024x1024", "n": 2}}


class Fake:
    def __init__(self, bodies=None, error=None, stream=False):
        self.bodies = list(bodies or [])
        self.error = error
        self.stream = stream
        self.requests = []

    def __call__(self, request, timeout=None):
        body = json.loads(request.data.decode("utf-8"))
        self.requests.append(body)
        if self.error is not None:
            raise self.error
        payload = self.bodies.pop(0) if self.bodies else {}
        if self.stream:
            text = "event: message\ndata: " + json.dumps(payload) + "\n\n"
        else:
            text = json.dumps(payload)
        return io.BytesIO(text.encode("utf-8"))


def result(payload):
    return {"jsonrpc": "2.0", "id": 1, "result": {"isError": False, "content": [{"type": "text", "text": json.dumps(payload)}]}}


@case
def list_models_prints_price_unit_and_link():
    fake = Fake([result(MODELS)])
    out = M.run(["list", "--type", "image", "--search", "banana", "--limit", "2"], opener=fake)
    assert "google/gemini-2.5-flash-image" in out and "USD 0.032099 per image" in out, out
    assert "price not stated" in out, out
    sent = fake.requests[0]
    assert sent["method"] == "tools/call" and sent["params"]["name"] == "list_models", sent
    assert sent["params"]["arguments"] == {"limit": 2, "type": "image", "search": "banana"}, sent


@case
def empty_list_says_so_instead_of_inventing():
    out = M.run(["list"], opener=Fake([result({"object": "list", "data": []})]))
    assert "No model matched" in out, out


@case
def model_prints_schema_json():
    out = M.run(["model", "google/gemini-2.5-flash-image"], opener=Fake([result(MODEL)]))
    assert json.loads(out)["parameters"]["properties"]["size"]["enum"] == ["1024x1024"], out


@case
def quote_reports_both_numbers_and_correction():
    out = M.run(["quote", "google/gemini-2.5-flash-image", "a pierogi", "--option", "n=2"], opener=Fake([result(QUOTE)]))
    assert "cost_usd: 0.06419866" in out and "max_cost_usd: 0.06419866" in out, out
    assert "1024x1024" in out and "https://martllm.com/models/x" in out, out


@case
def quote_without_numbers_is_refused():
    try:
        M.run(["quote", "m", "p"], opener=Fake([result({"object": "quote"})]))
    except M.MartLLMError as exc:
        assert "no cost_usd" in str(exc), exc
    else:
        raise AssertionError("a quote without cost_usd must not print a price")


@case
def event_stream_body_is_read():
    reply = M.parse_reply('event: message\ndata: {"jsonrpc":"2.0","id":1,"result":{"ok":true}}\n\n')
    assert reply["result"]["ok"] is True, reply


@case
def jsonrpc_error_becomes_a_clear_message():
    fake = Fake([{"jsonrpc": "2.0", "id": 1, "error": {"code": -32602, "message": "bad size"}}])
    try:
        M.call_tool("quote", {"model": "m"}, opener=fake)
    except M.MartLLMError as exc:
        assert "bad size" in str(exc), exc
    else:
        raise AssertionError("a JSON-RPC error must raise")


@case
def tool_error_text_is_surfaced():
    reply = {"jsonrpc": "2.0", "id": 1, "result": {"isError": True, "content": [{"type": "text", "text": "unknown model"}]}}
    try:
        M.call_tool("get_model", {"model": "nope"}, opener=Fake([reply]))
    except M.MartLLMError as exc:
        assert "unknown model" in str(exc), exc
    else:
        raise AssertionError("isError must raise")


@case
def http_and_network_errors_do_not_escape_as_tracebacks():
    http_err = urllib.error.HTTPError("https://api.martllm.com/mcp/public", 502, "Bad Gateway", {}, None)
    for fake in (Fake(error=http_err), Fake(error=urllib.error.URLError("down")), Fake([{}])):
        try:
            M.call_tool("list_models", {}, opener=fake)
        except M.MartLLMError:
            pass
        else:
            raise AssertionError("transport and empty answers must raise MartLLMError")


@case
def only_read_only_tools_are_callable_and_https_only():
    for tool in ("generate_image", "start_video", "edit_image"):
        try:
            M.build_call(tool, {})
        except M.MartLLMError:
            pass
        else:
            raise AssertionError("%s must be refused" % tool)
    try:
        M.check_endpoint("http://api.martllm.com/mcp/public")
    except M.MartLLMError:
        pass
    else:
        raise AssertionError("plain http must be refused")


@case
def bad_option_syntax_is_refused():
    try:
        M.parse_args_option(["nope"])
    except M.MartLLMError as exc:
        assert "key=value" in str(exc), exc
    else:
        raise AssertionError("an option without = must be refused")


def main():
    failed = 0
    for fn in CASES:
        try:
            fn()
            print("ok   %s" % fn.__name__)
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print("FAIL %s: %s" % (fn.__name__, exc))
    print("%d/%d passed" % (len(CASES) - failed, len(CASES)))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
