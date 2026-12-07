"""Offline tests: the model and the kosa8 API are mocked, no keys needed.

    python3 -m unittest discover -s tests
"""
import io
import json
import os
import sys
import unittest
import urllib.error

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import agent  # noqa: E402
from sandbox import Sandbox, SandboxError  # noqa: E402


class FakeSandbox:
    id = "sbx_test"

    def __init__(self, results):
        self.results, self.ran = list(results), []

    def run_python(self, code):
        self.ran.append(code)
        return self.results.pop(0)


class FakeLLM:
    def __init__(self, replies):
        self.replies, self.seen = list(replies), []

    def __call__(self, messages):
        self.seen.append(list(messages))
        return self.replies.pop(0)


class AgentTests(unittest.TestCase):
    def test_extract_code_from_fence_and_plain(self):
        self.assertEqual(agent.extract_code("hi\n```python\nprint(1)\n```\nbye"), "print(1)")
        self.assertEqual(agent.extract_code("print(2)"), "print(2)")

    def test_answer_on_first_success(self):
        sbx = FakeSandbox([(0, "work\n42\n", "")])
        answer, code = agent.solve("q", FakeLLM(["```python\nprint(42)\n```"]), sbx, log=lambda *_: None)
        self.assertEqual((answer, code), ("42", "print(42)"))

    def test_error_is_fed_back_then_retried(self):
        llm = FakeLLM(["```python\n1/0\n```", "```python\nprint(7)\n```"])
        sbx = FakeSandbox([(1, "", "ZeroDivisionError: division by zero"), (0, "7\n", "")])
        answer, _ = agent.solve("q", llm, sbx, log=lambda *_: None)
        self.assertEqual(answer, "7")
        self.assertIn("ZeroDivisionError", llm.seen[1][-1]["content"])

    def test_gives_up_after_max_attempts(self):
        sbx = FakeSandbox([(1, "", "boom")] * 2)
        with self.assertRaises(RuntimeError):
            agent.solve("q", FakeLLM(["x", "y"]), sbx, max_attempts=2, log=lambda *_: None)


class FakeResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class SandboxTests(unittest.TestCase):
    def test_create_exec_delete(self):
        calls = []

        def opener(req, timeout):
            calls.append((req.get_method(), req.full_url, json.loads(req.data) if req.data else None))
            if req.get_method() == "POST" and req.full_url.endswith("/v1/sandboxes"):
                return FakeResp(json.dumps({"sandbox": {"id": "sbx_1"}}).encode())
            if req.full_url.endswith("/exec"):
                return FakeResp(json.dumps({"exit": 0, "stdout": "6\n", "stderr": ""}).encode())
            return FakeResp(b"{}")

        with Sandbox(api_key="k", base_url="https://api.example", opener=opener) as s:
            self.assertEqual(s.run_python("print(6)"), (0, "6\n", ""))
        self.assertEqual([c[0] for c in calls], ["POST", "POST", "DELETE"])
        self.assertEqual(calls[0][2]["ttl_s"], 900)
        self.assertEqual(calls[0][2]["on_timeout"], "delete")
        self.assertEqual(calls[1][2]["cmd"], ["python3", "-c", "print(6)"])
        self.assertTrue(calls[2][1].endswith("/v1/sandboxes/sbx_1"))

    def test_http_error_is_readable(self):
        def opener(req, timeout):
            raise urllib.error.HTTPError(req.full_url, 402, "Payment Required", {}, io.BytesIO(b'{"error":"plan_required"}'))
        with self.assertRaises(SandboxError) as e:
            Sandbox(api_key="k", opener=opener).__enter__()
        self.assertIn("402", str(e.exception))

    def test_timeout_becomes_a_failed_run(self):
        def opener(req, timeout):
            raise urllib.error.HTTPError(req.full_url, 504, "Timeout", {}, io.BytesIO(b'{"error":"exec_timeout"}'))
        s = Sandbox(api_key="k", opener=opener)
        s.id = "sbx_1"
        self.assertEqual(s.run_python("while True: pass", timeout_s=5)[0], 124)

    def test_missing_key(self):
        old = os.environ.pop("KOSA8_API_KEY", None)
        try:
            with self.assertRaises(SandboxError):
                Sandbox()
        finally:
            if old is not None:
                os.environ["KOSA8_API_KEY"] = old


if __name__ == "__main__":
    unittest.main()
