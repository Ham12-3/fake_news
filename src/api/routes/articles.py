"""Article endpoints."""

from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import and_
from sqlalchemy.orm import Session

from src.database import get_db
from src.models import Article, Outlet

router = APIRouter()


class OutletResponse(BaseModel):
    """Outlet information."""

    id: int
    name: str
    domain: str

    class Config:
        from_attributes = True


class ArticleResponse(BaseModel):
    """Article response model."""

    id: int
    outlet_id: int
    outlet: OutletResponse | None
    url: str
    canonical_url: str | None
    title: str
    published_at: datetime | None
    fetched_at: datetime
    snippet: str | None
    processed: bool

    class Config:
        from_attributes = True


class ArticleListResponse(BaseModel):
    """Paginated article list response."""

    items: list[ArticleResponse]
    total: int
    page: int
    page_size: int


@router.get("", response_model=ArticleListResponse)
def get_articles(
    date: date | None = Query(None, description="Filter by publication date (YYYY-MM-DD)"),
    outlet_id: int | None = Query(None, description="Filter by outlet ID"),
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(20, ge=1, le=100, description="Items per page"),
    db: Session = Depends(get_db),
) -> ArticleListResponse:
    """
    Get articles with optional filtering by date and outlet.

    Args:
        date: Filter by publication date
        outlet_id: Filter by outlet
        page: Page number (1-indexed)
        page_size: Number of items per page

    Returns:
        Paginated list of articles
    """
    query = db.query(Article)

    # Apply filters
    if date:
        date_start = datetime.combine(date, datetime.min.time())
        date_end = date_start + timedelta(days=1)
        query = query.filter(
            and_(
                Article.published_at >= date_start,
                Article.published_at < date_end,
            )
        )

    if outlet_id:
        query = query.filter(Article.outlet_id == outlet_id)

    # Get total count
    total = query.count()

    # Apply pagination
    offset = (page - 1) * page_size
    articles = (
        query.order_by(Article.published_at.desc())
        .offset(offset)
        .limit(page_size)
        .all()
    )

    # Load outlets
    for article in articles:
        article.outlet = db.query(Outlet).get(article.outlet_id)

    return ArticleListResponse(
        items=articles,
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{article_id}", response_model=ArticleResponse)
def get_article(
    article_id: int,
    db: Session = Depends(get_db),
) -> ArticleResponse:
    """
    Get a specific article by ID.

    Args:
        article_id: Article ID

    Returns:
        Article details
    """
    article = db.query(Article).get(article_id)

    if not article:
        raise HTTPException(status_code=404, detail="Article not found")

    article.outlet = db.query(Outlet).get(article.outlet_id)
    return article
