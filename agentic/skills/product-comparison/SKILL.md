---
name: product-comparison
description: Build a normalized side-by-side attribute matrix and trade-offs for a small set of selected products. Activate when the user compares specific products or asks "which is better".
---

# When to use

Activate when the user selects 2–4 products to compare, or says "compare the first two",
"which is better", or similar. Resolve references like "the first two" from the current
session selection before comparing. Do not activate to search for new products.

# Procedure

1. Resolve the selected `parent_asin` set from session/mission state.
2. Fetch catalog facts and review summaries for each product through the catalog and review
   tools (same service layer as REST), not from memory.
3. Build a normalized attribute matrix: shared attributes as rows, products as columns
   (category, store, historical price, average rating, rating count, key features, review
   themes).
4. Derive concise trade-offs (what each product wins on and loses on) grounded in the matrix.

# Rules

- Compare only products that exist and were actually selected; do not add new candidates.
- Display any missing attribute as **unknown**, never as a guessed or implied value.
- Keep prices labelled as historical; do not compute "savings" against a fabricated baseline.
- Trade-off statements must be supported by a value in the matrix or a review `evidence_ref`.

# Output

A `ComparisonResult`: the attribute matrix, per-product pros/cons, and an explicit list of
unknown fields, written to shared state for the Response agent.
