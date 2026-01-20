"""Story clustering using embeddings."""

from datetime import datetime, timedelta

import numpy as np
import structlog
from sqlalchemy import and_
from sqlalchemy.orm import Session

from src.config import get_settings
from src.models import Article, Cluster, ClusterArticle

logger = structlog.get_logger(__name__)
settings = get_settings()

# Try to import HDBSCAN
try:
    import hdbscan

    HAS_HDBSCAN = True
except ImportError:
    HAS_HDBSCAN = False
    logger.warning("hdbscan not available, will use KMeans fallback")

# sklearn is required
from sklearn.cluster import KMeans
from sklearn.metrics.pairwise import cosine_similarity


class StoryClustering:
    """Clusters articles into story groups using embeddings."""

    def __init__(
        self,
        db: Session,
        min_cluster_size: int | None = None,
        min_samples: int | None = None,
    ):
        """
        Initialize story clustering.

        Args:
            db: Database session
            min_cluster_size: Minimum cluster size for HDBSCAN
            min_samples: Minimum samples for HDBSCAN
        """
        self.db = db
        self.min_cluster_size = min_cluster_size or settings.cluster_min_cluster_size
        self.min_samples = min_samples or settings.cluster_min_samples

    def cluster_articles_for_date(
        self,
        target_date: datetime,
    ) -> list[Cluster]:
        """
        Cluster articles for a specific date.

        Args:
            target_date: Date to cluster articles for

        Returns:
            List of created Cluster objects
        """
        logger.info("Clustering articles for date", date=target_date.strftime("%Y-%m-%d"))

        # Get articles with embeddings for the target date
        date_start = target_date.replace(hour=0, minute=0, second=0, microsecond=0)
        date_end = date_start + timedelta(days=1)

        # Delete existing clusters for this date to avoid duplicates
        existing_clusters = (
            self.db.query(Cluster)
            .filter(
                and_(
                    Cluster.date >= date_start,
                    Cluster.date < date_end,
                )
            )
            .all()
        )
        if existing_clusters:
            for cluster in existing_clusters:
                # Delete cluster-article relationships first
                self.db.query(ClusterArticle).filter(
                    ClusterArticle.cluster_id == cluster.id
                ).delete()
            # Delete the clusters
            self.db.query(Cluster).filter(
                and_(
                    Cluster.date >= date_start,
                    Cluster.date < date_end,
                )
            ).delete()
            self.db.commit()
            logger.info("Deleted existing clusters for date", count=len(existing_clusters))

        articles = (
            self.db.query(Article)
            .filter(
                and_(
                    Article.published_at >= date_start,
                    Article.published_at < date_end,
                    Article.embedding.isnot(None),
                )
            )
            .all()
        )

        if len(articles) < self.min_cluster_size:
            logger.info("Not enough articles to cluster", count=len(articles))
            return []

        logger.info("Found articles to cluster", count=len(articles))

        # Extract embeddings
        embeddings = np.array([article.embedding for article in articles])

        # Perform clustering
        labels = self._cluster_embeddings(embeddings)

        # Create clusters from labels
        clusters = self._create_clusters_from_labels(articles, labels, target_date)

        return clusters

    def _cluster_embeddings(self, embeddings: np.ndarray) -> np.ndarray:
        """
        Cluster embeddings using HDBSCAN or KMeans fallback.

        Args:
            embeddings: Array of embeddings

        Returns:
            Array of cluster labels (-1 for noise in HDBSCAN)
        """
        if HAS_HDBSCAN:
            return self._cluster_hdbscan(embeddings)
        else:
            return self._cluster_kmeans(embeddings)

    def _cluster_hdbscan(self, embeddings: np.ndarray) -> np.ndarray:
        """Cluster using HDBSCAN."""
        logger.debug("Using HDBSCAN clustering")
        clusterer = hdbscan.HDBSCAN(
            min_cluster_size=self.min_cluster_size,
            min_samples=self.min_samples,
            metric="euclidean",
            cluster_selection_method="eom",
        )
        labels = clusterer.fit_predict(embeddings)
        n_clusters = len(set(labels)) - (1 if -1 in labels else 0)
        logger.debug("HDBSCAN found clusters", n_clusters=n_clusters)
        return labels

    def _cluster_kmeans(self, embeddings: np.ndarray) -> np.ndarray:
        """Cluster using KMeans with heuristic for k."""
        n_samples = len(embeddings)

        # Heuristic: k = sqrt(n/2), with min/max bounds
        k = max(2, min(int(np.sqrt(n_samples / 2)), n_samples // self.min_cluster_size))

        logger.debug("Using KMeans clustering", k=k, n_samples=n_samples)
        kmeans = KMeans(n_clusters=k, random_state=42, n_init=10)
        labels = kmeans.fit_predict(embeddings)
        return labels

    def _create_clusters_from_labels(
        self,
        articles: list[Article],
        labels: np.ndarray,
        target_date: datetime,
    ) -> list[Cluster]:
        """
        Create Cluster objects from clustering labels.

        Args:
            articles: List of articles
            labels: Cluster labels
            target_date: Date for the clusters

        Returns:
            List of created Cluster objects
        """
        clusters = []
        unique_labels = set(labels)

        for label in unique_labels:
            if label == -1:  # Skip noise in HDBSCAN
                continue

            # Get articles in this cluster
            cluster_indices = np.where(labels == label)[0]
            cluster_articles = [articles[i] for i in cluster_indices]

            if len(cluster_articles) < self.min_cluster_size:
                continue

            # Create cluster
            cluster = Cluster(
                date=target_date,
                article_count=len(cluster_articles),
                outlet_count=len(set(a.outlet_id for a in cluster_articles)),
            )

            # Generate label and summary
            cluster.label = self._generate_cluster_label(cluster_articles)
            cluster.summary = self._generate_cluster_summary(cluster_articles)

            self.db.add(cluster)
            self.db.flush()  # Get cluster ID

            # Create cluster-article relationships
            for article in cluster_articles:
                membership = ClusterArticle(
                    cluster_id=cluster.id,
                    article_id=article.id,
                )
                self.db.add(membership)

            clusters.append(cluster)
            logger.info(
                "Created cluster",
                cluster_id=cluster.id,
                article_count=len(cluster_articles),
                label=cluster.label,
            )

        self.db.commit()
        return clusters

    def _generate_cluster_label(self, articles: list[Article]) -> str:
        """
        Generate a short label for the cluster.

        Uses the title of the most representative article (closest to centroid).

        Args:
            articles: Articles in the cluster

        Returns:
            Cluster label
        """
        if len(articles) == 1:
            return articles[0].title[:100]

        # Find centroid
        embeddings = np.array([a.embedding for a in articles])
        centroid = embeddings.mean(axis=0)

        # Find article closest to centroid
        similarities = cosine_similarity([centroid], embeddings)[0]
        best_idx = np.argmax(similarities)

        # Use title of most central article, truncated
        title = articles[best_idx].title
        if len(title) > 100:
            title = title[:97] + "..."

        return title

    def _generate_cluster_summary(self, articles: list[Article]) -> str:
        """
        Generate extractive summary from top articles.

        Args:
            articles: Articles in the cluster

        Returns:
            Summary text
        """
        # Take up to 5 articles with snippets
        articles_with_snippets = [a for a in articles if a.snippet][:5]

        if not articles_with_snippets:
            return "No summary available."

        # Find most central articles
        embeddings = np.array([a.embedding for a in articles_with_snippets])
        centroid = embeddings.mean(axis=0)
        similarities = cosine_similarity([centroid], embeddings)[0]

        # Sort by similarity to centroid
        sorted_indices = np.argsort(similarities)[::-1]

        # Build summary from snippets
        summary_parts = []
        total_length = 0
        max_summary_length = 500

        for idx in sorted_indices:
            article = articles_with_snippets[idx]
            snippet = article.snippet[:200] if article.snippet else ""

            if total_length + len(snippet) > max_summary_length:
                break

            if snippet:
                # Take first sentence or first 200 chars
                first_sentence = snippet.split(". ")[0]
                if len(first_sentence) < 50:
                    first_sentence = snippet[:200]
                summary_parts.append(first_sentence.strip())
                total_length += len(first_sentence)

        return " ".join(summary_parts) if summary_parts else "No summary available."
