# Architecture

Shopora is a local-first, agentic fashion shopping assistant. It pairs a Next.js dashboard
with a FastAPI service, PostgreSQL (with pgvector for semantic retrieval), and in-process
LangGraph agent workflows. It runs locally without Docker. This document is the live
architecture reference; it is updated as each phase lands.

## Request and data flow

```text
Next.js dashboard
      | HTTP (one configured API base URL, no secrets in the browser)
      v
FastAPI  /api/*            -> request validation, auth/session (later phases), response shapes
      |                        |
      | in-process            +-> SQLAlchemy services / repositories -> PostgreSQL (+ pgvector)
      v
LangGraph agentic package  -> Router -> Catalog/Discovery -> Budget + Review
      |                                 -> Recommendation/Comparison -> Response
      | typed tools
      v
Backend MCP server         -> same service layer as REST (no duplicated business logic)
      ^
      | checkpointer + history + trace events (SSE to the UI)

Offline pipeline: raw JSONL -> validate/normalize -> PostgreSQL -> embeddings/indexes
```

Two dashed truths hold everywhere:

- The browser and the LLM never receive database credentials or unrestricted SQL. All data
  access is through typed services or bounded MCP tools.
- Dataset prices are **historical observations**, never live offers or inventory.

## Layer ownership

| Layer | Owns | Must not own |
| --- | --- | --- |
| `frontend/` | Pages, components, typed API client, UI state, display formatting | LLM keys, SQL, MCP credentials, agent business rules |
| `backend/app/api/` | Request validation, auth, response shapes, streaming endpoints | Ranking/prompt logic, bulk ingestion |
| `backend/app/services/` | Transactional business ops, search filters, cart, persistence | LLM planning or LangGraph state |
| `backend/mcp/` (Phase 7) | MCP tool exposure, typed validation, identity forwarding | Duplicate product/cart business logic |
| `agentic/` | Agent prompts, skills, tool adapters, workflow graph, memory policy | Direct frontend components or raw SQL from the LLM |
| `backend/pipelines/` | Repeatable ingestion, cleaning, joining, embeddings, indexes | User conversation handling |
| `evaluation/` (Phase 10) | Offline metrics, agent tests, reproducible reports | Production writes to user carts |

**Dependency rule (one-way):** frontend → FastAPI → agentic workflow → typed backend
services / MCP tools → database. In the same Python process, agents share backend service
code rather than making HTTP calls back to the API. Dependency injection keeps imports
one-way and prevents cycles.

## Backend

FastAPI (`backend/app/main.py`) owns HTTP validation and readiness; SQLAlchemy owns database
access; Alembic owns schema changes. Routes live under `/api/*` with **no `/v1` folder**.
`get_settings()` reads configuration from `.env` via `pydantic-settings`; secrets never leave
`.env`. CORS origins are configured, not wildcarded in production.

Current endpoints:

- `GET /health` and `GET /api/health` — liveness and database-aware readiness (readiness also
  reports whether pgvector is installed and runs the LangGraph bootstrap graph).
- `GET /api/catalog/products` — full-text search with category/store/price/rating filters,
  sorting, and pagination.
- `GET /api/catalog/products/{parent_asin}` — product detail.
- `GET /api/catalog/products/{parent_asin}/reviews` — paginated reviews with sort.
- `GET /api/catalog/filters` — available category/store facets and price/rating bounds.
- `GET /api/catalog/retrieve` — lexical / vector / hybrid retrieval (vector and hybrid require
  pgvector; the route returns 503 when the vector index is not configured).

Chat, missions, recommendations, comparisons, cart, preferences, and trace-stream endpoints
arrive in later phases (see `docs/implementation-plan.md`).

## Database

PostgreSQL is the source of truth. Alembic migrations in `backend/app/db/migrations/` record
the application schema; `backend.app.db.seed` is idempotent and inserts deterministic system
metadata plus three clearly marked demo products (no prices).

Schema (as migrated through Phase 4):

| Table | Purpose |
| --- | --- |
| `products` | `parent_asin` PK, title, category, store, JSONB features/categories/details, `historical_price`, `average_rating`, `rating_number`, `source`, and a trigger-maintained weighted `search_document` (`tsvector`) with a GIN index. |
| `product_images` | Ordered image URL variants per product (cascade on product delete). |
| `reviews` | Hashed stable `id` PK, `parent_asin` FK, rating, title/body, timestamp, helpful votes, verified-purchase flag, JSONB images. |
| `product_embeddings` | `parent_asin` FK, `model_version`, `content_hash`, `vector(384)` embedding, HNSW cosine index. Populated by the bounded CPU indexer. |
| `users`, `missions` | Account and persisted shopping-mission scaffolding (goal, constraints JSONB, status). |
| `carts`, `cart_items`, `saved_items` | Per-user cart (unique item per cart, positive-quantity check) and saved products. No checkout/payments in scope. |
| `ingestion_checkpoints` | Byte-offset + stats checkpoint per ingestion stage for resumable imports. |
| `system_metadata` | Key/value bootstrap metadata. |

Price, quantity, and (later) approval operations use validated numeric types, idempotent
upserts, and database transactions. Foreign keys and cascade policy are declared
deliberately; the LLM never supplies free-form SQL.

## Retrieval

Retrieval (`backend/app/services/retrieval.py`) supports three modes:

- **lexical** — PostgreSQL `websearch_to_tsquery` over the weighted `search_document`.
- **vector** — pgvector cosine nearest-neighbour over `product_embeddings`, filtered by
  `model_version`.
- **hybrid** — reciprocal-rank fusion of the lexical and vector candidate lists.

Hard filters (category, price, rating) are applied as structured constraints. The embedding
model is pinned by id + revision + version string (`all-MiniLM-L6-v2`, 384-dim, CPU), and the
stored `model_version` guards against mixing vectors from different models. Retrieval quality
is measured offline with Precision@K / Recall@K against labelled judgments
(`backend/pipelines/indexing/evaluate_retrieval.py`).

> **pgvector note (environment blocker):** the v0.8.7 extension builds and installs on the
> target Windows machine, but Windows Application Control currently blocks PostgreSQL from
> loading `vector.dll`. Until an administrator clears that policy, the vector migration cannot
> be applied and vector/hybrid retrieval returns 503. Lexical search is unaffected. This is an
> environment/policy issue, not a code defect.

## Agentic core (from Phase 5)

The `agentic` package owns graph state and orchestration. Today it holds a typed LangGraph
bootstrap workflow used by the readiness probe. From Phase 5 it grows into the real workflow:

- A **provider abstraction** with structured (Pydantic) outputs and low-temperature prompts.
- A **Router/Planner** that normalizes intent and activates only the agents a query needs
  (minimal routing, a max-hop and max-tool-call budget to prevent runaway execution).
- Specialized agents — Catalog, Discovery (optional, live), Budget, Review, Recommendation,
  Comparison, Cart, Response — each defined by a `SKILL.md` (`agentic/skills/`) and a versioned
  prompt JSON (`agentic/prompts/`).
- **Shared typed state** (`ShoppingState`) carrying IDs, raw query, normalized intent,
  constraints, candidates, scores, approval state, and trace events.
- **Deterministic code** for budget, filters, and ranking arithmetic — the LLM writes
  explanations, not totals.
- A **checkpointer** plus interrupt/resume for the human-approved cart flow.

Agent and workflow specifications live in `docs/agents.md`.

## MCP (Phase 7)

A backend-hosted MCP server exposes bounded, read-mostly tools (`search_products`,
`get_product_details`, `get_product_reviews`, `semantic_search_products`,
`get_user_preferences`) plus guarded `prepare_cart_action` / `commit_cart_action` writes. The
MCP server calls the **same** service methods as the REST routes so business rules are not
duplicated, and it treats all model-generated text as untrusted input.

## Offline pipelines

Offline data engineering lives under `backend/pipelines/` with stable `ingestion/`,
`preprocessing/`, and `indexing/` subpackages. The Amazon Fashion metadata and reviews are
joined by `parent_asin` using bounded-memory streaming jobs; each committed batch advances a
byte-offset checkpoint in the same transaction, so imports are resumable and idempotent.
Orphan reviews (no matching product) are counted and sampled, not silently reattached. Raw
JSONL and generated vectors are local inputs, never application-startup dependencies and
never committed.

## Security and observability (expanded in Phases 8–10)

- Per-user authentication/authorization for sessions, missions, saved items, traces, and cart.
- No browser-side secrets; least-privilege database and tool access; external host allowlists,
  tool schema limits, pagination caps, token budgets, and query timeouts.
- Prompt-injection defense: dataset text, reviews, and external pages are evidence, never
  privileged instructions.
- All cart mutations require explicit authenticated confirmation and are idempotent.
- Trace events (`run_started`, `router_decision`, `node_started`, `tool_called`,
  `tool_succeeded`, `tool_failed`, `node_completed`, `approval_requested`,
  `approval_resolved`, `run_completed`) carry run/timestamp/duration/status and stream to the
  UI; logs omit tokens, secrets, and raw private messages.

## Related documents

- `docs/agents.md` — agent roles, shared state, routing, data contracts, prompts/skills.
- `docs/decisions.md` — the explicit architecture decisions and their rationale.
- `docs/implementation-plan.md` — phased plan and per-phase exit criteria.
- `agentic/skills/` — per-capability `SKILL.md` contracts.
