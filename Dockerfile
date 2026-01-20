FROM python:3.11-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    build-essential \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy dependency files
COPY pyproject.toml .
COPY README.md .

# Install Python dependencies
RUN pip install --no-cache-dir -e ".[dev]"

# Download spaCy model for better claim extraction
RUN python -m spacy download en_core_web_sm

# Copy application code
COPY . .

# Default command (overridden by docker-compose)
CMD ["python", "--version"]
