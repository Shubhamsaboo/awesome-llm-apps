# Copyright 2026 Google LLC
# SPDX-License-Identifier: Apache-2.0
# Adapted from the workshop handoff tests for a local driver and live board.

"""Offline tests: no SDK installation, Kubernetes calls or credentials."""

import io
import json
import os
import tempfile
import unittest
from contextlib import nullcontext, redirect_stdout
from email.message import Message
from pathlib import Path
from unittest.mock import Mock, patch

import cluster
import run


class LiveTest(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(run, "OUTPUT", Path(directory) / "live.json"))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch.dict(os.environ, {}, clear=True))

    def test_live_sizes(self):
        for flag, agents, left, right, followups in [
            ([], 20, 3, 2, 2),
            (["--small"], 3, 1, 1, 1),
            (["--fleet"], 100, 10, 10, 10),
        ]:
            with (
                self.subTest(agents=agents),
                patch.object(run.sys, "argv", ["run.py", "--live", *flag]),
            ):
                self.check_run(agents, {"left": left, "right": right}, followups)

    def check_run(self, agents, replicas, followups):
        workers = sum(replicas.values())
        assignments = {}
        slots = {}
        for side, count in replicas.items():
            for index in range(count):
                slots[f"uid-{side}-{index}"] = ("sdk-" + side, len(slots) + 1)

        def actor(verb, name, *args):
            number = int(name.split("-")[1])
            if verb == "create":
                self.assertNotIn(number, assignments)
            elif verb == "update":
                side = args[0].removeprefix("--worker-selector=side=")
                position = (number - 1) % workers
                index = (number - 1) // 10 if number in assignments else position // 2
                uid = f"uid-{side}-{index}"
                assignments[number] = {
                    "workerPool": "sdk-" + side,
                    "workerPodUid": uid,
                    "workerNamespace": cluster.SPACE,
                }
            elif verb == "resume":
                return json.dumps(
                    {
                        "status": {
                            "state": "ACTOR_STATE_RUNNING",
                            "workerAssignment": assignments[number],
                        }
                    }
                )
            else:
                self.assertEqual(verb, "suspend")
                self.assertIn("--mode=sync", args)
                return '{"status":{"state":"ACTOR_STATE_SUSPENDED"}}'

        def ask(number, action, token):
            self.assertIsNone(token)
            snapshot = json.loads(run.OUTPUT.read_text())
            self.assertEqual(snapshot["status"], "running")
            entry = next(
                t for t in snapshot["turns"] if t["agent"] == number and "end" not in t
            )
            self.assertIn("assigned", entry)
            self.assertNotIn("counts", entry)
            return {"saved": run.CSV} if action == "save" else {"counts": run.COUNTS}

        api = Mock(spec=cluster.Cluster)
        api.provision.return_value = slots
        api.actor.side_effect = actor
        api.proxy.side_effect = lambda name: nullcontext(int(name.split("-")[1]))
        with (
            patch.object(run, "Cluster", return_value=api),
            patch.object(run, "ask", ask),
            patch.object(run, "access_token") as auth,
        ):
            run.main()
            auth.assert_not_called()
            api.provision.assert_called_once_with(replicas, run.model())
        raw = run.OUTPUT.read_text()
        self.assertNotIn("uid-", raw)
        board = json.loads(raw)
        self.assertEqual(board["status"], "complete")
        self.assertEqual(board["model"], "scripted")
        self.assertEqual(board["workers"], workers)
        self.assertEqual(len(board["agents"]), agents)
        self.assertEqual(len(board["turns"]), agents + followups)
        saved = {}
        for entry in board["turns"]:
            times = [entry[k] for k in ("start", "assigned", "end", "released")]
            self.assertEqual(times, sorted(times))
            self.assertLessEqual(times[-1], board["elapsed"])
            if entry["turn"] == 1:
                self.assertNotIn("counts", entry)
                saved[entry["agent"]] = entry["worker"]
            else:
                self.assertNotEqual(entry["worker"], saved[entry["agent"]])
                self.assertEqual(entry["counts"], [1, 3, 2, 1, 4])
        self.assertEqual(set(saved), set(range(1, agents + 1)))
        for start in range(1, agents - workers + 2, workers):
            self.assertEqual(
                {saved[n] for n in range(start, start + workers)},
                set(range(1, workers + 1)),
            )
        if workers == 2:
            self.assertEqual(saved[1], saved[3])

    def test_setup_failure_is_visible_without_exporting_error_details(self):
        api = Mock(spec=cluster.Cluster)
        api.provision.side_effect = RuntimeError("private details")
        with self.assertRaises(RuntimeError):
            run.run(api, 20, 5, False)
        raw = run.OUTPUT.read_text()
        self.assertNotIn("private", raw)
        self.assertEqual(json.loads(raw)["status"], "failed")

    def test_correct_answer_without_read_is_not_enough(self):
        reply = (200, {}, json.dumps({"counts": [1, 3, 2, 1, 4]}).encode())
        with (
            patch.object(run, "post", return_value=reply),
            self.assertRaisesRegex(RuntimeError, "did not read"),
        ):
            run.ask(12345, "count", None)

    def test_relay_sends_authorization_only_to_gemini(self):
        for token in (None, "test-only"):
            payload = {
                "model": "google/" + run.model(),
                "messages": [
                    {"role": "tool", "name": "view_file", "content": "Rae,Fri"}
                ],
            }
            replies = [(202, {"X-Next": "a" * 32}, json.dumps(payload).encode())]
            if token:
                headers = Message()
                headers["Content-Type"] = "text/event-stream"
                replies.append((200, headers, b"stream"))
            replies.append((200, {}, json.dumps({"counts": run.COUNTS}).encode()))
            with (
                self.subTest(paid=bool(token)),
                patch.dict(os.environ, PROJECT_ID="example"),
                patch("offline.completion", return_value=b"stream") as scripted,
                patch.object(run, "post", side_effect=replies) as post,
            ):
                run.ask(12345, "count", token)
                self.assertEqual(scripted.called, token is None)
                for call in post.call_args_list:
                    connection, path, body, headers = call.args
                    if connection.host == "127.0.0.1":
                        self.assertNotIn("Authorization", headers)
                        self.assertEqual(connection.port, 12345)
                    else:
                        self.assertIsNotNone(token)
                        self.assertEqual(connection.host, "aiplatform.googleapis.com")
                        self.assertEqual(headers["Authorization"], "Bearer " + token)
                        self.assertIn("/projects/example/", path)
                        self.assertEqual(
                            json.loads(body)["max_completion_tokens"], 2048
                        )

    def test_unexpected_context_stops_before_writes(self):
        with patch.object(
            cluster.subprocess, "check_output", return_value="gke_other"
        ) as command:
            with self.assertRaisesRegex(ValueError, "FLEET_CONTEXT"):
                cluster.Cluster()
            command.assert_called_once()

    def test_cleanup_requires_matching_atespace_and_confirmation(self):
        for uid, answer in [("other", cluster.SPACE), ("original", "cancel")]:
            with (
                self.subTest(uid=uid),
                patch.object(cluster.subprocess, "check_output") as command,
            ):
                namespace = {"metadata": {"labels": {cluster.OWNER: "original"}}}
                spaces = {
                    "atespaces": [{"metadata": {"name": cluster.SPACE, "uid": uid}}]
                }
                command.side_effect = [
                    "kind-agent-fleet",
                    json.dumps(namespace),
                    json.dumps(spaces),
                ]
                with (
                    patch("builtins.input", return_value=answer),
                    self.assertRaises(RuntimeError),
                ):
                    cluster.Cluster().cleanup()
                self.assertEqual(command.call_count, 3)


if __name__ == "__main__":
    unittest.main()
