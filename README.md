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

## 🧰 Tech Stack (VeriStack)

| Layer | Tools |
|------|------|
| 🖥️ Frontend | Next.js (TypeScript) + Tailwind CSS + Recharts |
| 🧠 Backend | FastAPI (Python) + Pydantic + SQLAlchemy + Alembic |
| 🧵 Jobs | Celery + Redis |
| 🗄️ Data/Auth/Storage | PostgreSQL (Supabase) + Supabase Auth (JWT) + Supabase Storage |
| 📊 ML/Data | pandas + numpy + scikit-learn |
| 🔍 Observability | OpenTelemetry + structured logging |
| 🧪 Quality | Pytest + Ruff + mypy |
| 🚀 Deploy | Vercel (frontend) + Render (API + worker + Redis) + Supabase |
| 🧰 Local Dev | Docker Compose (Postgres + Redis) |
