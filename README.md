# VeriStack


## Tech Stack

### Frontend
- Next.js (TypeScript)
- Tailwind CSS
- Recharts (charts)

### Backend
- FastAPI (Python)
- Pydantic (validation)
- SQLAlchemy + Alembic (ORM + migrations)
- Celery (background jobs) + Redis (queue/broker)

### Data / Auth / Storage
- PostgreSQL (via Supabase in prod)
- Supabase Auth (JWT)
- Supabase Storage (artifacts + uploads)

### ML / Data
- pandas, numpy
- scikit-learn (baseline model training + inference)

### Observability / Quality
- OpenTelemetry (tracing)
- Structured logging
- Pytest (tests)
- Ruff (lint/format), mypy (type checks)

### Deployment
- Vercel (frontend)
- Render (FastAPI API + Celery worker + Redis)
- Supabase (Postgres/Auth/Storage)

### Local Development
- Docker Compose (Postgres + Redis)
