# Evaluation results

Generated 2026-11-28 05:55 UTC · catalog of 826,053 products · deterministic (no LLM)

## Summary against the proposal's criteria

| Criterion | Result |
|---|---|
| Product retrieval relevance | Precision@5 98.3%, Recall@5 (capped) 98.3% |
| Recommendation quality | 100.0% of 30 picks satisfy every stated constraint |
| Routing accuracy | route 100.0%, route and agents 69.0% (9 over-activations) |
| Tool execution accuracy | 100.0% (17 MCP calls) |
| Memory consistency | 100.0% of 13 checks |
| Task completion rate | 100.0% of 10 tasks |
| Response time | search p50 119.1 ms, recommend p50 722.6 ms (disabled (deterministic)) |

## 1. Retrieval relevance

Path: Catalog agent -> MCP search_products (lexical full-text search). Relevance = the title contains a labelled keyword. Recall is capped at K (a perfect top-K holds min(K, relevant in catalog) hits).

| Query | Relevant in top 5 | Relevant in catalog | P@5 | R@5 |
|---|---|---|---|---|
| running shoes | 5/5 | 10197 | 100.0% | 100.0% |
| summer dress | 5/5 | 120244 | 100.0% | 100.0% |
| leather wallet | 5/5 | 5277 | 100.0% | 100.0% |
| women's jeans | 4/5 | 14735 | 80.0% | 80.0% |
| winter jacket | 5/5 | 26047 | 100.0% | 100.0% |
| sunglasses | 5/5 | 19866 | 100.0% | 100.0% |
| backpack | 5/5 | 2587 | 100.0% | 100.0% |
| wrist watch | 5/5 | 27188 | 100.0% | 100.0% |
| wool socks | 5/5 | 16505 | 100.0% | 100.0% |
| yoga leggings | 5/5 | 28390 | 100.0% | 100.0% |
| baseball cap | 5/5 | 42645 | 100.0% | 100.0% |
| handbag | 5/5 | 27053 | 100.0% | 100.0% |

## 2. Recommendation quality

| Request | Picks | Violations |
|---|---|---|
| Which dress should I buy under $40 from the catalog? | 5 | 0 |
| Which shoes should I buy under $60 from the catalog? | 5 | 0 |
| Which watch band should I buy under $15 from the catalog? | 5 | 0 |
| What jeans do you recommend rated 4 stars or more from the catalog? | 5 | 0 |
| Which bag should I buy under $30 rated 4 stars or more from the catalog? | 5 | 0 |
| Which shirt should I buy from the catalog? (stored budget $30) | 5 | 0 |

## 3. Routing accuracy

Router: deterministic rules (no LLM). A case is fully correct only when the route is right and the set of agents that ran is exactly what the route needs.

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

Misses:

- "show me comfortable sneakers from the catalog": expected `search`, got `search`, extra agents ['search_critic']
- "find black leather boots from the catalog": expected `search`, got `search`, extra agents ['search_critic']
- "I'm looking for a wallet in the catalog": expected `search`, got `search`, extra agents ['search_critic']
- "red dresses under $40 from the catalog": expected `search`, got `search`, extra agents ['search_critic']
- "cheaper ones": expected `search`, got `search`, extra agents ['search_critic']
- "which running shoes should I buy under $60 from the catalog?": expected `recommend`, got `recommend`, extra agents ['search_critic']
- "what do you recommend for a winter coat from the catalog": expected `recommend`, got `recommend`, extra agents ['search_critic']
- "which sneakers are the best value under $80 from the catalog": expected `recommend`, got `recommend`, extra agents ['search_critic']
- "find me size M jeans from the catalog": expected `search`, got `search`, extra agents ['search_critic']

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
| Search the catalog | completed |
| Recommend with budget and review analysis | completed |
| Compare two shown products | completed |
| Cart: change is proposed and the run pauses | completed |
| Cart: nothing changes before approval | completed |
| Cart: approving applies the change | completed |
| Cart: declining leaves the cart unchanged | completed |
| Save an item from chat | completed |
| Remember a preference from chat | completed |
| Smalltalk gets a reply without searching | completed |
| Live web discovery returns store links | skipped |

## 7. Response time

LLM: disabled (deterministic). Wall time per chat turn including database access.

| Route | Turns | Mean | p50 | p95 | Max |
|---|---|---|---|---|---|
| search | 9 | 402.9 ms | 119.1 ms | 1030.4 ms | 1030.4 ms |
| recommend | 9 | 769.8 ms | 722.6 ms | 1448.4 ms | 1448.4 ms |

Mean time per agent:

- budget: 0.2 ms
- catalog: 557.9 ms
- recommendation: 0.3 ms
- response: 0.0 ms
- review: 15.1 ms
- router: 0.7 ms
- search_critic: 0.0 ms
