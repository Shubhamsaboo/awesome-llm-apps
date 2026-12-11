"""Generated artifacts must retain their own contents within one clock tick."""

import ast
import logging
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4


def load_tools(directory, responses):
    path = Path(__file__).with_name('tools.py')
    tree = ast.parse(path.read_text())
    functions = [n for n in tree.body if isinstance(n, ast.AsyncFunctionDef)]
    generate = AsyncMock(side_effect=responses)
    client = SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content=generate)))
    namespace = {
        'Client': lambda: client, 'ToolContext': object,
        'types': SimpleNamespace(Part=SimpleNamespace(from_bytes=lambda **kw: kw),
                                 GenerateContentConfig=lambda **kw: kw),
        'datetime': SimpleNamespace(now=lambda: datetime(2026,12,11,12,0,0)),
        'uuid4': uuid4, 'OUTPUTS_DIR': Path(directory), 'logger': logging.getLogger(__name__),
    }
    exec(compile(ast.Module(body=functions, type_ignores=[]), str(path), 'exec'), namespace)
    return namespace


class ArtifactIdentityTests(unittest.IsolatedAsyncioTestCase):
    async def test_battle_cards_do_not_overwrite_an_earlier_card(self):
        contents = ['<html>first card</html>', '<html>second card</html>']
        with tempfile.TemporaryDirectory() as directory:
            tools = load_tools(directory, [SimpleNamespace(text=c) for c in contents])
            context = SimpleNamespace(save_artifact=AsyncMock(return_value=0))
            results = [await tools['generate_battle_card_html']('data', context) for _ in contents]
            self.assertTrue(all(r['status']=='success' for r in results))
            names = [r['artifact'] for r in results]
            self.assertEqual(len(set(names)), 2)
            self.assertEqual([(Path(directory)/name).read_text() for name in names], contents)
            self.assertEqual([c.kwargs['filename'] for c in context.save_artifact.call_args_list], names)

    async def test_comparison_images_keep_distinct_artifacts_and_files(self):
        contents = [b'first image', b'second image']
        responses = [SimpleNamespace(candidates=[SimpleNamespace(content=SimpleNamespace(parts=[
            SimpleNamespace(inline_data=SimpleNamespace(data=data, mime_type='image/png'))
        ]))]) for data in contents]
        with tempfile.TemporaryDirectory() as directory:
            tools = load_tools(directory, responses)
            context = SimpleNamespace(save_artifact=AsyncMock(return_value=0))
            results = [await tools['generate_comparison_chart']('theirs','ours','data',context) for _ in contents]
            self.assertTrue(all(r['status']=='success' for r in results))
            names = [r['artifact'] for r in results]
            self.assertEqual(len(set(names)), 2)
            self.assertEqual([(Path(directory)/name).read_bytes() for name in names], contents)


if __name__ == '__main__':
    unittest.main()
