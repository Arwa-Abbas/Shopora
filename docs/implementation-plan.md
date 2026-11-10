# Implementation plan

The supplied blueprint is the source of truth. Work proceeds as runnable increments; later folders are added only when their phase starts.

## Phase 1 - bootstrap (implemented; native runtime verification pending)

- [x] Root Python package and `backend/`, `frontend/`, `agentic/` packages.
- [x] FastAPI liveness and database-aware readiness endpoints.
- [x] Next.js chat dashboard with the muted aubergine reference palette, light/dark switch, icon rail, collapsible dated chat history, responsive composer, Settings page, and chat-only trace rail.
- [x] Local PostgreSQL support without an extension requirement in Phase 1.
- [x] Initial Alembic migration and idempotent development seed.
- [x] LangGraph bootstrap workflow with typed state.
- [x] Backend smoke tests and live status in the trace rail; agent event data arrives with the chat workflow in Phase 5.
- [x] Browser-local conversation history for the preview; database-backed sessions and account isolation remain in Phase 8.
- [ ] Validate the complete native PostgreSQL/API/frontend flow on the target machine.

Exit proof: local PostgreSQL, FastAPI, and Next.js start; the browser reports API readiness.

## Phase 2 - schema and Amazon Fashion ingestion (implemented; full import optional)

- [x] Relational products, images, reviews, users, missions, cart and saved-item tables with foreign keys.
- [x] Streaming/batched JSONL metadata and review loader joined on `parent_asin`.
- [x] Transactional byte-offset checkpoints and restart option; idempotent product/review upserts.
- [x] Invalid-row, missing-price/image and orphan-review counts, plus a JSON report option.
- [x] Three clearly marked demo products in the idempotent seed.
- [x] Local PostgreSQL migration, seed, 600 metadata rows, resume check, and rollback-only review/orphan check.
- [ ] Full 2.5 GB dataset import; run explicitly when the local database has enough space and time.

Exit proof for code: migration has no model drift, parser tests pass, a second import resumes from the saved offset, and orphan reviews are counted without breaking the foreign key.

## Phase 3 - catalog search (implemented)

- [x] Weighted PostgreSQL full-text search with a trigger-maintained `tsvector` and GIN index.
- [x] Deterministic category, store, historical-price and rating filters.
- [x] Stable relevance, rating, review-count and price sorting with pagination.
- [x] Catalog, product detail, review and filter REST endpoints.
- [x] Data-backed Discover interface with responsive cards, filters, complete data states and a product/review detail drawer.
- [x] Historical-price and missing-data disclosures throughout the interface.

Exit proof: migration `20261109_0003` has no model drift; tests pass; the live API searches the local PostgreSQL catalog and the Discover page renders those records without fabricated product data.

## Phase 4 - embeddings and hybrid retrieval

- [x] Pin a CPU-friendly 384-dimensional Sentence Transformers model and add a bounded, incremental indexer.
- [x] Add versioned pgvector storage, lexical/vector candidates and reciprocal-rank fusion.
- [x] Add an evaluation command for labeled precision and recall at k.
- [x] Activate pgvector in the active PostgreSQL 17 database and apply the vector migration.
- [x] Index a bounded catalog slice and record lexical/vector/hybrid evaluation results.

On 2026-11-10, the local Windows PostgreSQL 17 database loaded pgvector 0.8.7, applied
`20261109_0004`, indexed 1,000 products, and passed `alembic check`. Eight labeled target
queries exercised all three retrieval modes; see `docs/evaluation/phase4-local.md` for results
and limitations. Extension activation and indexing remain per-database setup steps.

## Phase 5 - baseline agent workflow (implemented)

- [x] Provider abstraction (`agentic/models/`) with a Gemini REST provider and a deterministic
      no-provider path, selected from `LLM_PROVIDER` / `LLM_MODEL` / `LLM_API_KEY`.
- [x] Versioned, schema-validated prompts in `agentic/prompts/*.json`, loaded at startup.
- [x] Typed `ShoppingState` with additive reducers for trace and degradation markers.
- [x] Router, Catalog and Response agents with conditional LangGraph routing; only
      catalog-backed routes query the database.
- [x] Structured router output validated with Pydantic; unusable model output is repaired or
      rejected and always recorded as degraded, never accepted silently.
- [x] Typed catalog tool adapters over the existing service layer; no SQL or ORM in agents.
- [x] Real trace events (`run_started` to `run_completed`) with per-node durations, secret
      redaction, and a single `run_id` per turn.
- [x] `POST /api/chat` and `GET /api/chat/{session_id}`, with sessions/messages persisted by
      migration `20261109_0005`; a bounded persisted context window resolves multi-turn follow-ups.
- [x] Wire the dashboard chat page to `/api/chat` and render the trace panel from real events.

Exit proof: 59 tests pass and ruff is clean. The graph routes `search` (catalog call),
`cart` and `clarify` (no catalog call) distinctly, emits a complete trace for each, and
degrades to deterministic behaviour when the provider fails. Persisted history resolves an
elliptical follow-up such as `cheaper ones` without mixing trace events between turns.

The agent roles, shared state, routing, data contracts, and prompt/skill wiring are specified in `docs/agents.md`; the per-capability contracts live in `agentic/skills/`.

## Phase 6 - budget, review and recommendations (implemented)

- [x] Deterministic budget eligibility with exact remaining-budget/gap arithmetic, explicit
      `price_unknown` treatment, affordability and dollars-per-star value signals
      (`agentic/analysis/budget.py`).
- [x] Review retrieval and sampling with a composite `quality_score` that separates products
      sharing a star rating: Bayesian shrinkage, helpful-vote weighting, negation-aware lexicon
      sentiment, verified ratio, recency, and a recurring-complaint penalty
      (`agentic/analysis/{reviews,sentiment}.py`). Aspect themes and every claim carry real
      review ids as `evidence_refs`.
- [x] Deterministic relevance/quality/value ranking with hard constraints applied *before*
      scoring and explainable `score_components` (`agentic/analysis/ranking.py`).
- [x] Budget, Review and Recommendation agents, with Budget and Review fanned out in parallel
      and joined at Recommendation.
- [x] A `recommend` route distinct from `search`, so a plain search still pays for one catalog
      call and non-catalog routes touch no database.
- [x] Versioned `recommendation` and `review_summary` prompts; `allowed_tools` validated against
      the canonical tool registry at load time.
- [x] Ranked candidates, budget breakdown and review summaries persisted
      (migration `20261110_0006`) and rendered on the dashboard.

Exit proof: 150 tests pass and ruff is clean. An over-budget product with a perfect review
score is excluded while a poorly reviewed one inside budget is returned, so no soft signal
overrides a hard constraint. Two products sharing a rating are ordered by review quality, and a
lower-rated product with strong, helpful, verified reviews outranks a higher-rated one with a
thin unverified sample. `search` triggers no review reads and no ranking; `recommend` runs the
full fan-out under one `run_id` with both parallel branches present in the trace.

Deliberate deviation from the proposal's agent list: the Product Discovery agent (live external
sources) and the Cart agent are not part of this phase. Discovery needs an authorized external
provider and Cart requires the approval gate specified for Phase 8; both are tracked there
rather than stubbed here.

## Phase 7 - MCP

Expose bounded tools through an MCP server that delegates to the same backend service layer used by REST.

## Phase 8 - missions, memory and approval-gated cart

Persist explicit preferences, sessions and missions. Add LangGraph interrupt/resume and server-enforced prepare/confirm cart mutations.

## Phase 9 - comparison, traces and polish

Add comparison workflows, SSE trace UI, complete data states, accessibility and responsive behavior.

## Phase 10 - evaluation and release

Measure routing, retrieval, recommendation constraints, memory, cart safety and latency; freeze dependencies and document reproducible demos.

## Phase 11 - optional visual search

Only after the text system passes acceptance criteria, evaluate image coverage and add CLIP-like retrieval if useful.
