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
      | checkpointer + history + trace events (returned with chat reply; SSE unverified)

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
| `agentic/` | Agent prompts, skills, tool adapters, workflow graph, memory layer (short- and long-term) | Direct frontend components or raw SQL from the LLM |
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

- `POST /api/chat` — run one conversational turn through the agent graph; returns the reply,
  grounded candidates, recommendations, route, choices and trace events for that run.
- `GET /api/chat/{session_id}` — the stored turns of one conversation.
- `POST /api/chat/{session_id}/approval` — approve or reject an approval-gated cart change.
- `POST /api/auth/register`, `POST /api/auth/login`, `GET /api/auth/me` — preview
  account registration, bearer sign-in and current-account lookup.
- `GET /api/memory`, `PUT/DELETE /api/memory/{key}` — list, set and forget signed-in
  preferences.
- `GET /api/cart`; `POST /api/cart/actions`; `GET /api/cart/actions/{action_id}`;
  `POST /api/cart/actions/{action_id}/confirm|cancel` — view and approval-gate cart operations.
- `GET /api/saved`, `PUT/DELETE /api/saved/{parent_asin}` — saved-item bookmarks.
- `GET/POST /api/missions`, `GET/PATCH/DELETE /api/missions/{mission_id}` — create and maintain
  shopping missions.
- MCP is exposed by `backend/mcp/server.py` over stdio or local streamable HTTP; it is not an
  SSE endpoint.

## Database

PostgreSQL is the source of truth. Alembic migrations in `backend/app/db/migrations/` record
the application schema; `backend.app.db.seed` is idempotent and inserts deterministic system
metadata plus three clearly marked demo products (no prices).

Current schema:

| Table | Purpose |
| --- | --- |
| `products` | `parent_asin` PK, title, category, store, JSONB features/categories/details, `historical_price`, `average_rating`, `rating_number`, `source`, and a trigger-maintained weighted `search_document` (`tsvector`) with a GIN index. |
| `product_images` | Ordered image URL variants per product (cascade on product delete). |
| `reviews` | Hashed stable `id` PK, `parent_asin` FK, rating, title/body, timestamp, helpful votes, verified-purchase flag, JSONB images. |
| `product_embeddings` | `parent_asin` FK, `model_version`, `content_hash`, `vector(384)` embedding, HNSW cosine index. Populated by the bounded CPU indexer. |
| `users`, `missions` | Account and persisted shopping-mission scaffolding (goal, constraints JSONB, status). |
| `carts`, `cart_items`, `saved_items` | Per-user cart (unique item per cart, positive-quantity check) and saved products. No checkout/payments in scope. |
| `chat_sessions`, `chat_messages` | One conversation thread and its turns. Each assistant turn stores its route, grounded candidates and trace. |
| `user_preferences` | Whitelisted, strict-shape per-user preferences. |
| `cart_actions` | Expiring, user-bound, single-use cart proposals (token hash only). |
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

> **pgvector activation:** v0.8.7 is active on the verified Windows PostgreSQL 17 database;
> migration `0004` and a bounded 1,000-product index were applied on 2026-11-10. A new database
> still needs `CREATE EXTENSION IF NOT EXISTS vector` by a superuser before migration `0004`.
> Vector/hybrid retrieval returns 503 before the table is configured; lexical search is unaffected.

## Agentic core (Phase 5, implemented)

The `agentic` package owns graph state and orchestration. It holds the Phase 1 bootstrap
graph used by the readiness probe, and the shopping workflow that backs `/api/chat`:

```text
START -> router -> (conditional) -> catalog -> [budget + review] -> recommendation -> response
                   |-> web_discovery -> budget -> recommendation -> response
                   |-> compare | memory -> response
                   |-> cart_prepare -> cart_approval [interrupt] -> response
                   \-> response
```

The full routing table is in `docs/agents.md` (see "The complete flow").

- **Provider abstraction** (`agentic/models/`): agents depend on an `LLMProvider` protocol with
  two operations (`generate_text`, `generate_json`), never on a vendor SDK. `GeminiProvider`
  calls the Generative Language REST API and uses Gemini's native JSON mode for structured
  output. `build_provider()` returns `None` when `LLM_PROVIDER=none`, and the workflow then runs
  its deterministic path with no network calls — which is also how routing is unit-tested.
- **Versioned prompts** (`agentic/prompts/*.json`): system prompt, instructions, allowed tools
  and decoding settings live in JSON validated by `PromptSpec` at startup. User text is passed
  as the user turn and never interpolated into system instructions.
- **Router agent**: asks the LLM for a structured `RouterDecision`, validates it with Pydantic,
  then sanity-checks it (known route, non-empty search query, coherent price bounds). Unusable
  output is repaired from the deterministic rules or discarded, and either way a `degraded`
  marker is recorded — bad model output never passes silently. `agentic/agents/intent_rules.py`
  holds the pure-function fallback: keyword routing plus regex extraction of budget, rating and
  category constraints.
- **Catalog agent**: no LLM. Calls the catalog through the MCP tool layer (`backend.mcp.tools`, ADR-026), which wraps `backend.app.services.catalog`, so
  hard constraints become SQL filters the model cannot widen and results stay reproducible for
  Precision@K measurement.
- **Response agent**: the LLM writes the narrative from a compact fact sheet of already-retrieved
  values; it has no database access and cannot add products. A deterministic template produces
  the same information when no provider is configured or a call fails.
- **Typed state** (`ShoppingState`): additive reducers for `trace` and `degraded` so nodes append
  without read-modify-write, keeping future parallel nodes safe.
- **Tracing** (`agentic/observability/trace.py`): every node opens a span and emits
  `node_started` / tool / LLM / `node_completed` events under one `run_id`, with durations and
  secret redaction.
- **Conversation continuity**: the API loads a bounded context window from persisted chat
  messages for each turn. This survives API restarts and keeps per-run trace state isolated.
  Pause/resume approval is implemented with an in-process `MemorySaver` checkpointer
  (`agentic/workflows/checkpoint.py`), and conversation continuity is persisted in chat history.
  Durable/PostgreSQL graph checkpoints are not implemented (ADR-021).

Dependencies are injected as an `AgentDeps` bundle rather than imported, so the graph performs no
I/O of its own: production binds a request-scoped database session, and tests inject fakes.

Agent and workflow specifications live in `docs/agents.md`.

## MCP (Phase 7)

A backend-hosted MCP server (`backend/mcp/`, implemented in Phase 7) exposes bounded, read-only
catalog tools (`search_products`, `get_product_details`, `get_product_reviews`,
`semantic_search_products`, `get_catalog_filters`) plus user-scoped `get_user_preferences`,
`set_user_preference`, `view_cart`, `prepare_cart_action`, `commit_cart_action` and
`cancel_cart_action` (identity from `SHOPORA_MCP_TOKEN`); see `docs/mcp.md`. The Catalog and
Review agents call this tool layer in process (ADR-026). The
MCP server calls the **same** service methods as the REST routes so business rules are not
duplicated, and it treats all model-generated text as untrusted input.

## Offline pipelines

Offline data engineering lives under `backend/pipelines/` with stable `ingestion/`,
`indexing/`, and `evaluation/` subpackages (cleaning happens inside ingestion). The Amazon Fashion metadata and reviews are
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
