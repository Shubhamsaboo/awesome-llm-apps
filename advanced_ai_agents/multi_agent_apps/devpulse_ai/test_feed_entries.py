import unittest
from unittest.mock import patch

import feedparser
import httpx

from adapters.arxiv import fetch_arxiv_papers
from adapters.medium import fetch_medium_blogs


class FeedEntryTests(unittest.TestCase):
    def test_incomplete_rss_item_does_not_drop_the_next_article(self):
        feed = feedparser.parse('''<rss version="2.0"><channel><title>Example</title>
            <item><title>Missing link</title></item>
            <item><title>Valid</title><link>https://example.com/article</link><description>Body</description></item>
            </channel></rss>''')
        with patch("adapters.medium.FEEDS", ["https://example.com/feed"]), patch("adapters.medium.feedparser.parse", return_value=feed):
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
