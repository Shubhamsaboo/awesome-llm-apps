# Live worker handoff

Run three Antigravity SDK agents on two real gVisor workers in [kind](https://kind.sigs.k8s.io/). The default uses scripted model replies, real SDK file tools and real Substrate snapshots. No GKE cluster, model key or Google Cloud login is needed. Setup downloads images, Go modules and Python packages.

## Set up a disposable cluster

Use Linux x86-64 with Docker Engine and Buildx, Go 1.27, Git, kubectl and Python 3.11+. The two workers request 5 GiB of memory in total. Leave room for Kubernetes, Substrate and the build. Start in the `agent_substrate_fleet` directory in a fresh Bash shell. Keep it open for the setup and run.

These steps follow the [Substrate v1.1.0 quickstart](https://github.com/agent-substrate/substrate/blob/v1.1.0/docs/get-started/quickstart.md). The demo doesn't need the counter app or egress credential injection.

```bash
set -eo pipefail
app=$PWD
git clone --depth 1 --branch v1.1.0 https://github.com/agent-substrate/substrate.git "$HOME/agent-fleet-substrate"
cd "$HOME/agent-fleet-substrate"
export KIND_CLUSTER_NAME=agent-fleet ATE_INSTALL_KIND=true
export KUBECTL_CONTEXT=kind-agent-fleet KO_DOCKER_REPO=localhost:5001
hack/kind.sh get clusters
docker ps -a --filter name=kind-registry
```

**Stop if `agent-fleet` or `kind-registry` already exists.** The upstream creation script replaces a same-named cluster and may replace a registry. Use an isolated Docker host with port 5001 free. Review the script before running it.

```bash
hack/create-kind-cluster.sh
go run ./cmd/ate-setup deploy ate-system --credential-provider='{"enabled":false}' \
  --ingress-allowed-spiffe-ids=spiffe://cluster.local/ns/ate-system/sa/atenet-client
go install ./cmd/kubectl-ate
PATH="$(go env GOPATH)/bin:$PATH"
export PATH
WORKER_IMAGE=$(go run ./cmd/ate-setup publish worker-images | sed -n 's/^ateworker-gvisor: //p')
export WORKER_IMAGE
cd "$app"
image=localhost:5001/signup-agent
```

## Build and run

Build the actor and push it to the local registry. Use the default Docker builder on this host. [`.env.example`](.env.example) lists the settings; the CLI reads exported variables, not a file.

```bash
mkdir -p .runs
docker buildx build --platform linux/amd64 --provenance=false --push \
  --metadata-file .runs/sdk-build.json -t "$image:demo" live
digest=$(python3 -c 'import json; print(json.load(open(".runs/sdk-build.json"))["containerimage.digest"])')
export SDK_IMAGE="$image@$digest"
kubectl config current-context   # expect kind-agent-fleet
python3 live/run.py --live
```

Open the [viewer](../README.md) in another terminal. The driver creates the `agent-fleet` namespace and atespace. Agents 001 and 002 save ten signups each and suspend. Agent 003 reuses 001's worker. The driver then changes 001's worker selector to force its follow-up onto the other worker.

The app added a Friday signup after the first save. Agent 001 must resume the conversation, reopen the updated CSV and return its original batch ID and `1 3 2 1 4`. The driver checks the read and the worker Pod UIDs. The viewer gets only synthetic labels, counts and elapsed times in `.runs/live.json`. Timing excludes setup. This is a placement test, not a model benchmark.

```bash
kubectl ate get actors -a agent-fleet    # expect SUSPENDED
kubectl ate get workers -n agent-fleet
```

## Optional runs

Clean up the demo between runs. The `--fleet` and `--gemini` flags are independent.

- `python3 live/run.py --live --fleet` runs five batches of 20 saves, then ten follow-ups. The workers request **50 GiB and 5 CPUs**. This does not add nodes.
- `python3 live/run.py --live --gemini` makes billable model calls. Export `PROJECT_ID` and use a local `gcloud` account authorized for `GEMINI_MODEL` (default `gemini-3.8-flash`) at the global Vertex AI endpoint. Each turn allows six model calls and four tool calls. The driver relays requests over HTTPS. The access token stays on the host.
- For an existing, dedicated amd64 GKE development cluster with Substrate v1.1.0, skip the kind setup. Select and explicitly export the exact `gke_...` context as `FLEET_CONTEXT`. Set `WORKER_IMAGE` to your installation's gVisor image by digest and `image` to a writable registry path the cluster can pull. Use the matching `kubectl-ate` and follow **Build and run**. GKE and registry charges apply.

The [actor proxy](https://github.com/agent-substrate/substrate/blob/v1.1.0/docs/reference/kubectl-ate.md#sending-requests-to-an-actor) needs the `atenet-client` SPIFFE ID shown above on the router allowlist. It can reach any actor. Use a trusted, single-user host and a dedicated cluster with this access already configured. You need the usual `kubectl ate` permissions, including port forwarding and PodCertificateRequests in `ate-system`, plus permission to manage the demo namespace, WorkerPools and atespace. Don't broaden access on a shared cluster.

## Clean up

Check the context and confirm the namespace contains only the demo. Run this after a failed run too. Type `agent-fleet` when prompted to delete the demo actors, snapshots, template, atespace and entire namespace, including the workers.

```bash
kubectl config current-context
kubectl get all,workerpools -n agent-fleet
python3 live/run.py --cleanup
```

If namespace creation failed immediately after atespace creation, inspect `kubectl ate get atespace agent-fleet` and remove only the empty atespace you created with `kubectl ate delete atespace agent-fleet`.

The cluster and registry remain. To delete the **disposable kind cluster and its registry** after the last run, use `(cd "$HOME/agent-fleet-substrate" && KIND_CLUSTER_NAME=agent-fleet hack/delete-kind-cluster.sh)`. Do not run this for GKE. Manage remote images and cloud resources separately.

## Offline tests

```bash
python3 -B -m unittest discover -s live
```

The manifests follow the [Agent Substrate workshop](https://github.com/GoogleCloudPlatform/agent-substrate-workshop) examples, copyright 2026 Google LLC, Apache-2.0. No workshop checkout is required.
