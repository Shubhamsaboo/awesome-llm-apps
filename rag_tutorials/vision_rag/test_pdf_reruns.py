import base64
import gc
import io
import os
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import Mock, patch
import warnings

import fitz
import numpy as np
from PIL import ExifTags, Image, ImageFile
import streamlit as st
from streamlit.proto.Common_pb2 import FileURLs
from streamlit.runtime.media_file_manager import MediaFileManager
from streamlit.runtime.uploaded_file_manager import UploadedFile, UploadedFileRec
from streamlit.testing.v1 import AppTest


APP = Path(__file__).with_name("vision_rag.py")
ROTATED = Image.Exif()
ROTATED[ExifTags.Base.Orientation] = 6


def sideways_photo(width, height):
    # The camera stored red on the left. A clockwise turn puts it on top.
    photo = Image.new("RGB", (width, height), "red")
    photo.paste("blue", (width // 2, 0, width, height))
    return photo


def pdf_upload(file_id, name, *colors):
    with fitz.open() as document:
        for color in colors:
            page = document.new_page(width=72, height=72)
            page.draw_rect(page.rect, color=color, fill=color)
        record = UploadedFileRec(file_id, name, "application/pdf", document.tobytes())
    return UploadedFile(record, FileURLs())


def fresh_stream(upload):
    record = UploadedFileRec(upload.file_id, upload.name, upload.type, upload.getvalue())
    return UploadedFile(record, FileURLs())


class PdfRerunTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cohere = types.ModuleType("cohere")
        cls.cohere.ClientV2 = Mock()
        cls.cohere.Client = cls.cohere.ClientV2
        genai = types.ModuleType("google.genai")
        genai.Client = Mock()
        cls.gemini = genai.Client.return_value
        cls.sdk_modules = patch.dict("sys.modules", {"cohere": cls.cohere, "google.genai": genai})
        cls.sdk_modules.start()

    @classmethod
    def tearDownClass(cls):
        cls.sdk_modules.stop()

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.previous_cwd = os.getcwd()
        os.chdir(self.folder.name)
        st.cache_data.clear()

        self.client = Mock()
        self.client.embed.return_value = types.SimpleNamespace(
            embeddings=types.SimpleNamespace(float_=[[1.0, 0.0]])
        )
        self.cohere.ClientV2.return_value = self.client
        self.gemini.reset_mock()

        self.upload = pdf_upload("upload-1", "report.pdf", (1, 0, 0))
        self.uploader = patch("streamlit.file_uploader", return_value=[self.upload])
        self.upload_widget = self.uploader.start()
        self.app = self.new_app()

    def new_app(self):
        app = AppTest.from_file(str(APP))
        app.session_state["cohere_key"] = "test-cohere-key"
        app.session_state["google_key"] = "test-google-key"
        return app

    def tearDown(self):
        self.uploader.stop()
        st.cache_data.clear()
        os.chdir(self.previous_cwd)
        self.folder.cleanup()

    def upload_photo(self, data, name="photo.jpg", mime="image/jpeg"):
        record = UploadedFileRec(name, name, mime, data.getvalue())
        self.upload_widget.return_value = [UploadedFile(record, FileURLs())]

    def ask(self, question):
        self.gemini.models.generate_content.return_value.text = "Red."
        self.app.text_input(key="main_question_input").set_value(question).run()
        self.app.button(key="main_run_button").click().run()
        self.assertFalse(self.app.exception)
        self.assertFalse(self.app.error)
        return self.gemini.models.generate_content.call_args.kwargs["contents"][1]

    def embedded_image(self):
        uri = self.client.embed.call_args_list[0].kwargs["images"][0]
        header, encoded = uri.split(",", 1)
        return header, Image.open(io.BytesIO(base64.b64decode(encoded)))

    def assert_upright(self, image):
        width, height = image.size
        self.assertAlmostEqual(height / width, 2, delta=0.02)
        self.assertEqual(image.getexif().get(ExifTags.Base.Orientation, 1), 1)
        self.assertGreater(image.getpixel((width // 2, height // 4))[0], 200)
        self.assertGreater(image.getpixel((width // 2, height * 3 // 4))[2], 200)

    def test_phone_photo_is_upright_in_search_answer_and_previews(self):
        # Wide enough that Streamlit resizes both previews, which drops EXIF.
        data = io.BytesIO()
        sideways_photo(3000, 1500).save(data, "JPEG", exif=ROTATED)
        self.upload_photo(data)
        self.app.run()

        shown = []
        real_add = MediaFileManager.add

        def record_add(manager, content, *args, **kwargs):
            shown.append(content)
            return real_add(manager, content, *args, **kwargs)

        with patch.object(MediaFileManager, "add", record_add):
            answer_image = self.ask("What color is on top?")
        thumbnail, retrieved = [Image.open(io.BytesIO(content)) for content in shown[-2:]]
        self.assertEqual(thumbnail.width, 100)
        self.assertEqual(retrieved.width, 1460)

        header, embedded = self.embedded_image()
        self.assertEqual(header, "data:image/jpeg;base64")
        stages = {"search": embedded, "answer": answer_image, "thumbnail": thumbnail, "retrieved": retrieved}
        for stage, image in stages.items():
            with self.subTest(stage=stage):
                self.assert_upright(image)
        self.assertEqual(Path(self.app.session_state["image_paths"][0]).read_bytes(), data.getvalue())

    def test_multi_frame_uploads_close_their_files_and_keep_a_supported_format(self):
        cases = (
            ("portrait.jpg", "image/jpeg", "MPO", "RGB", "JPEG"),
            ("animated.png", "image/png", "PNG", "P", "PNG"),
        )
        for name, mime, saved_as, mode, sent_as in cases:
            with self.subTest(name=name):
                photo = sideways_photo(80, 40).convert(mode)
                data = io.BytesIO()
                photo.save(data, saved_as, exif=ROTATED, save_all=True, append_images=[photo.rotate(180)])
                with Image.open(data) as original:
                    self.assertEqual((original.format, original.n_frames), (saved_as, 2))
                self.upload_photo(data, name, mime)
                self.client.embed.reset_mock()
                self.app = self.new_app()
                with warnings.catch_warnings(record=True) as caught:
                    warnings.simplefilter("always")
                    self.app.run()
                    answer_image = self.ask("What color is on top?")
                    gc.collect()
                leaks = [str(w.message) for w in caught if w.category is ResourceWarning and name in str(w.message)]
                self.assertEqual(leaks, [])

                header, embedded = self.embedded_image()
                self.assertEqual(header, f"data:image/{sent_as.lower()};base64")
                self.assertEqual(embedded.format, sent_as)
                self.assert_upright(embedded.convert("RGB"))
                # The Gemini SDK chooses its encoder from these. A plain Image copy
                # breaks palette PNGs on old versions and sends photos as PNG on new ones.
                self.assertEqual(answer_image.format, sent_as)
                self.assertIsInstance(answer_image, ImageFile.ImageFile)
                self.assertTrue(answer_image.filename)
                self.assert_upright(answer_image.convert("RGB"))

    def test_missing_image_does_not_hide_the_other_thumbnails(self):
        self.app.run()
        Path(self.app.session_state["image_paths"][0]).unlink()
        self.app.run()
        self.assertFalse(self.app.exception)
        self.assertEqual([error.value for error in self.app.error], ["Missing: page_1.png"])

    def test_question_reruns_reuse_pdf_pages_and_embeddings(self):
        with patch("fitz.open", wraps=fitz.open) as open_pdf:
            self.app.run()
            self.assertFalse(self.app.exception)
            self.assertEqual([error.value for error in self.app.error], [])
            paths = list(self.app.session_state["image_paths"])
            embeddings = self.app.session_state["doc_embeddings"].copy()
            self.assertEqual(len(paths), 1)
            self.assertTrue(Path(paths[0]).is_file())

            self.upload_widget.return_value = [fresh_stream(self.upload)]
            self.app.text_input(key="main_question_input").set_value("What is shown?").run()
            self.assertFalse(self.app.exception)
            self.assertEqual([error.value for error in self.app.error], [])
            self.assertEqual(open_pdf.call_count, 1)
            self.assertEqual(self.client.embed.call_count, 1)
            self.assertEqual(self.app.session_state["image_paths"], paths)
            np.testing.assert_array_equal(self.app.session_state["doc_embeddings"], embeddings)

    def test_failed_pdf_processing_can_retry_the_same_upload(self):
        real_open = fitz.open
        attempts = 0

        def fail_once(*args, **kwargs):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise RuntimeError("temporary PDF processing failure")
            return real_open(*args, **kwargs)

        with patch("fitz.open", side_effect=fail_once):
            self.app.run()
            self.assertFalse(self.app.exception)
            self.assertTrue(self.app.error)
            self.assertEqual(self.app.session_state["image_paths"], [])

            self.app.run()
            self.assertFalse(self.app.exception)
            self.assertEqual([error.value for error in self.app.error], [])
            self.assertEqual(len(self.app.session_state["image_paths"]), 1)
            self.assertEqual(attempts, 2)

    def test_empty_embedding_is_retried_on_rerun(self):
        self.client.embed.side_effect = [
            types.SimpleNamespace(embeddings=None),
            self.client.embed.return_value,
        ]
        self.app.run()
        self.assertFalse(self.app.exception)
        self.assertEqual(self.app.session_state["image_paths"], [])

        self.app.run()
        self.assertFalse(self.app.exception)
        self.assertEqual(self.client.embed.call_count, 2)
        self.assertFalse(self.app.error)
        np.testing.assert_array_equal(self.app.session_state["doc_embeddings"], [[1.0, 0.0]])

    def test_partial_pdf_retries_only_the_missing_page(self):
        upload = pdf_upload("slides", "slides.pdf", (1, 0, 0), (0, 0, 1))
        self.upload_widget.return_value = [upload]
        blue = types.SimpleNamespace(embeddings=types.SimpleNamespace(float_=[[0.0, 1.0]]))
        self.client.embed.side_effect = [
            self.client.embed.return_value,
            TimeoutError("temporary embedding failure"),
            blue,  # Retry the second page.
            blue,  # Query for the same page.
        ]
        self.app.run()
        self.assertFalse(self.app.exception)
        self.assertEqual(self.client.embed.call_count, 2)
        self.assertTrue(self.app.error)
        self.assertEqual(len(self.app.session_state["image_paths"]), 1)
        np.testing.assert_array_equal(self.app.session_state["doc_embeddings"], [[1.0, 0.0]])

        # The first page must stay indexed even if its embedding has expired.
        st.cache_data.clear()
        self.upload_widget.return_value = [fresh_stream(upload)]
        self.app.text_input(key="main_question_input").set_value("Which page is blue?").run()
        self.assertFalse(self.app.exception)
        self.assertFalse(self.app.error)
        paths = self.app.session_state["image_paths"]
        self.assertEqual([Path(p).name for p in paths], ["page_1.png", "page_2.png"])
        np.testing.assert_array_equal(self.app.session_state["doc_embeddings"], np.eye(2))
        calls = self.client.embed.call_args_list
        self.assertEqual(len(calls), 3)
        self.assertEqual(calls[2].kwargs["images"], calls[1].kwargs["images"])

        generate = self.gemini.models.generate_content
        generate.return_value.text = "The second page."
        with patch("fitz.open", wraps=fitz.open) as open_pdf:
            self.app.button(key="main_run_button").click().run()
            self.assertFalse(self.app.exception)
            open_pdf.assert_not_called()
        self.assertEqual(self.client.embed.call_count, 4)
        generate.assert_called_once()
        image = generate.call_args.kwargs["contents"][1]
        self.assertEqual(image.getpixel((5, 5)), (0, 0, 255))

    def test_new_pdf_is_processed_after_a_previous_upload(self):
        self.app.run()
        second = pdf_upload("upload-2", "second.pdf", (0, 0, 1))
        self.upload_widget.return_value = [fresh_stream(self.upload), second]
        with patch("fitz.open", wraps=fitz.open) as open_pdf:
            self.app.run()
            self.assertFalse(self.app.exception)
            self.assertEqual([error.value for error in self.app.error], [])
            self.assertEqual(open_pdf.call_count, 1)
            self.assertEqual(len(self.app.session_state["image_paths"]), 2)
            self.assertEqual(self.app.session_state["doc_embeddings"].shape, (2, 2))


if __name__ == "__main__":
    unittest.main()
