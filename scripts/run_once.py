#!/usr/bin/env python
"""Run the full pipeline once (useful for testing or manual execution)."""

import argparse
import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

import structlog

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


def main():
    """Run pipeline components based on arguments."""
    parser = argparse.ArgumentParser(description="Run pipeline components manually")
    parser.add_argument(
        "component",
        choices=["all", "ingest", "extract", "process", "cluster"],
        default="all",
        help="Pipeline component to run",
    )
    args = parser.parse_args()

    from src.worker.tasks import (
        run_article_extraction,
        run_clustering_pipeline,
        run_full_pipeline,
        run_ingestion_pipeline,
        run_processing_pipeline,
    )

    if args.component == "all":
        logger.info("Running full pipeline")
        results = run_full_pipeline()
        logger.info("Pipeline complete", results=results)

    elif args.component == "ingest":
        logger.info("Running ingestion")
        results = run_ingestion_pipeline()
        logger.info("Ingestion complete", **results)

    elif args.component == "extract":
        logger.info("Running article extraction")
        results = run_article_extraction()
        logger.info("Extraction complete", **results)

    elif args.component == "process":
        logger.info("Running processing")
        results = run_processing_pipeline()
        logger.info("Processing complete", **results)

    elif args.component == "cluster":
        logger.info("Running clustering")
        results = run_clustering_pipeline()
        logger.info("Clustering complete", **results)


if __name__ == "__main__":
    main()
