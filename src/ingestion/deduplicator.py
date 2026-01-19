"""Article deduplication logic."""

from datetime import datetime

import structlog
from sqlalchemy import and_, func
from sqlalchemy.orm import Session

from src.models import Article, Outlet

logger = structlog.get_logger(__name__)


class Deduplicator:
    """Handles article deduplication by URL and content."""

    def __init__(self, db: Session):
        """
        Initialize deduplicator.

        Args:
            db: Database session
        """
        self.db = db

    def is_duplicate_by_url(self, canonical_url: str) -> bool:
        """
        Check if article with same canonical URL exists.

        Args:
            canonical_url: Canonical URL to check

        Returns:
            True if duplicate exists
        """
        exists = (
            self.db.query(Article)
            .filter(Article.canonical_url == canonical_url)
            .first()
            is not None
        )
        return exists

    def is_duplicate_by_title_outlet_date(
        self,
        title: str,
        outlet_id: int,
        published_at: datetime | None,
    ) -> bool:
        """
        Check if article with same title, outlet, and date exists.

        This catches duplicate articles that may have different URLs
        (e.g., tracking parameters, URL changes).

        Args:
            title: Article title
            outlet_id: Outlet ID
            published_at: Publication date

        Returns:
            True if duplicate exists
        """
        # Normalize title for comparison
        normalized_title = self._normalize_title(title)

        # Query for similar articles
        query = self.db.query(Article).filter(
            and_(
                Article.outlet_id == outlet_id,
                func.lower(Article.title) == normalized_title.lower(),
            )
        )

        # If we have a date, also check that
        if published_at:
            # Check same day
            date_start = published_at.replace(hour=0, minute=0, second=0, microsecond=0)
            date_end = published_at.replace(hour=23, minute=59, second=59, microsecond=999999)
            query = query.filter(
                and_(
                    Article.published_at >= date_start,
                    Article.published_at <= date_end,
                )
            )

        return query.first() is not None

    def is_duplicate_by_content_hash(self, content_hash: str) -> bool:
        """
        Check if article with same content hash exists.

        Args:
            content_hash: SHA256 hash of article content

        Returns:
            True if duplicate exists
        """
        if not content_hash:
            return False

        exists = (
            self.db.query(Article)
            .filter(Article.content_hash == content_hash)
            .first()
            is not None
        )
        return exists

    def is_duplicate(
        self,
        canonical_url: str,
        title: str,
        outlet_id: int,
        published_at: datetime | None,
        content_hash: str | None = None,
    ) -> bool:
        """
        Check all deduplication criteria.

        Args:
            canonical_url: Canonical URL
            title: Article title
            outlet_id: Outlet ID
            published_at: Publication date
            content_hash: Content hash (optional)

        Returns:
            True if article is a duplicate
        """
        # Check URL first (most common case)
        if self.is_duplicate_by_url(canonical_url):
            logger.debug("Duplicate by URL", url=canonical_url)
            return True

        # Check title + outlet + date
        if self.is_duplicate_by_title_outlet_date(title, outlet_id, published_at):
            logger.debug("Duplicate by title/outlet/date", title=title)
            return True

        # Check content hash if available
        if content_hash and self.is_duplicate_by_content_hash(content_hash):
            logger.debug("Duplicate by content hash", hash=content_hash[:16])
            return True

        return False

    def _normalize_title(self, title: str) -> str:
        """
        Normalize title for comparison.

        Args:
            title: Original title

        Returns:
            Normalized title
        """
        # Remove extra whitespace
        title = " ".join(title.split())
        # Remove common suffixes like " - BBC News"
        common_suffixes = [
            " - BBC News",
            " | The Guardian",
            " | Reuters",
            " - Sky News",
            " | Al Jazeera",
            " - NPR",
        ]
        for suffix in common_suffixes:
            if title.endswith(suffix):
                title = title[: -len(suffix)]
        return title.strip()

    def get_or_create_outlet(self, name: str, domain: str) -> Outlet:
        """
        Get existing outlet or create new one.

        Args:
            name: Outlet name
            domain: Outlet domain

        Returns:
            Outlet instance
        """
        outlet = self.db.query(Outlet).filter(Outlet.domain == domain).first()

        if not outlet:
            outlet = Outlet(name=name, domain=domain)
            self.db.add(outlet)
            self.db.flush()
            logger.info("Created new outlet", name=name, domain=domain)

        return outlet
