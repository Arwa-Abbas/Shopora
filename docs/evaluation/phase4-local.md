# Phase 4 local retrieval verification

On 2026-11-10, the Windows PostgreSQL 17 `shopora` database had 826,053 imported products.
The `postgres` role enabled pgvector 0.8.7, Alembic applied `20261109_0004`, and the pinned
`all-MiniLM-L6-v2` model indexed the first 1,000 products in ASIN order. `alembic current`
reported `20261109_0004 (head)`, and `alembic check` reported no new upgrade operations.

Eight manually selected queries span jewelry, footwear, apparel, and accessories. Each has
one known relevant product in the indexed slice, verified from its catalog title. The exact
judgments and returned ASINs are in `phase4-local-judgments.json` and
`phase4-local-results.json`.

| Mode | Known targets found in top 10 | Mean target recall@10 |
| --- | ---: | ---: |
| Lexical | 6/8 | 0.75 |
| Vector | 8/8 | 1.00 |
| Hybrid | 8/8 | 1.00 |

This is a local smoke evaluation, not a full relevance benchmark. Only one target per query
was judged; other returned products may also be relevant, so the report's precision@10
numbers should not be interpreted as true precision. The 1,000 embeddings are a bounded
ASIN-ordered slice, not a random sample or full-catalog index. Vector and hybrid results
can change as coverage expands. Lexical search runs against the entire imported catalog.

Reproduce after activating pgvector and applying the migration:

```bat
python -m backend.pipelines.indexing.product_embeddings --limit 1000 --batch-size 32
python -m backend.pipelines.indexing.evaluate_retrieval docs\evaluation\phase4-local-judgments.json --k 10 --output docs\evaluation\phase4-local-results.json
```
