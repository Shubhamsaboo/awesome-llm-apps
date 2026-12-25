"""Scripted stand-in for Gemini, so the demo runs without a key.

It chooses each step only from what the SDK actually sent. The file writes and
the test runs that follow are real.
"""

import json
import re

WORKSPACE = "/home/agent/workspace"
HEADER = '''def split_bill(total_cents, people):
    """Split a bill into whole-cent shares, one per person."""
'''
# Eight plausible fixes. The tests decide which are right.
IDEAS = {
    "round-down": "    return [total_cents // people] * people\n",
    "round-nearest": "    return [round(total_cents / people)] * people\n",
    "round-up": "    return [-(-total_cents // people)] * people\n",
    "use-decimal": (
        "    from decimal import Decimal\n\n"
        "    return [Decimal(total_cents) / people] * people\n"
    ),
    "last-pays-extra": (
        "    share = total_cents // people\n"
        "    return [share] * (people - 1) + [total_cents - share * (people - 1)]\n"
    ),
    "first-pays-extra": (
        "    share = total_cents // people\n"
        "    return [total_cents - share * (people - 1)] + [share] * (people - 1)\n"
    ),
    "running-total": (
        "    marks = [total_cents * i // people for i in range(people + 1)]\n"
        "    return [after - before for before, after in zip(marks, marks[1:])]\n"
    ),
    "spread-cents": (
        "    share, extra = divmod(total_cents, people)\n"
        "    return [share + (i < extra) for i in range(people)]\n"
    ),
}
TEST = (
    "run_command",
    {
        "CommandLine": "python -m unittest -q 2>&1",
        "Cwd": WORKSPACE,
        "WaitMsBeforeAsync": 10000,
    },
)


def text(message):
    content = message["content"]
    return content if isinstance(content, str) else json.dumps(content)


def verdict(output):
    failed = sorted(set(re.findall(r"(?:FAIL|ERROR): (\w+)", output)))
    if failed:
        return "FAIL " + " ".join(failed)
    if re.search(r"^\s*OK\s*$", output, re.MULTILINE):
        return "PASS"
    raise ValueError("The test output has no result")


def decide(messages):
    """Return ("tool", name, arguments) or ("answer", text)."""
    users = [i for i, message in enumerate(messages) if message["role"] == "user"]
    request = text(messages[users[-1]])
    ticket = re.search(r"Remember ticket ([0-9a-f]{8})", text(messages[users[0]]))
    if not ticket:
        raise ValueError("The original conversation is missing")
    steps = [TEST]
    if idea := re.search(r"Try the idea ([a-z-]+)\.", request):
        write = {
            "TargetFile": WORKSPACE + "/split.py",
            "Overwrite": True,
            "Description": "Try " + idea[1],
            "CodeContent": HEADER + IDEAS[idea[1]],
        }
        steps.insert(0, ("write_to_file", write))
    done = [m for m in messages[users[-1] :] if m["role"] == "tool"]
    if len(done) < len(steps):
        return ("tool", *steps[len(done)])
    return ("answer", f"{ticket[1]} {verdict(text(done[-1]))}")


def completion(payload):
    """Return the event stream for one chat completion, and the decision."""
    decision = decide(payload["messages"])
    if decision[0] == "tool":
        call = {
            "index": 0,
            "id": f"call_{len(payload['messages'])}",
            "type": "function",
            "function": {"name": decision[1], "arguments": json.dumps(decision[2])},
        }
        delta, reason = {"tool_calls": [call]}, "tool_calls"
    else:
        delta, reason = {"content": decision[1]}, "stop"

    def packet(delta, reason=None):
        body = {
            "id": "scripted",
            "object": "chat.completion.chunk",
            "created": 0,
            "model": payload["model"],
            "choices": [{"index": 0, "delta": delta, "finish_reason": reason}],
        }
        return f"data: {json.dumps(body)}\n\n"

    stream = packet({"role": "assistant", **delta}) + packet({}, reason)
    return (stream + "data: [DONE]\n\n").encode(), decision
