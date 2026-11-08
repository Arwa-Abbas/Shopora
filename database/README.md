# Database

Shopora uses local PostgreSQL. Alembic migrations in `backend/app/db/migrations/` manage the schema. `python -m backend.app.db.seed` inserts repeatable system metadata and three demo products. Phase 2 adds products, images, reviews, users, missions, carts, saved items, and ingestion checkpoints. Import raw Amazon Fashion files explicitly with `python -m backend.pipelines.ingestion.amazon_fashion`; see the root README for Windows Command Prompt instructions. A pgvector extension and vector schema will be added in Phase 4.
