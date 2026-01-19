"""Embedding generation for articles and claims."""

import numpy as np
import structlog

from src.config import get_settings

logger = structlog.get_logger(__name__)
settings = get_settings()

# Try to import sentence-transformers for local embeddings
try:
    from sentence_transformers import SentenceTransformer

    HAS_SENTENCE_TRANSFORMERS = True
except ImportError:
    HAS_SENTENCE_TRANSFORMERS = False
    logger.warning("sentence-transformers not available")

# Try to import OpenAI for API embeddings
try:
    import openai

    HAS_OPENAI = True
except ImportError:
    HAS_OPENAI = False


class EmbeddingGenerator:
    """Generates embeddings using local models or API."""

    def __init__(
        self,
        provider: str | None = None,
        model_name: str | None = None,
    ):
        """
        Initialize embedding generator.

        Args:
            provider: "local" or "openai" (default from settings)
            model_name: Model name/ID (default from settings)
        """
        self.provider = provider or settings.embedding_provider
        self.model_name = model_name or settings.embedding_model
        self._local_model: "SentenceTransformer | None" = None
        self._openai_client = None

        logger.info(
            "Initializing embedding generator",
            provider=self.provider,
            model=self.model_name,
        )

    @property
    def local_model(self) -> "SentenceTransformer":
        """Get or load local embedding model."""
        if self._local_model is None:
            if not HAS_SENTENCE_TRANSFORMERS:
                raise RuntimeError(
                    "sentence-transformers not installed. "
                    "Install with: pip install sentence-transformers"
                )
            logger.info("Loading local embedding model", model=self.model_name)
            self._local_model = SentenceTransformer(self.model_name)
        return self._local_model

    @property
    def openai_client(self):
        """Get or create OpenAI client."""
        if self._openai_client is None:
            if not HAS_OPENAI:
                raise RuntimeError("openai not installed. Install with: pip install openai")
            if not settings.openai_api_key:
                raise RuntimeError("OPENAI_API_KEY not set")
            self._openai_client = openai.OpenAI(api_key=settings.openai_api_key)
        return self._openai_client

    def generate(self, texts: list[str]) -> np.ndarray:
        """
        Generate embeddings for a list of texts.

        Args:
            texts: List of text strings

        Returns:
            NumPy array of embeddings (shape: [n_texts, embedding_dim])
        """
        if not texts:
            return np.array([])

        if self.provider == "local":
            return self._generate_local(texts)
        elif self.provider == "openai":
            return self._generate_openai(texts)
        else:
            raise ValueError(f"Unknown embedding provider: {self.provider}")

    def _generate_local(self, texts: list[str]) -> np.ndarray:
        """Generate embeddings using local sentence-transformers model."""
        logger.debug("Generating local embeddings", count=len(texts))
        embeddings = self.local_model.encode(
            texts,
            show_progress_bar=False,
            convert_to_numpy=True,
        )
        return embeddings

    def _generate_openai(self, texts: list[str]) -> np.ndarray:
        """Generate embeddings using OpenAI API."""
        logger.debug("Generating OpenAI embeddings", count=len(texts))

        # OpenAI has a limit on batch size
        batch_size = 100
        all_embeddings = []

        for i in range(0, len(texts), batch_size):
            batch = texts[i : i + batch_size]
            response = self.openai_client.embeddings.create(
                model=self.model_name,
                input=batch,
            )
            batch_embeddings = [item.embedding for item in response.data]
            all_embeddings.extend(batch_embeddings)

        return np.array(all_embeddings)

    def generate_single(self, text: str) -> list[float]:
        """
        Generate embedding for a single text.

        Args:
            text: Text string

        Returns:
            Embedding as list of floats
        """
        embeddings = self.generate([text])
        return embeddings[0].tolist()

    @property
    def dimensions(self) -> int:
        """Get embedding dimensions."""
        if self.provider == "local":
            return self.local_model.get_sentence_embedding_dimension()
        elif self.provider == "openai":
            # Common OpenAI embedding dimensions
            model_dims = {
                "text-embedding-3-small": 1536,
                "text-embedding-3-large": 3072,
                "text-embedding-ada-002": 1536,
            }
            return model_dims.get(self.model_name, 1536)
        return settings.embedding_dimensions
