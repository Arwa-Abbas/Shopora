# Code review findings (Phases 1–4)

Review date: 2026-11-09. Scope: backend, pipelines, migrations, agentic bootstrap, docs,
against the proposal and the ShopPilot implementation blueprint. Overall the code is clean,
well-bounded, and faithful to the blueprint: `ruff` passes and all modules compile. The items
below are the gaps worth addressing, ordered by priority.

## Blockers / must-track

1. **pgvector not loadable (environment, not code).** The v0.8.7 extension builds and installs
   on the target Windows host, but Windows Application Control blocks PostgreSQL from loading
   `vector.dll`. Until an administrator clears the policy, migration `0004` cannot apply and
   `/api/catalog/retrieve` returns 503 for `vector`/`hybrid`. Phase 4's two open items (activate
   pgvector, record evaluation results) are gated on this. Lexical search is unaffected.

## Correctness / robustness

2. **`alembic check` will report pending operations while 0004 is unapplied.** Because pgvector
   is blocked, the live DB sits at revision `0003`, so an `alembic check` sees `product_embeddings`
   as a missing table. That is expected drift from an unapplied migration, not model drift — but
   the Phase 4 exit proof ("no model drift") can only be demonstrated once the extension loads and
   `upgrade head` succeeds. Separately, confirm the HNSW index and the custom `vector(384)` /
   `TSVECTOR` types do not trip autogenerate once applied (custom `UserDefinedType`s are commonly
   flagged); add them to Alembic's `compare_type`/ignore rules if they do.

3. **Seed metadata is stale.** `seed.py` writes `schema_stage = "phase-3"` and prints
   "Phase 3 seed applied" though the repo is at Phase 4. Harmless, but update the stage string so
   the metadata reflects reality.

4. **Demo products rely on the search-document trigger.** `DEMO_PRODUCTS` omit `search_document`
   (NOT NULL in the model). This works only because migration `0003` installs a `BEFORE INSERT`
   trigger that fills it. Correct today — just note the dependency: seeding before `0003`, or any
   future bulk insert path that bypasses the trigger, would violate the NOT NULL constraint.

5. **Orphan reviews are discarded, not preserved.** The blueprint's data step 5 says to preserve
   unmatched reviews in an exception report. The loader counts orphans and keeps up to 10 example
   ASINs, but drops the rest (the `reviews.parent_asin` FK is NOT NULL). This is a deliberate,
   defensible deviation (recorded as ADR-013) — flagged so it is a choice, not an accident.

6. **Readiness couples backend to agentic import.** `api/health.py` imports and runs the LangGraph
   bootstrap graph. Fine for in-process MVP (ADR-004), but it means a broken agentic import fails
   readiness. Keep the bootstrap graph import-light so health stays cheap.

## Documentation gaps (addressed in this pass)

7. **`architecture.md` was 16 lines and pre-Phase-4.** Rewritten to cover the current flow,
   layer ownership, endpoints, schema, retrieval, the agentic core ahead, MCP, security, and
   observability.

8. **No agent/workflow spec existed.** Added `docs/agents.md` (agents, shared state, routing,
   data contracts, prompts/skills) — the reference needed before starting the agentic phase.

9. **Decisions were implicit.** Added `docs/decisions.md` (ADR-001…013) capturing the blueprint's
   explicit choices and the one deviation.

10. **No skills existed.** Added `agentic/skills/<name>/SKILL.md` for the six core capabilities
    plus a skills `README.md`, matching the blueprint's registry model.

11. **Blueprint docs still missing (future).** The blueprint's `docs/` tree also lists `setup.md`,
    `workflows.md`, `mcp.md`, `dataset.md`, `database.md`, `evaluation.md`, and `api.md`. Not
    created yet; add them as their phases land (API docs are partly covered by FastAPI's
    OpenAPI at `/docs`).

## Minor / nits

12. Python version skew in tooling: the project targets 3.12+ (uses `datetime.UTC`, 3.11+), which
    is correct for the target machine; just be aware a 3.10 interpreter cannot import these modules.
13. README roadmap phase labels differ slightly in wording from `implementation-plan.md` and the
    blueprint. They line up in substance; keep one canonical phase list (the implementation plan).
14. `cors` config uses a comma-split string with `allow_credentials=True`; fine for dev, but avoid
    wildcard origins in any shared/deployed environment.

## Not problems (verified)

- Reciprocal-rank fusion scoring, stable tie-breaking, and `vector_literal` dimension/bounds
  checks are covered by tests and behave correctly.
- Ingestion is bounded-memory, resumable (byte-offset checkpoints committed in the same
  transaction as the batch), and idempotent via upserts; review identity hashing is stable.
- Catalog search builds parameterized SQL with proper filters, sorting, and pagination; no
  free-form or LLM-supplied SQL anywhere.
