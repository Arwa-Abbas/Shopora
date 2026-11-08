# Database

Phase 1 uses a locally installed PostgreSQL server. Alembic migrations in `backend/app/db/migrations/` manage its schema, and `python -m backend.app.db.seed` inserts repeatable bootstrap rows. See the root README for Windows Command Prompt setup. A pgvector extension and vector schema will be added in Phase 4.
