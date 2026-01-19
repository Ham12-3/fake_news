"""Tests for claim extraction."""

import pytest

from src.processing.claims import ClaimExtractor, ExtractedClaim


class TestClaimExtractor:
    """Tests for ClaimExtractor class."""

    def test_extract_claims_from_text(self):
        """Test basic claim extraction."""
        extractor = ClaimExtractor()

        text = """
        The government announced a new policy yesterday. According to official data,
        unemployment fell by 2.5% last quarter. The minister stated that this represents
        a significant improvement. However, critics argue the methodology is flawed.
        """

        claims = extractor.extract_claims(text)

        assert len(claims) >= 1
        assert all(isinstance(c, ExtractedClaim) for c in claims)
        assert all(len(c.text) > 0 for c in claims)

    def test_extract_claims_with_numbers(self):
        """Test that claims with numbers are prioritized."""
        extractor = ClaimExtractor()

        text = """
        Sales increased by 15% year over year. The company reported $5 million in revenue.
        This is great news for shareholders. The CEO said the results exceeded expectations.
        """

        claims = extractor.extract_claims(text)

        # Claims with numbers should be present
        claim_texts = [c.text for c in claims]
        number_claims = [t for t in claim_texts if any(c.isdigit() for c in t)]
        assert len(number_claims) >= 1

    def test_extract_claims_respects_limits(self):
        """Test that extraction respects min/max limits."""
        extractor = ClaimExtractor(min_claims=2, max_claims=4)

        text = """
        First claim here. Second claim here. Third claim here. Fourth claim here.
        Fifth claim here. Sixth claim here. Seventh claim here. Eighth claim here.
        """

        claims = extractor.extract_claims(text)

        assert len(claims) <= 4

    def test_is_valid_sentence_rejects_questions(self):
        """Test that questions are rejected."""
        extractor = ClaimExtractor()

        assert not extractor._is_valid_sentence("What happened yesterday?")
        assert not extractor._is_valid_sentence("Why did this occur?")
        assert extractor._is_valid_sentence("The event occurred yesterday afternoon.")

    def test_is_valid_sentence_rejects_short_text(self):
        """Test that short sentences are rejected."""
        extractor = ClaimExtractor(min_claim_length=30)

        assert not extractor._is_valid_sentence("Short text.")
        assert extractor._is_valid_sentence("This is a sufficiently long sentence that should pass.")

    def test_is_valid_sentence_rejects_opinions(self):
        """Test that opinion-like sentences are rejected."""
        extractor = ClaimExtractor()

        assert not extractor._is_valid_sentence("I think this is the best policy ever implemented.")
        assert not extractor._is_valid_sentence("In my opinion, the results are good.")

    def test_score_claim_favors_statistics(self):
        """Test that claims with statistics score higher."""
        extractor = ClaimExtractor()

        stat_claim = "Sales increased by 25% last quarter."
        vague_claim = "Sales increased last quarter."

        stat_score = extractor._score_claim(stat_claim)
        vague_score = extractor._score_claim(vague_claim)

        assert stat_score > vague_score

    def test_score_claim_favors_attributions(self):
        """Test that claims with attributions score higher."""
        extractor = ClaimExtractor()

        attributed = "According to the report, temperatures will rise."
        unattributed = "Temperatures will rise."

        attr_score = extractor._score_claim(attributed)
        unattr_score = extractor._score_claim(unattributed)

        assert attr_score > unattr_score

    def test_clean_claim_normalizes_text(self):
        """Test that claims are cleaned properly."""
        extractor = ClaimExtractor()

        # Test whitespace normalization
        assert "Multiple spaces" in extractor._clean_claim("Multiple   spaces   here")

        # Test quote removal
        assert extractor._clean_claim('"Quoted text"')[0] != '"'

        # Test punctuation addition
        assert extractor._clean_claim("No ending punctuation").endswith(".")

    def test_extract_claims_handles_empty_text(self):
        """Test handling of empty text."""
        extractor = ClaimExtractor()

        assert extractor.extract_claims("") == []
        assert extractor.extract_claims(None) == []

    def test_split_sentences_basic(self):
        """Test basic sentence splitting."""
        extractor = ClaimExtractor()

        text = "First sentence. Second sentence! Third sentence?"
        sentences = extractor._split_sentences(text)

        assert len(sentences) >= 2


class TestExtractedClaim:
    """Tests for ExtractedClaim dataclass."""

    def test_extracted_claim_attributes(self):
        """Test ExtractedClaim has correct attributes."""
        claim = ExtractedClaim(
            text="The company reported record profits.",
            confidence=0.85,
        )

        assert claim.text == "The company reported record profits."
        assert claim.confidence == 0.85
