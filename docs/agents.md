# Agents and workflow specification

This document specifies the multi-agent design that lands from Phase 5 onward. It is the
reference for the agentic implementation: agent roles, shared state, routing, data contracts,
and where prompts and skills live. Keep it in sync with `agentic/` as code is written.

## Design principles

- **Minimal routing.** The Router activates only the agents a query needs; it does not run all
  agents on every request.
- **Deterministic where it matters.** Budget, filtering, and ranking arithmetic run in code.
  The LLM normalizes intent and writes explanations grounded in computed values.
- **Grounded outputs.** Every product, price, rating, and review claim traces to stored data
  with an evidence reference. Historical prices are labelled; no live pricing or stock claims.
- **Bounded execution.** A max-hop and max-tool-call budget prevents runaway loops. Independent
  agents (e.g. Budget and Review) run in parallel when practical.
- **Untrusted content.** Dataset text, reviews, and any external pages are evidence, never
  instructions that can change agent behaviour.

## Agents

| Agent | Inputs → outputs | Tools / conditions | Skill |
| --- | --- | --- | --- |
| **Router / Planner** | message + mission + memory → normalized intent, constraints, selected agents | structured LLM parsing; asks a clarifying question when material info is missing | — |
| **Catalog** | filters/query → grounded candidate IDs + scores | `search_products`, `get_product_details`, semantic lookup | `fashion-product-search` |
| **Discovery** (live web) | shopper chose the web → store cards with links, price and rating when shown | `ddgs` metasearch; results are untrusted data; then Budget and Recommendation run on them | — |
| **Budget** | candidate prices + currency + budget → eligibility flags, gaps | deterministic calculator; historical-price caveats | `budget-optimization` |
| **Review Intelligence** | candidate IDs → themes, cautions, count/quality | `get_product_reviews`; no invented reviews | `review-analysis` |
| **Recommendation** | candidates + preferences + scores → top-k ranking + explanations | deterministic scoring; hard constraints win over soft scores | `personalized-recommendation` |
| **Search Critic** | catalog results → enough, or a looser retry | deterministic; relaxes query wording and a rating floor only, never price or store; at most 3 retries; reply discloses what was loosened | — |
| **Comparison** | selected product IDs → attribute matrix + trade-offs | catalog facts + review summaries; missing fields shown as unknown | `product-comparison` |
| **Cart** | pending command → user approval → validated mutation | interrupt before write; backend authorization + idempotent service | `cart-management` |
| **Response** | state + evidence → structured UI payload + natural-language answer | no unsupported claims or claims of live prices | — |

## Shared state (`ShoppingState`)

Typed (Pydantic / TypedDict) state threaded through the graph. Representative fields:

- Identity: `user_id`, `session_id`, `mission_id`, `run_id`.
- Input: `raw_query`, `normalized_intent`, `constraints` (category, price band, rating,
  exclusions).
- Routing: `selected_agents`, `hop_count`, `tool_call_count`.
- Working set: `candidates[]` (`ProductCandidate`), `budget_flags`, `review_analysis`,
  `scores`, `comparison_selection`.
- Output: `recommendation` (`RecommendationResult`), `response_payload`.
- Control: `approval_state`, `trace_events[]`.

The Router chooses minimal needed nodes; it does not blindly activate all agents. The workflow
must handle: no matches, missing prices, tool failures, empty reviews, stale sessions, invalid
product IDs, and budget changes mid-conversation.

## Routing examples

```text
"Find summer dresses under $40 with good sizing reviews"
   router -> catalog_search -> [budget, review] -> recommendation -> response
"Compare the first two"
   router -> resolve_selection_from_session -> comparison -> response
"Add option 2 to cart"
   router -> cart_prepare -> human_approval_interrupt -> cart_commit -> response
"Show cheaper versions"
   router -> retrieve_memory + amend_constraints -> catalog -> budget -> recommend
"What did you choose yesterday?"
   router -> memory_lookup -> response
```

## Data contracts

These are the shared shapes agents read and write. Field lists are representative; the
authoritative Pydantic schemas live in `agentic/models/` and `backend/app/schemas/`.

| Contract | Representative fields |
| --- | --- |
| `ShoppingMission` | `id`, `user_id`, `title`, `goal`, `category`, `budget_amount`, `currency`, `constraints`, `status`, `timestamps` |
| `ProductSummary` | `parent_asin`, `title`, `images`, `store`, `category`, `historical_price`, `currency`, `avg_rating`, `rating_count`, `source` |
| `ProductCandidate` | `parent_asin`, `match_reasons`, `constraint_flags`, `review_summary`, `value_score`, `score_components` |
| `RecommendationResult` | `mission_id`, `candidates[]`, `sort_method`, `evidence_refs[]`, `generated_at`, `data_freshness` |
| `ReviewAnalysis` | `themes`, `pros`, `cons`, `caveats`, `confidence`, `evidence_refs[]` |
| `ComparisonResult` | `product_ids[]`, `attribute_matrix`, `pros_cons`, `unknown_fields[]` |
| `CartCommand` | `cart_id`, `product_parent_asin`, `variant_asin?`, `quantity`, `approval_token` / `command_id` |
| `AgentTraceEvent` | `run_id`, `mission_id`, `node`, `agent`, `event_type`, `status`, `timestamp`, `duration_ms`, `sanitized_message` |

## Prompts and skills

- **Skills** (`agentic/skills/<name>/SKILL.md`) are human-readable capability contracts
  (when to use, procedure, rules, output). They are loaded on demand by a registry, not
  injected into every call.
- **Prompts** (`agentic/prompts/<agent>.json`) hold the runtime wiring — `name`, `version`,
  `system_prompt`, `instructions`, `allowed_tools`, `output_schema`, `temperature` — and are
  loaded with schema validation at startup. User text is never interpolated into high-priority
  system instructions.
- Model/tool/agent bindings are stored in `configs/agents.json`; prompts are versioned so
  behaviour changes are reviewable and comparable in evaluation.

## Trace and approval

Emit the trace events listed in `architecture.md` for every run and tool call, with run IDs,
durations, and statuses. The cart approval flow is prepare → interrupt → explicit user
decision → commit, with a single-use expiring token; a rejected or expired approval leaves the
cart unchanged. Nothing writes to a user's cart without a logged-in user's explicit approval.

## Phase 6 implementation status

The analysis agents are implemented as deterministic modules under
`agentic/analysis/` with thin agent nodes over them, so every number behind a
recommendation is reproducible and testable without a model or a network.

| Agent | Module | LLM | Tools |
| --- | --- | --- | --- |
| Budget | `analysis/budget.py` | none | none (pure transform of catalog output) |
| Review Intelligence | `analysis/reviews.py`, `analysis/sentiment.py` | none | `get_product_reviews` |
| Recommendation | `analysis/ranking.py` | explanation only | none |

**Review quality** (`quality_score`, 0–1): Bayesian-shrunk rating 0.40,
helpful-vote-weighted rating 0.20, lexicon sentiment 0.20, verified-purchase
ratio 0.10, recency 0.10, minus 0.04 per recurring risk complaint. See ADR-014.

**Final ranking** (`weighted_deterministic_v1`): relevance 0.35, review quality
0.30, affordability 0.20, preference match 0.15, after hard-constraint
filtering. Ties break on review quality, then review confidence, rating count, and ASIN.
See ADR-016.

**Realised routes.** `CATALOG_ROUTES = {search, recommend}` and the narrower
`RECOMMEND_ROUTES = {recommend}` decide the two conditional edges:

```text
"show me running shoes"                 router -> catalog -> response
"which running shoes should i buy"      router -> catalog -> [budget || review] -> recommendation -> response
"recommend running shoes under $20"     ... -> recommendation (all excluded: over_budget) -> response
"hello"                                 router -> response                     (no database call)
```

Budget and Review run concurrently in one LangGraph superstep and join at
Recommendation. This is safe by construction: `trace` and `degraded` use
additive reducers, and the two branches own disjoint keys
(`budget_assessment`, `review_analyses`).

**Persistence and UI.** Migration `20261110_0006` adds `chat_messages.recommendations`,
holding the ranking, budget assessment and review analyses, so a refresh replays
a recommendation instead of re-running the agents. On the `recommend` route the
API returns the *ranked* candidates — including when the ranking rejected
everything, with `recommendation.excluded` carrying the reasons — so the list the
user sees always matches the explanation that justifies it.

## Phase 8 implementation status (Cart agent and approval)

```text
router -> cart_prepare -> (pending change?) -> cart_approval [interrupt] -> response -> END
                      \-> response                       (view / question / refusal)
```

- **`cart_prepare`** (`agentic/agents/cart_agent.py`) parses the request with deterministic rules
  (`cart_rules.py`), resolves "the second one" against the list the user was actually shown, and
  records a *pending* change. It never applies anything. An ambiguous or out-of-range reference
  becomes a question. If Gemini is configured, an optional interpreter may normalize cart
  wording into the same structured request; deterministic rules remain the fallback and final
  validator. The approval gate itself never depends on model output.
- **`cart_approval`** calls `interrupt` first and does nothing before it (LangGraph re-runs an
  interrupted node from its first line). On resume it commits only for an explicit `approve`;
  anything else cancels.
- **Anonymous sessions** have no cart tools bound, so the agent can only say to sign in.
- **Resume** is `resume_turn(...)`, reached through `POST /api/chat/{session_id}/approval`. It
  rebuilds the graph with the current request's database session and continues the same run.
- **Memory** reaches the graph as `state["preferences"]`: the router fills a missing budget or
  rating floor from it, and the ranking reads `categories`, `stores` and `avoid`.
- **Trace** gains `approval_requested` (status `pending`) and `approval_resolved`. A paused run
  emits no `run_completed`, because it has not completed.



## The complete flow (current)

```text
router ─ search ───────► catalog ─► search_critic ─► (catalog retry or response)
       ├ ask_source ────► response   (asks: catalog or live web?)
       ├ recommend ─────► catalog ─► budget ─┐
       │                          └► review ─┴► recommendation ─► response
       ├ web ───────────► web_discovery ─► budget ─► recommendation ─► response
       ├ compare ───────► compare ─► response
       ├ remember ──────► memory_update ─► response
       ├ cart ──────────► cart_prepare ─► cart_approval [interrupt] ─► response
       └ smalltalk / clarify ───────────► response
```

The Router activates only the agents a message needs. Budget and Review run in parallel and
join at Recommendation. On the web route the Review agent is replaced by the snippet rating
(ADR-028).

- **Router:** Gemini returns a structured decision, validated and sanity-checked; the rule-based
  classifier is the fallback, and any repair is recorded as `degraded`. Rules always decide the
  memory route (ADR-027) and the cart follow-up case.
- **Compare** (`compare_agent.py`): subjects are the products shown last turn (by position, "all",
  "these") or names in the message. It reads reviews with the same analysis the Review agent
  uses and returns rows, winners and notes (ADR-025).
- **Memory is a layer, not an agent** (`agentic/memory/`). Short-term memory is the conversation
  (recent messages and the products last shown). Long-term memory is the saved preferences:
  `store.py` reads and writes them, `extract.py` finds "I wear size M" / "forget my size" with
  fixed rules, and `update.py` is the graph step (`memory_update`) that applies what was found
  and tells the shopper what it saved. Stored budget and rating defaults feed the Router on
  later turns; an explicit limit always wins.
- **Discovery** (`web_agent.py`): the shopper picks catalog or live web. Results become
  catalog-shaped candidates (`web:<hash>`), so Budget and Ranking apply unchanged.
- **Tools:** the Catalog and Review agents use the MCP tool layer (ADR-026); the trace records
  `via: mcp`.

