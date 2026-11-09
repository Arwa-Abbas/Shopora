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
| **Discovery** (optional, live) | explicit current-market request → external offers with source/timestamp | authorized provider/API only; kept separate from historical catalog | — |
| **Budget** | candidate prices + currency + budget → eligibility flags, gaps | deterministic calculator; historical-price caveats | `budget-optimization` |
| **Review Intelligence** | candidate IDs → themes, cautions, count/quality | `get_product_reviews`, `get_rating_summary`; no invented reviews | `review-analysis` |
| **Recommendation** | candidates + preferences + scores → top-k ranking + explanations | deterministic scoring; hard constraints win over soft scores | `personalized-recommendation` |
| **Comparison** | selected product IDs → attribute matrix + trade-offs | catalog facts + review summaries; missing fields shown as unknown | `product-comparison` |
| **Cart** | pending command → user approval → validated mutation | interrupt before write; backend authorization + idempotent service | `cart-management` |
| **Response** | state + evidence → structured UI payload + natural-language answer | no unsupported claims or claims of live prices | — |
| **Visual Search** (last, optional) | uploaded photo → image embeddings → similar candidates | depends on image availability/quality; after all core phases | — |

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
