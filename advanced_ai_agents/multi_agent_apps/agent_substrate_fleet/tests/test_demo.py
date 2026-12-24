# Copyright 2026 Google LLC
# SPDX-License-Identifier: Apache-2.0

"""Exercise the command wrapper without Docker, Kubernetes or model calls."""

import json
import os
import runpy
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import app


class DemoTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.enterContext(patch.dict(os.environ, XDG_STATE_HOME=directory.name))
        self.demo = runpy.run_path(str(app.ROOT / "demo"))["main"].__globals__
        self.state = self.demo["STATE"]
        self.state.mkdir()
        self.record = {
            "agent-fleet-control-plane": "a" * 64,
            "agent-fleet-registry": "b" * 64,
        }
        self.command = Mock(return_value="agent-fleet-control-plane")
        self.inventory = Mock(return_value=self.record.copy())
        self.enterContext(
            patch.dict(self.demo, command=self.command, inventory=self.inventory)
        )

    def test_up_refuses_existing_resources(self):
        self.command.return_value = "2"
        with (
            patch("platform.system", return_value="Linux"),
            patch("platform.machine", return_value="x86_64"),
            patch("shutil.which", return_value="installed"),
            self.assertRaisesRegex(RuntimeError, "already in use"),
        ):
            self.demo["up"]()
        self.assertEqual(
            [c.args[:2] for c in self.command.call_args_list],
            [("docker", "buildx"), ("docker", "info")],
        )

    def test_up_records_registry_before_starting_it(self):
        registry_id = self.record["agent-fleet-registry"]
        self.inventory.side_effect = [{}, self.record.copy(), self.record.copy()]

        def command(*args, **kwargs):
            if args[:2] == ("docker", "info"):
                return "2"
            if args[:3] == ("kind", "get", "clusters"):
                return "other-cluster"
            if args[:3] == ("kind", "get", "nodes"):
                return "agent-fleet-control-plane"
            if args[:2] == ("docker", "create"):
                self.assertIn("127.0.0.1:5001:5000", args)
                return registry_id
            if args[:2] == ("docker", "start"):
                self.assertEqual(args[2], registry_id)
                self.assertEqual(
                    json.loads((self.state / "owner.json").read_text()), self.record
                )
                raise OSError("port already in use")
            return None

        self.command.side_effect = command
        with (
            patch("platform.system", return_value="Linux"),
            patch("platform.machine", return_value="x86_64"),
            patch("shutil.which", return_value="installed"),
            patch("socket.socket"),
            patch.dict(self.demo, build_tools=Mock()),
            patch("builtins.print"),
            self.assertRaisesRegex(OSError, "port already in use"),
        ):
            self.demo["up"]()

    def test_actor_pulls_use_only_the_demo_registry(self):
        self.demo["configure_registry"]()
        change, wait = self.command.call_args_list
        for call in (change, wait):
            self.assertIn("--context=kind-agent-fleet", call.args)
            self.assertIn(self.state / "kubeconfig", call.args)
            self.assertIn("ds/atelet", call.args)
        check, update = json.loads(change.args[-1])
        self.assertEqual(check["op"], "test")
        self.assertEqual(check["path"], update["path"])
        self.assertEqual(
            update["value"],
            "--localhost-registry-replacement=agent-fleet-registry:5000",
        )
        self.assertIn("rollout", wait.args)

    def test_run_defaults_to_scripted_replies(self):
        (self.state / "image").write_text(
            "localhost:5001/signup-agent@sha256:" + "c" * 64
        )
        self.enterContext(patch("sys.stdout.isatty", return_value=False))
        with patch.dict(self.demo, serve=lambda: app.serve(0)), patch("builtins.print"):
            self.demo["run"](Mock(small=False, fleet=False, gemini=False), self.record)
        self.assertEqual(
            self.command.call_args.args, (sys.executable, "-B", "live/run.py", "--live")
        )
        self.assertEqual(os.environ["FLEET_CONTEXT"], "kind-agent-fleet")
        self.assertIn("@sha256:", os.environ["WORKER_IMAGE"])

    def test_down_checks_ownership_again_after_confirmation(self):
        self.inventory.side_effect = [
            self.record.copy(),
            {**self.record, "agent-fleet-registry": "d" * 64},
        ]
        with (
            patch("builtins.input", return_value="agent-fleet"),
            patch("builtins.print"),
            self.assertRaisesRegex(RuntimeError, "replaced"),
        ):
            self.demo["down"](self.record)
        self.assertEqual(self.command.call_count, 1)
        self.assertEqual(self.command.call_args.args[:3], ("kind", "get", "nodes"))

    def test_down_requires_explicit_confirmation(self):
        with (
            patch("builtins.input", return_value=""),
            patch("builtins.print"),
            self.assertRaisesRegex(RuntimeError, "Canceled"),
        ):
            self.demo["down"](self.record)
        self.assertEqual(self.command.call_count, 1)

    def test_down_targets_single_cluster_and_recorded_registry(self):
        with (
            patch("builtins.input", return_value="agent-fleet"),
            patch("builtins.print"),
        ):
            self.demo["down"](self.record.copy())
        cluster, registry = self.command.call_args_list[-2:]
        self.assertEqual(
            cluster.args,
            (
                "kind",
                "delete",
                "cluster",
                "--name",
                "agent-fleet",
                "--kubeconfig",
                self.state / "kubeconfig",
            ),
        )
        self.assertEqual(registry.args, ("docker", "rm", "-f", "-v", "b" * 64))
