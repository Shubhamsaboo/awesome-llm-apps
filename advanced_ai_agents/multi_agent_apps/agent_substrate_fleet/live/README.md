# Run locally on kind

Run **20 Antigravity SDK agents on 5 workers**. The SDK writes and reopens real files. Model replies are scripted by default. No GKE, API key or model charges.

Use a dedicated Linux x86-64 machine with cgroup v2, local Docker Engine with Buildx, Git, Go 1.27+, kubectl and Python 3.11+. Leave 12.5 GiB for the workers plus room for Kubernetes and the build. Short on memory? Use `./demo run --small` for 3 agents on 2 workers (5 GiB).

From the root of your Awesome LLM Apps checkout:

```bash
cd advanced_ai_agents/multi_agent_apps/agent_substrate_fleet
./demo up
./demo run
```

Open the URL printed by `run`. Watch four batches of five, then agents 001 and 011 resume on different workers. Expect **22 completed turns and 2 handoffs**. The first setup downloads Substrate, builds tools and starts a dedicated kind cluster with a registry on localhost:5001.

## Run with Gemini Helium

To try a single handoff, follow the [Google Cloud setup](advanced.md#size-and-model) and use `./demo run --small --gemini` in place of `./demo run` on a fresh cluster. Google Cloud calls are billable. Expect four turns and one handoff. Agent 001 should reopen its CSV on the other worker and report `6 1 1 1 2` for Monday through Friday.

## Clean up

Press Ctrl+C to stop the viewer. Check the listed resources before confirming deletion of the demo cluster, its snapshots and its registry.

```bash
./demo down
```

See [advanced options and troubleshooting](advanced.md) for reruns, real Gemini calls, GKE and the 100-agent configuration.
