"""Exercise all three entry points with real files and offline SDK/UI boundaries."""

import io
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch


HERE = Path(__file__).resolve().parent
AUTOMATIC_APPS = ("chat_pdf.py", "chat_pdf_llama3.py")
PDF_A = b"%PDF-1.4\nfirst document\n%%EOF\n"
PDF_B = b"%PDF-1.4\nreplacement document\n%%EOF\n"


class Session(dict):
    def __getattr__(self, name):
        return self[name]

    def __setattr__(self, name, value):
        self[name] = value


class PdfSessionTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.tempdir = patch.object(tempfile, "tempdir", self.directory.name)
        self.tempdir.start()
        self.addCleanup(self.tempdir.stop)
        directory_factory = tempfile.TemporaryDirectory

        def tracked_directory(*args, **kwargs):
            directory = directory_factory(*args, **kwargs)
            self.addCleanup(directory.cleanup)
            return directory

        directories = patch.object(tempfile, "TemporaryDirectory", side_effect=tracked_directory)
        directories.start()
        self.addCleanup(directories.stop)
        self.apps = []
        self.source_paths = []
        self.fail_next_add = False
        self.factory = MagicMock(side_effect=self.create_app)

    def create_app(self, *, config):
        app = SimpleNamespace(config=config, uploads=[], questions=[])

        def add(path, *, data_type):
            self.assertEqual(data_type, "pdf_file")
            source = Path(path)
            self.source_paths.append(source)
            app.uploads.append(source.read_bytes())
            if self.fail_next_add:
                self.fail_next_add = False
                raise RuntimeError("document loader failed")

        def chat(question):
            app.questions.append(question)
            self.assertTrue(Path(config["vectordb"]["config"]["dir"]).is_dir())
            return "answer to " + question

        app.add = add
        app.chat = chat
        self.apps.append(app)
        return app

    def run_app(self, filename, state, *, data=PDF_A, question="question", key="key-a", add=False):
        ui = MagicMock()
        ui.session_state = state
        upload = None if data is None else io.BytesIO(data)
        if upload is not None:
            upload.name = "document.pdf"
        ui.file_uploader.return_value = upload
        ui.text_input.side_effect = lambda label, **kwargs: key if label == "OpenAI API Key" else question
        ui.chat_input.return_value = question
        ui.button.side_effect = lambda label: add and label == "Add to Knowledge Base"
        modules = {
            "streamlit": ui,
            "embedchain": SimpleNamespace(App=SimpleNamespace(from_config=self.factory)),
            "streamlit_chat": SimpleNamespace(message=MagicMock()),
        }
        with patch.dict(sys.modules, modules), patch.object(sys, "path", [str(HERE), *sys.path]):
            runpy.run_path(str(HERE / filename), run_name="__main__")
        return ui

    def test_automatic_apps_reuse_one_index_for_multiple_questions(self):
        for filename in AUTOMATIC_APPS:
            with self.subTest(app=filename):
                state = Session()
                start = len(self.apps)
                for question in ("first", "second", "third"):
                    self.run_app(filename, state, question=question)
                created = self.apps[start:]
                self.assertEqual(len(created), 1)
                self.assertEqual(len(created[0].uploads), 1)
                self.assertEqual(created[0].questions, ["first", "second", "third"])

    def test_all_loaders_read_complete_files_and_sources_are_removed(self):
        for filename in (*AUTOMATIC_APPS, "chat_pdf_llama3.2.py"):
            with self.subTest(app=filename):
                self.run_app(filename, Session(), add=True)
                self.assertEqual(self.apps[-1].uploads, [PDF_A])
                self.assertFalse(self.source_paths[-1].exists())

    def test_changed_content_with_same_name_gets_a_separate_index(self):
        for filename in AUTOMATIC_APPS:
            with self.subTest(app=filename):
                state = Session()
                start = len(self.apps)
                self.run_app(filename, state, question="old")
                self.run_app(filename, state, data=PDF_B, question="new")
                self.run_app(filename, state, data=PDF_B, question="follow-up")
                created = self.apps[start:]
                self.assertEqual(len(created), 2)
                self.assertEqual(created[0].questions, ["old"])
                self.assertEqual(created[1].questions, ["new", "follow-up"])
                self.assertNotEqual(created[0].config["vectordb"], created[1].config["vectordb"])

    def test_changed_openai_key_replaces_the_client_once(self):
        state = Session()
        self.run_app("chat_pdf.py", state, key="old-key")
        self.run_app("chat_pdf.py", state, key="new-key", question="new")
        self.run_app("chat_pdf.py", state, key="new-key", question="follow-up")
        self.assertEqual(len(self.apps), 2)
        self.assertEqual(self.apps[1].config["llm"]["config"]["api_key"], "new-key")
        self.assertEqual(self.apps[1].questions, ["new", "follow-up"])

    def test_failed_replacement_preserves_the_previous_index_and_can_retry(self):
        for filename in AUTOMATIC_APPS:
            with self.subTest(app=filename):
                state = Session()
                start = len(self.apps)
                self.run_app(filename, state, question="before")
                self.fail_next_add = True
                with self.assertRaisesRegex(RuntimeError, "document loader failed"):
                    self.run_app(filename, state, data=PDF_B)
                self.assertFalse(self.source_paths[-1].exists())
                self.assertFalse(Path(self.apps[-1].config["vectordb"]["config"]["dir"]).exists())
                self.run_app(filename, state, question="back to original")
                self.run_app(filename, state, data=PDF_B, question="retry")
                created = self.apps[start:]
                self.assertEqual(len(created), 3)
                self.assertEqual(created[0].questions, ["before", "back to original"])
                self.assertEqual(created[1].questions, [])
                self.assertEqual(created[2].questions, ["retry"])

    def test_sessions_do_not_share_apps_or_database_directories(self):
        for filename in AUTOMATIC_APPS:
            with self.subTest(app=filename):
                first, second = Session(), Session()
                self.run_app(filename, first, question="first session")
                self.run_app(filename, second, question="second session")
                a, b = self.apps[-2:]
                self.assertIsNot(a, b)
                self.assertNotEqual(a.config["vectordb"], b.config["vectordb"])
                self.assertEqual(a.questions, ["first session"])
                self.assertEqual(b.questions, ["second session"])

    def test_no_upload_does_not_create_an_app_or_answer_a_stale_question(self):
        for filename in AUTOMATIC_APPS:
            with self.subTest(app=filename):
                start = len(self.apps)
                ui = self.run_app(filename, Session(), data=None)
                self.assertEqual(len(self.apps), start)
                ui.write.assert_not_called()

    def test_manual_app_reuses_its_database_without_unused_directories(self):
        state = Session()
        self.run_app("chat_pdf_llama3.2.py", state, add=True, question="first")
        directories = set(Path(self.directory.name).iterdir())
        self.run_app("chat_pdf_llama3.2.py", state, question="second")
        self.run_app("chat_pdf_llama3.2.py", state, question="third")
        self.assertEqual(set(Path(self.directory.name).iterdir()), directories)
        self.assertEqual(len(self.apps), 1)
        self.assertEqual(len(self.apps[0].uploads), 1)
        self.assertEqual(self.apps[0].questions, ["first", "second", "third"])

    def test_manual_app_removes_source_files_when_ingestion_fails(self):
        self.fail_next_add = True
        with self.assertRaisesRegex(RuntimeError, "document loader failed"):
            self.run_app("chat_pdf_llama3.2.py", Session(), add=True)
        self.assertFalse(self.source_paths[-1].exists())


if __name__ == "__main__":
    unittest.main()
