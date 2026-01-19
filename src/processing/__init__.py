"""Processing module for embeddings, clustering, and claims."""

from src.processing.claim_matching import ClaimMatcher
from src.processing.claims import ClaimExtractor
from src.processing.clustering import StoryClustering
from src.processing.embeddings import EmbeddingGenerator

__all__ = ["EmbeddingGenerator", "StoryClustering", "ClaimExtractor", "ClaimMatcher"]
