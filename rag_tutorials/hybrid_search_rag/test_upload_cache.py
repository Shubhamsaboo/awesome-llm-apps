"""Offline upload lifecycle tests shared by the two standalone hybrid demos."""

import ast
import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock


class State(dict):
    __getattr__ = dict.__getitem__
    __setattr__ = dict.__setitem__


def load_upload(path, state, index):
    tree = ast.parse(path.read_text())
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'process_uploaded_document')
    namespace = {'st': SimpleNamespace(session_state=state), 'Path': Path,
                 'hashlib': hashlib, 'tempfile': tempfile, 'process_document': index}
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(path), 'exec'), namespace)
    return namespace['process_uploaded_document']


class UploadCacheTests(unittest.TestCase):
    def targets(self):
        root = Path(__file__).resolve().parents[1]
        return [root/'hybrid_search_rag/main.py', root/'local_hybrid_search_rag/local_main.py']

    def upload(self, content=b'first document'):
        file = io.BytesIO(content)
        file.name = 'report.pdf'
        return file

    def test_chat_reruns_reuse_successful_uploads(self):
        for path in self.targets():
            with self.subTest(path=path):
                state = State(my_config=object())
                index = Mock(return_value=True)
                process = load_upload(path, state, index)
                for _ in range(4):
                    self.assertTrue(process(self.upload()))
                self.assertEqual(index.call_count, 1)
                self.assertFalse(Path(index.call_args.args[0]).exists())

    def test_new_content_and_new_configuration_are_indexed(self):
        for path in self.targets():
            with self.subTest(path=path):
                state = State(my_config=object())
                index = Mock(return_value=True)
                process = load_upload(path, state, index)
                self.assertTrue(process(self.upload()))
                self.assertTrue(process(self.upload(b'updated report')))
                state.my_config = object()
                self.assertTrue(process(self.upload(b'updated report')))
                self.assertEqual(index.call_count, 3)

    def test_failed_ingestion_is_retryable_and_staging_file_is_complete(self):
        for path in self.targets():
            with self.subTest(path=path):
                state = State(my_config=object())
                paths = []
                def index(filename):
                    staged = Path(filename)
                    self.assertEqual(staged.read_bytes(), b'first document')
                    self.assertEqual(staged.name, 'report.pdf')
                    paths.append(staged)
                    return len(paths) > 1
                process = load_upload(path, state, index)
                self.assertFalse(process(self.upload()))
                self.assertEqual(state.processed_uploads, set())
                self.assertTrue(process(self.upload()))
                self.assertTrue(process(self.upload()))
                self.assertEqual(len(paths), 2)
                self.assertTrue(all(not p.exists() for p in paths))


if __name__ == '__main__':
    unittest.main()
