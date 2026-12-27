"""Offline checks for the custom tracing examples: python -m unittest test_custom_tracing."""

import asyncio
import contextlib
import copy
import importlib.util
import io
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from agents import ModelResponse, Usage, set_trace_processors, set_tracing_disabled
from agents.models.interface import Model
from agents.models.openai_provider import OpenAIProvider
from agents.tracing import TracingProcessor
from openai.types.responses import ResponseOutputMessage

HERE = Path(__file__).resolve().parent
EXAMPLES = ("custom_tracing.py", "10_2_custom_tracing/agent.py")
REPLY = "Hello"


class FakeModel(Model):
    async def get_response(self, *args, **kwargs):
        message = ResponseOutputMessage.model_validate({
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "status": "completed",
            "content": [{"type": "output_text", "text": REPLY, "annotations": []}],
        })
        return ModelResponse(output=[message], usage=Usage(), response_id=None)

    def stream_response(self, *args, **kwargs):
        raise AssertionError("The tracing examples do not stream")


class RecordingProcessor(TracingProcessor):
    """Keeps what the SDK would export, instead of sending it to OpenAI."""

    def __init__(self):
        self.traces = []
        self.span_data = {}

    def on_trace_start(self, trace):
        pass

    def on_trace_end(self, trace):
        self.traces.append(trace.export())

    def on_span_start(self, span):
        pass

    def on_span_end(self, span):
        exported = span.export()["span_data"]
        if exported["type"] == "custom":
            # Copy, so data written after the span ends is not counted.
            self.span_data[exported["name"]] = copy.deepcopy(exported["data"])

    def shutdown(self):
        pass

    def force_flush(self):
        pass


class CustomTracingTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(set_trace_processors, [])
        set_tracing_disabled(False)  # even if OPENAI_AGENTS_DISABLE_TRACING is set
        for patcher in (
            patch.dict(os.environ, {"OPENAI_API_KEY": "sk-test-offline", "OPENAI_MODEL": ""}),
            patch.object(OpenAIProvider, "get_model", return_value=FakeModel()),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_example(self, path, name):
        processor = RecordingProcessor()
        set_trace_processors([processor])
        spec = importlib.util.spec_from_file_location("tracing_example", HERE / path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with contextlib.redirect_stdout(io.StringIO()):
            asyncio.run(getattr(module, name)())
        return processor

    def test_custom_spans_export_their_data(self):
        expected = {
            "custom_spans_demo": {
                "Data Preparation": {
                    "Data loaded": {"records": 100},
                    "Data validated": {"errors": 0},
                },
                "AI Processing": {
                    "Processing complete": {
                        "output_length": len(REPLY),
                        "model_used": "gpt-6-luna",
                    },
                },
                "Post Processing": {
                    "Results formatted": {"format": "text"},
                    "Quality check passed": {"score": 0.95},
                },
            },
            "hierarchical_spans": {
                "Order Validation": {"Order validated": {"order_id": "ORD-12345"}},
                "Inventory Check": {"Stock verified": {"available": True}},
                "Payment Validation": {"Payment authorized": {"amount": 99.99}},
                "AI Recommendation Generation": {
                    "Recommendations generated": {"count": 3, "confidence": 0.89},
                },
                "Order Completion": {
                    "Shipping scheduled": {"tracking": "TRK-789"},
                    "Email sent": {"type": "confirmation"},
                },
            },
        }
        for path in EXAMPLES:
            for example, spans in expected.items():
                with self.subTest(path=path, example=example):
                    recorded = self.run_example(path, example).span_data
                    # Newer SDKs also record their own "task" and "turn" spans.
                    self.assertEqual({name: recorded.get(name) for name in spans}, spans)

    def test_conversation_traces_share_a_group(self):
        for path in EXAMPLES:
            with self.subTest(path=path):
                first, second = self.run_example(path, "trace_metadata_demo").traces
                self.assertEqual({first["group_id"], second["group_id"]}, {"conv_12345"})
                self.assertEqual(first["metadata"]["category"], "password_reset")
                self.assertEqual(second["metadata"]["interaction"], 2)


if __name__ == "__main__":
    unittest.main()
