import io
import unittest
from unittest.mock import patch

import feedparser
import httpx

from adapters.arxiv import fetch_arxiv_papers
from adapters.medium import fetch_medium_blogs


class FeedEntryTests(unittest.TestCase):
    def test_path_like_response_body_is_never_opened_as_a_local_file(self):
        local_feed = b'<rss version="2.0"><channel><item><title>Local file</title><link>https://example.com/local</link></item></channel></rss>'
        response = httpx.Response(
            200, content=b"/offline/feed.xml",
            request=httpx.Request("GET", "https://example.com/feed"),
        )
        with patch("adapters.medium.FEEDS", ["https://example.com/feed"]), \
             patch("httpx.get", return_value=response), \
             patch("feedparser.api.open", return_value=io.BytesIO(local_feed), create=True) as open_file:
            self.assertEqual(fetch_medium_blogs(), [])
        open_file.assert_not_called()

    def test_downloaded_feed_is_passed_as_a_byte_stream(self):
        body = b'<rss version="2.0"><channel><item><title>Streamed</title><link>https://example.com/article</link></item></channel></rss>'
        response = httpx.Response(200, content=body, request=httpx.Request("GET", "https://example.com/feed"))
        parse = feedparser.parse

        def parse_stream(source, **kwargs):
            self.assertTrue(callable(getattr(source, "read", None)))
            self.assertEqual(source.read(), body)
            source.seek(0)
            return parse(source, **kwargs)

        with patch("adapters.medium.FEEDS", ["https://example.com/feed"]), \
             patch("httpx.get", return_value=response), \
             patch("feedparser.parse", side_effect=parse_stream) as parser, \
             patch("feedparser.http.get", side_effect=AssertionError("unbounded feed download")):
            signals = fetch_medium_blogs()
        parser.assert_called_once()
        self.assertEqual([signal["title"] for signal in signals], ["Streamed"])

    def test_feed_timeout_does_not_discard_the_next_feed(self):
        xml = '<rss version="2.0"><channel><item><title>Recovered</title><link>https://example.com/article</link></item></channel></rss>'
        response = httpx.Response(200, text=xml, request=httpx.Request("GET", "https://example.com/healthy"))
        with patch("adapters.medium.FEEDS", ["https://example.com/slow", "https://example.com/healthy"]), \
             patch("httpx.get", side_effect=[httpx.ReadTimeout("stalled feed"), response]) as get, \
             patch("feedparser.http.get", side_effect=AssertionError("unbounded feed download")):
            signals = fetch_medium_blogs()
        self.assertEqual([signal["title"] for signal in signals], ["Recovered"])
        self.assertEqual(get.call_count, 2)
        for call in get.call_args_list:
            self.assertGreater(call.kwargs["timeout"], 0)
            self.assertLessEqual(call.kwargs["timeout"], 15)

    def test_http_error_body_is_not_ingested_as_a_feed(self):
        xml = '<rss version="2.0"><channel><item><title>Unavailable</title><link>https://example.com/error</link></item></channel></rss>'
        response = httpx.Response(503, text=xml, request=httpx.Request("GET", "https://example.com/feed"))
        with patch("adapters.medium.FEEDS", ["https://example.com/feed"]), \
             patch("httpx.get", return_value=response) as get, \
             patch("feedparser.http.get", side_effect=AssertionError("unbounded feed download")):
            self.assertEqual(fetch_medium_blogs(), [])
        self.assertEqual(get.call_count, 1)

    def test_redirected_feed_keeps_relative_links_and_content_encoding(self):
        xml = '<rss version="2.0"><channel><item><title>Café</title><link>../article</link></item></channel></rss>'
        response = httpx.Response(
            200, content=xml.encode("iso-8859-1"),
            headers={"content-type": "application/rss+xml; charset=iso-8859-1"},
            request=httpx.Request("GET", "https://example.com/blog/feeds/latest.xml"),
        )
        with patch("adapters.medium.FEEDS", ["https://example.com/old-feed"]), \
             patch("httpx.get", return_value=response) as get, \
             patch("feedparser.http.get", side_effect=AssertionError("unbounded feed download")):
            signals = fetch_medium_blogs()
        self.assertEqual(signals[0]["title"], "Café")
        self.assertEqual(signals[0]["url"], "https://example.com/blog/article")
        self.assertTrue(get.call_args.kwargs["follow_redirects"])

    def test_incomplete_rss_item_does_not_drop_the_next_article(self):
        xml = '''<rss version="2.0"><channel><title>Example</title>
            <item><title>Missing link</title></item>
            <item><title>Valid</title><link>https://example.com/article</link><description>Body</description></item>
            </channel></rss>'''
        response = httpx.Response(200, text=xml, request=httpx.Request("GET", "https://example.com/feed"))
        with patch("adapters.medium.FEEDS", ["https://example.com/feed"]), patch("httpx.get", return_value=response):
            signals = fetch_medium_blogs()
        self.assertEqual([signal["title"] for signal in signals], ["Valid"])
        self.assertEqual(signals[0]["id"], "https://example.com/article")

    def test_empty_atom_text_does_not_abort_following_entries(self):
        xml = '''<feed xmlns="http://www.w3.org/2005/Atom">
            <entry><id>https://arxiv.org/abs/1</id><title/><summary/></entry>
            <entry><id>https://arxiv.org/abs/2</id><title>Valid paper</title><summary>Abstract</summary></entry>
            </feed>'''
        response = httpx.Response(200, text=xml, request=httpx.Request("GET", "https://export.arxiv.org/api/query"))
        with patch("adapters.arxiv.httpx.get", return_value=response):
            signals = fetch_arxiv_papers()
        self.assertEqual([signal["title"] for signal in signals], ["Untitled", "Valid paper"])
        self.assertEqual(signals[0]["description"], "")


if __name__ == "__main__":
    unittest.main()
