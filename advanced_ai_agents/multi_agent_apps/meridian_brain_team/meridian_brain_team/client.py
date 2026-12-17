"""OpenAI-compatible chat client (stdlib only)."""
import json, os, urllib.request

class ChatClient:
    def __init__(self, base_url=None, api_key=None, model=None, timeout=60):
        self.base_url = (base_url or os.environ.get("MERIDIAN_BASE_URL", "https://api.malibu.tech/v1")).rstrip("/")
        self.api_key = api_key or os.environ.get("MERIDIAN_API_KEY", "")
        self.model = model or os.environ.get("MERIDIAN_MODEL", "zai-org/glm-5.3-flash-uncensored")
        self.timeout = timeout

    def complete(self, system, user, model=None):
        body = json.dumps({"model": model or self.model, "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user}]}).encode()
        req = urllib.request.Request(self.base_url + "/chat/completions", data=body,
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {self.api_key}"})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            return json.load(r)["choices"][0]["message"]["content"]

class OfflineClient:
    """Deterministic stub so the loop runs with no key (tests/demo)."""
    def complete(self, system, user, model=None):
        seat = system.split(":", 1)[0]
        return f"[{seat}] offline stub output for: {user[:80]}"
