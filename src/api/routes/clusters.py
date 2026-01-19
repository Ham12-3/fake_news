"""Cluster endpoints."""

from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import and_
from sqlalchemy.orm import Session

from src.database import get_db
from src.models import Article, Claim, Cluster, ClusterArticle, Outlet

router = APIRouter()


class ClusterSummaryResponse(BaseModel):
    """Cluster summary for list view."""

    id: int
    date: datetime
    label: str | None
    summary: str | None
    article_count: int
    outlet_count: int
    created_at: datetime

    class Config:
        from_attributes = True


class ClusterListResponse(BaseModel):
    """Paginated cluster list response."""

    items: list[ClusterSummaryResponse]
    total: int
    page: int
    page_size: int


class ArticleInClusterResponse(BaseModel):
    """Article within a cluster."""

    id: int
    title: str
    url: str
    published_at: datetime | None
    outlet_name: str
    outlet_domain: str
    snippet: str | None

    class Config:
        from_attributes = True


class ClaimInClusterResponse(BaseModel):
    """Claim associated with a cluster's articles."""

    id: int
    text: str
    article_id: int
    article_title: str
    confidence: float | None

    class Config:
        from_attributes = True


class ClusterDetailResponse(BaseModel):
    """Detailed cluster response."""

    id: int
    date: datetime
    label: str | None
    summary: str | None
    article_count: int
    outlet_count: int
    created_at: datetime
    articles: list[ArticleInClusterResponse]
    outlets: list[str]
    top_claims: list[ClaimInClusterResponse]

    class Config:
        from_attributes = True


@router.get("", response_model=ClusterListResponse)
def get_clusters(
    date: date | None = Query(None, description="Filter by date (YYYY-MM-DD)"),
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(20, ge=1, le=100, description="Items per page"),
    db: Session = Depends(get_db),
) -> ClusterListResponse:
    """
    Get clusters with optional filtering by date.

    Args:
        date: Filter by cluster date
        page: Page number (1-indexed)
        page_size: Number of items per page

    Returns:
        Paginated list of clusters
    """
    query = db.query(Cluster)

    # Apply date filter
    if date:
        date_start = datetime.combine(date, datetime.min.time())
        date_end = date_start + timedelta(days=1)
        query = query.filter(
            and_(
                Cluster.date >= date_start,
                Cluster.date < date_end,
            )
        )

    # Get total count
    total = query.count()

    # Apply pagination and ordering
    offset = (page - 1) * page_size
    clusters = (
        query.order_by(Cluster.article_count.desc(), Cluster.created_at.desc())
        .offset(offset)
        .limit(page_size)
        .all()
    )

    return ClusterListResponse(
        items=clusters,
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{cluster_id}", response_model=ClusterDetailResponse)
def get_cluster(
    cluster_id: int,
    db: Session = Depends(get_db),
) -> ClusterDetailResponse:
    """
    Get detailed information about a specific cluster.

    Args:
        cluster_id: Cluster ID

    Returns:
        Detailed cluster information with articles and claims
    """
    cluster = db.query(Cluster).get(cluster_id)

    if not cluster:
        raise HTTPException(status_code=404, detail="Cluster not found")

    # Get articles in cluster
    memberships = (
        db.query(ClusterArticle)
        .filter(ClusterArticle.cluster_id == cluster_id)
        .all()
    )

    article_ids = [m.article_id for m in memberships]
    articles = db.query(Article).filter(Article.id.in_(article_ids)).all()

    # Build article responses with outlet info
    article_responses = []
    outlets = set()
    for article in articles:
        outlet = db.query(Outlet).get(article.outlet_id)
        outlets.add(outlet.name)
        article_responses.append(
            ArticleInClusterResponse(
                id=article.id,
                title=article.title,
                url=article.url,
                published_at=article.published_at,
                outlet_name=outlet.name,
                outlet_domain=outlet.domain,
                snippet=article.snippet,
            )
        )

    # Sort articles by published date
    article_responses.sort(key=lambda a: a.published_at or datetime.min, reverse=True)

    # Get top claims from cluster articles
    claims = (
        db.query(Claim)
        .filter(Claim.article_id.in_(article_ids))
        .order_by(Claim.confidence.desc())
        .limit(10)
        .all()
    )

    claim_responses = []
    for claim in claims:
        article = next((a for a in articles if a.id == claim.article_id), None)
        claim_responses.append(
            ClaimInClusterResponse(
                id=claim.id,
                text=claim.text,
                article_id=claim.article_id,
                article_title=article.title if article else "Unknown",
                confidence=claim.confidence,
            )
        )

    return ClusterDetailResponse(
        id=cluster.id,
        date=cluster.date,
        label=cluster.label,
        summary=cluster.summary,
        article_count=cluster.article_count,
        outlet_count=cluster.outlet_count,
        created_at=cluster.created_at,
        articles=article_responses,
        outlets=sorted(outlets),
        top_claims=claim_responses,
    )
