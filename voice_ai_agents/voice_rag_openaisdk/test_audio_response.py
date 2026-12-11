"""Audio synthesis remains single-use, browser-ready, and resource scoped."""

import ast
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Dict
from unittest.mock import AsyncMock, Mock


class Client:
    def __init__(self, response=b'mp3 audio', error=None):
        self.create = AsyncMock(return_value=SimpleNamespace(content=response), side_effect=error)
        self.audio = SimpleNamespace(speech=SimpleNamespace(create=self.create))
        self.closed = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        self.closed = True


def load_query(client):
    path = Path(__file__).with_name('rag_voice.py')
    node = next(n for n in ast.parse(path.read_text()).body
                if isinstance(n, ast.AsyncFunctionDef) and n.name == 'process_query')
    state = SimpleNamespace(processor_agent=object(), tts_agent=object())
    namespace = {'Dict': Dict, 'QdrantClient': object, 'TextEmbedding': object,
        'st': SimpleNamespace(session_state=state, info=Mock(), write=Mock(), success=Mock(), error=Mock()),
        'Runner': SimpleNamespace(run=AsyncMock(side_effect=[SimpleNamespace(final_output='answer'), SimpleNamespace(final_output='speak clearly')])),
        'AsyncOpenAI': Mock(return_value=client)}
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(path), 'exec'), namespace)
    return namespace['process_query']


class AudioResponseTests(unittest.IsolatedAsyncioTestCase):
    async def query(self, client):
        class Vector(list):
            def tolist(self): return list(self)
        embeddings = SimpleNamespace(embed=lambda texts: [Vector([1,0])])
        database = SimpleNamespace(query_points=Mock(return_value=SimpleNamespace(points=[
            SimpleNamespace(payload={'content':'evidence','file_name':'guide.pdf'})])))
        return await load_query(client)('question', database, embeddings, 'docs', 'test-key', 'coral')

    async def test_one_synthesis_supplies_downloadable_browser_audio(self):
        client = Client()
        result = await self.query(client)
        self.assertEqual(result['status'], 'success')
        self.assertEqual(result['audio_bytes'], b'mp3 audio')
        self.assertNotIn('audio_path', result)
        client.create.assert_awaited_once()
        self.assertEqual(client.create.call_args.kwargs['response_format'], 'mp3')
        self.assertEqual(client.create.call_args.kwargs['input'], 'answer')
        self.assertTrue(client.closed)

    async def test_synthesis_errors_close_the_client(self):
        client = Client(error=RuntimeError('unavailable'))
        result = await self.query(client)
        self.assertEqual(result['status'], 'error')
        self.assertTrue(client.closed)

    async def test_empty_audio_is_not_reported_as_success(self):
        client = Client(response=b'')
        result = await self.query(client)
        self.assertEqual(result['status'], 'error')
        self.assertTrue(client.closed)


if __name__ == '__main__':
    unittest.main()
