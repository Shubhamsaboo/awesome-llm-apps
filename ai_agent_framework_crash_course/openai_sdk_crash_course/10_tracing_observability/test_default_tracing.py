"""Offline checks for the default tracing examples: python -m unittest test_default_tracing."""

import asyncio
import contextlib
import importlib.util
import io
import os
import re
import unittest
from pathlib import Path
from unittest.mock import patch

from agents import ModelResponse, Usage, set_trace_processors, set_tracing_disabled
from agents.models.interface import Model
from agents.models.openai_provider import OpenAIProvider
from agents.tracing import TracingProcessor
from openai.types.responses import ResponseOutputMessage

HERE = Path(__file__).resolve().parent
EXAMPLES = ("default_tracing.py", "10_1_default_tracing/agent.py")


class FakeModel(Model):
    async def get_response(self, *args, **kwargs):
        message = ResponseOutputMessage.model_validate({
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "status": "completed",
            "content": [{"type": "output_text", "text": "Hello", "annotations": []}],
        })
        return ModelResponse(output=[message], usage=Usage(), response_id=None)

    def stream_response(self, *args, **kwargs):
        raise AssertionError("The tracing examples do not stream")


class RecordingProcessor(TracingProcessor):
    """Keeps the traces the SDK would export, instead of sending them to OpenAI."""

    def __init__(self):
        self.traces = []

    def on_trace_start(self, trace):
        self.traces.append(trace)

    def on_trace_end(self, trace):
        pass

    def on_span_start(self, span):
        pass

    def on_span_end(self, span):
        pass

    def shutdown(self):
        pass

    def force_flush(self):
        pass


class DefaultTracingTests(unittest.TestCase):
    def setUp(self):
        self.processor = RecordingProcessor()
        set_tracing_disabled(False)  # even if OPENAI_AGENTS_DISABLE_TRACING is set
        set_trace_processors([self.processor])
        self.addCleanup(set_trace_processors, [])
        for patcher in (
            patch.dict(os.environ, {"OPENAI_API_KEY": "sk-test-offline"}),
            patch.object(OpenAIProvider, "get_model", return_value=FakeModel()),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_printed_ids_are_the_exported_traces(self):
        for path in EXAMPLES:
            for name, trace_count in (
                ("basic_automatic_tracing", 1),
                ("multiple_separate_traces", 2),
                ("trace_structure_demo", 1),
                ("tracing_configuration", 1),  # the run with tracing disabled has no trace
            ):
                with self.subTest(path=path, example=name):
                    self.processor.traces.clear()
                    spec = importlib.util.spec_from_file_location("tracing_example", HERE / path)
                    module = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(module)
                    output = io.StringIO()
                    with contextlib.redirect_stdout(output):
                        asyncio.run(getattr(module, name)())

                    exported = [trace.trace_id for trace in self.processor.traces]
                    self.assertEqual(len(set(exported)), trace_count)
                    self.assertEqual(re.findall(r"trace_\w{32}", output.getvalue()), exported)
                    # Still the runner's own automatic trace, not a custom trace() block.
                    self.assertEqual(
                        {trace.name for trace in self.processor.traces}, {"Agent workflow"}
                    )


if __name__ == "__main__":
    unittest.main()
