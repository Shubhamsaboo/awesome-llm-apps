"""Freeze one agent mid-task, wake eight copies, and let the tests pick a fix."""

import argparse
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import gvisor
import scripted

LAST_RUN = gvisor.ROOT / ".runs" / "last.json"
MAX_MODEL_CALLS = 16
STEP = {"write_to_file": "editing", "run_command": "testing"}


def ask(sandbox, prompt, mark):
    status, data = sandbox.call("POST", "/ask", prompt.encode())
    for _ in range(MAX_MODEL_CALLS):
        if status != 202:
            break
        stream, decision = scripted.completion(json.loads(data))
        if decision[0] == "tool":
            mark(STEP[decision[1]])
        status, data = sandbox.call("POST", "/reply", stream)
    if status != 200:
        raise RuntimeError(f"{sandbox.name}: HTTP {status} {data[:400].decode()}")
    return json.loads(data)["answer"]


def pick_winner(branches):
    """Tests first, then the shortest file. The agent's own claim never counts."""
    passing = [branch for branch in branches if branch["passed"]]
    if not passing:
        return None
    return min(passing, key=lambda b: (len(b["code"].split()), b["name"]))["name"]


def explore(sandbox, image, parent, mark):
    """Wake one fork, try one idea, and check the result outside the agent."""
    name = sandbox.name
    try:
        mark("waking")
        woke = sandbox.fork_from(image)
        for key in ("boot", "ticket", "conversation"):
            if woke[key] != parent[key]:
                raise RuntimeError(f"{name} did not inherit the parent's {key}")
        named = json.loads(sandbox.call("POST", "/branch", name.encode())[1])
        mark("awake")
        answer = ask(sandbox, f"Try the idea {name}. Then run the tests.", mark)
        ticket, _, claim = answer.partition(" ")
        if ticket != parent["ticket"]:
            raise RuntimeError(f"{name} forgot the ticket")
        # The agent could have edited the tests. Put the originals back first.
        original = (gvisor.ROOT / "sandbox/project/test_split.py").read_text()
        restore = "import sys; open('test_split.py', 'w').write(sys.argv[1])"
        code, output = sandbox.command("python", "-c", restore, original)
        if code:
            raise RuntimeError(f"{name}: could not restore the tests: {output}")
        code, output = sandbox.command("python", "-m", "unittest", "-q")
        result = scripted.verdict(output)
        if (code == 0) != (result == "PASS"):
            raise RuntimeError(f"{name}: exit code and test output disagree")
        source = sandbox.command("cat", "split.py")[1]
        mark("passed" if code == 0 else "failed")
        return {
            "name": name,
            "passed": code == 0,
            "failed_tests": result.split()[1:],
            "claim": claim,
            "code": source,
            "random_at_wake": woke["random"],
            "random_after_naming": named["random"],
        }
    finally:
        sandbox.delete()


def run(ideas):
    model = os.environ.get("GEMINI_MODEL", "gemini-helium")
    if not (gvisor.CACHE / "rootfs").exists():
        raise RuntimeError("Run setup first: fork.py setup")
    with gvisor.scratch() as folder:
        image = folder / "snapshot"
        events = []
        start = time.monotonic()

        def marker(who):
            def mark(step):
                events.append(
                    {"t": round(time.monotonic() - start, 3), "who": who, "step": step}
                )
                print(f"{events[-1]['t']:6.2f}s  {who:18} {step}", flush=True)

            return mark

        mark = marker("parent")
        first = gvisor.Sandbox(folder, "parent", model)
        try:
            mark("booting")
            first.boot()
            mark("awake")
            answer = ask(first, "The tests fail. Run them and report.", mark)
            parent = json.loads(first.call("GET", "/status")[1])
            if answer.split()[:2] != [parent["ticket"], "FAIL"]:
                raise RuntimeError("The parent did not reproduce the bug")
            mark("freezing")
            size = first.freeze(image)
            mark("frozen")
        finally:
            first.delete()
        with ThreadPoolExecutor(max_workers=len(ideas)) as pool:
            jobs = [
                pool.submit(
                    explore, gvisor.Sandbox(folder, idea, model), image, parent, marker(idea)
                )
                for idea in ideas
            ]
            branches = [job.result() for job in jobs]
    return {
        "model": "scripted",
        "gvisor": gvisor.RELEASE,
        "bug": (gvisor.ROOT / "sandbox/project/split.py").read_text(),
        "parent": {
            "ticket": parent["ticket"],
            "conversation": parent["conversation"],
            "failed_tests": answer.split()[2:],
            "snapshot_bytes": size,
        },
        "branches": branches,
        "winner": pick_winner(branches),
        "events": sorted(events, key=lambda event: event["t"]),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("setup", "run"))
    parser.add_argument("--forks", type=int, default=8, choices=range(2, 9))
    args = parser.parse_args()
    if args.action == "setup":
        gvisor.setup()
        return
    # Take ideas from the end, so even a small run includes a working fix.
    result = run(list(scripted.IDEAS)[-args.forks :])
    LAST_RUN.parent.mkdir(exist_ok=True)
    LAST_RUN.write_text(json.dumps(result, indent=1) + "\n")
    print(f"Winner: {result['winner']}. Watch it: python3 app.py --last")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"Stopped: {error}")
