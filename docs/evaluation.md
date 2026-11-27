# Evaluation

The proposal (section 5) lists seven criteria. One command measures all of them and writes a
report:

```bash
python -m backend.pipelines.evaluation.run                 # no LLM; works with a loaded catalog
python -m backend.pipelines.evaluation.run --llm           # the Router uses Gemini (needs .env)
python -m backend.pipelines.evaluation.run --llm --web     # also runs the live web task
python -m backend.pipelines.evaluation.run --k 10 --json data/evaluation/results/raw.json
```

It reads `DATABASE_URL` from `.env`, needs the migrated database with the catalog loaded, and
writes `docs/evaluation/results.md`. Every section that touches the database runs in a
transaction that is rolled back, so it leaves no users, carts, saved items or preferences behind.
The labelled cases are in `backend/pipelines/evaluation/cases.py`; edit them freely.

## What is measured

| Proposal criterion | How it is measured |
| --- | --- |
| Product retrieval relevance | 12 labelled queries through the Catalog agent's real path (MCP `search_products`). A result is relevant when its title contains a labelled keyword. Reports Precision@K and Recall@K. |
| Recommendation quality | Ranked turns with a budget, a rating floor, or both, and a turn that relies on a stored budget. Every returned pick is checked against the stated constraints. |
| Routing accuracy | About 30 labelled messages (search, source question, web, recommend, compare, cart and saved, memory, smalltalk, follow-ups). A case passes only if the route is right **and** the set of agents that ran is exactly what that route needs (no over-activation). |
| Tool execution accuracy | A real in-memory MCP client calls every tool with valid arguments (must succeed) and invalid ones (must be refused cleanly): oversized pages, inverted price ranges, malformed ids, unknown preference keys, a wrong approval token, an unknown product. |
| Memory consistency | A scripted conversation: a size and a budget are stored; the budget applies to a later search; an explicit budget overrides it; a follow-up ("cheaper ones") keeps its subject; preferences persist; "forget my budget" removes it and it stops applying; an anonymous user's statement is never stored. |
| Task completion rate | End-to-end tasks: search, recommend, compare, propose a cart change (the run pauses and the cart is untouched), approve it (the cart changes), decline another (the cart does not change), save an item, remember a preference, smalltalk, and optionally live web discovery. |
| Response time | Wall time per chat turn for search and recommend (mean, p50, p95, max) and mean time per agent from the trace. |

## Limits to state in the report

- **Relevance by keyword.** Precision and Recall use a transparent keyword rule on titles, not
  human judgments. It is a proxy: a "wool socks" query that returns plain socks counts as a miss.
  Recall is capped at K (a perfect top-K holds `min(K, relevant in catalog)` hits), because the
  catalog holds hundreds of matches for common words.
- **Lexical retrieval.** The agents use full-text search. The hybrid (vector) comparison across
  three modes is the separate `python -m backend.pipelines.indexing.evaluate_retrieval` command.
- **Latency without an LLM** measures our code and the database only. Run with `--llm` for the
  end-to-end figure, which is dominated by the model call.
- **Routing labels** are written from intent. A rule-based pass on a small set can look perfect;
  the Gemini run (`--llm`) is the more informative one, and any miss is listed in the report.
- **Live web** is skipped unless you pass `--web`, because it needs network access and its
  results change.

## Reading the report

The report starts with a summary table (one row per proposal criterion), then a section per
criterion with the per-case detail. A failing check shows `FAIL` with the reason, and routing
misses are listed with the expected and actual route and any extra or missing agents.
