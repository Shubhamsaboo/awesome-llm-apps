"""Exercise real demo event loops with deterministic SDK event fixtures."""

import importlib.util
import sys
import inspect
import unittest
from pathlib import Path
from types import SimpleNamespace, ModuleType
from unittest.mock import AsyncMock, MagicMock, patch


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
    service = SimpleNamespace(get_session=AsyncMock(return_value=object()),
                              create_session=AsyncMock(return_value=object()))
    async def stream(**kwargs):
        for value in events:
            yield value
    runner = SimpleNamespace(session_service=service,
                             run_async=(lambda **kwargs: iter(events)) if sync else stream)
    construct = lambda *args, **kwargs: SimpleNamespace(**kwargs)
    definitions = {
        'google': {}, 'google.adk': {},
        'google.adk.agents': {'LlmAgent': construct, 'SequentialAgent': construct},
        'google.adk.agents.callback_context': {'CallbackContext': object},
        'google.adk.runners': {'Runner': lambda **kwargs: runner, 'InMemoryRunner': lambda **kwargs: runner},
        'google.adk.sessions': {'InMemorySessionService': lambda **kwargs: service, 'DatabaseSessionService': lambda **kwargs: service},
        'google.adk.tools': {'google_search': object(), 'BaseTool': object, 'FunctionTool': construct},
        'google.adk.tools.agent_tool': {'AgentTool': construct},
        'google.adk.tools.tool_context': {'ToolContext': object},
        'google.genai': {'types': SimpleNamespace(Content=SimpleNamespace, Part=SimpleNamespace)},
        'dotenv': {'load_dotenv': lambda: None},
        'agent': {'llm_agent_with_callbacks': object(), 'runner': runner},
    }
    modules = {}
    for module_name, attributes in definitions.items():
        module = ModuleType(module_name)
        vars(module).update(attributes)
        modules[module_name] = module
    ui = MagicMock()
    ui.session_state = type('State', (dict,), {'__getattr__':dict.__getitem__, '__setattr__':dict.__setitem__})(messages=[])
    ui.chat_input.return_value = None
    ui.button.return_value = False
    ui.columns.return_value = [MagicMock(), MagicMock(), MagicMock()]
    modules['streamlit'] = ui
    spec = importlib.util.spec_from_file_location('adk_demo_fixture', path)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, modules):
        spec.loader.exec_module(module)
    function = getattr(module, name)
    args = ('user', 'hello') if len(inspect.signature(function).parameters) == 2 else ('hello',)
    return function(*args)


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
