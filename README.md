# VeriStack
## 🧰 Tech Stack (VeriStack)

┌──────────────────────────────────────────────────────────────┐
│  🖥️  Frontend                                                │
│  • Next.js (TypeScript)                                      │
│  • Tailwind CSS                                              │
│  • Recharts (dashboards)                                     │
├──────────────────────────────────────────────────────────────┤
│  🧠 Backend                                                  │
│  • FastAPI (Python)                                          │
│  • Pydantic (validation)                                     │
│  • SQLAlchemy + Alembic (ORM + migrations)                   │
│  • Celery + Redis (background jobs + queue)                  │
├──────────────────────────────────────────────────────────────┤
│  🗄️  Data / Auth / Storage                                   │
│  • PostgreSQL (Supabase in prod)                             │
│  • Supabase Auth (JWT)                                       │
│  • Supabase Storage (uploads + model artifacts)              │
├──────────────────────────────────────────────────────────────┤
│  📊 ML / Data                                                │
│  • pandas, numpy                                             │
│  • scikit-learn (baseline training + inference)              │
├──────────────────────────────────────────────────────────────┤
│  🔍 Observability / Quality                                  │
│  • OpenTelemetry (tracing)                                   │
│  • Structured logging                                        │
│  • Pytest (tests)                                            │
│  • Ruff (lint/format) + mypy (type checks)                   │
├──────────────────────────────────────────────────────────────┤
│  🚀 Deployment                                               │
│  • Vercel (frontend)                                         │
│  • Render (FastAPI API + Celery worker + Redis)              │
│  • Supabase (Postgres/Auth/Storage)                          │
├──────────────────────────────────────────────────────────────┤
│  🧪 Local Dev                                                │
│  • Docker Compose (Postgres + Redis)                         │
└──────────────────────────────────────────────────────────────┘
