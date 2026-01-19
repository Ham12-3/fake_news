"""Integration tests for News and Claims Monitor."""

import os
from datetime import datetime
from unittest.mock import MagicMock, patch

import pytest


# Skip if not running integration tests
pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_INTEGRATION_TESTS") != "1",
    reason="Integration tests disabled. Set RUN_INTEGRATION_TESTS=1 to enable.",
)


class TestIngestionIntegration:
    """Integration tests for the ingestion pipeline."""

    @pytest.fixture
    def mock_rss_response(self):
        """Create a mock RSS response."""
        return """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0">
            <channel>
                <title>Test Feed</title>
                <link>https://example.com</link>
                <description>A test RSS feed</description>
                <item>
                    <title>Test Article 1</title>
                    <link>https://example.com/article-1</link>
                    <pubDate>Mon, 15 Jan 2024 12:00:00 GMT</pubDate>
                    <description>This is the first test article with some content.</description>
                </item>
                <item>
                    <title>Test Article 2</title>
                    <link>https://example.com/article-2</link>
                    <pubDate>Mon, 15 Jan 2024 13:00:00 GMT</pubDate>
                    <description>This is the second test article with different content.</description>
                </item>
            </channel>
        </rss>
        """

    @patch("httpx.Client")
    def test_fetch_and_parse_rss(self, mock_client_class, mock_rss_response):
        """Test fetching and parsing an RSS feed."""
        # Setup mock
        mock_response = MagicMock()
        mock_response.text = mock_rss_response
        mock_response.raise_for_status = MagicMock()

        mock_client = MagicMock()
        mock_client.get.return_value = mock_response
        mock_client_class.return_value.__enter__ = MagicMock(return_value=mock_client)
        mock_client_class.return_value.__exit__ = MagicMock(return_value=False)

        from src.ingestion.rss_fetcher import FeedConfig, RSSFetcher

        fetcher = RSSFetcher()
        fetcher._client = mock_client

        feed_config = FeedConfig(
            name="Test Feed",
            url="https://example.com/rss",
            outlet="Example News",
            domain="example.com",
        )

        items = fetcher.fetch_feed(feed_config)

        assert len(items) == 2
        assert items[0].title == "Test Article 1"
        assert items[1].title == "Test Article 2"
        assert items[0].outlet == "Example News"

    def test_claim_extraction_pipeline(self):
        """Test the claim extraction pipeline."""
        from src.processing.claims import ClaimExtractor

        extractor = ClaimExtractor()

        # Sample article text
        article_text = """
        The government announced today that inflation has fallen to 3.5% in December,
        down from 4.2% in November. According to the Office for National Statistics,
        this represents the lowest rate in two years. The Prime Minister stated that
        the figures show economic policies are working. However, opposition leaders
        claimed the statistics do not reflect the real cost of living pressures faced
        by ordinary families. Consumer spending rose by 1.2% during the holiday period.
        """

        claims = extractor.extract_claims(article_text)

        # Should extract multiple claims
        assert len(claims) >= 3

        # Claims should contain factual statements
        claim_texts = [c.text for c in claims]

        # At least one should mention the statistics
        stats_claims = [t for t in claim_texts if "%" in t or "percent" in t.lower()]
        assert len(stats_claims) >= 1

    def test_embedding_generation(self):
        """Test embedding generation (mocked for CI)."""
        # This test mocks the embedding generation to avoid requiring the model
        from unittest.mock import patch

        import numpy as np

        with patch("src.processing.embeddings.HAS_SENTENCE_TRANSFORMERS", True):
            from src.processing.embeddings import EmbeddingGenerator

            with patch.object(EmbeddingGenerator, "local_model") as mock_model:
                mock_model.encode.return_value = np.random.rand(2, 384)
                mock_model.get_sentence_embedding_dimension.return_value = 384

                generator = EmbeddingGenerator(provider="local")
                generator._local_model = mock_model

                texts = ["First text", "Second text"]
                embeddings = generator.generate(texts)

                assert embeddings.shape == (2, 384)

    def test_deduplication_logic(self):
        """Test deduplication across different scenarios."""
        from unittest.mock import MagicMock

        from src.ingestion.deduplicator import Deduplicator

        mock_db = MagicMock()
        deduplicator = Deduplicator(mock_db)

        # Test title normalization
        title1 = "Breaking: Major Event Occurs - BBC News"
        title2 = "Breaking: Major Event Occurs"

        normalized1 = deduplicator._normalize_title(title1)
        normalized2 = deduplicator._normalize_title(title2)

        assert normalized1 == normalized2


class TestAPIIntegration:
    """Integration tests for the API layer."""

    @pytest.fixture
    def test_client(self):
        """Create a test client."""
        from unittest.mock import patch

        # Mock database
        with patch("src.api.routes.health.get_db"):
            from fastapi.testclient import TestClient

            from src.api.main import app

            return TestClient(app)

    def test_health_endpoint(self, test_client):
        """Test the health check endpoint."""
        with patch("src.api.routes.health.get_db") as mock_get_db:
            mock_db = MagicMock()
            mock_get_db.return_value = iter([mock_db])

            response = test_client.get("/health")

            assert response.status_code == 200
            data = response.json()
            assert "status" in data
            assert "version" in data


class TestEndToEndPipeline:
    """End-to-end pipeline tests."""

    def test_full_pipeline_mock(self):
        """Test the full pipeline with mocked components."""
        from unittest.mock import MagicMock, patch

        # Mock all external dependencies
        with patch("src.worker.tasks.get_db_session") as mock_db_session:
            mock_db = MagicMock()
            mock_db_session.return_value = mock_db

            with patch("src.worker.tasks.RSSFetcher") as mock_fetcher_class:
                mock_fetcher = MagicMock()
                mock_fetcher.load_feeds_config.return_value = []
                mock_fetcher_class.return_value.__enter__ = MagicMock(return_value=mock_fetcher)
                mock_fetcher_class.return_value.__exit__ = MagicMock(return_value=False)

                from src.worker.tasks import run_ingestion_pipeline

                stats = run_ingestion_pipeline()

                assert "feeds_processed" in stats
                assert "articles_created" in stats
                assert "duplicates_skipped" in stats
