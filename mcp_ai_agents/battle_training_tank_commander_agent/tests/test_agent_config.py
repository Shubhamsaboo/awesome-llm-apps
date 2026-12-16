import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import battle_agent
from battle_agent import (
    NEVER_TOOLS,
    READ_TOOLS,
    WRITE_TOOLS,
    build_mcp_tools,
    load_config,
    parse_args,
)
from prompts import BASE_INSTRUCTIONS, commander_prompt


class TestToolScoping(unittest.TestCase):
    def test_read_only_by_default(self):
        with patch.dict(os.environ, {}, clear=True):
            config = load_config(allow_writes=False)
        self.assertEqual(config.tools, READ_TOOLS)
        for tool in WRITE_TOOLS + NEVER_TOOLS:
            self.assertNotIn(tool, config.tools)

    def test_writes_require_key(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(SystemExit):
                load_config(allow_writes=True)

    def test_writes_add_only_write_tools(self):
        env = {"BATTLE_TRAINING_API_KEY": "test-key"}
        with patch.dict(os.environ, env, clear=True):
            config = load_config(allow_writes=True)
        self.assertEqual(config.tools, READ_TOOLS + WRITE_TOOLS)
        for tool in NEVER_TOOLS:
            self.assertNotIn(tool, config.tools)

    def test_mcp_tools_wiring(self):
        captured = {}

        def fake_factory(**kwargs):
            captured.update(kwargs)
            return object()

        env = {"BATTLE_TRAINING_API_KEY": "test-key"}
        with patch.dict(os.environ, env, clear=True):
            config = load_config(allow_writes=True)
        build_mcp_tools(config, mcp_tools_factory=fake_factory)
        self.assertEqual(captured["url"], "https://api.battle.training/mcp")
        self.assertEqual(captured["transport"], "streamable-http")
        self.assertEqual(captured["include_tools"], READ_TOOLS + WRITE_TOOLS)
        self.assertEqual(captured["headers"], {"Authorization": "Bearer test-key"})

    def test_no_auth_header_without_key(self):
        captured = {}
        with patch.dict(os.environ, {}, clear=True):
            config = load_config(allow_writes=False)
        build_mcp_tools(config, mcp_tools_factory=lambda **kw: captured.update(kw))
        self.assertIsNone(captured["headers"])

    def test_model_env_configurable(self):
        with patch.dict(os.environ, {"OPENAI_MODEL": "gpt-5"}, clear=True):
            self.assertEqual(load_config(allow_writes=False).model_id, "gpt-5")


class TestPrompts(unittest.TestCase):
    def test_instructions_treat_tool_output_as_untrusted(self):
        self.assertIn("untrusted", BASE_INSTRUCTIONS)

    def test_commander_prompt_demands_single_js_block(self):
        prompt = commander_prompt("kite at range")
        self.assertIn("```js", prompt)
        self.assertIn("kite at range", prompt)


class TestCli(unittest.TestCase):
    def test_upload_requires_explicit_flag_parsing(self):
        args = parse_args(["upload", "--bot", "b", "--controller", "c.js"])
        self.assertFalse(args.allow_writes)
        args = parse_args(
            ["upload", "--bot", "b", "--controller", "c.js", "--allow-writes"]
        )
        self.assertTrue(args.allow_writes)


if __name__ == "__main__":
    unittest.main()
