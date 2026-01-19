"""Claim extraction from article text."""

import re
from dataclasses import dataclass

import structlog

from src.config import get_settings

logger = structlog.get_logger(__name__)
settings = get_settings()

# Try to import spaCy for better sentence splitting
try:
    import spacy

    HAS_SPACY = True
except ImportError:
    HAS_SPACY = False
    logger.warning("spacy not available, using basic sentence splitting")

# Try to import nltk for basic sentence tokenization
try:
    import nltk

    HAS_NLTK = True
    # Try to download punkt if not available
    try:
        nltk.data.find("tokenizers/punkt")
    except LookupError:
        try:
            nltk.download("punkt", quiet=True)
        except Exception:
            pass
except ImportError:
    HAS_NLTK = False


@dataclass
class ExtractedClaim:
    """A claim extracted from text."""

    text: str
    confidence: float


class ClaimExtractor:
    """Extracts factual claims from article text."""

    # Patterns that indicate claim-like sentences
    CLAIM_INDICATORS = [
        r"\d+",  # Contains numbers (statistics, dates)
        r"according to",
        r"reported",
        r"announced",
        r"confirmed",
        r"denied",
        r"claimed",
        r"stated",
        r"said",
        r"revealed",
        r"showed",
        r"found",
        r"discovered",
        r"estimated",
        r"predicted",
        r"percent",
        r"%",
        r"\$",
        r"£",
        r"million",
        r"billion",
        r"increased",
        r"decreased",
        r"rose",
        r"fell",
        r"signed",
        r"passed",
        r"approved",
        r"rejected",
    ]

    # Patterns that indicate non-claim sentences (opinions, questions, etc.)
    NON_CLAIM_PATTERNS = [
        r"^\s*\?",  # Questions
        r"\?$",  # Ends with question mark
        r"^(I think|I believe|In my opinion|Perhaps|Maybe)",
        r"^(Why|How|What|When|Where|Who)\s",
        r"^(Click|Subscribe|Follow|Share|Read more)",
        r"^(Copyright|©|\d{4}\s+All rights)",
    ]

    def __init__(
        self,
        min_claims: int = 3,
        max_claims: int = 7,
        min_claim_length: int = 30,
        max_claim_length: int = 300,
    ):
        """
        Initialize claim extractor.

        Args:
            min_claims: Minimum claims to extract per article
            max_claims: Maximum claims to extract per article
            min_claim_length: Minimum claim character length
            max_claim_length: Maximum claim character length
        """
        self.min_claims = min_claims
        self.max_claims = max_claims
        self.min_claim_length = min_claim_length
        self.max_claim_length = max_claim_length
        self._nlp = None

    @property
    def nlp(self):
        """Get spaCy model for sentence splitting."""
        if self._nlp is None and HAS_SPACY:
            try:
                self._nlp = spacy.load("en_core_web_sm")
            except OSError:
                logger.warning("spaCy model not found, using basic splitting")
        return self._nlp

    def extract_claims(self, text: str) -> list[ExtractedClaim]:
        """
        Extract factual claims from text.

        Args:
            text: Article text or snippet

        Returns:
            List of extracted claims
        """
        if not text:
            return []

        # Split into sentences
        sentences = self._split_sentences(text)

        # Score and filter sentences
        scored_sentences = []
        for sentence in sentences:
            if self._is_valid_sentence(sentence):
                score = self._score_claim(sentence)
                if score > 0:
                    scored_sentences.append((sentence, score))

        # Sort by score and take top claims
        scored_sentences.sort(key=lambda x: x[1], reverse=True)

        claims = []
        for sentence, score in scored_sentences[: self.max_claims]:
            claims.append(
                ExtractedClaim(
                    text=self._clean_claim(sentence),
                    confidence=min(score / 5.0, 1.0),  # Normalize to 0-1
                )
            )

        # Ensure minimum claims if possible
        if len(claims) < self.min_claims and len(sentences) >= self.min_claims:
            # Add more sentences even if they score lower
            for sentence in sentences:
                if len(claims) >= self.min_claims:
                    break
                if self._is_valid_sentence(sentence):
                    text = self._clean_claim(sentence)
                    if text not in [c.text for c in claims]:
                        claims.append(ExtractedClaim(text=text, confidence=0.3))

        logger.debug("Extracted claims", count=len(claims))
        return claims[: self.max_claims]

    def _split_sentences(self, text: str) -> list[str]:
        """Split text into sentences."""
        if self.nlp:
            doc = self.nlp(text)
            return [sent.text.strip() for sent in doc.sents]
        elif HAS_NLTK:
            try:
                from nltk.tokenize import sent_tokenize

                return sent_tokenize(text)
            except Exception:
                pass

        # Fallback: basic regex splitting
        sentences = re.split(r"(?<=[.!?])\s+", text)
        return [s.strip() for s in sentences if s.strip()]

    def _is_valid_sentence(self, sentence: str) -> bool:
        """Check if sentence is a valid potential claim."""
        sentence = sentence.strip()

        # Check length
        if len(sentence) < self.min_claim_length:
            return False
        if len(sentence) > self.max_claim_length:
            return False

        # Check against non-claim patterns
        for pattern in self.NON_CLAIM_PATTERNS:
            if re.search(pattern, sentence, re.IGNORECASE):
                return False

        return True

    def _score_claim(self, sentence: str) -> float:
        """
        Score a sentence for claim-likeness.

        Higher score = more likely to be a factual claim.
        """
        score = 0.0

        # Check for claim indicators
        for indicator in self.CLAIM_INDICATORS:
            if re.search(indicator, sentence, re.IGNORECASE):
                score += 1.0

        # Bonus for specific named entity-like patterns
        # (countries, organizations, people mentioned)
        if re.search(r"[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*", sentence):
            score += 0.5

        # Penalty for first-person
        if re.search(r"\b(I|we|my|our)\b", sentence, re.IGNORECASE):
            score -= 1.0

        # Penalty for subjective language
        subjective = ["amazing", "terrible", "best", "worst", "incredible", "horrible"]
        for word in subjective:
            if word in sentence.lower():
                score -= 0.5

        return max(score, 0)

    def _clean_claim(self, sentence: str) -> str:
        """Clean and normalize a claim sentence."""
        # Remove extra whitespace
        sentence = " ".join(sentence.split())

        # Remove quotes if they wrap the whole sentence
        if sentence.startswith('"') and sentence.endswith('"'):
            sentence = sentence[1:-1]

        # Ensure ends with punctuation
        if not sentence.endswith((".", "!", "?")):
            sentence += "."

        return sentence
