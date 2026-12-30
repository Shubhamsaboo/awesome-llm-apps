# Copyright 2026 Google LLC
# SPDX-License-Identifier: Apache-2.0
# Adapted from the Antigravity SDK workshop's setup and cleanup scripts.

"""Provision the demo on an existing cluster. Never install or reconfigure it."""

import json
import os
import re
import selectors
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path
from string import Template
from uuid import UUID

SPACE = "agent-fleet"
OWNER = "agent-fleet-atespace-uid"
HERE = Path(__file__).resolve().parent


def image(name):
    ref = os.environ.get(name, "")
    if not re.fullmatch(r"[a-z0-9][a-zA-Z0-9._:/-]*@sha256:[a-f0-9]{64}", ref):
        raise ValueError(f"Set {name} to an image pinned by digest (@sha256:...)")
    return ref


def proxy_port(stream):
    # kubectl-ate binds port 0 itself. Never probe a guessed or shared port.
    deadline = time.monotonic() + 150
    output = b""
    with selectors.DefaultSelector() as selector:
        selector.register(stream, selectors.EVENT_READ)
        while len(output) < 65536 and selector.select(deadline - time.monotonic()):
            chunk = os.read(stream.fileno(), 4096)
            if not chunk:
                break
            output += chunk
            match = re.search(
                rb"^Proxying 127\.0\.0\.1:(\d+) -> ", output, re.MULTILINE
            )
            if match:
                return int(match[1])
    raise RuntimeError("Could not start kubectl ate proxy actor. Check cluster access.")


class Cluster:
    def __init__(self):
        self.context = os.environ.get("FLEET_CONTEXT", "kind-agent-fleet")
        current = subprocess.check_output(
            ["kubectl", "config", "current-context"], text=True, timeout=15
        ).strip()
        if current != self.context or not re.fullmatch(
            r"(?:kind-|gke_)[A-Za-z0-9._-]+", self.context
        ):
            raise ValueError("Select the kind or GKE context named by FLEET_CONTEXT")

    def command(self, *args, manifest=None):
        return subprocess.check_output(
            [*args, "--context=" + self.context], input=manifest, text=True, timeout=180
        )

    def get(self, resource, *args):
        return json.loads(
            self.command("kubectl-ate", "get", resource, *args, "-o=json")
        )

    def actor(self, verb, name, *args):
        return self.command("kubectl-ate", verb, "actor", name, "-a", SPACE, *args)

    @contextmanager
    def proxy(self, actor):
        # Invoke the plugin directly so the process we close owns the listener.
        args = [
            "kubectl-ate",
            "proxy",
            "actor",
            actor,
            "0:80",
            "-a",
            SPACE,
            "--address=127.0.0.1",
            "--context=" + self.context,
        ]
        with subprocess.Popen(args, stderr=subprocess.PIPE) as process:
            try:
                yield proxy_port(process.stderr)
            finally:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()

    def provision(self, replicas, model):
        sdk_image, worker_image = image("SDK_IMAGE"), image("WORKER_IMAGE")
        if self.command("kubectl", "get", "ns", SPACE, "--ignore-not-found", "-o=name"):
            raise RuntimeError(
                "Namespace agent-fleet already exists. Check cleanup first."
            )
        # Create, never apply. An existing atespace must not be reused.
        created = self.command("kubectl-ate", "create", "atespace", SPACE, "-o=json")
        uid = str(UUID(json.loads(created)["metadata"]["uid"]))
        namespace = {
            "apiVersion": "v1",
            "kind": "Namespace",
            "metadata": {"name": SPACE, "labels": {OWNER: uid}},
        }
        self.command("kubectl", "create", "-f", "-", manifest=json.dumps(namespace))
        workload = f"{SPACE}-{uid}"
        pool = Template((HERE / "workerpool.yaml.tmpl").read_text())
        for side, count in replicas.items():
            manifest = pool.substitute(
                SIDE=side,
                WORKLOAD=workload,
                REPLICAS=count,
                WORKER_IMAGE=worker_image,
            )
            self.command("kubectl", "create", "-f", "-", manifest=manifest)
        print("Waiting for gVisor workers...", flush=True)
        slots = self.wait_for_workers(replicas)
        manifest = Template((HERE / "template.yaml.tmpl").read_text()).substitute(
            SDK_IMAGE=sdk_image, WORKLOAD=workload, GEMINI_MODEL=model
        )
        self.command(
            "kubectl-ate", "create", "actor-template", "-f", "-", manifest=manifest
        )
        print("Waiting for the initial actor snapshot...", flush=True)
        deadline = time.monotonic() + 600
        while time.monotonic() < deadline:
            template = self.get("actor-template", "signups", "-a", SPACE)
            snapshot = template.get("status", {}).get("goldenSnapshotStatus", {})
            if snapshot.get("errorMessage"):
                raise RuntimeError("Snapshot failed. Inspect the signups template.")
            if snapshot.get("goldenTag", {}).get("name"):
                return slots
            time.sleep(2)
        raise TimeoutError("Timed out waiting for the initial snapshot")

    def wait_for_workers(self, replicas):
        deadline = time.monotonic() + 600
        while time.monotonic() < deadline:
            workers = self.get("workers", "-n", SPACE).get("workers", [])
            active = sorted(
                (worker["workerPool"], worker["workerPodUid"])
                for worker in workers
                if worker["status"]["state"] == "WORKER_STATE_ACTIVE"
            )
            pools = [pool for pool, _ in active]
            if (
                pools
                == ["sdk-left"] * replicas["left"] + ["sdk-right"] * replicas["right"]
            ):
                return {uid: (pool, slot) for slot, (pool, uid) in enumerate(active, 1)}
            time.sleep(2)
        raise TimeoutError(
            "Timed out waiting for workers. Check Pod events and capacity."
        )

    def cleanup(self):
        namespace = json.loads(self.command("kubectl", "get", "ns", SPACE, "-o=json"))
        owner = namespace["metadata"].get("labels", {}).get(OWNER)
        spaces = self.get("atespaces").get("atespaces", [])
        existing = {s["metadata"]["name"]: s["metadata"]["uid"] for s in spaces}
        if not owner or existing.get(SPACE, owner) != owner:
            raise RuntimeError("Not a matching fleet namespace and atespace. Stopping.")
        answer = input(
            f"Delete demo actors, snapshots and the entire {SPACE} namespace on "
            f"{self.context}? Type {SPACE}: "
        )
        if answer != SPACE:
            raise RuntimeError("Canceled")
        if SPACE in existing:
            actors = self.get("actors", "-a", SPACE).get("actors", [])
            for actor in actors:
                name = actor["metadata"]["name"]
                if (
                    re.fullmatch(r"agent-[0-9]{3}", name)
                    and actor["actorTemplate"]["name"] == "signups"
                ):
                    self.actor("delete", name)
            templates = self.get("actor-templates", "-a", SPACE).get(
                "actorTemplates", []
            )
            if any(t["metadata"]["name"] == "signups" for t in templates):
                self.command(
                    "kubectl-ate", "delete", "actor-template", "signups", "-a", SPACE
                )
            self.command("kubectl-ate", "delete", "atespace", SPACE)
        self.command("kubectl", "delete", "namespace", SPACE, "--timeout=150s")
