"""Pytest configuration and fixtures."""

import os
import sys
from pathlib import Path

import pytest

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))


@pytest.fixture(scope="session")
def project_root_path():
    """Get the project root path."""
    return project_root


@pytest.fixture
def sample_article_text():
    """Provide sample article text for testing."""
    return """
    The government announced today that inflation has fallen to 3.5% in December,
    down from 4.2% in November. According to the Office for National Statistics,
    this represents the lowest rate in two years.

    The Prime Minister stated that the figures show economic policies are working.
    However, opposition leaders claimed the statistics do not reflect the real
    cost of living pressures faced by ordinary families.

    Consumer spending rose by 1.2% during the holiday period, driven largely by
    online retail sales which increased by 8% compared to last year.

    Economic experts predict that inflation will continue to fall throughout 2024,
    potentially reaching the 2% target by the summer months.
    """


@pytest.fixture
def sample_claims():
    """Provide sample extracted claims."""
    return [
        "Inflation has fallen to 3.5% in December.",
        "Consumer spending rose by 1.2% during the holiday period.",
        "Online retail sales increased by 8% compared to last year.",
        "Inflation will continue to fall throughout 2024.",
    ]
