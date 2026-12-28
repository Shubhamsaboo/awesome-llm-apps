# Other ways to run the fleet

Start with the [kind quickstart](README.md). Run commands from the example directory, one level above this guide.

## Size and model

Choose one size per fresh cluster. These memory requests cover workers only.

| Command | Agents | Workers | Memory | Follow-ups |
| --- | ---: | ---: | ---: | ---: |
| `./demo run --small` | 3 | 2 | 5 GiB | 1 |
| `./demo run` | 20 | 5 | 12.5 GiB | 2 |
| `./demo run --fleet` | 100 | 20 | 50 GiB | 10 |

The driver saves ten signups per agent, then suspends the actor. For each follow-up it selects the opposite worker pool. It checks that the worker Pod changed, the conversation retained the batch ID and the SDK read the file with the extra Friday signup. Agent 001 should return `6 1 1 1 2` for Monday through Friday. Each agent has distinct rows and daily totals. The driver checks the actual file read as well as the answer, so even a different file with matching totals fails.

Add `--gemini` to any size to make **billable Google Cloud calls**. Export `PROJECT_ID` and sign in locally with a `gcloud` account authorized for `GEMINI_MODEL` (default `gemini-helium`) at the global endpoint. The driver sends the synthetic conversation and tool output over HTTPS. The access token stays on the host. Each turn allows up to six model calls and four tool calls.

## Inspect or repeat a local run

`./demo up` builds tools from [Substrate v1.1.0](https://github.com/agent-substrate/substrate/tree/v1.1.0) and installs the gVisor components on `kind-agent-fleet`. It uses a private kubeconfig and a local registry on port 5001. Use a trusted single-user machine. The [actor proxy](https://github.com/agent-substrate/substrate/blob/v1.1.0/docs/reference/kubectl-ate.md#sending-requests-to-an-actor) uses an identity that can reach any actor in this cluster.

```bash
state="${XDG_STATE_HOME:-$HOME/.local/state}/agent-substrate-fleet"
KUBECONFIG="$state/kubeconfig" "$state/kubectl-ate" get actors -a agent-fleet --context=kind-agent-fleet
KUBECONFIG="$state/kubeconfig" "$state/kubectl-ate" get workers -n agent-fleet --context=kind-agent-fleet
```

- After a successful run, expect suspended actors and active workers. If you redirected stdout, the viewer stops at completion. Run `python3 app.py` and select **Last run** to reopen `.runs/live.json`.
- If workers stay pending, check `kubectl --kubeconfig "$state/kubeconfig" --context=kind-agent-fleet -n agent-fleet get events`. Check Docker's memory limit before trying a smaller size.
- For another run, stop the viewer, review and confirm `./demo down`, then start again with `./demo up`. Cleanup removes the dedicated cluster, including its snapshots, and the registry with its data. The tools, source cache and last run remain. The next run replaces the local events.
- If setup failed, check `docker ps -a --filter name=agent-fleet`. The wrapper refuses to replace existing resources. If kind failed before recording ownership, it may have retained a node. Inspect the failed creation and verify ownership manually. Do not remove a cluster or registry you don't recognize.

## Existing GKE cluster (optional, billable)

Use a dedicated amd64 development cluster with Substrate v1.1.0 and the matching `kubectl-ate` on your path. Skip `./demo up`. The router must already allow `spiffe://cluster.local/ns/ate-system/sa/atenet-client`. Don't broaden access on a shared cluster. You need permission for port forwarding and PodCertificateRequests in `ate-system`, plus access to manage the example namespace, WorkerPools and atespace.

Select your cluster and export its exact `gke_...` context as `FLEET_CONTEXT`. Set `WORKER_IMAGE` to the installation's gVisor worker image by digest. Set `image` to a writable registry path the cluster can pull from, without a tag. The next commands publish the actor image to that registry. Registry and cluster charges apply.

```bash
kubectl config current-context  # Check against FLEET_CONTEXT first.
mkdir -p .runs
docker buildx build --platform linux/amd64 --provenance=false --push \
  --metadata-file .runs/sdk-build.json -t "${image:?Set the registry path}:demo" live
digest=$(python3 -c 'import json; print(json.load(open(".runs/sdk-build.json"))["containerimage.digest"])')
export SDK_IMAGE="$image@$digest"
python3 live/run.py --live
```

Start `python3 app.py` in another terminal to watch. The same size and model flags work here. The driver reads exported variables, not a file. See [example settings](.env.example).

After a run or failure, verify the context and inspect `kubectl get all,workerpools -n agent-fleet`. If the namespace contains only this demo, `python3 live/run.py --cleanup` asks for confirmation before deleting the actors, snapshots, template, atespace and entire namespace. If namespace creation failed, inspect the atespace separately. Manage remote images and cloud resources separately. `./demo down` only operates on local kind.

The manifests follow the [Agent Substrate workshop](https://github.com/GoogleCloudPlatform/agent-substrate-workshop) examples, copyright 2026 Google LLC, Apache-2.0.
