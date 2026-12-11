"""Offline chunk-window contracts, without loading model or search clients."""

import ast
import unittest
from pathlib import Path
from typing import List


path = Path(__file__).with_name('tools.py')
node = next(n for n in ast.parse(path.read_text()).body
            if isinstance(n, ast.FunctionDef) and n.name == 'chunk_text')
namespace = {'List': List}
exec(compile(ast.Module(body=[node], type_ignores=[]), str(path), 'exec'), namespace)
chunk_text = namespace['chunk_text']


class ChunkParameterTests(unittest.TestCase):
    def test_nonprogressing_windows_are_rejected(self):
        for size, overlap in [(0,0), (-1,0), (3,3), (3,4)]:
            with self.subTest(size=size, overlap=overlap), self.assertRaises(ValueError):
                chunk_text('one two three four five', size, overlap)

    def test_negative_overlap_cannot_silently_skip_words(self):
        with self.assertRaises(ValueError):
            chunk_text('one two three four five', 2, -1)

    def test_valid_windows_preserve_the_entire_document(self):
        words = [f'word{i}' for i in range(17)]
        for size, overlap in [(1,0), (4,0), (4,3), (5,2), (20,0)]:
            with self.subTest(size=size, overlap=overlap):
                chunks = chunk_text(' '.join(words), size, overlap)
                self.assertTrue(all(0 < len(c.split()) <= size for c in chunks))
                rebuilt = chunks[0].split()
                for chunk in chunks[1:]:
                    rebuilt.extend(chunk.split()[overlap:])
                self.assertEqual(rebuilt, words)

    def test_empty_text_and_default_window_remain_supported(self):
        self.assertEqual(chunk_text(''), [])
        self.assertEqual(chunk_text('short document'), ['short document'])


if __name__ == '__main__':
    unittest.main()
