"""Claim group endpoints."""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from src.database import get_db
from src.models import Article, Claim, ClaimGroup, ClaimGroupClaim, Outlet

router = APIRouter()


class OutletClaimInfo(BaseModel):
    """Outlet information with claim details."""

    outlet_name: str
    outlet_domain: str
    article_title: str
    article_url: str
    claim_text: str
    published_at: datetime | None

    class Config:
        from_attributes = True


class ClaimGroupSummaryResponse(BaseModel):
    """Claim group summary for list view."""

    id: int
    claim_count: int
    representative_text: str | None
    created_at: datetime

    class Config:
        from_attributes = True


class ClaimGroupListResponse(BaseModel):
    """Paginated claim group list response."""

    items: list[ClaimGroupSummaryResponse]
    total: int
    page: int
    page_size: int


class ClaimInGroupResponse(BaseModel):
    """Claim within a group."""

    id: int
    text: str
    article_id: int
    article_title: str
    article_url: str
    outlet_name: str
    similarity_score: float | None
    published_at: datetime | None

    class Config:
        from_attributes = True


class ClaimGroupDetailResponse(BaseModel):
    """Detailed claim group response."""

    id: int
    claim_count: int
    representative_text: str | None
    summary: str | None
    created_at: datetime
    claims: list[ClaimInGroupResponse]
    outlets: list[OutletClaimInfo]

    class Config:
        from_attributes = True


@router.get("", response_model=ClaimGroupListResponse)
def get_claim_groups(
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(20, ge=1, le=100, description="Items per page"),
    min_claims: int = Query(2, ge=1, description="Minimum claims in group"),
    db: Session = Depends(get_db),
) -> ClaimGroupListResponse:
    """
    Get claim groups with optional filtering.

    Args:
        page: Page number (1-indexed)
        page_size: Number of items per page
        min_claims: Minimum number of claims in group

    Returns:
        Paginated list of claim groups
    """
    query = db.query(ClaimGroup).filter(ClaimGroup.claim_count >= min_claims)

    # Get total count
    total = query.count()

    # Apply pagination and ordering
    offset = (page - 1) * page_size
    groups = (
        query.order_by(ClaimGroup.claim_count.desc(), ClaimGroup.created_at.desc())
        .offset(offset)
        .limit(page_size)
        .all()
    )

    # Build response with representative text
    items = []
    for group in groups:
        rep_text = None
        if group.representative_claim_id:
            rep_claim = db.query(Claim).get(group.representative_claim_id)
            if rep_claim:
                rep_text = rep_claim.text

        items.append(
            ClaimGroupSummaryResponse(
                id=group.id,
                claim_count=group.claim_count,
                representative_text=rep_text,
                created_at=group.created_at,
            )
        )

    return ClaimGroupListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{group_id}", response_model=ClaimGroupDetailResponse)
def get_claim_group(
    group_id: int,
    db: Session = Depends(get_db),
) -> ClaimGroupDetailResponse:
    """
    Get detailed information about a specific claim group.

    Shows which outlets repeated similar claims.

    Args:
        group_id: Claim group ID

    Returns:
        Detailed claim group information
    """
    group = db.query(ClaimGroup).get(group_id)

    if not group:
        raise HTTPException(status_code=404, detail="Claim group not found")

    # Get all claims in this group
    memberships = (
        db.query(ClaimGroupClaim)
        .filter(ClaimGroupClaim.group_id == group_id)
        .all()
    )

    claims_response = []
    outlets_info = []

    for membership in memberships:
        claim = db.query(Claim).get(membership.claim_id)
        if not claim:
            continue

        article = db.query(Article).get(claim.article_id)
        outlet = db.query(Outlet).get(article.outlet_id) if article else None

        claims_response.append(
            ClaimInGroupResponse(
                id=claim.id,
                text=claim.text,
                article_id=claim.article_id,
                article_title=article.title if article else "Unknown",
                article_url=article.url if article else "",
                outlet_name=outlet.name if outlet else "Unknown",
                similarity_score=membership.similarity_score,
                published_at=article.published_at if article else None,
            )
        )

        if outlet and article:
            outlets_info.append(
                OutletClaimInfo(
                    outlet_name=outlet.name,
                    outlet_domain=outlet.domain,
                    article_title=article.title,
                    article_url=article.url,
                    claim_text=claim.text,
                    published_at=article.published_at,
                )
            )

    # Sort claims by similarity
    claims_response.sort(key=lambda c: c.similarity_score or 0, reverse=True)

    # Sort outlets by published date
    outlets_info.sort(key=lambda o: o.published_at or datetime.min, reverse=True)

    # Get representative text
    rep_text = None
    if group.representative_claim_id:
        rep_claim = db.query(Claim).get(group.representative_claim_id)
        if rep_claim:
            rep_text = rep_claim.text

    return ClaimGroupDetailResponse(
        id=group.id,
        claim_count=group.claim_count,
        representative_text=rep_text,
        summary=group.summary,
        created_at=group.created_at,
        claims=claims_response,
        outlets=outlets_info,
    )
