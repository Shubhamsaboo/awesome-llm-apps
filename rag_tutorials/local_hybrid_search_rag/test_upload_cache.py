"""Offline upload lifecycle tests for Local Hybrid Search RAG."""

import importlib.util
import io
import unittest
from pathlib import Path
from unittest.mock import Mock


class State(dict):
    __getattr__ = dict.__getitem__
    __setattr__ = dict.__setitem__


def load_upload(state, index):
    spec = importlib.util.spec_from_file_location("upload_cache_fixture", Path(__file__).with_name("upload_cache.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return lambda uploaded: module.process_uploaded_document(uploaded, state.get("my_config"), state, index)


class UploadCacheTests(unittest.TestCase):
    def upload(self, content=b'first document'):
        file = io.BytesIO(content)
        file.name = 'report.pdf'
        return file

    def test_chat_reruns_reuse_successful_uploads(self):
        state = State(my_config=object())
        index = Mock(return_value=True)
        process = load_upload(state, index)
        for _ in range(4):
            self.assertTrue(process(self.upload()))
        self.assertEqual(index.call_count, 1)
        self.assertFalse(Path(index.call_args.args[0]).exists())

    def test_new_content_and_new_configuration_are_indexed(self):
        state = State(my_config=object())
        index = Mock(return_value=True)
        process = load_upload(state, index)
        self.assertTrue(process(self.upload()))
        self.assertTrue(process(self.upload(b'updated report')))
        state.my_config = object()
        self.assertTrue(process(self.upload(b'updated report')))
        self.assertEqual(index.call_count, 3)

    def test_failed_ingestion_is_retryable_and_staging_file_is_complete(self):
        state = State(my_config=object())
        paths = []
        def index(filename):
            staged = Path(filename)
            self.assertEqual(staged.read_bytes(), b'first document')
            self.assertEqual(staged.name, 'report.pdf')
            paths.append(staged)
            return len(paths) > 1
        process = load_upload(state, index)
        self.assertFalse(process(self.upload()))
        self.assertEqual(state.processed_uploads, set())
        self.assertTrue(process(self.upload()))
        self.assertTrue(process(self.upload()))
        self.assertEqual(len(paths), 2)
        self.assertTrue(all(not p.exists() for p in paths))


if __name__ == '__main__':
    unittest.main()
