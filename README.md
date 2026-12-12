# VeriStack

VeriStack is a small **feature-store style** project that lets you define features once, **backfill** them for training, **serve** them for online inference, and **verify** offline/online consistency to reduce training-serving skew.

> Built as an ML-engineering portfolio project: data → features → training → serving → monitoring.

---

## What VeriStack Does

### ✅ Feature Registry
- Create **Feature Sets** (entity type + description)
- Define **Features** as SQL templates (versioned, reproducible)
- Publish **Feature Set Versions** (frozen snapshots)

### ✅ Offline Store (Training Backfills)
- Materialize a version into offline feature values for training
- Build a training matrix from historical feature values + labels

### ✅ Online Store (Low-latency Serving)
- Maintain the latest feature values per entity
- Fetch a feature vector quickly for inference

### ✅ Model Training + Inference
- Train a baseline model (scikit-learn) on offline features
- Serve predictions using online features through an API endpoint

### ✅ Verification + Monitoring
- Offline/online **consistency checks** (mismatch rates per feature)
- Basic monitoring: latency, missing feature rate, prediction distribution, drift (optional)

---

## Demo Workflow (How You Use It)
1. Create a **Feature Set** (e.g., `customer`)
2. Add features (e.g., `logins_7d`, `purchases_30d`, `avg_session_time`)
3. Publish a **version** (e.g., `v0.1`)
4. Run **Offline Materialization** (backfill training features)
5. Train a model and save the artifact
6. Run **Online Materialization** (latest features)
7. Call `/predict` for an entity
8. View consistency + monitoring dashboards

---

## 🧰 Tech Stack

| Layer | Tools |
|------|------|
| 🖥️ Frontend | Next.js (TypeScript) + Tailwind CSS + Recharts |
| 🧠 Backend | FastAPI (Python) + Pydantic + SQLAlchemy + Alembic |
| 🧵 Jobs | Celery + Redis (or inline with `JOBS_EAGER=true`) |
| 🗄️ Data/Auth | PostgreSQL + Supabase Auth (JWT) |
| 📊 ML/Data | pandas + numpy + scikit-learn |
| 🧪 Quality | Pytest + Ruff + mypy + GitHub Actions (incl. secret scan & dependency audits) |
| 🧰 Local Dev | Docker Compose (Postgres + Redis) |

---

## 🚀 Quickstart (local)

Prereqs: Docker, Python 3.10+, Node 22+.

```bash
# 1. Secrets for docker-compose (git-ignored). Use strong values: openssl rand -hex 18
cp .env.example .env

# 2. Postgres + Redis (bound to 127.0.0.1 only)
docker compose up -d

# 3. Backend
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env            # use the same passwords as the root .env
alembic upgrade head
uvicorn app.main:app --reload   # http://localhost:8000/docs

# 4. Frontend (new terminal)
cd frontend
cp .env.example .env.local
npm install && npm run dev      # http://localhost:3000
```

Then click **Load demo data**, open the `customer` feature set, publish `v0.1`, run
**Offline backfill** → **Train** (Models page) → **Online materialize** → **Predict**,
and check **Verification & Monitoring**.

To run jobs on a worker instead of inline: set `JOBS_EAGER=false` and run
`celery -A app.worker worker --loglevel=info` in `backend/`.

### Writing features

A feature is a single `SELECT` over the source tables (`events`, `labels`) that returns
`entity_id` and `value`, and is filtered by `:as_of` (and optionally `:window_start`, i.e.
`as_of - window_days`):

```sql
SELECT entity_id, COUNT(*) AS value
FROM events
WHERE event_type = 'login' AND ts > :window_start AND ts <= :as_of
GROUP BY entity_id
```

---

## 🔐 Security model

| Risk | Mitigation |
|------|------------|
| Secrets in git | `.env*` git-ignored everywhere (only `*.env.example` committed); no credentials in `alembic.ini` or compose; CI runs gitleaks |
| User-written feature SQL | Static validation (single `SELECT`/`WITH`, no comments/`;`, no write/DDL keywords, no dangerous functions, allow-listed tables only, only `:as_of`/`:window_start` binds), then run in a **read-only transaction** with a statement timeout and row cap, through a dedicated **`veristack_reader`** role that can only `SELECT` `events`/`labels` (`FEATURE_DATABASE_URL`) |
| Unauthenticated access | Every `/api/*` route requires a Supabase JWT (HS256 secret or JWKS); algorithm chosen by configured key type; `exp`/`sub`/`aud` required; anon tokens refused |
| Dev shortcuts leaking to prod | `ENVIRONMENT=production` refuses `AUTH_DISABLED`, wildcard CORS, and missing JWT config; disables `/docs`, `/openapi.json` and `/api/demo/seed` |
| Pickle (joblib) code execution | Models are only loaded from `ARTIFACT_DIR`, by a random server-generated name, after verifying the SHA-256 recorded at training time |
| Info leakage | Generic 500s (details only in server logs); DB errors are trimmed |
| Browser attacks | Strict CORS allow-list; CSP, `X-Frame-Options: DENY`, `nosniff`, Referrer-Policy (API and frontend) |
| Exposed services | Postgres/Redis bound to `127.0.0.1`; Redis requires a password; API container runs as non-root |
| Vulnerable dependencies | Pinned versions; `npm audit` and `pip-audit` in CI |

> **Note:** any authenticated user can manage all feature sets and models (single-tenant).
> Add per-user ownership/roles before exposing it to untrusted users.

---

## 🧪 Tests

```bash
cd backend && pytest -q && ruff check . && mypy app
cd frontend && npm run lint && npm run typecheck && npm run build
```

Backend tests use SQLite and cover the SQL sandbox (injection attempts), JWT handling,
production config guards, the end-to-end pipeline, point-in-time correctness,
late-data skew detection, model-artifact tampering, and migrations.
