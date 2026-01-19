.PHONY: help install dev-install services services-down migrate seed api worker scheduler dashboard test lint format clean

# Default target
help:
	@echo "News and Claims Monitor - Available Commands"
	@echo "============================================="
	@echo ""
	@echo "Setup:"
	@echo "  make install       - Install production dependencies"
	@echo "  make dev-install   - Install development dependencies"
	@echo "  make services      - Start Docker services (Postgres, Redis)"
	@echo "  make services-down - Stop Docker services"
	@echo "  make migrate       - Run database migrations"
	@echo "  make seed          - Seed feeds from config into database"
	@echo ""
	@echo "Run:"
	@echo "  make api           - Start FastAPI server"
	@echo "  make worker        - Start RQ worker"
	@echo "  make scheduler     - Start RQ scheduler"
	@echo "  make dashboard     - Start Streamlit dashboard"
	@echo "  make run-all       - Start all services in background"
	@echo ""
	@echo "Development:"
	@echo "  make test          - Run tests"
	@echo "  make test-cov      - Run tests with coverage"
	@echo "  make lint          - Run linter (ruff)"
	@echo "  make format        - Format code (ruff)"
	@echo "  make clean         - Remove cache and build files"
	@echo ""
	@echo "Pipeline:"
	@echo "  make ingest        - Run ingestion pipeline once"
	@echo "  make process       - Run processing pipeline once"
	@echo "  make cluster       - Run clustering pipeline once"

# Installation
install:
	pip install -e .

dev-install:
	pip install -e ".[dev]"
	python -m spacy download en_core_web_sm || echo "spaCy model download failed, claim extraction will use fallback"

# Docker services
services:
	docker compose up -d
	@echo "Waiting for services to be ready..."
	@sleep 5
	@echo "Services started. Postgres: localhost:5432, Redis: localhost:6379"

services-down:
	docker compose down

services-logs:
	docker compose logs -f

# Database
migrate:
	alembic upgrade head

migrate-down:
	alembic downgrade -1

seed:
	python scripts/seed_feeds.py

# Run services
api:
	uvicorn src.api.main:app --reload --host 0.0.0.0 --port 8000

worker:
	python scripts/run_worker.py

scheduler:
	python scripts/run_scheduler.py

dashboard:
	streamlit run src/dashboard/app.py --server.port 8501

# Run all (use with tmux or separate terminals)
run-all:
	@echo "Starting all services..."
	@echo "Use Ctrl+C to stop. For production, run each in a separate terminal."
	@make api &
	@make worker &
	@make scheduler &
	@make dashboard

# Pipeline commands
ingest:
	python -c "from src.worker.tasks import run_ingestion_pipeline; print(run_ingestion_pipeline())"

process:
	python -c "from src.worker.tasks import run_processing_pipeline; print(run_processing_pipeline())"

cluster:
	python -c "from src.worker.tasks import run_clustering_pipeline; print(run_clustering_pipeline())"

full-pipeline:
	python -c "from src.worker.tasks import run_full_pipeline; print(run_full_pipeline())"

# Testing
test:
	pytest tests/ -v

test-cov:
	pytest tests/ -v --cov=src --cov-report=html --cov-report=term

test-integration:
	RUN_INTEGRATION_TESTS=1 pytest tests/test_integration.py -v

# Code quality
lint:
	ruff check src/ tests/

lint-fix:
	ruff check src/ tests/ --fix

format:
	ruff format src/ tests/

# Cleanup
clean:
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name ".pytest_cache" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name ".ruff_cache" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name "*.egg-info" -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete 2>/dev/null || true
	rm -rf htmlcov/ .coverage 2>/dev/null || true
