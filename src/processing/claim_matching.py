"""Claim matching and grouping using vector similarity."""

import numpy as np
import structlog
from sqlalchemy import text
from sqlalchemy.orm import Session

from src.config import get_settings
from src.models import Claim, ClaimGroup, ClaimGroupClaim

logger = structlog.get_logger(__name__)
settings = get_settings()


class ClaimMatcher:
    """Matches and groups similar claims using vector similarity."""

    def __init__(
        self,
        db: Session,
        similarity_threshold: float | None = None,
        top_k: int = 20,
    ):
        """
        Initialize claim matcher.

        Args:
            db: Database session
            similarity_threshold: Minimum cosine similarity for grouping
            top_k: Number of similar claims to retrieve
        """
        self.db = db
        self.similarity_threshold = similarity_threshold or settings.claim_similarity_threshold
        self.top_k = top_k

    def find_similar_claims(
        self,
        embedding: list[float],
        exclude_claim_id: int | None = None,
    ) -> list[tuple[Claim, float]]:
        """
        Find claims similar to the given embedding.

        Args:
            embedding: Query embedding
            exclude_claim_id: Claim ID to exclude from results

        Returns:
            List of (Claim, similarity_score) tuples
        """
        # Use pgvector's cosine similarity search
        # Note: pgvector uses <=> for cosine distance (1 - similarity)
        embedding_str = "[" + ",".join(str(x) for x in embedding) + "]"

        query = text(
            """
            SELECT id, text, article_id, embedding, confidence, created_at,
                   1 - (embedding <=> CAST(:embedding AS vector)) as similarity
            FROM claims
            WHERE embedding IS NOT NULL
            """
            + (f" AND id != {exclude_claim_id}" if exclude_claim_id else "")
            + """
            ORDER BY embedding <=> CAST(:embedding AS vector)
            LIMIT :limit
            """
        )

        result = self.db.execute(
            query,
            {"embedding": embedding_str, "limit": self.top_k},
        )

        similar_claims = []
        for row in result:
            claim = self.db.query(Claim).get(row.id)
            if claim:
                similar_claims.append((claim, float(row.similarity)))

        return similar_claims

    def match_claim_to_group(self, claim: Claim) -> ClaimGroup | None:
        """
        Match a claim to an existing group or create a new one.

        Args:
            claim: Claim to match

        Returns:
            ClaimGroup the claim was added to (or newly created)
        """
        if not claim.embedding:
            logger.warning("Claim has no embedding", claim_id=claim.id)
            return None

        # Find similar claims
        similar = self.find_similar_claims(claim.embedding, exclude_claim_id=claim.id)

        # Filter by threshold
        similar_above_threshold = [
            (c, score) for c, score in similar if score >= self.similarity_threshold
        ]

        if similar_above_threshold:
            # Find the group(s) that similar claims belong to
            existing_groups = {}
            for similar_claim, score in similar_above_threshold:
                # Check if this claim is in a group
                membership = (
                    self.db.query(ClaimGroupClaim)
                    .filter(ClaimGroupClaim.claim_id == similar_claim.id)
                    .first()
                )
                if membership:
                    if membership.group_id not in existing_groups:
                        existing_groups[membership.group_id] = []
                    existing_groups[membership.group_id].append((similar_claim, score))

            if existing_groups:
                # Add to the group with most similar claims
                best_group_id = max(existing_groups.keys(), key=lambda g: len(existing_groups[g]))
                best_score = max(s for _, s in existing_groups[best_group_id])

                group = self.db.query(ClaimGroup).get(best_group_id)
                if group:
                    self._add_claim_to_group(claim, group, best_score)
                    return group

            # No existing group found, but we have similar claims
            # Create new group with this claim and the most similar one
            best_similar, best_score = similar_above_threshold[0]
            group = self._create_group_with_claims([claim, best_similar], best_score)
            return group

        # No similar claims above threshold - create new group with just this claim
        group = self._create_group_with_claims([claim], 1.0)
        return group

    def _add_claim_to_group(
        self,
        claim: Claim,
        group: ClaimGroup,
        similarity_score: float,
    ) -> None:
        """Add a claim to an existing group."""
        # Check if already in group
        existing = (
            self.db.query(ClaimGroupClaim)
            .filter(
                ClaimGroupClaim.group_id == group.id,
                ClaimGroupClaim.claim_id == claim.id,
            )
            .first()
        )

        if existing:
            return

        membership = ClaimGroupClaim(
            group_id=group.id,
            claim_id=claim.id,
            similarity_score=similarity_score,
        )
        self.db.add(membership)

        # Update group count
        group.claim_count = (
            self.db.query(ClaimGroupClaim)
            .filter(ClaimGroupClaim.group_id == group.id)
            .count()
        ) + 1

        self.db.commit()
        logger.info(
            "Added claim to group",
            claim_id=claim.id,
            group_id=group.id,
            score=similarity_score,
        )

    def _create_group_with_claims(
        self,
        claims: list[Claim],
        initial_score: float,
    ) -> ClaimGroup:
        """Create a new group with the given claims."""
        # Create group
        group = ClaimGroup(
            representative_claim_id=claims[0].id if claims else None,
            claim_count=len(claims),
        )
        self.db.add(group)
        self.db.flush()

        # Add claims to group
        for claim in claims:
            membership = ClaimGroupClaim(
                group_id=group.id,
                claim_id=claim.id,
                similarity_score=initial_score,
            )
            self.db.add(membership)

        self.db.commit()
        logger.info("Created new claim group", group_id=group.id, claim_count=len(claims))
        return group

    def process_new_claim(self, claim: Claim) -> ClaimGroup | None:
        """
        Process a newly created claim by matching it to groups.

        Args:
            claim: New claim to process

        Returns:
            ClaimGroup the claim was added to
        """
        return self.match_claim_to_group(claim)

    def regroup_all_claims(self) -> int:
        """
        Re-process all claims and rebuild groups.

        This is useful for reclustering after threshold changes.

        Returns:
            Number of groups created
        """
        logger.info("Regrouping all claims")

        # Clear existing groups
        self.db.query(ClaimGroupClaim).delete()
        self.db.query(ClaimGroup).delete()
        self.db.commit()

        # Get all claims with embeddings
        claims = self.db.query(Claim).filter(Claim.embedding.isnot(None)).all()

        logger.info("Processing claims", count=len(claims))

        for claim in claims:
            self.match_claim_to_group(claim)

        group_count = self.db.query(ClaimGroup).count()
        logger.info("Regrouping complete", group_count=group_count)
        return group_count
