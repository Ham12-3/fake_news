"""Configuration management for News and Claims Monitor."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Database
    database_url: str = "postgresql://newsmonitor:newsmonitor_dev@localhost:5432/news_monitor"

    # Redis
    redis_url: str = "redis://localhost:6379/0"

    # Embedding configuration
    embedding_provider: Literal["local", "openai"] = "local"
    embedding_model: str = "all-MiniLM-L6-v2"
    embedding_dimensions: int = 384  # Default for all-MiniLM-L6-v2

    # OpenAI (optional)
    openai_api_key: str | None = None

    # LLM for enhanced processing (optional)
    llm_provider: str | None = None
    llm_model: str | None = None

    # Claim matching
    claim_similarity_threshold: float = 0.85

    # Clustering
    cluster_min_samples: int = 2
    cluster_min_cluster_size: int = 3

    # Rate limiting
    fetch_rate_limit: float = 1.0  # Requests per second

    # Logging
    log_level: str = "INFO"

    # Worker
    ingestion_interval_minutes: int = 15

    # Paths
    @property
    def project_root(self) -> Path:
        """Get project root directory."""
        return Path(__file__).parent.parent

    @property
    def feeds_config_path(self) -> Path:
        """Get feeds configuration file path."""
        return self.project_root / "config" / "feeds.yaml"


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()
