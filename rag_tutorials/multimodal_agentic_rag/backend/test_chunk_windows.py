"""Text ingestion must not embed a trailing window made entirely of overlap."""

import math
import os
import sys
import unittest
from types import ModuleType
from unittest.mock import Mock, patch

genai = ModuleType('google.genai')
genai.Client = object
genai.types = ModuleType('google.genai.types')
google = ModuleType('google')
google.genai = genai
with patch.dict(sys.modules, {'google':google, 'google.genai':genai, 'google.genai.types':genai.types}):
    from rag_store import CHUNK_OVERLAP, CHUNK_WORDS, MultimodalRagStore, _chunk_text


class ChunkWindowTests(unittest.TestCase):
    def test_windows_cover_every_word_without_a_redundant_tail(self):
        for count in (1,170,171,269,270,299,300,304,305,306,405,430):
            with self.subTest(count=count):
                words = [f'word{i}' for i in range(count)]
                chunks = _chunk_text(' '.join(words))
                expected = 1 + max(0, math.ceil((count-CHUNK_WORDS)/(CHUNK_WORDS-CHUNK_OVERLAP)))
                self.assertEqual(len(chunks), expected)
                rebuilt = chunks[0].split()
                for chunk in chunks[1:]:
                    rebuilt.extend(chunk.split()[CHUNK_OVERLAP:])
                self.assertEqual(rebuilt, words)

    def test_ingestion_embeds_only_windows_with_new_evidence(self):
        with patch.dict(os.environ, {'GOOGLE_API_KEY':''}):
            store = MultimodalRagStore(dimensions=2)
        store._embed_text = Mock(return_value=[1,0])
        source = store.add_text_source('report', ' '.join(f'word{i}' for i in range(300)))
        self.assertEqual(source.chunks, 2)
        self.assertEqual(len(store.chunks), 2)
        self.assertEqual(store._embed_text.call_count, 2)

    def test_empty_and_whitespace_text_remain_empty(self):
        self.assertEqual(_chunk_text(' \n\t '), [])


if __name__ == '__main__':
    unittest.main()
