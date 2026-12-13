"""Audio synthesis remains single-use, browser-ready, and resource scoped."""

import importlib.util
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace, ModuleType
from unittest.mock import AsyncMock, Mock, patch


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
    names = ('streamlit', 'dotenv', 'qdrant_client', 'qdrant_client.http',
             'qdrant_client.http.models', 'langchain_text_splitters',
             'langchain_community', 'langchain_community.document_loaders',
             'fastembed', 'openai', 'agents')
    modules = {name: ModuleType(name) for name in names}
    attributes = {
        'dotenv': {'load_dotenv': lambda: None},
        'qdrant_client': {'QdrantClient': object},
        'qdrant_client.http': {'models': modules['qdrant_client.http.models']},
        'qdrant_client.http.models': {'Distance': object, 'VectorParams': object},
        'langchain_text_splitters': {'RecursiveCharacterTextSplitter': object},
        'langchain_community.document_loaders': {'PyPDFLoader': object},
        'fastembed': {'TextEmbedding': object},
        'openai': {'AsyncOpenAI': Mock(return_value=client)},
        'agents': {'Agent': object, 'Runner': SimpleNamespace(run=AsyncMock(side_effect=[
            SimpleNamespace(final_output='answer'), SimpleNamespace(final_output='speak clearly')]))},
    }
    for name, values in attributes.items():
        vars(modules[name]).update(values)
    state = SimpleNamespace(processor_agent=object(), tts_agent=object())
    vars(modules['streamlit']).update(session_state=state, info=Mock(), write=Mock(), success=Mock(), error=Mock())
    spec = importlib.util.spec_from_file_location('voice_rag_fixture', path)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, modules):
        spec.loader.exec_module(module)
    return module.process_query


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
