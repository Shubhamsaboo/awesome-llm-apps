"""Article API regressions using real routes, response models and SQLite files."""

from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from routers.article_router import router
from services import article_service, db_service


class ArticleCategoryBatchTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        sources = self.directory / "sources.db"
        tracking = self.directory / "tracking.db"
        with sqlite3.connect(sources) as connection:
            connection.executescript("""
                CREATE TABLE sources (id INTEGER PRIMARY KEY, name TEXT);
                CREATE TABLE source_feeds (id INTEGER PRIMARY KEY, source_id INTEGER);
                INSERT INTO sources VALUES (1, 'News'), (2, 'Empty');
                INSERT INTO source_feeds VALUES (10, 1);
            """)
        self.categories = {}
        with sqlite3.connect(tracking) as connection:
            connection.executescript("""
                CREATE TABLE crawled_articles (
                    id INTEGER PRIMARY KEY, title TEXT, url TEXT, published_date TEXT,
                    summary TEXT, feed_id INTEGER, processed INTEGER, ai_status TEXT,
                    content TEXT, metadata TEXT
                );
                CREATE TABLE article_categories (
                    article_id INTEGER, category_name TEXT NOT NULL,
                    PRIMARY KEY (article_id, category_name)
                );
            """)
            for article_id in range(1, 121):
                connection.execute(
                    "INSERT INTO crawled_articles VALUES (?, ?, ?, ?, '', 10, 1, 'success', '', '{}')",
                    (article_id, f"Article {article_id}", f"https://example.com/{article_id}",
                     "2026-01-01T12:00:00" if article_id <= 60 else "2026-01-02T12:00:00"),
                )
                categories = [] if article_id % 4 == 0 else ["news"]
                if article_id % 3 == 0:
                    categories.append("business")
                self.categories[article_id] = sorted(categories)
                connection.executemany(
                    "INSERT INTO article_categories VALUES (?, ?)",
                    [(article_id, category) for category in categories],
                )
        self.enterContext(patch.object(article_service.sources_db, "db_path", str(sources)))
        self.enterContext(patch.object(article_service.tracking_db, "db_path", str(tracking)))
        app = FastAPI()
        app.include_router(router, prefix="/articles")
        self.client = self.enterContext(TestClient(app))
        self.statements = []
        self.connections = 0
        original_connect = sqlite3.connect

        def connect(*args, **kwargs):
            self.connections += 1
            connection = original_connect(*args, **kwargs)
            connection.set_trace_callback(self.statements.append)
            return connection

        self.enterContext(patch.object(db_service.sqlite3, "connect", side_effect=connect))

    def get_page(self, **params):
        self.connections = 0
        self.statements.clear()
        response = self.client.get("/articles/", params=params)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def assert_categories(self, items):
        for item in items:
            self.assertEqual(item["categories"], self.categories[item["id"]])
            self.assertEqual(item["source_name"], "News")

    def test_page_size_does_not_add_one_connection_per_article(self):
        for per_page in (1, 10, 100):
            with self.subTest(per_page=per_page):
                result = self.get_page(per_page=per_page)
                self.assertEqual([item["id"] for item in result["items"]], list(range(120, 120 - per_page, -1)))
                self.assert_categories(result["items"])
                self.assertEqual(result["total"], 120)
                self.assertEqual(result["total_pages"], (120 + per_page - 1) // per_page)
                # Count the real SQLite connections opened by the production service.
                self.assertLessEqual(self.connections, 4)

    def test_page_boundaries_keep_empty_and_multiple_categories(self):
        result = self.get_page(page=2, per_page=100)
        self.assertEqual([item["id"] for item in result["items"]], list(range(20, 0, -1)))
        self.assert_categories(result["items"])
        self.assertTrue(result["has_prev"])
        self.assertFalse(result["has_next"])

    def test_category_filter_preserves_all_categories_on_matching_articles(self):
        result = self.get_page(category="BUSINESS", per_page=100)
        self.assertEqual([item["id"] for item in result["items"]], list(range(120, 0, -3)))
        self.assertEqual(result["total"], 40)
        self.assert_categories(result["items"])

    def test_source_date_and_search_filters_keep_their_results(self):
        result = self.get_page(source="News", date_to="2026-01-01", search="Article 5", per_page=100)
        self.assertEqual([item["id"] for item in result["items"]], [*range(59, 49, -1), 5])
        self.assertEqual(result["total"], 11)
        self.assert_categories(result["items"])

    def test_empty_page_does_not_load_categories_or_sources(self):
        for params in ({"page": 100}, {"source": "Empty"}, {"source": "Missing"}):
            with self.subTest(params=params):
                result = self.get_page(**params)
                self.assertEqual(result["items"], [])
                self.assertFalse(any("article_categories" in sql for sql in self.statements))
        result = self.get_page(page=100)
        self.assertEqual(self.connections, 2)
        self.assertEqual(result["total"], 120)

    def test_detail_route_keeps_its_categories(self):
        response = self.client.get("/articles/3")
        self.assertEqual(response.status_code, 200, response.text)
        self.assert_categories([response.json()])


if __name__ == "__main__":
    unittest.main()
