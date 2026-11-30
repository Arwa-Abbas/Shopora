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
**Status:** superseded by ADR-026 for catalog and review tool access. LangGraph still executes
inside the FastAPI process and no agent makes HTTP calls back to the API. ADR-026 adds the
in-process MCP bridge used by the Catalog and Review agents, while external MCP clients remain
separate local stdio/localhost processes. Rationale: lower latency and no duplicated business
logic, with a shared tool implementation.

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

## ADR-012 — Fashion-first scope
**Status:** accepted. The MVP specializes in fashion products.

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

## ADR-020 — The approval gate is enforced by the service, not by the graph
**Status:** accepted. Every cart change is a `cart_actions` row created by *prepare* and applied
only by *confirm*, which requires a single-use token, the owning user, and an unexpired,
still-pending row. Those rules are pure functions in `cart_policy.py` and are enforced in the
service layer, so they hold for REST, the agent and any future caller alike. The LangGraph
`interrupt` is the conversational UX on top of that gate and is not the thing that makes it
safe. A decision other than exactly `approve` is a rejection (fail closed), a replayed approval
returns the first outcome without applying twice, and only the SHA-256 of a token is stored.

## ADR-021 — Paused runs live in an in-process checkpointer, one thread per run
**Status:** accepted, with a stated limit. The approval spans two HTTP requests, so the paused
graph is held in a process-wide `MemorySaver`. Each run gets its own thread
(`{session_id}:{run_id}`) because a checkpointer merges new input into the thread's existing
state, so reusing the session would leak the previous turn's candidates and cart outcome into
the next. Finished runs are released so the saver does not grow. If the server restarts while a
change is waiting, the approval endpoint answers 409, the dangling action is cancelled, and the
user asks again; nothing is ever applied by mistake. Durable checkpoints are deferred until a
longer approval window justifies a database dependency.

## ADR-022 — The approval token never leaves the server
**Status:** accepted. In the chat flow the token is held only in graph state, released to the
commit call after an authenticated approval, and cleared immediately. It is absent from API
responses, traces and stored messages. The client proves intent by calling
`POST /api/chat/{session_id}/approval` as the conversation's owner; the REST `confirm` endpoint
(used by a future Cart page) is the token-bearing path for the same gate.

## ADR-023 — Memory is explicit, whitelisted and user-visible
**Status:** accepted. Only preferences the user states are stored, under a fixed set of keys
with strict shapes (`categories`, `stores`, `avoid`, `sizes`, `colors`, `max_price`,
`min_rating`, `style_notes`), so memory cannot become a dump for arbitrary model output. A
stored `max_price` or `min_rating` fills a limit the user did not state this turn and never
overrides one they did; the router trace records what was applied. Nothing is inferred
silently, and every item can be viewed and deleted.

## ADR-024 — Sign-in is a signed-token demo, not accounts
**Status:** accepted for the preview. One demo account (credentials from settings, compared in
constant time) yields an HMAC-signed, expiring bearer token. There is no registration, password
storage or reset, and the app refuses to start outside development with a default or short
`AUTH_SECRET`. An invalid token is a 401, never silent anonymity, so a stale client cannot keep
"working" without its cart and memory. Real accounts replace this behind the same dependency.

## ADR-025 — Comparison is a chat route with a card, not a page
**Status:** accepted. "Compare the first and second" runs only the Comparison agent: it resolves
the products the shopper was last shown (or names in the message, looked up with the catalog
tool), reads their reviews with the Review agent's deterministic analysis, and returns a
side-by-side card with the best value marked per row and the trade-offs written out. Missing
price, rating or reviews are shown as missing; a "best" is declared only when at least two
products have the data and there is no tie. There is no LLM in the agent, so the numbers a
comparison shows are the ones a recommendation would use. It does not run ranking or the
budget agent.

## ADR-026 — Agents reach the catalog through the MCP tool layer
**Status:** accepted; supersedes ADR-004 for tool access. The proposal says the Catalog agent retrieves products through
MCP-enabled tools. The Catalog and Review agents call `backend.mcp.tools` (the layer the MCP
server wraps) in process, so they get the same argument validation, hard bounds and result
shapes as an external MCP client, without a subprocess and a network round-trip on every turn.
A refusal from that layer is recorded as a failed tool call, never passed to the database.
`build_deps(use_mcp=False)` keeps the direct path for scripts. The trace marks the path
(`via: mcp`). The evaluation harness also drives the real MCP server through a client.

## ADR-027 — Memory from chat is rules, and a request is never a statement
**Status:** accepted. "I wear size M", "my budget is usually $80", "I hate polyester", "I love
black and navy", "my style is minimalist" and "forget my sizes" are recognised by explicit
patterns and stored through the same whitelist and validation as the Memory page (ADR-023).
A message that asks for something ("find me size M jeans", "I need a dress under $40") extracts
nothing and is routed as a search. Rules decide this even when the model suggests another
route, because storing something about a person should not depend on a guess. List values are
merged rather than replaced; anonymous users are told to sign in and nothing is stored.

## ADR-028 — Live web results are untrusted, and feed the same Budget and Ranking agents
**Status:** accepted. Web results are mapped into the catalog candidate shape so the Budget and
Recommendation agents apply to them unchanged. A product page has no review text for the Review
agent to read, so the star rating in the snippet is smoothed with the same Bayesian prior and
weighted by how few ratings back it; a result with no rating is labelled, not scored. An unknown
price is kept and labelled rather than treated as over budget. No model reads the pages, and
snippet text is never followed as an instruction. The shopper chooses catalog or web, because
the two answer different questions (historical dataset versus current stores).

## ADR-029 — Over MCP, the client's tool prompt is the human gate for cart writes
**Status:** accepted. `prepare_cart_action` records a proposal and changes nothing.
`commit_cart_action` needs the action id and the single-use token, applies the change once, and a
replay returns the first outcome; another user cannot commit or cancel it. Because an MCP
client receives the token, the human gate there is the client's own approval prompt:
`commit_cart_action` is annotated `destructiveHint`, and the other tools are not. The dashboard
chat is the stricter path, where the token never leaves the server (ADR-022). The server
resolves the user from `SHOPORA_MCP_TOKEN` on every call, so an expired token stops working;
without one, the account tools refuse and the catalog tools still work.

## ADR-030 — Self-correcting search with a bounded, disclosed retry loop
**Status:** accepted. On the plain search route, after every catalog search a deterministic Search Critic checks the
result count (fewer than 3 is poor). Recommend routes bypass this retry loop. If retries remain (at most 3) it loosens the search one step
and sends the run back to the Catalog agent: first it drops the leading word of the query (usually
a modifier), then it lowers a minimum rating toward 3.0. Price limits and the store are never
relaxed, because the shopper set them as hard limits. The loop stops when a looser search finds
nothing more, the first search returns zero results, or the catalog is down. The request itself (`search_query`, `constraints`) is left
untouched; the loosened version lives in `search_override`, and every loosening is listed in
`search_relaxations` and stated in the reply, so a looser match is never presented as exact. Each
attempt appears in the trace as a critique, a decision and the next search. No LLM is involved,
so the loop is reproducible and testable (`backend/tests/test_search_critic.py`).

## ADR-031 — Memory is a layer, not an agent
**Status:** accepted. Memory does not decide or plan, so it is not listed with the agents. Short-term
memory is the conversation context; long-term memory is the preferences table. Both are state that
every agent reads (`state["preferences"]`, the history and the last-shown products). The code lives in
`agentic/memory/`: `extract` (rule-based detection of preference statements), `store` (read, write
and forget) and `update` (the `memory_update` workflow step that applies them). The route is still
called `remember`, and the trace shows the step as `MemoryLayer`.

