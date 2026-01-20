"""Background tasks for news ingestion and processing."""

from datetime import datetime

import structlog
from sqlalchemy.orm import Session

from src.config import get_settings
from src.database import get_db_session
from src.ingestion import ArticleExtractor, Deduplicator, RSSFetcher
from src.models import Article, Claim, Feed
from src.processing import ClaimExtractor, ClaimMatcher, EmbeddingGenerator, StoryClustering

logger = structlog.get_logger(__name__)
settings = get_settings()


def run_ingestion_pipeline() -> dict:
    """
    Run the RSS ingestion pipeline.

    Fetches all configured feeds, deduplicates, and stores new articles.

    Returns:
        Dictionary with ingestion statistics
    """
    logger.info("Starting ingestion pipeline")

    db = get_db_session()
    stats = {
        "feeds_processed": 0,
        "items_fetched": 0,
        "articles_created": 0,
        "duplicates_skipped": 0,
    }

    try:
        with RSSFetcher() as fetcher:
            feeds_config = fetcher.load_feeds_config()
            deduplicator = Deduplicator(db)

            for feed_config in feeds_config:
                try:
                    # Get or create outlet
                    outlet = deduplicator.get_or_create_outlet(
                        name=feed_config.outlet,
                        domain=feed_config.domain,
                    )

                    # Get or create feed record
                    feed = db.query(Feed).filter(Feed.url == feed_config.url).first()
                    if not feed:
                        feed = Feed(
                            outlet_id=outlet.id,
                            url=feed_config.url,
                            name=feed_config.name,
                            active=True,
                        )
                        db.add(feed)
                        db.flush()

                    # Fetch feed items
                    items = fetcher.fetch_feed(feed_config)
                    stats["feeds_processed"] += 1
                    stats["items_fetched"] += len(items)

                    # Process each item
                    for item in items:
                        # Check for duplicates
                        if deduplicator.is_duplicate(
                            canonical_url=item.canonical_url,
                            title=item.title,
                            outlet_id=outlet.id,
                            published_at=item.published_at,
                        ):
                            stats["duplicates_skipped"] += 1
                            continue

                        # Create article record
                        article = Article(
                            outlet_id=outlet.id,
                            feed_id=feed.id,
                            url=item.url,
                            canonical_url=item.canonical_url,
                            title=item.title,
                            published_at=item.published_at,
                            snippet=item.description,
                            processed=False,
                        )
                        db.add(article)
                        stats["articles_created"] += 1

                    # Update feed last fetched time
                    feed.last_fetched_at = datetime.utcnow()
                    db.commit()

                except Exception as e:
                    logger.error("Error processing feed", feed=feed_config.name, error=str(e))
                    db.rollback()
                    continue

    finally:
        db.close()

    logger.info("Ingestion pipeline complete", **stats)
    return stats


def run_article_extraction(article_ids: list[int] | None = None) -> dict:
    """
    Extract article content for articles without snippets.

    Args:
        article_ids: Specific article IDs to process (default: all without snippets)

    Returns:
        Dictionary with extraction statistics
    """
    logger.info("Starting article extraction")

    db = get_db_session()
    stats = {
        "articles_processed": 0,
        "extractions_successful": 0,
        "extractions_failed": 0,
    }

    try:
        # Get articles to process
        query = db.query(Article).filter(Article.snippet.is_(None))
        if article_ids:
            query = query.filter(Article.id.in_(article_ids))

        articles = query.limit(100).all()  # Process in batches

        with ArticleExtractor() as extractor:
            for article in articles:
                stats["articles_processed"] += 1

                try:
                    content = extractor.extract(article.url)
                    if content:
                        article.snippet = content.snippet
                        article.content_hash = content.content_hash
                        stats["extractions_successful"] += 1
                    else:
                        stats["extractions_failed"] += 1
                except Exception as e:
                    logger.error("Extraction failed", article_id=article.id, error=str(e))
                    stats["extractions_failed"] += 1

            db.commit()

    finally:
        db.close()

    logger.info("Article extraction complete", **stats)
    return stats


def run_processing_pipeline() -> dict:
    """
    Run the processing pipeline for unprocessed articles.

    Generates embeddings, extracts claims, and matches claims to groups.

    Returns:
        Dictionary with processing statistics
    """
    logger.info("Starting processing pipeline")

    db = get_db_session()
    stats = {
        "articles_processed": 0,
        "embeddings_generated": 0,
        "claims_extracted": 0,
        "claims_matched": 0,
    }

    try:
        # Get unprocessed articles with snippets
        articles = (
            db.query(Article)
            .filter(
                Article.processed == False,  # noqa: E712
                Article.snippet.isnot(None),
            )
            .limit(200)  # Process in batches (increased for faster catchup)
            .all()
        )

        if not articles:
            logger.info("No articles to process")
            return stats

        logger.info("Processing articles", count=len(articles))

        # Initialize processors
        embedding_gen = EmbeddingGenerator()
        claim_extractor = ClaimExtractor()
        claim_matcher = ClaimMatcher(db)

        for article in articles:
            # Store article_id before try block in case transaction fails
            article_id = article.id
            try:
                # Generate embedding for article
                text_for_embedding = f"{article.title}. {article.snippet or ''}"
                article.embedding = embedding_gen.generate_single(text_for_embedding)
                stats["embeddings_generated"] += 1

                # Extract claims
                claims = claim_extractor.extract_claims(article.snippet or article.title)

                for extracted_claim in claims:
                    # Create claim record
                    claim = Claim(
                        article_id=article.id,
                        text=extracted_claim.text,
                        confidence=extracted_claim.confidence,
                    )

                    # Generate embedding for claim
                    claim.embedding = embedding_gen.generate_single(claim.text)
                    db.add(claim)
                    db.flush()
                    stats["claims_extracted"] += 1

                    # Match claim to group
                    group = claim_matcher.process_new_claim(claim)
                    if group:
                        stats["claims_matched"] += 1

                # Mark article as processed
                article.processed = True
                stats["articles_processed"] += 1
                db.commit()  # Commit after each successful article

            except Exception as e:
                logger.error("Error processing article", article_id=article_id, error=str(e))
                db.rollback()  # Rollback failed transaction to allow next article to process
                continue

        db.commit()

    finally:
        db.close()

    logger.info("Processing pipeline complete", **stats)
    return stats


def run_clustering_pipeline(target_date: datetime | None = None) -> dict:
    """
    Run story clustering for a specific date.

    Args:
        target_date: Date to cluster (default: today)

    Returns:
        Dictionary with clustering statistics
    """
    if target_date is None:
        target_date = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)

    logger.info("Starting clustering pipeline", date=target_date.strftime("%Y-%m-%d"))

    db = get_db_session()
    stats = {
        "date": target_date.strftime("%Y-%m-%d"),
        "clusters_created": 0,
        "articles_clustered": 0,
    }

    try:
        clustering = StoryClustering(db)
        clusters = clustering.cluster_articles_for_date(target_date)

        stats["clusters_created"] = len(clusters)
        stats["articles_clustered"] = sum(c.article_count for c in clusters)

    finally:
        db.close()

    logger.info("Clustering pipeline complete", **stats)
    return stats


def run_full_pipeline() -> dict:
    """
    Run the complete pipeline: ingestion, extraction, processing, and clustering.

    Returns:
        Dictionary with combined statistics
    """
    logger.info("Starting full pipeline")

    results = {
        "ingestion": run_ingestion_pipeline(),
        "extraction": run_article_extraction(),
        "processing": run_processing_pipeline(),
        "clustering": run_clustering_pipeline(),
    }

    logger.info("Full pipeline complete", results=results)
    return results
