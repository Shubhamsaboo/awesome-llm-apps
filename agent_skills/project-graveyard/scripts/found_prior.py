#!/usr/bin/env python3
"""
found_prior.py — necromancer-mode lookup: has this idea already been buried?

    python3 found_prior.py "newsletter analytics dashboard" --state state.json
    python3 found_prior.py newsletter --state state.json --json

Reads the state file written by `graveyard.py --state FILE`, matches project
names/paths against the words of the idea, and prints the candidates as JSON
(one line). Stdlib only, read-only, no network, no subprocess, no scan: this
answers "did I already start this?" in milliseconds, before any scaffolding.

Exit codes: 0 = at least one candidate (or no state file: nothing to report),
1 = no candidate, 2 = usage error. The state file is treated as optional: a
missing or unreadable file is "no evidence", never a crash.
"""

import argparse
import json
import os
import re
import sys

STOP_WORDS = frozenset("""
a an the my our your this that to for of in on with and or app apps project
projects tool tools new build make create start starting scaffold v1 v2 v3
idea small simple quick tiny mini helper service
""".split())

MIN_TOKEN = 3


def idea_tokens(idea):
    """Lowercase slug words of the idea, stop words dropped, order kept unique."""
    raw = re.split(r"[^a-z0-9]+", idea.lower())
    seen, out = set(), []
    for word in raw:
        if len(word) < MIN_TOKEN or word in STOP_WORDS or word in seen:
            continue
        seen.add(word)
        out.append(word)
    return out


def load_state(path, errors):
    """Return the state dict, or None when there is nothing readable."""
    if not path:
        return None
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        errors.append("could not read state %s: %s" % (path, exc))
        return None
    return data if isinstance(data, dict) else None


def candidates(state):
    """Every recorded scan entry that could be a prior attempt at something."""
    last = state.get("last_scan")
    if not isinstance(last, dict):
        return []
    out = []
    for key in ("dead", "finished"):
        rows = last.get(key)
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            entry = {"verdict": key, "name": row.get("name") or "",
                     "path": row.get("path") or ""}
            for field in ("pulse", "lifespan_days", "commits", "cause", "causes"):
                if field in row:
                    entry[field] = row[field]
            out.append(entry)
    return out


def match(entries, tokens):
    """Entries whose name or path contains one or more idea tokens."""
    hits = []
    for entry in entries:
        haystack = ("%s %s" % (entry.get("name", ""), entry.get("path", ""))).lower()
        matched = [t for t in tokens if t in haystack]
        if matched:
            item = dict(entry)
            item["matched"] = matched
            hits.append(item)
    hits.sort(key=lambda e: (-len(e["matched"]), -(e.get("pulse") or 0), e.get("name", "")))
    return hits


def search(idea, state_path):
    errors = []
    tokens = idea_tokens(idea)
    state = load_state(state_path, errors)
    entries = candidates(state) if state else []
    return {
        "idea": idea,
        "tokens": tokens,
        "state": state_path if state else None,
        "checked": len(entries),
        "hits": match(entries, tokens) if tokens else [],
        "errors": errors,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Necromancer mode: find a prior attempt at a new project idea in a graveyard state file.")
    parser.add_argument("idea", nargs="+", help="the new project idea, e.g. 'newsletter analytics dashboard'")
    parser.add_argument("--state", metavar="FILE", help="state file written by graveyard.py --state")
    parser.add_argument("--json", action="store_true", help="one JSON line on stdout (default anyway)")
    args = parser.parse_args(argv)

    result = search(" ".join(args.idea), args.state)
    print(json.dumps(result, ensure_ascii=False))
    if result["errors"]:
        return 2
    return 0 if result["hits"] else 1


if __name__ == "__main__":
    sys.exit(main())
