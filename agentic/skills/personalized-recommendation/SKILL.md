---
name: personalized-recommendation
description: Combine relevance, budget, review confidence, and stored preferences into a deterministic top-k ranking with explanations. Activate when the user wants a recommendation or a ranked shortlist.
---

# When to use

Activate when the user wants a recommendation, a "best option", or a ranked shortlist, after
candidates have been retrieved and (where relevant) budget- and review-scored. This is the
agent that produces the final ordered result; the other analysis agents feed it.

# Procedure

1. Gather candidate signals from shared state: retrieval relevance score, budget flags,
   review confidence, and category/attribute match against the user's preferences.
2. Apply **hard constraints first** (budget ceiling when price is known, required category,
   explicit exclusions). Hard constraints always win over soft scores.
3. Compute a deterministic weighted score in code from documented components
   (`score_components`): relevance, affordability, review confidence, preference match.
   Weights are configuration, chosen by evaluation — not invented per request.
4. Produce an ordered top-k list; use the LLM only to write the natural-language explanation
   for each pick, grounded in the already-computed `score_components` and `evidence_refs`.

# Rules

- Hard constraints are never overridden by a high soft score.
- Ranking arithmetic is deterministic; the model does not reorder results on intuition.
- Every recommendation's explanation must reference real `score_components` and review
  `evidence_refs`; no unsupported superlatives ("the best on the market").
- Candidates with unknown prices may be ranked only when the user's budget is not a hard
  constraint, and must be labelled `price_unknown`.
- Never claim live pricing, stock, or Amazon affiliation.

# Output

A `RecommendationResult`: ordered `candidates[]` with `score_components`, `evidence_refs`,
the `sort_method`, and `data_freshness`, written to shared state.
