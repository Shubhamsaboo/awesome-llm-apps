"""Import the real app with the locked packages. No network, keys or database needed."""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

# A separate process keeps the real agents and logging setup out of the offline tests.
SCRIPT = """
import json
from fastapi.testclient import TestClient
from main import app

client = TestClient(app)  # Not entered, so the database pool is never opened.
statuses = [client.get("/api/health").status_code]
for headers in ({}, {"X-Plan-Key": "wrong"}, {"X-Plan-Key": "fixture"}):
    statuses.append(client.post("/api/plan/trigger", json={}, headers=headers).status_code)
print(json.dumps(statuses))
"""


class AppStartupTests(unittest.TestCase):
    def test_locked_packages_start_the_app_and_the_trigger_needs_its_key(self):
        keys = ("EXA_API_KEY", "FIRECRAWL_API_KEY", "OPENROUTER_API_KEY", "OPENAI_API_KEY")
        env = dict(os.environ, **dict.fromkeys(keys, "offline"), BACKEND_API_SECRET="fixture",
                   DATABASE_URL="postgresql://offline:offline@127.0.0.1:1/offline")
        result = subprocess.run([sys.executable, "-c", SCRIPT], cwd=Path(__file__).parent,
                                env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr[-3000:])
        self.assertEqual(json.loads(result.stdout.splitlines()[-1]), [200, 403, 403, 422])


if __name__ == "__main__":
    unittest.main()
