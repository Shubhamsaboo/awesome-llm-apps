#!/usr/bin/env python3
"""Read-only CLI client for the public beBee Jobs & Salaries MCP endpoint.

Stdlib-only Python 3. Pins requests to https://bebee.com/mcp with bounded
timeouts, strict input validation, and an offline --fixture mode for tests.
"""

import argparse
import json
import re
import sys
import urllib.error
import urllib.request

MCP_URL = "https://bebee.com/mcp"
COUNTRY_RE = re.compile(r"^[a-z]{2}$")
DEFAULT_TIMEOUT = 15
MAX_TIMEOUT = 30
MAX_TEXT_LEN = 120


def validate_country(code):
    norm = (code or "").strip().lower()
    if not COUNTRY_RE.match(norm):
        raise ValueError(f"Invalid ISO-3166-1 alpha-2 country code: {code!r}")
    return norm


def validate_text(value, label):
    cleaned = " ".join((value or "").split())
    if not cleaned:
        raise ValueError(f"{label} must not be empty")
    if len(cleaned) > MAX_TEXT_LEN:
        raise ValueError(f"{label} exceeds {MAX_TEXT_LEN} characters")
    return cleaned


def validate_timeout(timeout):
    t = int(timeout)
    if t < 1 or t > MAX_TIMEOUT:
        raise ValueError(f"timeout must be between 1 and {MAX_TIMEOUT} seconds")
    return t


def build_rpc_payload(command, args):
    if command == "list-tools":
        return {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}

    if command == "salary":
        params_args = {
            "country": validate_country(args.country),
            "occupation": validate_text(args.occupation, "occupation"),
        }
        if args.city:
            params_args["city"] = validate_text(args.city, "city")
        tool_name = "get_salary_benchmark"
    elif command == "skill":
        params_args = {"skill": validate_text(args.skill, "skill")}
        tool_name = "get_skill_salary_premium"
    elif command == "jobs":
        params_args = {
            "country": validate_country(args.country),
            "query": validate_text(args.query, "query"),
        }
        if args.location:
            params_args["location"] = validate_text(args.location, "location")
        tool_name = "build_job_search_action"
    else:
        raise ValueError(f"Unsupported command: {command}")

    return {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": tool_name, "arguments": params_args},
    }


def extract_result(rpc_response):
    if not isinstance(rpc_response, dict):
        raise ValueError("MCP response must be a JSON object")
    if "error" in rpc_response and rpc_response["error"] is not None:
        err = rpc_response["error"]
        msg = err.get("message", "Unknown MCP error") if isinstance(err, dict) else str(err)
        return {"ok": False, "error": msg}

    result = rpc_response.get("result")
    if not isinstance(result, dict):
        return {"ok": False, "error": "Missing result object in MCP response"}

    if "tools" in result and isinstance(result["tools"], list):
        return {
            "ok": True,
            "tools": [
                {
                    "name": t.get("name"),
                    "description": t.get("description", ""),
                }
                for t in result["tools"]
                if isinstance(t, dict)
            ],
        }

    content = result.get("content", [])
    texts = []
    if isinstance(content, list):
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                texts.append(item.get("text", ""))
    payload = {
        "ok": not bool(result.get("isError")),
        "data": result.get("structuredContent"),
        "text": "\n".join(texts).strip(),
    }
    return payload


def send_mcp_request(payload, timeout=DEFAULT_TIMEOUT, fixture_path=None):
    timeout = validate_timeout(timeout)
    if fixture_path:
        with open(fixture_path, "r", encoding="utf-8") as fh:
            return json.load(fh)

    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        MCP_URL,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "User-Agent": "awesome-llm-apps-bebee-skill/1.0",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8")
    return json.loads(raw)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Read-only CLI for the public beBee Jobs & Salaries MCP endpoint."
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=DEFAULT_TIMEOUT,
        help=f"HTTPS timeout in seconds (1-{MAX_TIMEOUT}, default {DEFAULT_TIMEOUT}).",
    )
    parser.add_argument(
        "--fixture",
        help="Optional path to a local JSON-RPC response file for offline testing.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("list-tools", help="List available read-only MCP tools.")

    p_sal = sub.add_parser("salary", help="Look up annual salary percentiles.")
    p_sal.add_argument("--country", required=True, help="ISO-3166-1 alpha-2 country code.")
    p_sal.add_argument("--occupation", required=True, help="Occupation or job title.")
    p_sal.add_argument("--city", help="Optional city inside the country.")

    p_skill = sub.add_parser("skill", help="Look up skill salary premium.")
    p_skill.add_argument("--skill", required=True, help="Skill name (e.g., NLP, Cloud Security).")

    p_jobs = sub.add_parser("jobs", help="Build a canonical beBee job search deep-link.")
    p_jobs.add_argument("--country", required=True, help="ISO-3166-1 alpha-2 country code.")
    p_jobs.add_argument("--query", required=True, help="Job title or search query.")
    p_jobs.add_argument("--location", help="Optional city or region.")

    return parser.parse_args(argv)


def main(argv=None):
    try:
        args = parse_args(argv)
        payload = build_rpc_payload(args.command, args)
        rpc_resp = send_mcp_request(payload, timeout=args.timeout, fixture_path=args.fixture)
        output = extract_result(rpc_resp)
    except ValueError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        return 2
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        print(json.dumps({"ok": False, "error": f"Request failed: {exc}"}, indent=2))
        return 1

    print(json.dumps(output, indent=2, ensure_ascii=False))
    return 0 if output.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
