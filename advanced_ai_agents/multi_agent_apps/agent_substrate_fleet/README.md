# 100 Antigravity SDK agents on 20 workers

<img align="right" src="static/handoff.webp" width="224" alt="Sofia saves a CSV on worker 11. Daniel takes that worker. Sofia reads the same file on worker 16.">

Sofia asks her agent to clean a signup list. The agent saves the CSV and goes to sleep. Daniel gets its worker. When Sofia asks for daily totals, her agent wakes up on a different worker. Can it still read the file?

[Agent Substrate](https://github.com/agent-substrate/substrate) gives each agent a sandbox called an *actor*. An idle actor can suspend, leaving a snapshot of its memory and files. Another actor can use the worker Pod in the meantime.

**Explore the recording.** The 24-second film shows the handoff. Replay lets you pause the original run and follow any agent. You only need Python 3.11+ and a browser.

[Run locally on kind](live/README.md) · [View Agent Substrate on GitHub](https://github.com/agent-substrate/substrate)

```bash
# From the root of this checkout:
cd advanced_ai_agents/multi_agent_apps/agent_substrate_fleet
python3 app.py
```

Open **http://127.0.0.1:8174/**. The 100-agent recording plays at 5× speed. Watch Sofia's green actor move to worker 11, then follow it to worker 16 after Daniel takes 11. Select an actor or a timestamp to inspect the handoff.

<br clear="all">

![Fleet explorer replay paused on Sofia's second turn](assets/fleet.jpg)

## What's recorded?

The [sample](static/sample.json) contains relative event times from one run on Google Kubernetes Engine (GKE) with Agent Substrate v1.1.0, Antigravity SDK 0.1.24 and Gemini 3.8 Flash. The names and tasks are synthetic. The assignments and tool events were recorded. The 24-second film is a time-lapse, not a screen recording.

- **100 agents** shared 20 worker Pods. At most 20 were assigned at once.
- All **110 turns** finished. Eight of the ten follow-ups ran on a different worker.
- **0.44 s** was the median time from dispatch to task acceptance. It excludes queueing and model inference. For example, Sofia's follow-up waited 3.68 s in the app queue before its 0.41 s wake.

Click **Replay handoff** to follow Sofia from worker 11 to worker 16. The bars under the workers show occupancy. The counters follow the playhead; the median covers the full recording.

## Run it yourself

**Run locally** opens the [kind guide](live/README.md) on GitHub. Check the Linux and memory requirements first. From the example directory:

```bash
./demo up     # Create a dedicated local cluster.
./demo run    # Open the printed URL. Press Ctrl+C when done.
./demo down   # Review and confirm removal of the demo cluster and registry.
```

By default, 20 SDK agents share five gVisor workers. Model replies are scripted. No cloud account or model key is required. The [other options](live/advanced.md) include a smaller run, 100 agents, Gemini and GKE.

The viewer switches to **Live** when a new run starts. Select **Replay** for the recording or **Last run** for your results. The browser never provisions resources.

The live example deliberately moves each returning agent to a different worker. After the first save, the app adds a Friday signup to the CSV. To pass, the agent must recover the batch ID from the original conversation **and** return the updated counts from the file. The scripted responder reads the SDK tool output. This tests state recovery, not the original run's latency.

## Offline checks

```bash
python3 -B -m unittest discover -s tests
python3 -B -m unittest discover -s live
node --test tests/replay.test.mjs  # Node 20+ for the replay checks only
```

## Credits

*The Handoff* is included as a silent animated preview. To play a local copy with sound and [English captions](static/handoff.vtt), start the viewer with `python3 app.py --film /path/to/the-handoff.mp4`. The video stays on the host. Yolo, the [Agent Substrate mascot](https://github.com/agent-substrate/substrate/tree/main/logo), was designed by Nan Hockin and appears resized under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The viewer bundles [DM Sans](static/OFL-dm-sans.txt) and [Instrument Serif](static/OFL-instrument.txt) under the SIL Open Font License.
