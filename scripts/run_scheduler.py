#!/usr/bin/env python
"""Run the RQ scheduler for periodic tasks."""

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

import structlog
from redis import Redis
from rq import Queue
from rq_scheduler import Scheduler

from src.config import get_settings

# Configure logging
structlog.configure(
    processors=[
        structlog.stdlib.filter_by_level,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.UnicodeDecoder(),
        structlog.dev.ConsoleRenderer(),
    ],
    wrapper_class=structlog.stdlib.BoundLogger,
    context_class=dict,
    logger_factory=structlog.stdlib.LoggerFactory(),
    cache_logger_on_first_use=True,
)

logger = structlog.get_logger(__name__)


def main():
    """Start the RQ scheduler with periodic tasks."""
    settings = get_settings()
    redis_conn = Redis.from_url(settings.redis_url)
    queue = Queue(connection=redis_conn)
    scheduler = Scheduler(queue=queue, connection=redis_conn)

    # Clear existing scheduled jobs
    for job in scheduler.get_jobs():
        scheduler.cancel(job)
        logger.info("Cancelled existing job", job_id=job.id)

    # Schedule ingestion pipeline every 15 minutes
    scheduler.schedule(
        scheduled_time=datetime.now(timezone.utc) + timedelta(seconds=10),  # Start after 10 seconds
        func="src.worker.tasks.run_full_pipeline",
        interval=settings.ingestion_interval_minutes * 60,
        repeat=None,  # Repeat forever
        queue_name="default",
    )
    logger.info(
        "Scheduled full pipeline",
        interval_minutes=settings.ingestion_interval_minutes,
    )

    logger.info("Starting scheduler")
    scheduler.run()


if __name__ == "__main__":
    main()
