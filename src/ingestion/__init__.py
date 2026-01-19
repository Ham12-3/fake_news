"""Ingestion module for fetching and processing news articles."""

from src.ingestion.article_extractor import ArticleExtractor
from src.ingestion.deduplicator import Deduplicator
from src.ingestion.rss_fetcher import RSSFetcher

__all__ = ["RSSFetcher", "ArticleExtractor", "Deduplicator"]
