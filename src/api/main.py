"""FastAPI application main module."""

from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.api.routes import articles, claim_groups, claims, clusters, health
from src.config import get_settings

logger = structlog.get_logger(__name__)
settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan handler."""
    logger.info("Starting News and Claims Monitor API")
    yield
    logger.info("Shutting down News and Claims Monitor API")


app = FastAPI(
    title="News and Claims Monitor",
    description="API for monitoring news articles, clustering stories, and tracking claims",
    version="0.1.0",
    lifespan=lifespan,
)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Configure appropriately for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(health.router, tags=["Health"])
app.include_router(articles.router, prefix="/articles", tags=["Articles"])
app.include_router(clusters.router, prefix="/clusters", tags=["Clusters"])
app.include_router(claims.router, prefix="/claims", tags=["Claims"])
app.include_router(claim_groups.router, prefix="/claim-groups", tags=["Claim Groups"])
