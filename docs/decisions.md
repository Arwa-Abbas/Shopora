# Architecture decision record

Short, dated records of the decisions that shape Shopora, with their rationale and status.
New decisions are appended; superseded ones are marked, not deleted.

## ADR-001 — PostgreSQL + pgvector, not MongoDB
**Status:** accepted. Structured products/variants/reviews, join keys, user/cart transactions,
filters, and hybrid vector retrieval are best served by relational constraints and SQL; JSONB
columns cover variable fashion details. A single store avoids a separate vector database for
the MVP.

## ADR-002 — LangGraph (Python) for agent orchestration
**Status:** accepted. We need conditional routing, typed shared state, parallelizable analysis,
a checkpointer, and interrupt/resume for human approval. LangGraph provides these directly.

## ADR-003 — FastAPI + SQLAlchemy 2 + Alembic, routes under `/api/*`
**Status:** accepted. Typed request/response validation, migrations, and a conventional service
layer. No `/v1` folder; versioning, if ever needed, is deferred.

## ADR-004 — Agentic package runs in-process for the MVP
**Status:** accepted. LangGraph executes inside the FastAPI process; agents call backend
service code directly instead of making HTTP calls back to the API. MCP can be launched
separately (local stdio/localhost) to demonstrate the protocol. Rationale: lower latency and
no duplicated business logic.

## ADR-005 — Historical prices only; no live pricing or inventory claims
**Status:** accepted. Dataset prices are stored as `historical_price` and always labelled as
historical. The system never claims current price, stock, Amazon affiliation, or checkout.
Local-currency conversion is shown only with an explicit, documented rate.

## ADR-006 — Pinned CPU embedding model, versioned vectors
**Status:** accepted. `all-MiniLM-L6-v2` (384-dim) pinned by id + revision; the stored
`model_version` guards against mixing vectors from different models. CPU-friendly batch jobs
first; approximate (HNSW) indexes after enough rows are loaded.

## ADR-007 — Hybrid retrieval via reciprocal-rank fusion
**Status:** accepted. Start with exact filters + full-text search, add vector similarity, then
fuse the two candidate lists with RRF and apply hard constraints. Weights are chosen by offline
evaluation (Precision@K / Recall@K), not by LLM intuition.

## ADR-008 — Single service layer shared by REST and MCP
**Status:** accepted. MCP tools call the same backend service methods as REST routes, so
product/cart business rules exist in exactly one place. All model-generated text is treated as
untrusted input.

## ADR-009 — Deterministic budget, filters, and ranking arithmetic
**Status:** accepted. Budget eligibility, filtering, and ranking scores are computed in code.
The LLM normalizes intent and writes explanations grounded in the computed `score_components`;
it does not produce totals or reorder results on intuition.

## ADR-010 — Cart writes behind a mandatory human-approval gate
**Status:** accepted. Cart mutations use prepare → interrupt → explicit approval → commit, with
a single-use expiring token and idempotent, server-authorized writes. No write occurs without
a logged-in user's explicit confirmation. No checkout/payments in scope.

## ADR-011 — Skills as on-demand capability contracts
**Status:** accepted. Each agent capability is described by a `SKILL.md` loaded on demand by a
registry, rather than injecting every instruction into every model call. Runtime wiring
(prompt, tools, schema) lives in versioned prompt JSON separate from the human-readable skill.

## ADR-012 — Fashion-first scope; voice excluded; visual search last
**Status:** accepted. The MVP specializes in fashion products. Voice is out of scope. Image /
visual similarity search is optional and only attempted after all core text phases pass.

## ADR-013 — Reviews store a non-null `parent_asin`; orphans are reported, not reattached
**Status:** accepted (deviation from the blueprint's nullable-FK suggestion). Reviews require a
matching product; unmatched reviews are counted and sampled in the ingestion report and skipped
rather than stored against an incorrect or null product. Revisit if orphan-review analysis
becomes a product requirement — a nullable FK or a staging table would then be reconsidered.

## ADR-014 — Review quality is a composite score, not the star average
**Status:** accepted. A rounded star rating cannot separate two products that share it, so the
Review agent computes a `quality_score` in `agentic/analysis/reviews.py` from five normalised
components: a Bayesian-shrunk rating (0.40), a helpful-vote-weighted rating (0.20), lexicon
sentiment over review text (0.20), the verified-purchase ratio (0.10) and a recency decay
(0.10), minus a penalty for recurring complaints about sizing, quality, durability or accuracy.
Shrinkage uses a 4.0 prior with a weight of 20 virtual ratings, so a 5.0 from three ratings
cannot outrank a 4.6 from nine thousand. The mechanism is rating-agnostic: it separates
products at any rating level, and a lower-rated product with strong evidence can outrank a
higher-rated one with thin, unverified, complaint-heavy reviews.

## ADR-015 — Sentiment is lexicon-based, not model-based
**Status:** accepted. Review sentiment feeds a numeric ranking, and ranking inputs must be
reproducible: the same text must always yield the same score, and a reviewer must not be able
to change our score by writing instructions in their review. A small, auditable, negation-aware
fashion lexicon is therefore used instead of an LLM call. Revisit only if evaluation shows the
lexicon materially misreads the corpus; an LLM classifier would need caching and a fixed
version to preserve reproducibility.

## ADR-016 — Hard constraints are applied before scoring, in code
**Status:** accepted. `agentic/analysis/ranking.py` filters candidates that violate a stated
budget, minimum price or minimum rating *before* computing any score, and records each removal
with a reason code. A soft signal therefore cannot promote an over-budget product, however good
its reviews. Final order is a deterministic weighted sum (relevance 0.35, review quality 0.30,
affordability 0.20, preference match 0.15) with documented tie-breakers, so ranking is
reproducible and Precision@K remains measurable.

## ADR-017 — The LLM explains the ranking; it never produces it
**Status:** accepted. The Recommendation agent computes the order and the `score_components`,
then passes only those computed facts to a versioned prompt that writes prose. The prompt is
told not to reorder, and the agent enforces this structurally: the completion replaces only the
`explanation` string. On any provider failure a deterministic explanation built from the same
components is used and the turn is marked degraded. The Response agent passes that narrative
through rather than regenerating it, so the same facts are never narrated twice.

## ADR-018 — Unknown values score neutrally and are labelled, never zero
**Status:** accepted. A missing price is not free and a product without reviews is not bad. Both
score at the neutral midpoint (0.5) for their component and carry an explicit label
(`price_unknown`, `no_review_evidence`) that surfaces in the UI. The one exception is a stated
hard budget ceiling: an unknown price cannot be proven to respect it, so such candidates are
excluded with the reason `price_unknown_with_budget` rather than ranked.

## ADR-019 — A separate `recommend` route, narrower than `search`
**Status:** accepted. The proposal requires the Router to activate only the agents a query
needs. "Show me running shoes" therefore pays for one catalog call, while "which should I buy"
routes to `recommend` and fans out to Budget and Review in parallel before ranking. "Top rated
shoes" stays a `search` with a rating filter, because that phrasing states a constraint rather
than asking to be chosen for; a recommendation request with nothing concrete to rank routes to
`clarify` instead of guessing a query. Parallel fan-out is safe because `trace` and `degraded`
use additive reducers and Budget and Review write disjoint state keys.
