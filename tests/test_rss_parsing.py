"""Tests for RSS parsing and deduplication."""

from datetime import datetime
from unittest.mock import MagicMock, patch

import pytest

from src.ingestion.rss_fetcher import FeedConfig, FeedItem, RSSFetcher


class TestFeedItem:
    """Tests for FeedItem class."""

    def test_canonical_url_removes_tracking(self):
        """Test that canonical URL removes tracking parameters."""
        item = FeedItem(
            title="Test Article",
            url="https://example.com/article?utm_source=twitter&utm_medium=social",
            published_at=datetime.now(),
            description="Test description",
            outlet="Example News",
            domain="example.com",
            feed_url="https://example.com/rss",
        )

        assert item.canonical_url == "https://example.com/article"

    def test_canonical_url_preserves_path(self):
        """Test that canonical URL preserves the path."""
        item = FeedItem(
            title="Test Article",
            url="https://example.com/news/2024/01/test-article",
            published_at=datetime.now(),
            description="Test description",
            outlet="Example News",
            domain="example.com",
            feed_url="https://example.com/rss",
        )

        assert item.canonical_url == "https://example.com/news/2024/01/test-article"

    def test_dedupe_key_is_consistent(self):
        """Test that dedupe key is consistent for same inputs."""
        published = datetime(2024, 1, 15, 12, 0, 0)

        item1 = FeedItem(
            title="Same Title",
            url="https://example.com/article1",
            published_at=published,
            description="Desc 1",
            outlet="Example News",
            domain="example.com",
            feed_url="https://example.com/rss",
        )

        item2 = FeedItem(
            title="Same Title",
            url="https://example.com/article2",  # Different URL
            published_at=published,
            description="Desc 2",
            outlet="Example News",
            domain="example.com",
            feed_url="https://example.com/rss2",
        )

        assert item1.dedupe_key == item2.dedupe_key

    def test_dedupe_key_differs_for_different_titles(self):
        """Test that dedupe key differs for different titles."""
        published = datetime(2024, 1, 15, 12, 0, 0)

        item1 = FeedItem(
            title="Title One",
            url="https://example.com/article1",
            published_at=published,
            description="Desc",
            outlet="Example News",
            domain="example.com",
            feed_url="https://example.com/rss",
        )

        item2 = FeedItem(
            title="Title Two",
            url="https://example.com/article1",
            published_at=published,
            description="Desc",
            outlet="Example News",
            domain="example.com",
            feed_url="https://example.com/rss",
        )

        assert item1.dedupe_key != item2.dedupe_key


class TestRSSFetcher:
    """Tests for RSSFetcher class."""

    def test_load_feeds_config(self, tmp_path):
        """Test loading feeds from YAML config."""
        config_content = """
feeds:
  - name: Test Feed
    url: https://example.com/rss
    outlet: Example News
    domain: example.com
  - name: Another Feed
    url: https://another.com/feed
    outlet: Another News
    domain: another.com
"""
        config_file = tmp_path / "feeds.yaml"
        config_file.write_text(config_content)

        fetcher = RSSFetcher()
        feeds = fetcher.load_feeds_config(config_file)

        assert len(feeds) == 2
        assert feeds[0].name == "Test Feed"
        assert feeds[0].url == "https://example.com/rss"
        assert feeds[0].outlet == "Example News"
        assert feeds[1].name == "Another Feed"

    def test_parse_entry_with_valid_data(self):
        """Test parsing a valid feed entry."""
        fetcher = RSSFetcher()
        feed_config = FeedConfig(
            name="Test Feed",
            url="https://example.com/rss",
            outlet="Example News",
            domain="example.com",
        )

        entry = MagicMock()
        entry.get = lambda k, default="": {
            "title": "Test Article Title",
            "link": "https://example.com/article",
            "summary": "This is the article summary.",
        }.get(k, default)
        entry.published_parsed = (2024, 1, 15, 12, 0, 0, 0, 0, 0)

        item = fetcher._parse_entry(entry, feed_config)

        assert item is not None
        assert item.title == "Test Article Title"
        assert item.url == "https://example.com/article"
        assert item.outlet == "Example News"
        assert item.published_at.year == 2024

    def test_parse_entry_missing_title(self):
        """Test that entry without title returns None."""
        fetcher = RSSFetcher()
        feed_config = FeedConfig(
            name="Test Feed",
            url="https://example.com/rss",
            outlet="Example News",
            domain="example.com",
        )

        entry = MagicMock()
        entry.get = lambda k, default="": {
            "title": "",
            "link": "https://example.com/article",
        }.get(k, default)

        item = fetcher._parse_entry(entry, feed_config)
        assert item is None

    def test_parse_entry_missing_link(self):
        """Test that entry without link returns None."""
        fetcher = RSSFetcher()
        feed_config = FeedConfig(
            name="Test Feed",
            url="https://example.com/rss",
            outlet="Example News",
            domain="example.com",
        )

        entry = MagicMock()
        entry.get = lambda k, default="": {
            "title": "Title",
            "link": "",
        }.get(k, default)

        item = fetcher._parse_entry(entry, feed_config)
        assert item is None

    @patch("src.ingestion.rss_fetcher.httpx.Client")
    def test_rate_limiting(self, mock_client_class):
        """Test that rate limiting waits between requests."""
        import time

        fetcher = RSSFetcher(rate_limit=10.0)  # 10 req/sec = 0.1s between requests

        # First request should not wait
        start = time.time()
        fetcher._wait_for_rate_limit("example.com")
        first_elapsed = time.time() - start

        # Second request should wait
        start = time.time()
        fetcher._wait_for_rate_limit("example.com")
        second_elapsed = time.time() - start

        assert first_elapsed < 0.05  # First request is immediate
        assert second_elapsed >= 0.08  # Second should wait ~0.1s


class TestDeduplication:
    """Tests for deduplication logic."""

    def test_normalize_title_removes_suffixes(self):
        """Test that common suffixes are removed from titles."""
        from src.ingestion.deduplicator import Deduplicator

        # Create a mock session
        mock_db = MagicMock()
        deduplicator = Deduplicator(mock_db)

        title = "Breaking News Story - BBC News"
        normalized = deduplicator._normalize_title(title)
        assert normalized == "Breaking News Story"

        title2 = "Important Update | The Guardian"
        normalized2 = deduplicator._normalize_title(title2)
        assert normalized2 == "Important Update"

    def test_normalize_title_removes_whitespace(self):
        """Test that extra whitespace is normalized."""
        from src.ingestion.deduplicator import Deduplicator

        mock_db = MagicMock()
        deduplicator = Deduplicator(mock_db)

        title = "  Multiple   spaces   here  "
        normalized = deduplicator._normalize_title(title)
        assert normalized == "Multiple spaces here"
