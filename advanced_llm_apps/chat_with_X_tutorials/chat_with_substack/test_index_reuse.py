"""Offline Streamlit regressions for newsletter index lifetime."""

import os
from pathlib import Path
import sys
import tempfile
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from streamlit.testing.v1 import AppTest


APP = Path(__file__).with_name("chat_substack.py")
NEWSLETTER = "https://example.substack.com/p/first"


class IndexReuseTests(unittest.TestCase):
    def setUp(self):
        self.instances = []
        self.fail_next_load = False

        def from_config(config):
            bot = Mock()

            def add(*args, **kwargs):
                if self.fail_next_load:
                    self.fail_next_load = False
                    raise RuntimeError("Newsletter temporarily unavailable")

            bot.add.side_effect = add
            bot.query.return_value = "Newsletter answer"
            self.instances.append((config, bot))
            return bot

        module = ModuleType("embedchain")
        module.App = SimpleNamespace(from_config=from_config)
        modules = patch.dict(sys.modules, {"embedchain": module})
        modules.start()
        self.addCleanup(modules.stop)
        environment = patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        mkdtemp = tempfile.mkdtemp
        directories = patch.object(
            tempfile, "mkdtemp", side_effect=lambda: mkdtemp(dir=directory.name)
        )
        directories.start()
        self.addCleanup(directories.stop)

    def app(self):
        app = AppTest.from_file(str(APP)).run()
        app.text_input[0].input("first-key").run()
        app.text_input[1].input(NEWSLETTER).run()
        return app

    def test_questions_reuse_the_index_until_an_explicit_reload(self):
        app = self.app()
        app.text_input[2].input("Summarize this article").run()
        app.text_input[2].input("What is the conclusion?").run()
        self.assertEqual(len(app.exception), 0)
        self.assertEqual(sum(bot.add.call_count for _, bot in self.instances), 1)
        bot = self.instances[-1][1]
        self.assertEqual(bot.query.call_count, 2)
        app.button[0].click().run()
        self.assertEqual(len(app.exception), 0)
        self.assertEqual(sum(bot.add.call_count for _, bot in self.instances), 2)

    def test_a_different_newsletter_uses_a_separate_index(self):
        app = self.app()
        previous = self.instances[-1][1]
        app.text_input[1].input("https://other.substack.com/p/second").run()
        self.assertEqual(len(app.exception), 0)
        current = self.instances[-1][1]
        self.assertIsNot(current, previous)
        current.add.assert_called_once_with(
            "https://other.substack.com/p/second", data_type="substack"
        )

    def test_a_new_api_key_rebuilds_the_client_and_index(self):
        app = self.app()
        previous = self.instances[-1][1]
        app.text_input[0].input("replacement-key").run()
        self.assertEqual(len(app.exception), 0)
        config, current = self.instances[-1]
        self.assertIsNot(current, previous)
        self.assertEqual(config["llm"]["config"]["api_key"], "replacement-key")
        current.add.assert_called_once_with(NEWSLETTER, data_type="substack")

    def test_a_failed_load_is_retried(self):
        self.fail_next_load = True
        app = self.app()
        self.assertEqual(len(app.exception), 1)
        app.run()
        self.assertEqual(len(app.exception), 0)
        self.assertEqual(sum(bot.add.call_count for _, bot in self.instances), 2)


if __name__ == "__main__":
    unittest.main()
