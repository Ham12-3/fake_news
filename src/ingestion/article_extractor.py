"""Article text extraction with rate limiting."""

import hashlib
import time
from dataclasses import dataclass
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx
import structlog

from src.config import get_settings

logger = structlog.get_logger(__name__)
settings = get_settings()

# Try to import extraction libraries
try:
    import trafilatura

    HAS_TRAFILATURA = True
except ImportError:
    HAS_TRAFILATURA = False
    logger.warning("trafilatura not available, using fallback extraction")

try:
    from readability import Document

    HAS_READABILITY = True
except ImportError:
    HAS_READABILITY = False
    logger.warning("readability-lxml not available")


@dataclass
class ExtractedContent:
    """Extracted article content."""

    snippet: str  # Max 1000 chars
    content_hash: str  # SHA256 of full text for deduplication
    full_text_length: int


class ArticleExtractor:
    """Extracts article text with polite headers and rate limiting."""

    def __init__(
        self,
        rate_limit: float | None = None,
        timeout: float = 30.0,
        max_snippet_length: int = 1000,
    ):
        """
        Initialize article extractor.

        Args:
            rate_limit: Maximum requests per second per domain
            timeout: HTTP request timeout in seconds
            max_snippet_length: Maximum length of stored snippet
        """
        self.rate_limit = rate_limit or settings.fetch_rate_limit
        self.timeout = timeout
        self.max_snippet_length = max_snippet_length
        self.last_request_time: dict[str, float] = {}
        self.robots_cache: dict[str, RobotFileParser] = {}
        self._client: httpx.Client | None = None

    @property
    def client(self) -> httpx.Client:
        """Get or create HTTP client."""
        if self._client is None:
            self._client = httpx.Client(
                timeout=self.timeout,
                headers={
                    "User-Agent": "NewsClaimsMonitor/1.0 (Research Bot; +https://github.com/news-claims-monitor)",
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "Accept-Language": "en-US,en;q=0.5",
                },
                follow_redirects=True,
            )
        return self._client

    def _get_domain(self, url: str) -> str:
        """Extract domain from URL."""
        parsed = urlparse(url)
        return parsed.netloc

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

    def _check_robots_txt(self, url: str) -> bool:
        """
        Check if URL is allowed by robots.txt.

        Args:
            url: URL to check

        Returns:
            True if fetching is allowed
        """
        parsed = urlparse(url)
        domain = parsed.netloc
        robots_url = f"{parsed.scheme}://{domain}/robots.txt"

        if domain not in self.robots_cache:
            rp = RobotFileParser()
            try:
                rp.set_url(robots_url)
                rp.read()
                self.robots_cache[domain] = rp
            except Exception as e:
                logger.warning("Failed to fetch robots.txt", domain=domain, error=str(e))
                # If we can't fetch robots.txt, assume allowed but be conservative
                return True

        return self.robots_cache[domain].can_fetch("NewsClaimsMonitor", url)

    def extract(self, url: str, check_robots: bool = True) -> ExtractedContent | None:
        """
        Extract article content from URL.

        Args:
            url: Article URL
            check_robots: Whether to check robots.txt first

        Returns:
            ExtractedContent or None if extraction fails
        """
        logger.info("Extracting article", url=url)
        domain = self._get_domain(url)

        # Check robots.txt
        if check_robots and not self._check_robots_txt(url):
            logger.info("URL disallowed by robots.txt", url=url)
            return None

        # Respect rate limiting
        self._wait_for_rate_limit(domain)

        # Fetch the page
        try:
            response = self.client.get(url)
            response.raise_for_status()
        except httpx.HTTPError as e:
            logger.error("Failed to fetch article", url=url, error=str(e))
            return None

        html = response.text

        # Extract text content
        text = self._extract_text(html, url)
        if not text:
            logger.warning("Failed to extract text", url=url)
            return None

        # Create hash of full content
        content_hash = hashlib.sha256(text.encode()).hexdigest()

        # Create snippet (first N characters, respecting word boundaries)
        snippet = self._create_snippet(text, self.max_snippet_length)

        return ExtractedContent(
            snippet=snippet,
            content_hash=content_hash,
            full_text_length=len(text),
        )

    def _extract_text(self, html: str, url: str) -> str | None:
        """
        Extract main text content from HTML.

        Args:
            html: HTML content
            url: Source URL (for context)

        Returns:
            Extracted text or None
        """
        # Try trafilatura first (better quality)
        if HAS_TRAFILATURA:
            text = trafilatura.extract(
                html,
                include_comments=False,
                include_tables=False,
                no_fallback=False,
            )
            if text:
                return text.strip()

        # Fallback to readability-lxml
        if HAS_READABILITY:
            try:
                doc = Document(html)
                # Get summary and strip HTML
                summary = doc.summary()
                # Simple HTML tag stripping
                import re

                text = re.sub(r"<[^>]+>", "", summary)
                text = re.sub(r"\s+", " ", text).strip()
                if text:
                    return text
            except Exception as e:
                logger.warning("Readability extraction failed", url=url, error=str(e))

        return None

    def _create_snippet(self, text: str, max_length: int) -> str:
        """
        Create a snippet from text, respecting word boundaries.

        Args:
            text: Full text
            max_length: Maximum snippet length

        Returns:
            Truncated snippet
        """
        if len(text) <= max_length:
            return text

        # Find the last space before max_length
        truncated = text[:max_length]
        last_space = truncated.rfind(" ")

        if last_space > max_length * 0.8:  # Only use if not too short
            truncated = truncated[:last_space]

        return truncated.strip() + "..."

    def close(self) -> None:
        """Close the HTTP client."""
        if self._client:
            self._client.close()
            self._client = None

    def __enter__(self) -> "ArticleExtractor":
        return self

    def __exit__(self, *args) -> None:
        self.close()
