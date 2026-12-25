# Fork Your Agent

An agent runs your tests and finds a bug. You freeze it there, then wake eight copies. Each one remembers the conversation, has its own copy of the files, and tries a different fix. The tests pick the winner.

![Eight forks of one agent. Two fixes pass and the shortest one wins.](assets/fork.jpg)

## Watch a recorded run

You need Python 3.12+ and a browser. From the root of this checkout:

```bash
cd advanced_ai_agents/multi_agent_apps/fork_your_agent
python3 app.py
```

Open **http://127.0.0.1:8175/**. Select a fork to read its fix. Drag the slider to see what each one was doing.

The whole run took 5.7 seconds. All eight forks woke together, each in about a second, from one 111 MB snapshot.

## Run it yourself

Live runs need **Linux x86-64, root, Docker and [uv](https://docs.astral.sh/uv/)**. No Kubernetes, cloud account or API key. It was tested on 4 CPUs and 15 GB of memory. Use `--forks 2` on a smaller machine.

```bash
sudo env "PATH=$PATH" uv run fork.py setup   # Download gVisor and build the agent image.
sudo env "PATH=$PATH" uv run fork.py run
python3 app.py --last
```

If your network re-signs HTTPS, set `BUILD_CA_BUNDLE` to its CA file before `setup`.

**Model replies are scripted in this version.** The eight fixes are written in [`scripted.py`](scripted.py). The Antigravity SDK session, the sandboxes, the file edits and the test runs are real.

## How it works

1. The agent runs in a [gVisor](https://gvisor.dev) sandbox with no network. Its model requests leave through the driver, so no key would ever enter the sandbox.
2. After it reproduces the bug, `runsc checkpoint` saves its memory and files. The SDK session is still open at that point.
3. `runsc restore` starts eight sandboxes from that one snapshot.
4. The driver restores the original tests in each fork and runs them itself. An agent's claim that it passed doesn't count.

The bug is in [`split.py`](sandbox/project/split.py). It splits a bill into fractions of a cent. Most of the obvious fixes lose a cent or charge one person more.

## Forks wake up identical

A fork copies everything in memory, including things you may expect to be unique:

| After waking | Same in every fork? |
| --- | --- |
| Conversation ID | Yes |
| Python's `random` sequence | Yes, until reseeded |
| `secrets` and `uuid4` | No, these stay unique |

So the driver names each fork and reseeds `random` before giving it work. Do the same with any session ID or random seed your agent sends to another service.

## Limits

- Sandboxes have no CPU or memory caps here. Don't use this setup for untrusted code on a shared machine.
- [Agent Substrate](https://github.com/agent-substrate/substrate) v1.1.0 uses the same gVisor release and can create actors from a tagged snapshot. This demo calls gVisor directly and hasn't been run on Substrate.

## Offline checks

```bash
python3 -B -m unittest discover -s tests
node --test tests/replay.test.mjs  # Node 20+
```
