"""Claim endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from src.database import get_db
from src.models import Article, Claim, ClaimGroup, ClaimGroupClaim, Outlet
from src.processing import EmbeddingGenerator

router = APIRouter()


class ClaimArticleResponse(BaseModel):
    """Article associated with a claim."""

    id: int
    title: str
    url: str
    outlet_name: str

    class Config:
        from_attributes = True


class ClaimResponse(BaseModel):
    """Claim response model."""

    id: int
    article_id: int
    text: str
    confidence: float | None
    article: ClaimArticleResponse | None
    group_id: int | None

    class Config:
        from_attributes = True


class ClaimSearchResponse(BaseModel):
    """Claim search results."""

    items: list[ClaimResponse]
    total: int
    query: str


@router.get("", response_model=ClaimSearchResponse)
def search_claims(
    query: str = Query(..., min_length=3, description="Search query"),
    limit: int = Query(20, ge=1, le=100, description="Maximum results"),
    use_semantic: bool = Query(True, description="Use semantic search"),
    db: Session = Depends(get_db),
) -> ClaimSearchResponse:
    """
    Search claims by text or semantic similarity.

    Args:
        query: Search query
        limit: Maximum number of results
        use_semantic: Whether to use embedding-based semantic search

    Returns:
        Matching claims
    """
    if use_semantic:
        # Semantic search using embeddings
        try:
            embedding_gen = EmbeddingGenerator()
            query_embedding = embedding_gen.generate_single(query)
            embedding_str = "[" + ",".join(str(x) for x in query_embedding) + "]"

            sql = text(
                """
                SELECT id, text, article_id, confidence,
                       1 - (embedding <=> :embedding::vector) as similarity
                FROM claims
                WHERE embedding IS NOT NULL
                ORDER BY embedding <=> :embedding::vector
                LIMIT :limit
                """
            )

            result = db.execute(sql, {"embedding": embedding_str, "limit": limit})
            claim_ids = [row.id for row in result]

        except Exception:
            # Fallback to text search if embedding fails
            claims = (
                db.query(Claim)
                .filter(Claim.text.ilike(f"%{query}%"))
                .limit(limit)
                .all()
            )
            claim_ids = [c.id for c in claims]
    else:
        # Text-based search
        claims = (
            db.query(Claim)
            .filter(Claim.text.ilike(f"%{query}%"))
            .limit(limit)
            .all()
        )
        claim_ids = [c.id for c in claims]

    # Fetch full claim objects with related data
    claims = db.query(Claim).filter(Claim.id.in_(claim_ids)).all()

    claim_responses = []
    for claim in claims:
        article = db.query(Article).get(claim.article_id)
        outlet = db.query(Outlet).get(article.outlet_id) if article else None

        # Get group ID if exists
        membership = (
            db.query(ClaimGroupClaim)
            .filter(ClaimGroupClaim.claim_id == claim.id)
            .first()
        )

        claim_responses.append(
            ClaimResponse(
                id=claim.id,
                article_id=claim.article_id,
                text=claim.text,
                confidence=claim.confidence,
                article=ClaimArticleResponse(
                    id=article.id,
                    title=article.title,
                    url=article.url,
                    outlet_name=outlet.name if outlet else "Unknown",
                )
                if article
                else None,
                group_id=membership.group_id if membership else None,
            )
        )

    return ClaimSearchResponse(
        items=claim_responses,
        total=len(claim_responses),
        query=query,
    )


@router.get("/{claim_id}", response_model=ClaimResponse)
def get_claim(
    claim_id: int,
    db: Session = Depends(get_db),
) -> ClaimResponse:
    """
    Get a specific claim by ID.

    Args:
        claim_id: Claim ID

    Returns:
        Claim details
    """
    claim = db.query(Claim).get(claim_id)

    if not claim:
        raise HTTPException(status_code=404, detail="Claim not found")

    article = db.query(Article).get(claim.article_id)
    outlet = db.query(Outlet).get(article.outlet_id) if article else None

    membership = (
        db.query(ClaimGroupClaim)
        .filter(ClaimGroupClaim.claim_id == claim.id)
        .first()
    )

    return ClaimResponse(
        id=claim.id,
        article_id=claim.article_id,
        text=claim.text,
        confidence=claim.confidence,
        article=ClaimArticleResponse(
            id=article.id,
            title=article.title,
            url=article.url,
            outlet_name=outlet.name if outlet else "Unknown",
        )
        if article
        else None,
        group_id=membership.group_id if membership else None,
    )
