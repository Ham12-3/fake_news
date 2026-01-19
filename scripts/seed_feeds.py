#!/usr/bin/env python
"""Seed the database with feeds from feeds.yaml configuration."""

import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

import structlog
import yaml

from src.config import get_settings
from src.database import get_db_session
from src.models import Feed, Outlet

# Configure logging
structlog.configure(
    processors=[
        structlog.stdlib.filter_by_level,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.dev.ConsoleRenderer(),
    ],
    wrapper_class=structlog.stdlib.BoundLogger,
    context_class=dict,
    logger_factory=structlog.stdlib.LoggerFactory(),
    cache_logger_on_first_use=True,
)

logger = structlog.get_logger(__name__)


def seed_feeds():
    """Load feeds from config and insert into database."""
    settings = get_settings()
    config_path = settings.feeds_config_path

    logger.info("Loading feeds config", path=str(config_path))

    with open(config_path) as f:
        config = yaml.safe_load(f)

    db = get_db_session()

    outlets_created = 0
    feeds_created = 0
    feeds_skipped = 0

    try:
        for feed_data in config.get("feeds", []):
            # Get or create outlet
            outlet = db.query(Outlet).filter(Outlet.domain == feed_data["domain"]).first()
            if not outlet:
                outlet = Outlet(
                    name=feed_data["outlet"],
                    domain=feed_data["domain"],
                )
                db.add(outlet)
                db.flush()
                outlets_created += 1
                logger.info("Created outlet", name=outlet.name, domain=outlet.domain)

            # Check if feed exists
            existing_feed = db.query(Feed).filter(Feed.url == feed_data["url"]).first()
            if existing_feed:
                feeds_skipped += 1
                continue

            # Create feed
            feed = Feed(
                outlet_id=outlet.id,
                url=feed_data["url"],
                name=feed_data["name"],
                active=True,
            )
            db.add(feed)
            feeds_created += 1
            logger.info("Created feed", name=feed.name, url=feed.url)

        db.commit()

    finally:
        db.close()

    logger.info(
        "Seeding complete",
        outlets_created=outlets_created,
        feeds_created=feeds_created,
        feeds_skipped=feeds_skipped,
    )


if __name__ == "__main__":
    seed_feeds()
