"""SQLAlchemy models for News and Claims Monitor."""

from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from src.config import get_settings

settings = get_settings()


class Base(DeclarativeBase):
    """Base class for all models."""

    pass


class Outlet(Base):
    """News outlet/publisher."""

    __tablename__ = "outlets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    domain: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    # Relationships
    feeds: Mapped[list["Feed"]] = relationship("Feed", back_populates="outlet")
    articles: Mapped[list["Article"]] = relationship("Article", back_populates="outlet")


class Feed(Base):
    """RSS feed for an outlet."""

    __tablename__ = "feeds"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    outlet_id: Mapped[int] = mapped_column(Integer, ForeignKey("outlets.id"), nullable=False)
    url: Mapped[str] = mapped_column(String(512), nullable=False, unique=True)
    name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_fetched_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    # Relationships
    outlet: Mapped["Outlet"] = relationship("Outlet", back_populates="feeds")


class Article(Base):
    """News article."""

    __tablename__ = "articles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    outlet_id: Mapped[int] = mapped_column(Integer, ForeignKey("outlets.id"), nullable=False)
    feed_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("feeds.id"), nullable=True)
    url: Mapped[str] = mapped_column(String(1024), nullable=False)
    canonical_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    snippet: Mapped[str | None] = mapped_column(Text, nullable=True)  # Max 1000 chars
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)  # SHA256 hex
    embedding: Mapped[list[float] | None] = mapped_column(
        Vector(settings.embedding_dimensions), nullable=True
    )
    processed: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    # Relationships
    outlet: Mapped["Outlet"] = relationship("Outlet", back_populates="articles")
    claims: Mapped[list["Claim"]] = relationship("Claim", back_populates="article")
    cluster_memberships: Mapped[list["ClusterArticle"]] = relationship(
        "ClusterArticle", back_populates="article"
    )

    __table_args__ = (
        UniqueConstraint("canonical_url", name="uq_article_canonical_url"),
        Index("ix_article_published_at", "published_at"),
        Index("ix_article_outlet_title_date", "outlet_id", "title", "published_at"),
    )


class Cluster(Base):
    """Story cluster - groups related articles."""

    __tablename__ = "clusters"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    label: Mapped[str | None] = mapped_column(String(255), nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    article_count: Mapped[int] = mapped_column(Integer, default=0)
    outlet_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    # Relationships
    article_memberships: Mapped[list["ClusterArticle"]] = relationship(
        "ClusterArticle", back_populates="cluster"
    )

    __table_args__ = (Index("ix_cluster_date", "date"),)


class ClusterArticle(Base):
    """Many-to-many relationship between clusters and articles."""

    __tablename__ = "cluster_articles"

    cluster_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("clusters.id"), primary_key=True
    )
    article_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("articles.id"), primary_key=True
    )
    similarity_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    # Relationships
    cluster: Mapped["Cluster"] = relationship("Cluster", back_populates="article_memberships")
    article: Mapped["Article"] = relationship("Article", back_populates="cluster_memberships")


class Claim(Base):
    """Extracted factual claim from an article."""

    __tablename__ = "claims"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    article_id: Mapped[int] = mapped_column(Integer, ForeignKey("articles.id"), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[list[float] | None] = mapped_column(
        Vector(settings.embedding_dimensions), nullable=True
    )
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    # Relationships
    article: Mapped["Article"] = relationship("Article", back_populates="claims")
    group_memberships: Mapped[list["ClaimGroupClaim"]] = relationship(
        "ClaimGroupClaim", back_populates="claim"
    )


class ClaimGroup(Base):
    """Group of similar claims."""

    __tablename__ = "claim_groups"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    representative_claim_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("claims.id"), nullable=True
    )
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    claim_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    # Relationships
    claim_memberships: Mapped[list["ClaimGroupClaim"]] = relationship(
        "ClaimGroupClaim", back_populates="group"
    )


class ClaimGroupClaim(Base):
    """Many-to-many relationship between claim groups and claims."""

    __tablename__ = "claim_group_claims"

    group_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("claim_groups.id"), primary_key=True
    )
    claim_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("claims.id"), primary_key=True
    )
    similarity_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    # Relationships
    group: Mapped["ClaimGroup"] = relationship("ClaimGroup", back_populates="claim_memberships")
    claim: Mapped["Claim"] = relationship("Claim", back_populates="group_memberships")
