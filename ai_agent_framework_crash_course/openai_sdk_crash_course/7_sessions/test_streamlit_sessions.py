"""Offline UI regressions using the SDK's real SQLiteSession storage."""

import asyncio
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from agents import Runner, SQLiteSession, TResponseInputItem
from streamlit.testing.v1 import AppTest


APP = Path(__file__).with_name("streamlit_sessions_app.py").resolve()


def assistant_message(*texts: str) -> TResponseInputItem:
    return {
        "id": "msg_demo", "type": "message", "role": "assistant", "status": "completed",
        "content": [{"type": "output_text", "text": text, "annotations": []} for text in texts],
    }


class SessionLifecycleTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        previous_directory = Path.cwd()
        os.chdir(directory.name)
        self.addCleanup(os.chdir, previous_directory)
        self.apps = []
        self.addCleanup(self.close_sessions)
        environment = patch.dict(os.environ, {"OPENAI_AGENTS_DISABLE_TRACING": "1"})
        environment.start()
        self.addCleanup(environment.stop)
        dotenv = patch("dotenv.load_dotenv", return_value=False)
        dotenv.start()
        self.addCleanup(dotenv.stop)

        async def run(agent, user_input, *, session):
            await session.add_items([
                {"role": "user", "content": user_input},
                {"role": "assistant", "content": "Saved your message."},
            ])
            return SimpleNamespace(final_output="Saved your message.")

        runner = patch.object(Runner, "run", side_effect=run)
        runner.start()
        self.addCleanup(runner.stop)

    def close_sessions(self):
        for app in self.apps:
            for session in app.session_state.session_manager.sessions.values():
                session.close()

    def app(self):
        app = AppTest.from_file(str(APP)).run()
        self.apps.append(app)
        self.assertEqual(len(app.exception), 0)
        return app

    def send(self, app, kind, text):
        app.text_input(key=f"{kind}_input").input(text)
        app.button(key=f"FormSubmitter:{kind}_form-Send Message").click().run()
        self.assertEqual(len(app.exception), 0)

    def items(self, app, session_id):
        return asyncio.run(
            app.session_state.session_manager.get_session_items(session_id)
        )

    def test_in_memory_conversation_is_not_reopened_in_a_new_session(self):
        first = self.app()
        self.send(first, "in_memory", "Only in the first session")
        second = self.app()
        self.send(second, "in_memory", "Only in the second session")
        contents = [item["content"] for item in self.items(second, "in_memory_demo")]
        self.assertNotIn("Only in the first session", contents)
        self.assertIn("Only in the second session", contents)
        self.assertFalse(Path("demo_sessions.db").exists())

    def test_persistent_history_can_be_read_before_sending_another_message(self):
        first = self.app()
        self.send(first, "persistent", "Keep this persistent message")
        second = self.app()
        second.button(key="show_persistent").click().run()
        self.assertEqual(len(second.exception), 0)
        self.assertTrue(any(
            "Keep this persistent message" in element.value
            for element in second.markdown
        ))

    def test_custom_items_are_saved_before_the_first_model_message(self):
        app = self.app()
        app.selectbox[0].select("Memory Operations").run()
        app.text_area[0].input("My favorite color is blue")
        app.text_area[1].input("I will remember blue")
        app.button(key="FormSubmitter:add_items_form-➕ Add Items").click().run()
        self.assertEqual(len(app.exception), 0)
        self.assertEqual(self.items(app, "memory_operations_demo"), [
            {"role": "user", "content": "My favorite color is blue"},
            {"role": "assistant", "content": "I will remember blue"},
        ])
        next(button for button in app.button if button.label == "↶ Undo Last Response").click().run()
        self.assertEqual(len(self.items(app, "memory_operations_demo")), 1)

    def test_multi_session_history_reopens_the_correct_database(self):
        cases = [
            ("user_alice", "multi_user.db", "📋 Alice's History"),
            ("user_bob", "multi_user.db", "📋 Bob's History"),
            ("customer_handoff", "shared.db", "📋 Show Shared Conversation"),
        ]
        for session_id, database, _ in cases:
            session = SQLiteSession(session_id, database)
            asyncio.run(session.add_items([
                {"role": "user", "content": f"Stored for {session_id}"},
            ]))
            session.close()

        app = self.app()
        app.selectbox[0].select("Multi Sessions").run()
        for session_id, _, label in cases:
            with self.subTest(session_id=session_id):
                next(button for button in app.button if button.label == label).click().run()
                self.assertEqual(len(app.exception), 0)
                self.assertTrue(any(
                    f"Stored for {session_id}" in element.value
                    for element in app.markdown
                ))

    def test_shared_history_displays_message_parts_without_rewriting_them(self):
        items: list[TResponseInputItem] = [
            {"role": "user", "content": [{"type": "input_text", "text": "When is the workshop?"}]},
            assistant_message("It starts at ten.", "Doors open at nine."),
        ]
        session = SQLiteSession("customer_handoff", "shared.db")
        asyncio.run(session.add_items(items))
        session.close()

        app = self.app()
        app.selectbox[0].select("Multi Sessions").run()
        next(b for b in app.button if b.label == "📋 Show Shared Conversation").click().run()
        self.assertEqual(len(app.exception), 0)
        history = "\n".join(row.value for row in app.markdown)
        self.assertIn("When is the workshop?", history)
        self.assertIn("It starts at ten.\nDoors open at nine.", history)
        self.assertNotIn("input_text", history)
        self.assertNotIn("output_text", history)
        self.assertEqual(self.items(app, "customer_handoff"), items)

    def test_memory_preview_and_undo_handle_mixed_session_items(self):
        app = self.app()
        app.selectbox[0].select("Memory Operations").run()
        session = app.session_state.session_manager.get_session("memory_operations_demo")
        text = "Workshop: " + "x" * 95
        event = {"type": "reasoning", "id": "rs_demo", "summary": []}
        asyncio.run(session.add_items([event, assistant_message(text)]))

        next(b for b in app.button if b.label == "🔍 Get All Items").click().run()
        self.assertEqual(len(app.exception), 0)
        history = "\n".join(row.value for row in app.markdown)
        self.assertIn("reasoning", history)
        self.assertNotIn("rs_demo", history)
        self.assertIn(text[:100] + "...", history)
        self.assertNotIn(text, history)

        next(b for b in app.button if b.label == "↶ Undo Last Response").click().run()
        self.assertEqual(len(app.exception), 0)
        self.assertEqual(app.success[0].value, f"Removed: assistant - {text[:50]}...")
        self.assertEqual(self.items(app, "memory_operations_demo"), [event])

    def test_in_memory_history_survives_widget_reruns_in_the_same_session(self):
        app = self.app()
        self.send(app, "in_memory", "First turn")
        self.send(app, "in_memory", "Second turn")
        self.assertEqual(
            [item["content"] for item in self.items(app, "in_memory_demo") if item["role"] == "user"],
            ["First turn", "Second turn"],
        )


if __name__ == "__main__":
    unittest.main()
