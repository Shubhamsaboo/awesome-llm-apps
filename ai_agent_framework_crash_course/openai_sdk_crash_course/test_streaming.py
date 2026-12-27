"""Offline checks for the streaming examples: python -m unittest test_streaming."""

import asyncio
import contextlib
import importlib.util
import io
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from agents import function_tool
from agents.models.interface import Model
from agents.models.openai_provider import OpenAIProvider
from openai.types.responses import (
    Response,
    ResponseCompletedEvent,
    ResponseCreatedEvent,
    ResponseTextDeltaEvent,
)
from streamlit.testing.v1 import AppTest

HERE = Path(__file__).resolve().parent
CHUNKS = ["Streaming ", "sends ", "text ", "as ", "it ", "arrives."]
TEXT = "".join(CHUNKS)
RESPONSE = Response.model_validate({
    "id": "resp_1",
    "object": "response",
    "created_at": 0,
    "model": "fake",
    "parallel_tool_calls": False,
    "tool_choice": "auto",
    "tools": [],
    "output": [{
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "status": "completed",
        "content": [{"type": "output_text", "text": TEXT, "annotations": []}],
    }],
})


class FakeModel(Model):
    """Streams CHUNKS as Responses API events, so the real Runner drives the examples."""

    async def get_response(self, *args, **kwargs):
        raise AssertionError("The streaming examples should not make a blocking call")

    async def stream_response(self, *args, **kwargs):
        yield ResponseCreatedEvent(type="response.created", response=RESPONSE, sequence_number=0)
        for number, chunk in enumerate(CHUNKS, start=1):
            yield ResponseTextDeltaEvent(
                type="response.output_text.delta",
                delta=chunk,
                item_id="msg_1",
                output_index=0,
                content_index=0,
                logprobs=[],
                sequence_number=number,
            )
        yield ResponseCompletedEvent(
            type="response.completed", response=RESPONSE, sequence_number=len(CHUNKS) + 1
        )


class ToolCallingModel(FakeModel):
    """Calls the `ping` tool on the first turn, then streams CHUNKS."""

    called = False

    async def stream_response(self, *args, **kwargs):
        if self.called:
            async for event in super().stream_response():
                yield event
            return
        self.called = True
        call = {"type": "function_call", "call_id": "call_1", "name": "ping", "arguments": "{}"}
        yield ResponseCompletedEvent(
            type="response.completed",
            response=Response.model_validate({**RESPONSE.model_dump(), "output": [call]}),
            sequence_number=0,
        )


def load(relative_path):
    """Import a tutorial file by path (its folder name is not a valid module name)."""
    spec = importlib.util.spec_from_file_location("streaming_example", HERE / relative_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class StreamingTests(unittest.TestCase):
    def setUp(self):
        for patcher in (
            patch.dict(os.environ, {
                "OPENAI_API_KEY": "sk-test-offline",
                "OPENAI_AGENTS_DISABLE_TRACING": "1",
            }),
            patch("dotenv.load_dotenv", return_value=False),
            patch.object(OpenAIProvider, "get_model", return_value=FakeModel()),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_example(self, module, name):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = asyncio.run(getattr(module, name)())
        return result, output.getvalue()

    def test_personal_assistant_example(self):
        module = load("1_starter_agent/1_personal_assistant_agent/agent.py")
        self.assertEqual(self.run_example(module, "streaming_example")[0], TEXT)

    def test_execution_methods_example(self):
        module = load("4_running_agents/4_1_execution_methods/agent.py")
        result, output = self.run_example(module, "streaming_execution_example")
        self.assertEqual(result, TEXT)
        self.assertIn(TEXT, output)

    def test_streaming_events_examples(self):
        module = load("4_running_agents/4_4_streaming_events/agent.py")
        for name in (
            "basic_streaming_example",
            "advanced_streaming_example",
            "streaming_with_error_handling",
        ):
            with self.subTest(name):
                result, output = self.run_example(module, name)
                self.assertEqual(result, TEXT)
                self.assertIn(TEXT, output)

        with self.subTest("lifecycle events"):
            _, output = self.run_example(module, "basic_streaming_example")
            self.assertIn("[EVENT] Response started", output)
            self.assertIn("[EVENT] Response completed", output)

        with self.subTest("custom_streaming_processing"):
            analytics, _ = self.run_example(module, "custom_streaming_processing")
            self.assertEqual(analytics["chunk_sizes"], [len(chunk) for chunk in CHUNKS])
            self.assertEqual(analytics["total_words"], len(TEXT.split()))

        with self.subTest("custom_streaming_processing empty stream"):
            with patch(f"{__name__}.CHUNKS", []):
                analytics, output = self.run_example(module, "custom_streaming_processing")
            self.assertEqual(analytics["chunk_sizes"], [])
            self.assertEqual(analytics["total_words"], 0)
            self.assertIn("Average chunk size: 0.0 chars", output)

    def test_tool_call_events(self):
        module = load("4_running_agents/4_4_streaming_events/agent.py")
        module.root_agent.tools = [function_tool(lambda: "pong", name_override="ping")]
        module.root_agent.model = ToolCallingModel()
        result, output = self.run_example(module, "advanced_streaming_example")
        self.assertEqual(result, TEXT)
        self.assertIn("[EVENT] Tool call started", output)
        self.assertIn("[EVENT] Tool call completed", output)

    def test_starter_app(self):
        app = AppTest.from_file(str(HERE / "1_starter_agent/app.py")).run()
        app.sidebar.selectbox[0].set_value("Streaming").run()
        app.chat_input[0].set_value("Hello").run()
        self.assertEqual(
            app.session_state["messages"][-1], {"role": "assistant", "content": TEXT}
        )

    def test_agent_runner_app(self):
        for demo, button in (
            ("Execution Methods", "Run Streaming"),
            ("Streaming Events", "Start Streaming"),
            ("Streaming Events", "Stream with Analytics"),
        ):
            with self.subTest(button):
                app = AppTest.from_file(str(HERE / "4_running_agents/agent_runner.py")).run()
                app.sidebar.selectbox[0].set_value(demo).run()
                next(b for b in app.button if b.label == button).click().run()
                self.assertEqual([error.value for error in app.error], [])
                self.assertIn(f"**Response:**\n{TEXT}", [m.value for m in app.markdown])


if __name__ == "__main__":
    unittest.main()
