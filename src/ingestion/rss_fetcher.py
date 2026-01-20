"""RSS feed fetcher with rate limiting and caching."""

import hashlib
import re
import time
from dataclasses import dataclass
from datetime import datetime
from html import unescape
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import feedparser
import httpx
import structlog
import yaml

from src.config import get_settings

logger = structlog.get_logger(__name__)
settings = get_settings()


def strip_html_tags(text: str) -> str:
    """Remove HTML tags and decode HTML entities from text."""
    if not text:
        return ""
    # Remove HTML tags
    clean = re.sub(r"<[^>]+>", "", text)
    # Decode HTML entities
    clean = unescape(clean)
    # Normalize whitespace
    clean = re.sub(r"\s+", " ", clean).strip()
    return clean


@dataclass
class FeedConfig:
    """Configuration for an RSS feed."""

    name: str
    url: str
    outlet: str
    domain: str


@dataclass
class FeedItem:
    """Parsed item from an RSS feed."""

    title: str
    url: str
    published_at: datetime | None
    description: str | None
    outlet: str
    domain: str
    feed_url: str

    @property
    def canonical_url(self) -> str:
        """Get canonical URL by removing tracking parameters."""
        parsed = urlparse(self.url)
        # Remove common tracking parameters
        clean_url = f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
        return clean_url

    @property
    def dedupe_key(self) -> str:
        """Generate a key for deduplication based on title, outlet, and date."""
        date_str = self.published_at.strftime("%Y-%m-%d") if self.published_at else "unknown"
        key = f"{self.outlet}|{self.title}|{date_str}"
        return hashlib.sha256(key.encode()).hexdigest()


class RSSFetcher:
    """Fetches and parses RSS feeds with rate limiting."""

    def __init__(
        self,
        rate_limit: float | None = None,
        timeout: float = 30.0,
    ):
        """
        Initialize RSS fetcher.

        Args:
            rate_limit: Maximum requests per second (default from settings)
            timeout: HTTP request timeout in seconds
        """
        self.rate_limit = rate_limit or settings.fetch_rate_limit
        self.timeout = timeout
        self.last_request_time: dict[str, float] = {}
        self._client: httpx.Client | None = None

    @property
    def client(self) -> httpx.Client:
        """Get or create HTTP client."""
        if self._client is None:
            self._client = httpx.Client(
                timeout=self.timeout,
                headers={
                    "User-Agent": "NewsClaimsMonitor/1.0 (RSS Reader; +https://github.com/news-claims-monitor)",
                    "Accept": "application/rss+xml, application/xml, text/xml, */*",
                },
                follow_redirects=True,
            )
        return self._client

    def _wait_for_rate_limit(self, domain: str) -> None:
        """Wait if necessary to respect rate limiting for a domain."""
        if domain in self.last_request_time:
            elapsed = time.time() - self.last_request_time[domain]
            min_interval = 1.0 / self.rate_limit
            if elapsed < min_interval:
                sleep_time = min_interval - elapsed
                logger.debug("Rate limiting", domain=domain, sleep_time=sleep_time)
                time.sleep(sleep_time)
        self.last_request_time[domain] = time.time()

    def load_feeds_config(self, config_path: Path | None = None) -> list[FeedConfig]:
        """
        Load feed configurations from YAML file.

        Args:
            config_path: Path to feeds.yaml (default from settings)

        Returns:
            List of FeedConfig objects
        """
        path = config_path or settings.feeds_config_path
        logger.info("Loading feeds config", path=str(path))

        with open(path) as f:
            config = yaml.safe_load(f)

        feeds = []
        for feed_data in config.get("feeds", []):
            feeds.append(
                FeedConfig(
                    name=feed_data["name"],
                    url=feed_data["url"],
                    outlet=feed_data["outlet"],
                    domain=feed_data["domain"],
                )
            )

        logger.info("Loaded feeds", count=len(feeds))
        return feeds

    def fetch_feed(self, feed: FeedConfig) -> list[FeedItem]:
        """
        Fetch and parse a single RSS feed.

        Args:
            feed: Feed configuration

        Returns:
            List of parsed feed items
        """
        logger.info("Fetching feed", name=feed.name, url=feed.url)

        # Respect rate limiting
        domain = urlparse(feed.url).netloc
        self._wait_for_rate_limit(domain)

        try:
            response = self.client.get(feed.url)
            response.raise_for_status()
        except httpx.HTTPError as e:
            logger.error("Failed to fetch feed", feed=feed.name, error=str(e))
            return []

        # Parse the feed
        parsed = feedparser.parse(response.text)

        if parsed.bozo and not parsed.entries:
            logger.warning("Feed parsing error", feed=feed.name, error=str(parsed.bozo_exception))
            return []

        items = []
        for entry in parsed.entries:
            item = self._parse_entry(entry, feed)
            if item:
                items.append(item)

        logger.info("Parsed feed items", feed=feed.name, count=len(items))
        return items

    def _parse_entry(self, entry: Any, feed: FeedConfig) -> FeedItem | None:
        """
        Parse a single feed entry.

        Args:
            entry: feedparser entry object
            feed: Feed configuration

        Returns:
            FeedItem or None if parsing fails
        """
        # Get required fields
        title = entry.get("title", "").strip()
        link = entry.get("link", "").strip()

        if not title or not link:
            return None

        # Parse published date
        published_at = None
        if "published_parsed" in entry and entry.published_parsed:
            try:
                published_at = datetime(*entry.published_parsed[:6])
            except (TypeError, ValueError):
                pass
        elif "updated_parsed" in entry and entry.updated_parsed:
            try:
                published_at = datetime(*entry.updated_parsed[:6])
            except (TypeError, ValueError):
                pass

        # Get description/summary (strip HTML tags)
        description = None
        if "summary" in entry and entry.summary:
            description = strip_html_tags(entry.summary)[:1000]
        elif "description" in entry and entry.description:
            description = strip_html_tags(entry.description)[:1000]

        return FeedItem(
            title=title,
            url=link,
            published_at=published_at,
            description=description,
            outlet=feed.outlet,
            domain=feed.domain,
            feed_url=feed.url,
        )

    def fetch_all_feeds(self, feeds: list[FeedConfig] | None = None) -> list[FeedItem]:
        """
        Fetch all configured feeds.

        Args:
            feeds: List of feed configs (default: load from config file)

        Returns:
            List of all fetched items
        """
        if feeds is None:
            feeds = self.load_feeds_config()

        all_items = []
        for feed in feeds:
            try:
                items = self.fetch_feed(feed)
                all_items.extend(items)
            except Exception as e:
                logger.error("Error fetching feed", feed=feed.name, error=str(e))
                continue

        logger.info("Fetched all feeds", total_items=len(all_items))
        return all_items

    def close(self) -> None:
        """Close the HTTP client."""
        if self._client:
            self._client.close()
            self._client = None

    def __enter__(self) -> "RSSFetcher":
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()
