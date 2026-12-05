import unittest
from types import SimpleNamespace
from unittest.mock import patch

from verified_quote import load_verified_quote


URL = "https://docs.python.org/3/library/itertools.html"
QUOTE = "The iterator returns one item at a time."


def result(url, text):
    return SimpleNamespace(documents=[SimpleNamespace(url=url, content=text)])


class VerifiedQuoteTests(unittest.TestCase):
    def test_indexes_only_the_verified_passage(self):
        text = "Unrelated context. The iterator returns one item\nat a time. Another line."
        with patch("web_router.WebRouter.extract", return_value=result(URL, text)) as extract:
            doc = load_verified_quote(URL + "#example", QUOTE)
        extract.assert_called_once_with(URL, format="text", timeout=30)
        self.assertEqual(doc.page_content, QUOTE)
        self.assertEqual(doc.metadata, {"source": URL})

    def test_requires_matching_page_and_full_words(self):
        for response, quote in [
            (result("https://www.w3.org/", QUOTE), QUOTE),
            (result(URL, "The iterator returns 48 hours of recorded testing data."), "8 hours of recorded testing data."),
            (result(URL, "The iterator returns values one at a time."), QUOTE),
            (result(URL, "prefixThe iterator returns one item at a time."), QUOTE),
        ]:
            with self.subTest(quote=quote), patch("web_router.WebRouter.extract", return_value=response):
                with self.assertRaises(ValueError):
                    load_verified_quote(URL, quote)

    def test_rejects_unsupported_sources_before_extraction(self):
        for source in ["http://docs.python.org/3/", "https://docs.python.org.example/", "https://docs.python.org@other.example/"]:
            with self.subTest(source=source), patch("web_router.WebRouter.extract") as extract:
                with self.assertRaises(ValueError):
                    load_verified_quote(source, QUOTE)
                extract.assert_not_called()
