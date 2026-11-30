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

Exit proof: test count is unverified in this document; the graph routes `search` (catalog call),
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

Exit proof: test count is unverified in this document. An over-budget product with a perfect review
score is excluded while a poorly reviewed one inside budget is returned, so no soft signal
overrides a hard constraint. Two products sharing a rating are ordered by review quality, and a
lower-rated product with strong, helpful, verified reviews outranks a higher-rated one with a
thin unverified sample. `search` triggers no review reads and no ranking; `recommend` runs the
full fan-out under one `run_id` with both parallel branches present in the trace.

The proposal's Product Discovery and Cart agents were not part of this phase. Both are now built
(Phase 6b and Phase 8 below).

## Phase 7 - MCP (implemented)

- [x] `backend/mcp/` package: `tools.py` (validated, bounded operations over the shared service
      layer) and `server.py` (FastMCP server, stdio or local streamable HTTP).
- [x] Five read-only tools: `search_products`, `get_product_details`, `get_product_reviews`,
      `semantic_search_products`, `get_catalog_filters`, all annotated `readOnlyHint`.
- [x] Model-supplied arguments treated as untrusted: pattern-checked identifiers, length-capped
      text, range-checked filters, hard ceilings on page size, review count and text length.
- [x] Prices always labelled historical; review text returned with an explicit untrusted-content
      note; a missing vector index or embedding model yields a clear tool error, not a crash.
- [x] One short-lived database session per tool call; nothing is held between calls.
- [x] Protocol-level tests drive a real MCP client against the server in memory.
- [x] `mcp==1.12.0` pinned in `pyproject.toml`; setup documented in `docs/mcp.md`.

Exit proof: test count is unverified in this document. A stdio client launched as a subprocess
initialises the server and lists all five tools with their schemas. Out-of-contract arguments
(oversized pages, inverted price ranges, malformed identifiers, SQL-shaped input) are rejected
before any query runs.

The preference and cart tools needed user identity and the approval gate, so they shipped
with Phase 8 (`docs/mcp.md`). Tool calls against a real PostgreSQL through an MCP client are
covered by the integration tests and by the evaluation harness.

## Phase 8 - memory, cart, missions and the account UI (implemented)

Backend (migration `20261127_0007`):

- [x] Preview sign-in: demo credentials from settings, HMAC-signed expiring bearer token,
      `GET /api/auth/me`; an invalid token is a 401, never silent anonymity (ADR-024). Two demo
      accounts (Guest and Arwa) so per-account isolation can be shown.
- [x] Memory: whitelisted, validated, user-visible preferences (`GET /api/memory`,
      `PUT/DELETE /api/memory/{key}`),
      loaded into every signed-in chat turn (ADR-023).
- [x] Approval-gated cart: `cart_actions` with a single-use, expiring, user-bound token stored
      only as a hash; no endpoint changes the cart in one call (ADR-020).
- [x] Cart agent with LangGraph `interrupt`/`resume`; applies a change only on an explicit
      approval (`POST /api/chat/{session_id}/approval`). Cart changes are one item at a time.
- [x] Saved items (service, API, chat): "save the first one", "save all of them", "show my
      saved items". Saved items are bookmarks, so they change immediately and need no approval.
- [x] Missions (service, API, page).
- [x] Session ownership and per-account chat history.
- [x] Optional Gemini interpretation of cart wording, validated and with a rule fallback.

Frontend:

- [x] Real login, per-account chat history, approval card in chat, Cart page (photos, prices,
      quantity steppers, order summary), Saved page, Memory page, Missions page.

Later additions to this phase:

- [x] **Memory from chat.** "I wear size M", "my budget is usually $80", "I hate polyester" and
      "forget my sizes" are recognised by deterministic rules and stored through the same
      validation as the Memory page (ADR-027).
- [x] **MCP preference and cart tools** with user identity, and the Catalog and Review agents
      now reach their data through the MCP tool layer (ADR-026, ADR-029).
- [x] Message ordering fix (user message and reply no longer share a timestamp).
- [x] Optional Langfuse Gemini call tracing: model, usage metadata, latency and
      route/run metadata are recorded only when keys are configured; prompt/user content remains
      disabled unless `LANGFUSE_CAPTURE_CONTENT=true`.

Deliberately not built: durable checkpoints (ADR-021). A paused approval is held in server
memory; if the API restarts while a change is waiting, it is cancelled and the shopper asks
again.

Exit proof: backend tests pass against a real PostgreSQL 17 (including a rolled-back
integration suite for the cart, saved items, missions and MCP account tools), ruff is clean,
and the frontend passes `tsc`, `eslint` and `next build`.

## Phase 6b - Product Discovery agent, live web (implemented)

The proposal's Product Discovery agent searches live external sources for additional products,
prices and purchase links.

- [x] `ddgs` metasearch (no API key) for text and image results, cleaned, de-duplicated and
      bounded; editorial pages and non-store domains are filtered out.
- [x] The shopper chooses: for a plain search the Router asks "catalog or live web?" and
      answers from the chosen source. Naming a source in the message skips the question.
- [x] Web results are mapped into the catalog candidate shape so the **Budget** and
      **Recommendation** agents run on them unchanged: over-budget results are dropped.
- [x] The Review agent cannot run on web results (a search result has no review text), so the
      star rating printed in the snippet is used with the same Bayesian smoothing, and a result
      with no rating is labelled "No rating found" rather than scored (ADR-028).
- [x] Result cards link to the store and show rating and budget chips.

Limit: snippets often omit price and rating, so some cards are labelled unknown. Reading the
product pages themselves (for example their structured data) would fix that and is not built.

## Phase 9 - comparison, traces and polish (comparison implemented)

- [x] **Comparison agent**, in chat (ADR-025). "Compare the first and second", "compare these",
      or "compare red dress vs blue dress". It builds a side-by-side card (price, rating, review
      quality, verified purchases, what reviewers praise and complain about, store), marks the
      best value per row, writes the trade-offs, and shows missing data as missing. There is no
      separate Compare page.
- [ ] SSE trace stream (the trace panel works but arrives with the reply).
- [ ] Accessibility and responsive pass, and a sweep of empty and error states.

## Phase 10 - evaluation and release (harness implemented; run it on the full database)

- [x] `python -m backend.pipelines.evaluation.run` measures all seven criteria from the
      proposal: retrieval Precision@K and Recall@K, recommendation constraint satisfaction,
      routing accuracy (route and agents activated), MCP tool execution accuracy, memory
      consistency, task completion (including the approval-gated cart) and response time. It
      rolls back everything it touches. See `docs/evaluation.md`.
- [ ] Run it on the full catalog (and once with `--llm`) and keep the generated
      `docs/evaluation/results.md`.
- [ ] Freeze dependencies. The demo script is `docs/demo-script.md`.
- Docker packaging is out of scope.
