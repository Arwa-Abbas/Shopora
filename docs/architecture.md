# Architecture

```text
Next.js browser -> FastAPI /api/* -> services/repositories -> PostgreSQL
                         |
                         +-> in-process LangGraph workflows -> typed tools/services
```

Phase 1 intentionally contains only the minimum vertical slice. FastAPI owns HTTP validation and readiness; SQLAlchemy owns database access; Alembic owns schema changes. The `agentic` package owns graph state and orchestration and must not issue unrestricted LLM-generated SQL. The frontend consumes one configured API base URL and contains no provider or database secrets.

PostgreSQL is the source of truth. Alembic records the application schema. `backend.app.db.seed` is safe to rerun and inserts deterministic bootstrap metadata in Phase 1. pgvector is introduced with semantic retrieval in Phase 4.

Raw Amazon Fashion metadata and reviews are local inputs, not application startup dependencies. They are joined by `parent_asin` in Phase 2 using bounded-memory streaming jobs.

Offline data engineering lives under `backend/pipelines/` with stable `ingestion/`, `preprocessing/`, and `indexing/` subpackages. Pipeline modules may use backend database models and repositories, but request handlers do not import or run bulk ingestion jobs.
