# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

# Modified to use per-actor proxies, scripted replies and live progress.

"""Run the Antigravity SDK on Agent Substrate. Model replies are scripted unless --gemini is set."""

import argparse
import fcntl
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection, HTTPSConnection
from pathlib import Path

from cluster import SPACE, Cluster
from signups import signup_rows, totals

OUTPUT = Path(__file__).resolve().parents[1] / ".runs" / "live.json"
CSV = "signup_clean.csv"


def model():
    name = os.environ.get("GEMINI_MODEL", "gemini-helium")
    if not re.fullmatch(r"gemini-[a-z0-9.-]{1,100}", name):
        raise ValueError("Set GEMINI_MODEL to a Gemini model ID")
    return name


def post(connection, path, body, headers):
    try:
        connection.request("POST", path, body, headers)
        response = connection.getresponse()
        data = response.read(2**20 + 1)
        if response.status not in (200, 202):
            raise RuntimeError(f"{connection.host}: HTTP {response.status}")
        if len(data) > 2**20:
            raise RuntimeError(f"{connection.host}: response exceeds 1 MiB")
        return response.status, response.headers, data
    finally:
        connection.close()


def verified_read(messages, number):
    # Compare every data row, including the post-save edit. The SDK adds line
    # numbers and surrounding text. A different actor can have the same file name.
    for msg in messages:
        if msg["role"] == "tool" and msg.get("name") == "view_file":
            rows = re.findall(r"^[ \d:]*([A-Za-z]+[0-9]+,[A-Za-z]+)[ \r]*$", msg["content"], re.M)
            if rows == signup_rows(number, updated=True):
                return True
    return False


def ask(port, action, token, number, on_tool=None):
    headers = {"X-Agent-Number": str(number)} if action == "save" else {}
    body = b""
    next_step = action
    read_updated_file = False
    for step in range(7):
        status, response, body = post(
            HTTPConnection("127.0.0.1", port, timeout=225),
            "/" + next_step,
            body,
            headers,
        )
        if status == 200:
            if action == "count" and not read_updated_file:
                raise RuntimeError("Agent did not read the updated CSV")
            expected = {"saved": CSV} if action == "save" else {"counts": totals(number)}
            if json.loads(body) != expected:
                raise RuntimeError(f"Unexpected {action} result")
            return expected
        if step == 6:
            break
        next_step = response.get("X-Next")
        if not re.fullmatch(r"[a-f0-9]{32}", next_step or ""):
            raise RuntimeError("Missing model request ID")
        payload = json.loads(body)
        if payload["model"] != "google/" + model():
            raise RuntimeError("Unexpected model")
        payload["max_completion_tokens"] = 2048
        # Check the actual tool output sent to the model, not just its answer.
        messages = payload["messages"]
        read_updated_file |= verified_read(messages, number)
        tool = "write_to_file" if action == "save" else "view_file"
        if on_tool and any(m["role"] == "tool" and m.get("name") == tool for m in messages):
            on_tool()
            on_tool = None
        if token is None:
            from offline import completion

            body = completion(payload)
            headers["Content-Type"] = "text/event-stream"
            continue
        # Only forward the SDK payload, never actor-supplied URLs or headers.
        project = os.environ["PROJECT_ID"]
        _, response, body = post(
            HTTPSConnection("aiplatform.googleapis.com", timeout=90),
            f"/v1/projects/{project}/locations/global/endpoints/openapi/chat/completions",
            json.dumps(payload).encode(),
            {"Content-Type": "application/json", "Authorization": "Bearer " + token},
        )
        content_type = response.get_content_type()
        if content_type not in ("application/json", "text/event-stream"):
            raise RuntimeError("Unexpected model response")
        headers["Content-Type"] = content_type
    raise RuntimeError("Too many model requests")


class Board:
    """One writer at a time. Readers see a complete old or new document."""

    def __init__(self, agents, workers, gemini):
        self.lock = threading.Lock()
        self.start = None
        self.data = {
            "model": model() if gemini else "scripted",
            "workers": workers,
            "agents": [f"Agent {n:03}" for n in range(1, agents + 1)],
            "turns": [],
        }
        self.publish("running")

    def publish(self, status):
        elapsed = 0.0 if self.start is None else time.monotonic() - self.start
        self.data.update(status=status, elapsed=elapsed)
        with tempfile.NamedTemporaryFile(
            dir=OUTPUT.parent, mode="w", delete=False
        ) as tmp:
            json.dump(self.data, tmp)
        os.replace(tmp.name, OUTPUT)

    def mark(self, turn, event, **fields):
        with self.lock:
            if event == "start":
                self.data["turns"].append(turn)
            turn[event] = time.monotonic() - self.start
            turn.update(fields)
            self.publish("running")


def turn(cluster, board, slots, number, action, token):
    actor = f"agent-{number:03}"
    save = action == "save"
    if save:
        cluster.actor("create", actor, "--template=signups")
    # Restart the alternation each batch so the larger pool gets the extra actor.
    position = (number - 1) % len(slots)
    side = "left" if position % 2 == 0 else "right"
    if not save:
        side = "right" if side == "left" else "left"
    cluster.actor("update", actor, "--worker-selector=side=" + side)
    entry = {"agent": number, "turn": 1 if save else 2, "file": CSV}
    with cluster.proxy(actor) as port:
        board.mark(entry, "start")
        status = json.loads(cluster.actor("resume", actor, "-o=json"))["status"]
        try:
            worker = status["workerAssignment"]
            uid = worker["workerPodUid"]
            if (
                status["state"] != "ACTOR_STATE_RUNNING"
                or worker["workerNamespace"] != SPACE
                or worker["workerPool"] != "sdk-" + side
                or uid not in slots
                or slots[uid][0] != worker["workerPool"]
            ):
                raise RuntimeError(f"Unexpected or replaced worker for {actor}")
            slot = slots[uid][1]
            board.mark(entry, "assigned", worker=slot)
            result = ask(port, action, token, number, lambda: board.mark(entry, "tool"))
            board.mark(entry, "end", **({} if save else result))
        finally:
            suspended = json.loads(
                cluster.actor("suspend", actor, "--mode=sync", "-o=json")
            )
            if suspended["status"]["state"] != "ACTOR_STATE_SUSPENDED":
                raise RuntimeError(f"{actor} did not suspend")
            board.mark(entry, "released")
    print(f"{actor}  worker {slot}  {result}  suspended", flush=True)
    return uid


def access_token():
    if not re.fullmatch(
        r"[a-z][a-z0-9-]{4,28}[a-z0-9]", os.environ.get("PROJECT_ID", "")
    ):
        raise ValueError("Set PROJECT_ID to your Google Cloud project ID")
    token = subprocess.check_output(
        ["gcloud", "auth", "print-access-token"], text=True, timeout=30
    ).strip()
    if not token:
        raise RuntimeError("No gcloud access token")
    return token


def run(cluster, agents, workers, gemini):
    replicas = {"left": (workers + 1) // 2, "right": workers // 2}
    followups = range(1, agents + 1, 10)
    board = Board(agents, workers, gemini)
    try:
        token = access_token() if gemini else None
        slots = cluster.provision(replicas, model())
        board.start = time.monotonic()
        saved = {}
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for first in range(1, agents + 1, workers):
                numbers = range(first, min(first + workers, agents + 1))
                if gemini and first != 1:
                    token = access_token()
                jobs = {
                    n: pool.submit(turn, cluster, board, slots, n, "save", token)
                    for n in numbers
                }
                for n, job in jobs.items():
                    saved[n] = job.result()
            if workers == 2 and saved[1] != saved[3]:
                raise RuntimeError("Agent 003 did not reuse the first worker")
            token = access_token() if gemini else None
            jobs = {
                n: pool.submit(turn, cluster, board, slots, n, "count", token)
                for n in followups
            }
            for n, job in jobs.items():
                if job.result() == saved[n]:
                    raise RuntimeError(f"Agent {n} did not change workers")
    except BaseException:
        board.publish("failed")
        raise
    board.publish("complete")
    print(f"{agents} agents, {workers} workers, verified handoffs: {len(followups)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--live", action="store_true", help="run 20 agents on 5 workers by default"
    )
    mode.add_argument(
        "--cleanup", action="store_true", help="confirm removal of this demo"
    )
    size = parser.add_mutually_exclusive_group()
    size.add_argument(
        "--small",
        dest="size",
        action="store_const",
        const=(3, 2),
        help="3 agents on 2 workers",
    )
    size.add_argument(
        "--fleet",
        dest="size",
        action="store_const",
        const=(100, 20),
        help="100 agents on 20 workers",
    )
    parser.add_argument(
        "--gemini", action="store_true", help="use billable Gemini calls"
    )
    args = parser.parse_args()
    if args.cleanup and (args.gemini or args.size):
        parser.error("Use --cleanup alone")
    OUTPUT.parent.mkdir(mode=0o700, exist_ok=True)
    with (OUTPUT.parent / "live.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            sys.exit("Another fleet command is running")
        cluster = Cluster()
        if args.cleanup:
            cluster.cleanup()
        else:
            agents, workers = args.size or (20, 5)
            run(cluster, agents, workers, args.gemini)


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as error:
        sys.exit(f"Fleet stopped: {error}. See live/README.md for cleanup.")
