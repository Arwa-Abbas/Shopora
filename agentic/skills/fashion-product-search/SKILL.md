---
name: fashion-product-search
description: Retrieve grounded fashion product candidates from the local Amazon Fashion catalog using lexical, semantic, or hybrid retrieval. Activate when a query needs products found or filtered from the catalog.
---

# When to use

Activate when the user wants to find, browse, or filter fashion products, or when another
agent needs a grounded candidate set to reason over (budget, review, recommendation,
comparison). Do not activate for questions that are purely about an already-selected product,
for cart actions, or for live external prices (that is the optional Discovery agent).

# Procedure

1. Receive the normalized intent and constraints from the Router (query text, category,
   price band, minimum rating, desired result count `k`).
2. Choose a retrieval mode:
   - `lexical` for exact keyword / attribute queries,
   - `vector` for fuzzy natural-language intent ("breathable black sneakers"),
   - `hybrid` (default) to fuse both with reciprocal-rank fusion.
3. Call the catalog retrieval tool (`search_products` / `semantic_search_products`), which
   delegates to `backend.app.services.retrieval.retrieve`. Pass hard filters (category,
   price, rating) as structured arguments; never as free text appended to SQL.
4. Apply hard constraints (category, price when known, explicit exclusions) to the fused
   candidate set.
5. Return bounded `ProductCandidate` records (grounded `parent_asin` + score + match reasons).

# Rules

- Return only `parent_asin` values that exist in the local catalog. Never invent products.
- Respect the maximum `k` and pagination bounds enforced by the tool schema.
- If vector retrieval is unavailable (pgvector not enabled), fall back to `lexical` and record
  the degraded mode in the trace instead of failing silently.
- Prices are historical observations. Do not present them as current offers or inventory.
- When no product matches, return an empty candidate set with a "no matches" reason, never a
  fabricated or loosened result the user did not ask for.

# Output

A list of `ProductCandidate` objects with `parent_asin`, `match_reasons`, `score_components`,
and the retrieval `mode` actually used, written to shared state for downstream agents.
