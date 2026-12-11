"""Exercise real demo event loops with deterministic SDK event fixtures."""

import ast
import inspect
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock


ROOT = Path(__file__).resolve().parent
TARGETS = [
    ('5_memory_agent/5_1_in_memory_conversation_agent/agent.py', 'chat'),
    ('5_memory_agent/5_2_persistent_conversation_agent/agent.py', 'chat'),
    ('6_callbacks/6_1_agent_lifecycle_callbacks/agent.py', 'run_agent'),
    ('6_callbacks/6_1_agent_lifecycle_callbacks/app.py', 'get_response'),
    ('6_callbacks/6_2_llm_interaction_callbacks/agent.py', 'run_agent'),
    ('6_callbacks/6_3_tool_execution_callbacks/agent.py', 'run_agent'),
    ('9_multi_agent_patterns/9_1_sequential_agent/agent.py', 'analyze_business_intelligence'),
]


def event(parts):
    return SimpleNamespace(is_final_response=lambda: True,
                           content=SimpleNamespace(parts=parts))


def load_loop(path, name, events, sync=False):
    tree = ast.parse(path.read_text())
    node = next(n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == name)
    service = SimpleNamespace(get_session=AsyncMock(return_value=object()),
                              create_session=AsyncMock(return_value=object()))
    async def stream(**kwargs):
        for value in events:
            yield value
    runner = SimpleNamespace(session_service=service,
                             run_async=(lambda **kwargs: iter(events)) if sync else stream)
    namespace = {'runner': runner, 'session_service': service, 'inspect': inspect,
                 'types': SimpleNamespace(Content=SimpleNamespace, Part=SimpleNamespace)}
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(path), 'exec'), namespace)
    args = ('user', 'hello') if len(node.args.args) == 2 else ('hello',)
    return namespace[name](*args)


class FinalTextTests(unittest.IsolatedAsyncioTestCase):
    async def test_complete_text_skips_nontext_and_thought_parts(self):
        parts = [SimpleNamespace(text=None), SimpleNamespace(text='internal', thought=True),
                 SimpleNamespace(text='Hello '), SimpleNamespace(text='world!')]
        for relative, name in TARGETS:
            with self.subTest(path=relative):
                self.assertEqual(await load_loop(ROOT/relative, name, [event(parts)]), 'Hello world!')

    async def test_empty_or_nontext_final_parts_return_empty_text(self):
        for relative, name in TARGETS:
            for parts in (None, [], [SimpleNamespace(text=None)]):
                with self.subTest(path=relative, parts=parts):
                    self.assertEqual(await load_loop(ROOT/relative, name, [event(parts)]), '')

    async def test_sequential_sync_stream_retains_last_complete_answer(self):
        relative, name = TARGETS[-1]
        events = [event([SimpleNamespace(text='research')]),
                  event([SimpleNamespace(text='Final '), SimpleNamespace(text='plan')])]
        self.assertEqual(await load_loop(ROOT/relative, name, events, sync=True), 'Final plan')


if __name__ == '__main__':
    unittest.main()
