# News and Claims Monitor (MVP)

A system for monitoring news articles, clustering related stories, extracting factual claims, and tracking claim propagation across outlets.

## Features

- **RSS Ingestion**: Fetches news from 35+ RSS feeds (UK + global sources)
- **Story Clustering**: Groups related articles using embeddings and HDBSCAN
- **Claim Extraction**: Extracts factual claims from article text
- **Claim Matching**: Groups similar claims across outlets using vector similarity
- **Dashboard**: Streamlit-based UI for exploring stories and claims
- **REST API**: FastAPI endpoints for programmatic access

## Tech Stack

- **Python 3.10+**
- **FastAPI**: REST API
- **Streamlit**: Dashboard UI
- **PostgreSQL + pgvector**: Storage and vector similarity search
- **Redis + RQ**: Background task queue
- **sentence-transformers**: Local embedding generation
- **HDBSCAN/KMeans**: Clustering algorithms
- **Alembic**: Database migrations

## Quick Start (Windows)

### Prerequisites

- Python 3.10 or higher
- Docker Desktop for Windows
- Git

### 1. Clone and Setup

```powershell
# Clone the repository
git clone <repository-url>
cd news-claims-monitor

# Create virtual environment
python -m venv venv
.\venv\Scripts\activate

# Install dependencies
pip install -e ".[dev]"

# Download spaCy model (optional, for better claim extraction)
python -m spacy download en_core_web_sm
```

### 2. Start Services

```powershell
# Start PostgreSQL and Redis using Docker
docker compose up -d

# Wait a few seconds for services to initialize
Start-Sleep -Seconds 5
```

### 3. Initialize Database

```powershell
# Copy environment file
copy .env.example .env

# Run migrations
alembic upgrade head

# Seed feeds from config
python scripts/seed_feeds.py
```

### 4. Run the Application

Open 4 separate PowerShell terminals:

**Terminal 1 - API Server:**
```powershell
.\venv\Scripts\activate
uvicorn src.api.main:app --reload --port 8000
```

**Terminal 2 - Worker:**
```powershell
.\venv\Scripts\activate
python scripts/run_worker.py
```

**Terminal 3 - Scheduler:**
```powershell
.\venv\Scripts\activate
python scripts/run_scheduler.py
```

**Terminal 4 - Dashboard:**
```powershell
.\venv\Scripts\activate
streamlit run src/dashboard/app.py --server.port 8501
```

### 5. Access the Application

- **Dashboard**: http://localhost:8501
- **API**: http://localhost:8000
- **API Docs**: http://localhost:8000/docs

## Quick Start (Linux/Mac)

```bash
# Setup
python -m venv venv
source venv/bin/activate
pip install -e ".[dev]"

# Start services
make services
make migrate
make seed

# Run (in separate terminals)
make api       # Terminal 1
make worker    # Terminal 2
make scheduler # Terminal 3
make dashboard # Terminal 4
```

## Configuration

### Environment Variables

Copy `.env.example` to `.env` and configure:

```env
# Database
DATABASE_URL=postgresql://newsmonitor:newsmonitor_dev@localhost:5432/news_monitor

# Redis
REDIS_URL=redis://localhost:6379/0

# Embedding configuration (default: local)
EMBEDDING_PROVIDER=local
EMBEDDING_MODEL=all-MiniLM-L6-v2

# Optional: OpenAI for embeddings
# EMBEDDING_PROVIDER=openai
# OPENAI_API_KEY=sk-...

# Claim matching threshold (0.0 to 1.0)
CLAIM_SIMILARITY_THRESHOLD=0.85

# Ingestion interval (minutes)
INGESTION_INTERVAL_MINUTES=15
```

### Adding/Modifying Feeds

Edit `config/feeds.yaml`:

```yaml
feeds:
  - name: "Feed Name"
    url: "https://example.com/rss"
    outlet: "Outlet Name"
    domain: "example.com"
```

Then re-seed: `python scripts/seed_feeds.py`

## API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/health` | GET | Health check |
| `/articles` | GET | List articles (filter by date) |
| `/articles/{id}` | GET | Get article details |
| `/clusters` | GET | List story clusters (filter by date) |
| `/clusters/{id}` | GET | Get cluster details with articles |
| `/claims` | GET | Search claims |
| `/claims/{id}` | GET | Get claim details |
| `/claim-groups` | GET | List claim groups |
| `/claim-groups/{id}` | GET | Get claim group with outlets |

### Example Requests

```bash
# Get today's articles
curl "http://localhost:8000/articles?date=2024-01-15"

# Get clusters for a date
curl "http://localhost:8000/clusters?date=2024-01-15"

# Search claims
curl "http://localhost:8000/claims?query=inflation"
```

## Dashboard Pages

### Today's Stories
- View clustered stories for a selected date
- See article count and outlet distribution
- Expandable story details

### Story Detail
- Timeline of articles in a story
- List of outlets covering the story
- Extracted claims from the story

### Claim Explorer
- Search claims by keyword or semantic similarity
- View claim groups (similar claims across outlets)
- Track which outlets repeated similar claims

## Data Model

```
outlets (id, name, domain)
    └── feeds (id, outlet_id, url, active)
    └── articles (id, outlet_id, url, title, published_at, snippet, embedding)
            └── claims (id, article_id, text, embedding, confidence)
                    └── claim_group_claims (group_id, claim_id)
                            └── claim_groups (id, representative_claim_id)

clusters (id, date, label, summary)
    └── cluster_articles (cluster_id, article_id)
```

## Running the Pipeline

### Automatic (via Scheduler)
The scheduler runs the full pipeline every 15 minutes.

### Manual Execution
```bash
# Run full pipeline once
python scripts/run_once.py all

# Run specific components
python scripts/run_once.py ingest   # Fetch RSS feeds
python scripts/run_once.py process  # Generate embeddings, extract claims
python scripts/run_once.py cluster  # Cluster today's articles
```

## Testing

```bash
# Run all tests
pytest tests/ -v

# Run with coverage
pytest tests/ -v --cov=src --cov-report=html

# Run integration tests (requires running services)
RUN_INTEGRATION_TESTS=1 pytest tests/test_integration.py -v
```

## Linting and Formatting

```bash
# Check code style
ruff check src/ tests/

# Auto-fix issues
ruff check src/ tests/ --fix

# Format code
ruff format src/ tests/
```

## Project Structure

```
news-claims-monitor/
├── config/
│   └── feeds.yaml          # RSS feed configuration
├── src/
│   ├── api/                # FastAPI application
│   │   ├── main.py
│   │   └── routes/
│   ├── dashboard/          # Streamlit dashboard
│   │   └── app.py
│   ├── ingestion/          # RSS fetching and extraction
│   │   ├── rss_fetcher.py
│   │   ├── article_extractor.py
│   │   └── deduplicator.py
│   ├── processing/         # Embeddings, clustering, claims
│   │   ├── embeddings.py
│   │   ├── clustering.py
│   │   ├── claims.py
│   │   └── claim_matching.py
│   ├── worker/             # Background tasks
│   │   └── tasks.py
│   ├── models/             # SQLAlchemy models
│   │   └── models.py
│   ├── config.py           # Settings management
│   └── database.py         # Database connection
├── scripts/                # Utility scripts
├── tests/                  # Test suite
├── alembic/                # Database migrations
├── docker-compose.yml      # Docker services
├── pyproject.toml          # Project configuration
├── Makefile               # Common commands
└── README.md
```

## Ethical Considerations

This system is designed to respect publisher rights:

- **Robots.txt**: Respects robots.txt directives
- **Rate Limiting**: Configurable rate limiting (default: 1 req/sec per domain)
- **No Paywall Bypass**: Only accesses publicly available RSS content
- **Limited Storage**: Stores only snippets (max 1000 chars), not full articles
- **Attribution**: Preserves source URL and outlet information

## Troubleshooting

### Docker services won't start
```powershell
# Check if ports are in use
netstat -ano | findstr "5432"
netstat -ano | findstr "6379"

# Restart Docker Desktop
```

### Database connection errors
```powershell
# Check if Postgres is running
docker compose ps

# Check logs
docker compose logs postgres
```

### Embedding model download slow
The first run downloads the sentence-transformers model (~100MB). This is cached for subsequent runs.

### Claim extraction produces few results
Install spaCy for better sentence segmentation:
```bash
pip install spacy
python -m spacy download en_core_web_sm
```

## License

MIT License - See LICENSE file for details.
