# 100 Antigravity SDK agents on 20 workers

<img align="right" src="static/handoff.webp" width="224" alt="Sofia reopens her CSV on another worker after Daniel takes her original slot.">

**How can 100 agents share 20 workers without losing their files or conversation history?**

An agent only needs a worker while it’s doing something. In this demo, up to 20 agents run at once. [Agent Substrate](https://github.com/agent-substrate/substrate) gives each agent its own sandbox, called an *actor*. When the actor pauses, a snapshot preserves its files and conversation, freeing the worker for someone else.

Follow Sofia’s agent in the replay. It saves a signup list on **worker 7**, then pauses. Daniel’s agent takes worker 7. When Sofia asks for daily totals, her agent resumes from its snapshot on **worker 19** and reopens her updated file.

## Watch the Gemini Helium replay

You only need **Python 3.11+ and a browser**. The viewer runs locally and replays a recorded 100-agent run without calling a model or starting a cluster.

```bash
git clone https://github.com/Shubhamsaboo/awesome-llm-apps.git
cd awesome-llm-apps/advanced_ai_agents/multi_agent_apps/agent_substrate_fleet
python3 app.py
```

Once `app.py` is running, open `http://127.0.0.1:8174/` directly in your browser's address bar (it is a local loopback server, not a hosted URL) and click **Replay handoff** to follow Sofia. Select any agent to inspect its timeline, or choose **Watch film** for a 24-second animated overview.

<br clear="all">

![Fleet explorer replay paused on Sofia's second turn](assets/fleet.jpg)

## What's in the replay?

The replay captures **Gemini Helium** on Google Cloud through 100 saves and ten follow-ups. The workers ran in a kind cluster on a Google Compute Engine VM with Agent Substrate v1.1.0 and Antigravity SDK 0.1.24. Names and signups are synthetic. The host recorded worker assignments and tool events over SSH, so timings include network overhead.

- All **110 turns** finished. All ten returning agents changed workers by design.
- Sharing **20 worker slots** across 100 agents uses 80% fewer slots than dedicating one per agent. This measures capacity only.

### How the demo checks the handoff

Each agent saves ten distinct signup rows. The app then adds a Friday signup. Sofia’s agent must recover its original batch ID from the conversation, reopen the updated CSV and return **6, 1, 1, 1, 2** for Monday through Friday. The driver checks the actual rows too, so a swapped file fails even if its totals match.

```mermaid
flowchart LR
  A[Sofia saves her CSV] --> B[Actor suspended]
  B --> C[Daniel uses the freed worker]
  B --> D[Snapshot with CSV and conversation]
  D --> E[Sofia resumes on another worker]
  E --> F[Check batch ID, file rows and totals]
```

## Run it yourself

Follow the [Linux setup guide](live/README.md), then run `./demo up` from the example directory. Choose **one** command per fresh cluster. Allow extra memory for Kubernetes and the image build.

| Command | Agents | Workers | Worker memory | Expected handoffs |
| --- | ---: | ---: | ---: | ---: |
| `./demo run --small` | 3 | 2 | 5 GiB | 1 |
| `./demo run` | 20 | 5 | 12.5 GiB | 2 |
| `./demo run --fleet` | 100 | 20 | 50 GiB | 10 |

**Scripted mode** is the default. The SDK writes and reads real files without a model key or cloud account.

**Gemini Helium** uses billable Google Cloud calls. After [configuring your Google Cloud project](live/advanced.md#size-and-model), add `--gemini` to any command above. To reproduce the recorded fleet size, run `./demo run --fleet --gemini`. Set `GEMINI_MODEL` to override the default `gemini-helium`.

Open the local URL printed by the driver in your browser to watch **Live**. Switch to **Replay** for the bundled Gemini Helium run or **Last run** for your own results. When finished, stop the viewer with Ctrl+C and run `./demo down` to remove the demo cluster, snapshots and registry.

## Offline checks

```bash
python3 -B -m unittest discover -s tests
python3 -B -m unittest discover -s live
node --test tests/replay.test.mjs  # Node 20+ for the replay checks only
```

## Credits

*The Handoff* is included as a silent animated preview. To play a local copy with sound and [English captions](static/handoff.vtt), start the viewer with `python3 app.py --film /path/to/the-handoff.mp4`. The video stays on the host. Yolo, the [Agent Substrate mascot](https://github.com/agent-substrate/substrate/tree/main/logo), was designed by Nan Hockin and appears resized under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The viewer bundles [DM Sans](static/OFL-dm-sans.txt) and [Instrument Serif](static/OFL-instrument.txt) under the SIL Open Font License.
