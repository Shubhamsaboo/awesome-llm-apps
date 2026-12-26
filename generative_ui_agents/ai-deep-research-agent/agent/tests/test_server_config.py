"""Server defaults of main.py: which websites may call it and where it listens."""
import importlib.util
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

SERVER_ENV = ("ALLOWED_ORIGINS", "SERVER_HOST", "SERVER_PORT", "SERVER_RELOAD")


def load_main(**env):
    """Import main.py with the agent, its libraries and the .env file replaced by fakes."""
    names = ("agent", "ag_ui_langgraph", "copilotkit", "copilotkit.langgraph", "dotenv")
    fakes = {name: MagicMock() for name in names}
    fakes["copilotkit.langgraph"].copilotkit_customize_config.return_value = {}
    clean = {key: value for key, value in os.environ.items() if key not in SERVER_ENV}
    spec = importlib.util.spec_from_file_location(
        "research_server_main", Path(__file__).parents[1] / "main.py"
    )
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, fakes), patch.dict(os.environ, {**clean, **env}, clear=True):
        spec.loader.exec_module(module)
        with patch("uvicorn.run") as run:
            module.main()
    return module, run.call_args.kwargs


class ServerConfigTests(unittest.TestCase):
    def test_other_websites_cannot_call_the_agent_from_a_browser(self):
        module, _ = load_main()
        client = TestClient(module.app)
        cases = [("http://localhost:3000", "http://localhost:3000"), ("https://evil.example", None)]
        for origin, allowed in cases:
            response = client.get("/health", headers={"Origin": origin})
            self.assertEqual(response.headers.get("access-control-allow-origin"), allowed, origin)
            self.assertNotIn("access-control-allow-credentials", response.headers)

    def test_server_stays_on_this_machine_and_does_not_reload_by_default(self):
        _, started = load_main()
        self.assertEqual(started["host"], "127.0.0.1")
        self.assertFalse(started["reload"])

    def test_host_and_reload_follow_the_environment(self):
        _, started = load_main(SERVER_HOST="0.0.0.0", SERVER_RELOAD="true")
        self.assertEqual(started["host"], "0.0.0.0")
        self.assertTrue(started["reload"])


if __name__ == "__main__":
    unittest.main()
