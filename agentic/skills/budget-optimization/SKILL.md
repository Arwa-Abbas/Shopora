---
name: budget-optimization
description: Evaluate product candidates against a user budget and value-for-money constraints using deterministic arithmetic over historical prices. Activate when a query includes a budget, price ceiling, or value trade-off.
---

# When to use

Activate when the user states a budget, a price ceiling, or a value-for-money goal
("under $40", "cheapest that still has good reviews", "best value"). Do not activate to
decide relevance or to rank final recommendations on your own.

# Procedure

1. Read candidate `historical_price` and currency from shared state (produced by
   `fashion-product-search`).
2. Run deterministic budget logic in code, not in the LLM: mark each candidate eligible or
   ineligible against the ceiling, compute remaining budget, and compute budget gaps.
3. Treat missing prices explicitly: a product with an unknown price is neither "within" nor
   "over" budget — flag it as `price_unknown`, never as free or as zero.
4. Produce value signals (e.g. price relative to the eligible set) for the Recommendation
   agent to weight, without making the final ranking decision here.

# Rules

- All budget arithmetic is deterministic code. Never let the model guess totals or discounts.
- Prices are historical dataset values in their stored currency. Do not convert to local
  currency unless an explicit, documented conversion rate is provided, and label it when used.
- Never claim a live price, a discount, a sale, or inventory status.
- Do not silently drop `price_unknown` candidates; pass them through with their flag so the
  user can decide.

# Output

Per-candidate `budget_flags` (`within_budget` | `over_budget` | `price_unknown`),
`remaining_budget`, and `budget_gap` values written to shared state.
