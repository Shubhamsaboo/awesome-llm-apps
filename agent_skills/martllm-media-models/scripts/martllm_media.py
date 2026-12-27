#!/usr/bin/env python3
"""Keyless MartLLM media catalog and quote client (Python 3 stdlib only).

Talks to MartLLM's public, read-only MCP endpoint over streamable HTTP with
JSON-RPC 2.0. Nothing is made, held or charged: the only tools called are
list_models, get_model and quote. No account, no API key, no file access.

Usage:
    martllm_media.py list [--type image|video|music|speech|chat] [--search word] [--limit 10]
    martllm_media.py model <model-id>
    martllm_media.py quote <model-id> <prompt> [--option key=value ...]
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request

ENDPOINT = "https://api.martllm.com/mcp/public"
TIMEOUT_S = 30
ALLOWED_TYPES = ("chat", "image", "video", "music", "speech", "transcription")


class MartLLMError(RuntimeError):
    """A clear failure from the catalog endpoint or its answer."""


def check_endpoint(endpoint: str) -> str:
    if not endpoint.startswith("https://"):
        raise MartLLMError("endpoint must be an https URL: %r" % endpoint)
    return endpoint


def parse_args_option(pairs):
    options = {}
    for pair in pairs or []:
        if "=" not in pair:
            raise MartLLMError("option must look like key=value: %r" % pair)
        key, value = pair.split("=", 1)
        key = key.strip()
        if not key:
            raise MartLLMError("option has an empty key: %r" % pair)
        options[key] = value.strip()
    return options


def build_call(tool: str, arguments: dict, call_id: int = 1) -> dict:
    if tool not in ("list_models", "get_model", "quote"):
        raise MartLLMError("only read-only tools are allowed here, got %r" % tool)
    return {
        "jsonrpc": "2.0",
        "id": call_id,
        "method": "tools/call",
        "params": {"name": tool, "arguments": arguments},
    }


def parse_reply(raw: str) -> dict:
    """Accept a plain JSON body or a text/event-stream body of `data:` lines."""
    text = (raw or "").strip()
    if not text:
        raise MartLLMError("empty answer from the catalog endpoint")
    if text.startswith("{"):
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise MartLLMError("answer is not valid JSON: %s" % exc) from exc
    last = None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("data:"):
            chunk = line[5:].strip()
            if chunk and chunk != "[DONE]":
                try:
                    last = json.loads(chunk)
                except json.JSONDecodeError as exc:
                    raise MartLLMError("stream chunk is not valid JSON: %s" % exc) from exc
    if last is None:
        raise MartLLMError("answer is neither JSON nor an event stream with data lines")
    return last


def call_tool(tool: str, arguments: dict, endpoint: str = ENDPOINT, opener=None) -> dict:
    check_endpoint(endpoint)
    body = json.dumps(build_call(tool, arguments)).encode("utf-8")
    request = urllib.request.Request(
        endpoint,
        data=body,
        headers={"Content-Type": "application/json", "Accept": "application/json, text/event-stream"},
        method="POST",
    )
    open_fn = opener or urllib.request.urlopen
    try:
        with open_fn(request, timeout=TIMEOUT_S) as response:
            raw = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        raise MartLLMError("catalog endpoint answered HTTP %s" % exc.code) from exc
    except urllib.error.URLError as exc:
        raise MartLLMError("catalog endpoint unreachable: %s" % exc.reason) from exc
    reply = parse_reply(raw)
    if "error" in reply and reply["error"]:
        message = reply["error"].get("message") if isinstance(reply["error"], dict) else str(reply["error"])
        raise MartLLMError("tool %s failed: %s" % (tool, message))
    result = reply.get("result")
    if not isinstance(result, dict):
        raise MartLLMError("tool %s returned no result object" % tool)
    if result.get("isError"):
        raise MartLLMError("tool %s reported an error: %s" % (tool, payload_text(result)))
    return result


def payload_text(result: dict) -> str:
    parts = []
    for item in result.get("content") or []:
        if isinstance(item, dict) and item.get("type") == "text":
            parts.append(str(item.get("text") or ""))
    return "\n".join(parts).strip()


def payload_json(result: dict):
    structured = result.get("structuredContent")
    if structured is not None:
        return structured
    text = payload_text(result)
    if not text:
        raise MartLLMError("tool result has neither structuredContent nor text")
    return json.loads(text)


def format_model_row(model: dict) -> str:
    name = model.get("id") or model.get("model") or "?"
    pricing = model.get("pricing") if isinstance(model.get("pricing"), dict) else {}
    unit = pricing.get("unit") or model.get("unit") or ""
    price = pricing.get("usd", model.get("price_usd", model.get("price")))
    kind = model.get("type") or model.get("modality") or ""
    page = model.get("page_url") or ""
    price_text = "price not stated" if price is None else "USD %s per %s" % (price, unit or "request")
    display = model.get("display_name")
    label = "%s [%s]" % (name, display) if display and display != name else name
    return "- %s%s: %s%s" % (label, " (%s)" % kind if kind else "", price_text, " | %s" % page if page else "")


def format_quote(answer: dict) -> str:
    cost = answer.get("cost_usd")
    hold = answer.get("max_cost_usd")
    if cost is None:
        raise MartLLMError("quote answer has no cost_usd; do not promise a price")
    lines = ["cost_usd: %s" % cost]
    if hold is None:
        lines.append("max_cost_usd: not stated (do not start a paid job without one)")
    else:
        lines.append("max_cost_usd: %s" % hold)
    unit = answer.get("unit")
    units = answer.get("units")
    if unit:
        lines.append("billed per: %s%s" % (unit, " x %s" % units if units is not None else ""))
    page = answer.get("page_url")
    if page:
        lines.append("page_url: %s" % page)
    corrected = answer.get("corrected_request")
    if corrected:
        lines.append("corrected_request: %s" % json.dumps(corrected, ensure_ascii=False, sort_keys=True))
    return "\n".join(lines)


def run(argv=None, opener=None) -> str:
    parser = argparse.ArgumentParser(prog="martllm_media.py", description="Read-only MartLLM media catalog and price quote")
    sub = parser.add_subparsers(dest="command", required=True)
    p_list = sub.add_parser("list")
    p_list.add_argument("--type", choices=ALLOWED_TYPES)
    p_list.add_argument("--search")
    p_list.add_argument("--limit", type=int, default=10)
    p_model = sub.add_parser("model")
    p_model.add_argument("model_id")
    p_quote = sub.add_parser("quote")
    p_quote.add_argument("model_id")
    p_quote.add_argument("prompt")
    p_quote.add_argument("--option", action="append", default=[])
    args = parser.parse_args(argv)

    if args.command == "list":
        arguments = {"limit": max(1, min(args.limit, 50))}
        if args.type:
            arguments["type"] = args.type
        if args.search:
            arguments["search"] = args.search
        data = payload_json(call_tool("list_models", arguments, opener=opener))
        rows = None
        if isinstance(data, dict):
            rows = data.get("data") if isinstance(data.get("data"), list) else data.get("models")
        elif isinstance(data, list):
            rows = data
        rows = rows or []
        if not rows:
            return "No model matched. Try a broader search word or another type."
        header = "Prices are live from MartLLM; link the model's page_url so the user can check."
        return header + "\n" + "\n".join(format_model_row(m) for m in rows)

    if args.command == "model":
        data = payload_json(call_tool("get_model", {"model": args.model_id}, opener=opener))
        return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True)

    arguments = {"model": args.model_id, "prompt": args.prompt}
    options = parse_args_option(args.option)
    arguments.update(options)
    try:
        data = payload_json(call_tool("quote", arguments, opener=opener))
    except MartLLMError as exc:
        # Option types differ per model (a size may be a string or a number).
        # Send everything as text first; on a type complaint retry once with
        # whole numbers and true/false typed, then report what the model says.
        if "type" not in str(exc):
            raise
        typed = {}
        for key, value in options.items():
            typed[key] = int(value) if value.isdigit() else (value.lower() == "true" if value.lower() in ("true", "false") else value)
        arguments.update(typed)
        data = payload_json(call_tool("quote", arguments, opener=opener))
    return format_quote(data)


def main(argv=None):
    try:
        print(run(argv))
    except MartLLMError as exc:
        print("MartLLM lookup failed: %s" % exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
