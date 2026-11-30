# Evaluation results

Generated 2026-11-30 21:47 UTC · catalog of 3 products · LLM enabled

## Summary against the proposal's criteria

| Criterion | Result |
|---|---|
| Product retrieval relevance | Precision@5 0.0%, Recall@5 (capped) 0.0% |
| Recommendation quality | n/a of 0 picks satisfy every stated constraint |
| Routing accuracy | route 100.0%, route and agents 100.0% (0 over-activations) |
| Tool execution accuracy | 100.0% (17 MCP calls) |
| Memory consistency | 100.0% of 13 checks |
| Task completion rate | 37.5% of 8 tasks |
| Response time | search p50 2396.2 ms, recommend p50 1188.8 ms (enabled) |

## Langfuse LLM usage and cost

Langfuse not configured; cost not measured

## 1. Retrieval relevance

Path: Catalog agent -> MCP search_products (lexical full-text search). Relevance = the title contains a labelled keyword. Recall is capped at K (a perfect top-K holds min(K, relevant in catalog) hits).

| Query | Relevant in top 5 | Relevant in catalog | P@5 | R@5 |
|---|---|---|---|---|
| running shoes | 0/0 | 1 | 0.0% | 0.0% |
| summer dress | 0/0 | 0 | 0.0% | n/a |
| leather wallet | 0/0 | 0 | 0.0% | n/a |
| women's jeans | 0/0 | 0 | 0.0% | n/a |
| winter jacket | 0/0 | 1 | 0.0% | 0.0% |
| sunglasses | 0/0 | 0 | 0.0% | n/a |
| backpack | 0/0 | 0 | 0.0% | n/a |
| wrist watch | 0/0 | 0 | 0.0% | n/a |
| wool socks | 0/0 | 0 | 0.0% | n/a |
| yoga leggings | 0/0 | 0 | 0.0% | n/a |
| baseball cap | 0/0 | 0 | 0.0% | n/a |
| handbag | 0/0 | 1 | 0.0% | 0.0% |

## 2. Recommendation quality

| Request | Picks | Violations |
|---|---|---|
| Which dress should I buy under $40 from the catalog? | 0 | no picks (nothing fit) |
| Which shoes should I buy under $60 from the catalog? | 0 | no picks (nothing fit) |
| Which watch band should I buy under $15 from the catalog? | 0 | no picks (nothing fit) |
| What jeans do you recommend rated 4 stars or more from the catalog? | 0 | no picks (nothing fit) |
| Which bag should I buy under $30 rated 4 stars or more from the catalog? | 0 | no picks (nothing fit) |
| Which shirt should I buy from the catalog? (stored budget $30) | 0 | no picks (nothing fit) |

## 3. Routing accuracy

Router: Gemini + rule fallback. A case is fully correct only when the route is right and the set of agents that ran is exactly what the route needs.

| Route | Accuracy |
|---|---|
| ask_source | 100.0% |
| cart | 100.0% |
| compare | 100.0% |
| recommend | 100.0% |
| remember | 100.0% |
| search | 100.0% |
| smalltalk | 100.0% |
| web | 100.0% |

## 4. Tool execution accuracy

Valid calls succeeded: 100.0%. Invalid calls refused cleanly: 100.0%. Tools exercised: commit_cart_action, get_catalog_filters, get_product_details, get_product_reviews, get_user_preferences, prepare_cart_action, search_products, set_user_preference, view_cart.

| Tool | Expected | Outcome | Correct |
|---|---|---|---|
| search_products | ok | ok | yes |
| search_products | ok | ok | yes |
| search_products | refused | refused | yes |
| search_products | refused | refused | yes |
| get_catalog_filters | ok | ok | yes |
| get_product_details | ok | ok | yes |
| get_product_details | refused | refused | yes |
| get_product_reviews | ok | ok | yes |
| get_product_reviews | refused | refused | yes |
| set_user_preference | ok | ok | yes |
| set_user_preference | refused | refused | yes |
| get_user_preferences | ok | ok | yes |
| view_cart | ok | ok | yes |
| prepare_cart_action | ok | ok | yes |
| commit_cart_action | refused | refused | yes |
| commit_cart_action | ok | ok | yes |
| prepare_cart_action | refused | refused | yes |

## 5. Memory consistency

| Check | Result |
|---|---|
| size said in chat is stored | pass |
| the statement was routed to the Memory agent | pass |
| repeating a statement does not duplicate it | pass |
| a second size is added, not overwritten | pass |
| budget said in chat is stored | pass |
| stored budget is applied to a search that states none | pass |
| an explicit budget overrides the stored one | pass |
| conversation context resolves a follow-up | pass |
| preferences persist across turns and sessions | pass |
| a forget request removes the preference | pass |
| a forgotten budget is no longer applied | pass |
| an anonymous user's statement is never stored | pass |
| other keys survive a forget | pass |

## 6. Task completion

| Task | Result |
|---|---|
| Search the catalog | FAILED · 0 results |
| Recommend with budget and review analysis | FAILED · 0 picks |
| Compare two shown products | FAILED · not_found |
| Cart: change is proposed and the run pauses | FAILED · pending approval |
| Cart: nothing changes before approval | completed |
| Save an item from chat | FAILED |
| Remember a preference from chat | completed |
| Smalltalk gets a reply without searching | completed |
| Live web discovery returns store links | skipped |

## 7. Response time

LLM: enabled. Wall time per chat turn including database access.

| Route | Turns | Mean | p50 | p95 | Max |
|---|---|---|---|---|---|
| search | 9 | 2445.4 ms | 2396.2 ms | 2951.8 ms | 2951.8 ms |
| recommend | 9 | 1206.3 ms | 1188.8 ms | 1465.4 ms | 1465.4 ms |

Mean time per agent:

- budget: 0.0 ms
- catalog: 5.9 ms
- recommendation: 0.0 ms
- response: 599.7 ms
- review: 0.0 ms
- router: 1168.7 ms
