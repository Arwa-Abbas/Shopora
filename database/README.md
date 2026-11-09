# Database

Shopora uses local PostgreSQL. Alembic migrations in `backend/app/db/migrations/` manage the schema. `python -m backend.app.db.seed` inserts repeatable system metadata and three demo products. Import raw Amazon Fashion files explicitly with `python -m backend.pipelines.ingestion.amazon_fashion`; see the root README for Windows Command Prompt instructions. The vector migration requires pgvector installed in the PostgreSQL server installation and enabled by `CREATE EXTENSION vector` in the Shopora database.
