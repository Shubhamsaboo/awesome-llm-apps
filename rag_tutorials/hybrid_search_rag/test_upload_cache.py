"""Offline upload lifecycle tests shared by the two standalone hybrid demos."""

import importlib.util
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock


class State(dict):
    __getattr__ = dict.__getitem__
    __setattr__ = dict.__setitem__


def load_upload(path, state, index):
    spec = importlib.util.spec_from_file_location("upload_cache_fixture", path.with_name("upload_cache.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return lambda uploaded: module.process_uploaded_document(uploaded, state.get("my_config"), state, index)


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
