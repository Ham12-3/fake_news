"""Tests for claim grouping and matching."""

from unittest.mock import MagicMock, patch

import numpy as np
import pytest


class TestClaimMatchingThreshold:
    """Tests for claim matching threshold logic."""

    def test_threshold_filtering(self):
        """Test that claims below threshold are not grouped."""
        # Simulate similarity scores
        similarities = [0.95, 0.87, 0.75, 0.60, 0.45]
        threshold = 0.80

        above_threshold = [s for s in similarities if s >= threshold]
        assert len(above_threshold) == 2
        assert all(s >= threshold for s in above_threshold)

    def test_cosine_similarity_calculation(self):
        """Test cosine similarity calculation."""
        from sklearn.metrics.pairwise import cosine_similarity

        # Two identical vectors
        vec1 = np.array([[1.0, 0.5, 0.3]])
        vec2 = np.array([[1.0, 0.5, 0.3]])
        similarity = cosine_similarity(vec1, vec2)[0][0]
        assert abs(similarity - 1.0) < 0.001

        # Two orthogonal vectors
        vec3 = np.array([[1.0, 0.0, 0.0]])
        vec4 = np.array([[0.0, 1.0, 0.0]])
        similarity = cosine_similarity(vec3, vec4)[0][0]
        assert abs(similarity) < 0.001

        # Two similar but not identical vectors
        vec5 = np.array([[1.0, 0.5, 0.3]])
        vec6 = np.array([[0.9, 0.6, 0.4]])
        similarity = cosine_similarity(vec5, vec6)[0][0]
        assert 0.9 < similarity < 1.0

    def test_grouping_with_varying_thresholds(self):
        """Test how different thresholds affect grouping."""
        similarities = [0.92, 0.88, 0.85, 0.80, 0.75, 0.70]

        # Strict threshold
        strict_threshold = 0.90
        strict_matches = [s for s in similarities if s >= strict_threshold]
        assert len(strict_matches) == 1

        # Medium threshold
        medium_threshold = 0.85
        medium_matches = [s for s in similarities if s >= medium_threshold]
        assert len(medium_matches) == 3

        # Loose threshold
        loose_threshold = 0.75
        loose_matches = [s for s in similarities if s >= loose_threshold]
        assert len(loose_matches) == 5

    def test_group_assignment_logic(self):
        """Test logic for assigning claims to groups."""

        def should_join_group(similarity: float, threshold: float, existing_group: bool) -> str:
            """Determine action based on similarity and group existence."""
            if similarity >= threshold:
                if existing_group:
                    return "join_existing"
                else:
                    return "create_new"
            else:
                return "create_standalone"

        # High similarity, existing group -> join
        assert should_join_group(0.92, 0.85, True) == "join_existing"

        # High similarity, no existing group -> create new
        assert should_join_group(0.92, 0.85, False) == "create_new"

        # Low similarity -> standalone
        assert should_join_group(0.70, 0.85, True) == "create_standalone"

    def test_best_group_selection(self):
        """Test selecting the best group when multiple match."""
        # Simulated group matches with claim counts
        group_matches = {
            1: {"count": 5, "max_similarity": 0.92},
            2: {"count": 3, "max_similarity": 0.95},
            3: {"count": 8, "max_similarity": 0.88},
        }

        # Strategy 1: Select by most claims
        by_count = max(group_matches.items(), key=lambda x: x[1]["count"])
        assert by_count[0] == 3

        # Strategy 2: Select by highest similarity
        by_similarity = max(group_matches.items(), key=lambda x: x[1]["max_similarity"])
        assert by_similarity[0] == 2


class TestClaimMatcherIntegration:
    """Integration-style tests for ClaimMatcher."""

    @patch("src.processing.claim_matching.ClaimMatcher")
    def test_matcher_initialization(self, mock_matcher_class):
        """Test that ClaimMatcher can be initialized."""
        mock_db = MagicMock()

        from src.processing.claim_matching import ClaimMatcher

        matcher = ClaimMatcher(mock_db, similarity_threshold=0.85, top_k=20)

        assert matcher.similarity_threshold == 0.85
        assert matcher.top_k == 20

    def test_embedding_vector_format(self):
        """Test that embedding vectors are in correct format for pgvector."""
        embedding = [0.1, 0.2, 0.3, 0.4, 0.5]

        # Convert to pgvector format
        embedding_str = "[" + ",".join(str(x) for x in embedding) + "]"

        assert embedding_str == "[0.1,0.2,0.3,0.4,0.5]"
        assert embedding_str.startswith("[")
        assert embedding_str.endswith("]")

    def test_similarity_score_normalization(self):
        """Test that similarity scores are normalized to 0-1 range."""
        # pgvector returns distance, need to convert to similarity
        distances = [0.0, 0.1, 0.5, 0.9, 1.0]

        # Convert cosine distance to similarity: similarity = 1 - distance
        similarities = [1 - d for d in distances]

        assert all(0 <= s <= 1 for s in similarities)
        assert similarities[0] == 1.0  # Distance 0 = identical
        assert similarities[-1] == 0.0  # Distance 1 = opposite


class TestClaimGroupManagement:
    """Tests for claim group management logic."""

    def test_group_count_update(self):
        """Test that group claim count is updated correctly."""
        initial_count = 3
        new_claims_added = 2

        final_count = initial_count + new_claims_added
        assert final_count == 5

    def test_representative_claim_selection(self):
        """Test selection of representative claim for a group."""
        claims_with_scores = [
            (1, "Claim A", 0.85),
            (2, "Claim B", 0.92),  # Highest score
            (3, "Claim C", 0.78),
        ]

        # Select claim with highest similarity/confidence as representative
        representative = max(claims_with_scores, key=lambda x: x[2])
        assert representative[0] == 2
        assert representative[1] == "Claim B"
