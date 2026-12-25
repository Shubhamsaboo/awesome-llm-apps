"""Script just the two CSV prompts, using the real SDK for all file operations."""

import json
import re
from collections import Counter

CSV_PATH = "/home/agent/workspace/signup_clean.csv"


def completion(payload):
    """Reply in the streaming format expected by LocalOpenAIAgentConfig."""
    messages = payload["messages"]
    users = [message["content"] for message in messages if message["role"] == "user"]
    batch = re.search(r"Remember batch ([0-9a-f]{8}) ", users[0])
    tool = payload["tools"][0]["function"]["name"]
    if not batch or tool not in ("write_to_file", "view_file"):
        raise ValueError("Expected the signups task and its original conversation")
    last = messages[-1]
    if last["role"] == "user":
        if tool == "write_to_file":
            rows = users[0].split("\nname,day\n", 1)[1].split("\n</USER_REQUEST>", 1)[0]
            arguments = {
                "TargetFile": CSV_PATH,
                "Overwrite": False,
                "Description": "Save ten signups",
                "CodeContent": "name,day\n" + rows + "\n",
            }
        else:
            arguments = {"AbsolutePath": CSV_PATH}
        call = {
            "index": 0,
            "id": "call_" + tool,
            "type": "function",
            "function": {"name": tool, "arguments": json.dumps(arguments)},
        }
        delta = {"role": "assistant", "tool_calls": [call]}
        finish = "tool_calls"
    elif last["role"] == "tool" and last.get("name") == tool:
        answer = "SAVED"
        if tool == "view_file":
            # view_file prefixes each line with its line number. Count the
            # rows it actually returned, not those in the original prompt.
            days = re.findall(
                r"^[ \d:]*[A-Za-z]+[0-9]*,(Mon|Tue|Wed|Thu|Fri)\s*$",
                last["content"],
                re.MULTILINE,
            )
            if not days:
                raise ValueError("The SDK did not return any signup rows")
            counts = Counter(days)
            answer = (
                batch[1]
                + " "
                + " ".join(str(counts[d]) for d in ("Mon", "Tue", "Wed", "Thu", "Fri"))
            )
        delta = {"role": "assistant", "content": answer}
        finish = "stop"
    else:
        raise ValueError("Expected a user request or the file tool's reply")

    def chunk(change, reason=None):
        packet = {
            "id": "chatcmpl-local",
            "object": "chat.completion.chunk",
            "created": 0,
            "model": payload["model"],
            "choices": [{"index": 0, "delta": change, "finish_reason": reason}],
        }
        return "data: " + json.dumps(packet) + "\n\n"

    return (chunk(delta) + chunk({}, finish) + "data: [DONE]\n\n").encode()
