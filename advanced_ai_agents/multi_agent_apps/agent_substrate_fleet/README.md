# 100 Antigravity SDK agents on 20 workers

<img align="right" src="static/handoff.webp" width="224" alt="Sofia reopens her CSV on another worker after Daniel takes her original slot.">

Sofia asks her agent to clean a signup list. The agent saves the CSV and goes to sleep. Daniel gets its worker. When Sofia asks for daily totals, her agent wakes up on a different worker. Can it still read the file?

[Agent Substrate](https://github.com/agent-substrate/substrate) gives each agent a sandbox called an *actor*. An idle actor can suspend, leaving a snapshot of its memory and files. Another actor can use the worker Pod in the meantime.

**Explore the recording.** The 24-second film shows the handoff. Replay lets you pause the original run and follow any agent. You only need Python 3.11+ and a browser.

[Run locally on kind](live/README.md) · [View Agent Substrate on GitHub](https://github.com/agent-substrate/substrate)

```bash
# From the root of this checkout:
cd advanced_ai_agents/multi_agent_apps/agent_substrate_fleet
python3 app.py
```

Open **http://127.0.0.1:8174/**. The 100-agent recording plays at 5× speed. Follow Sofia’s green actor as it switches workers. Select an actor or a timestamp to inspect the handoff.

<br clear="all">

![Fleet explorer replay paused on Sofia's second turn](assets/fleet.jpg)

## What's recorded?

The [recording](static/sample.json) follows **Gemini Helium** on Vertex AI through 100 saves and ten follow-ups. The workers ran in a kind cluster on a Google Compute Engine VM with Agent Substrate v1.1.0 and Antigravity SDK 0.1.24. Names and signups are synthetic. The host recorded worker assignments and tool events over SSH, so timings include network overhead.

- All **110 turns** finished. All ten returning agents changed workers by design.
- Sharing **20 worker slots** across 100 agents uses 80% fewer slots than dedicating one per agent. This measures capacity only.

Click **Replay handoff** to see Daniel take Sofia’s worker. The bars below the workers show occupancy over time.

```mermaid
flowchart LR
  A[Sofia saves her CSV] --> B[Actor suspended]
  B --> C[Daniel uses the freed worker]
  B --> D[Snapshot with CSV and conversation]
  D --> E[Sofia resumes on another worker]
  E --> F[Check batch ID, file rows and totals]
```

## Run it yourself

| Mode | Requirements | Model |
| --- | --- | --- |
| Replay | Python 3.11+ and a browser | Recorded Gemini Helium |
| Local demo | [Linux and kind setup](live/README.md), 5 / 12.5 / 50 GiB for 2 / 5 / 20 workers plus overhead | Scripted, no key |
| Add `--gemini` | Same setup plus an authorized Google Cloud project and gcloud | Vertex AI, billable. Defaults to `gemini-helium`, configurable via `GEMINI_MODEL` |

**Run locally** opens the [kind guide](live/README.md) on GitHub. Check the Linux and memory requirements first. From the example directory:

```bash
./demo up     # Create a dedicated local cluster.
./demo run    # Open the printed URL. Press Ctrl+C when done.
./demo down   # Review and confirm removal of the demo cluster and registry.
```

By default, 20 SDK agents share five gVisor workers. Model replies are scripted. No cloud account or model key is required. The [other options](live/advanced.md) include a smaller run, 100 agents, Gemini and GKE.

The viewer switches to **Live** when a new run starts. Select **Replay** for the recording or **Last run** for your results. The browser never provisions resources.

The live example deliberately moves each returning agent to a different worker. After the first save, the app adds a Friday signup to the CSV. To pass, the agent must recover the batch ID from the original conversation **and** return the updated counts from the file. Every agent has distinct signup rows and weekday totals. The driver checks the rows the SDK actually read, so another agent’s file cannot pass just because its name matches.

## Offline checks

```bash
python3 -B -m unittest discover -s tests
python3 -B -m unittest discover -s live
node --test tests/replay.test.mjs  # Node 20+ for the replay checks only
```

## Credits

*The Handoff* is included as a silent animated preview. To play a local copy with sound and [English captions](static/handoff.vtt), start the viewer with `python3 app.py --film /path/to/the-handoff.mp4`. The video stays on the host. Yolo, the [Agent Substrate mascot](https://github.com/agent-substrate/substrate/tree/main/logo), was designed by Nan Hockin and appears resized under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The viewer bundles [DM Sans](static/OFL-dm-sans.txt) and [Instrument Serif](static/OFL-instrument.txt) under the SIL Open Font License.
