"""A tiny client for a disposable kosa8 cloud sandbox (stdlib only).

The agent's code runs here, inside a microVM with its own kernel and disk,
not in the Python process that runs the agent.
"""
import json
import os
import urllib.error
import urllib.request


class SandboxError(RuntimeError):
    pass


class Sandbox:
    def __init__(self, api_key=None, base_url=None, template=None, ttl_s=900, opener=None):
        self.api_key = api_key or os.environ.get("KOSA8_API_KEY", "")
        if not self.api_key:
            raise SandboxError("KOSA8_API_KEY is not set (see .env.example)")
        self.base_url = (base_url or os.environ.get("KOSA8_API_URL", "https://api.kosa8.com")).rstrip("/")
        self.template = template or os.environ.get("KOSA8_TEMPLATE", "python")
        self.ttl_s = ttl_s  # with on_timeout "delete", kosa8 removes it after this even if we crash
        self._open = opener or urllib.request.urlopen
        self.id = None

    def _call(self, method, path, body=None, timeout=120):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base_url + path, data=data, method=method, headers={
            "Authorization": "Bearer " + self.api_key,
            "Content-Type": "application/json",
            "User-Agent": "awesome-llm-apps-sandboxed-code-agent",
        })
        try:
            with self._open(req, timeout=timeout) as r:
                raw = r.read()
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:500]
            raise SandboxError("kosa8 %s %s -> %s: %s" % (method, path, e.code, detail)) from None
        return json.loads(raw) if raw else {}

    def __enter__(self):
        j = self._call("POST", "/v1/sandboxes", {"template": self.template, "ttl_s": self.ttl_s, "on_timeout": "delete"})
        self.id = j["sandbox"]["id"]
        return self

    def run_python(self, code, timeout_s=60):
        """Run code with python3 in the sandbox. Returns (exit_code, stdout, stderr)."""
        try:
            j = self._call("POST", "/v1/sandboxes/%s/exec" % self.id,
                           {"cmd": ["python3", "-c", code], "timeout_s": timeout_s}, timeout=timeout_s + 30)
        except SandboxError as e:
            if "exec_timeout" in str(e):  # the script ran too long: tell the model, don't crash
                return 124, "", "timed out after %d s" % timeout_s
            raise
        return j.get("exit"), j.get("stdout", ""), j.get("stderr", "")

    def __exit__(self, *exc):
        if self.id:
            try:
                self._call("DELETE", "/v1/sandboxes/" + self.id)
            except SandboxError:
                pass  # ttl_s + on_timeout "delete" removes it anyway
        return False
