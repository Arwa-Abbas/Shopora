# Shopora

**An agentic fashion shopping assistant**

Shopora helps people find and compare fashion products through a conversational,
multi-agent workflow grounded in the Amazon Reviews 2023 Fashion dataset. It pairs a
Next.js dashboard with a FastAPI service, PostgreSQL, and LangGraph + Langchain agents.
## Features and status

| Area | Available now | Planned |
| --- | --- | --- |
| Dashboard | Live agent chat with ranked recommendation cards, score breakdowns, review summaries and budget breakdown, **side-by-side product comparison in chat**, live web result cards with store links, approval card for cart changes, data-backed Discover catalog, Cart, Saved, Memory and Missions pages, per-account chat history, real-time agent trace panel, light/dark mode | Responsive and accessibility pass |
| API | Health/readiness, catalog search, filters, product details, reviews, `POST /api/chat`, sign-in, memory, the approval-gated cart, saved items, missions, interactive API docs | SSE trace stream |
| Agents | Router, Catalog, Product Discovery (live web), Budget, Review, Recommendation, Comparison, a Search Critic that retries poor searches with a looser query, Cart (human approval via LangGraph interrupt/resume) and Response on LangGraph with conditional routing and a parallel analysis fan-out; Gemini or a deterministic provider; memory saved from chat ("I wear size M"); a memory layer (short-term chat context, long-term saved preferences) shared by all agents; per-run trace events | Visual Search (optional) |
| MCP | Catalog tools plus user-scoped preference and cart tools; the Catalog and Review agents call the MCP tool layer | |
| Evaluation | One command measures all seven criteria from the proposal (`docs/evaluation.md`) | Run on the full catalog |
| Data | Relational schema, migrations, idempotent demo seed, resumable Amazon Fashion import, weighted full-text index, pgvector retrieval and evaluation tools | Full-catalog embedding coverage |

## Technology

- **Frontend:** Next.js, React, TypeScript, Tailwind
- **Backend:** Python 3.12+, FastAPI, SQLAlchemy 2, Alembic, Pydantic
- **Agents:** LangGraph and LangChain-core; Google Gemini via REST (optional)
- **Database:** local PostgreSQL 16/17; pgvector for semantic retrieval (enabled on the verified PostgreSQL 17 setup)

```text
Shopora/
├── agentic/                 # LangGraph workflow, agents, prompts, tools, providers
│   ├── agents/              #   router / catalog / budget / review / recommendation / response
│   ├── analysis/            #   deterministic budget, review and ranking maths (no LLM)
│   ├── models/              #   LLM provider abstraction (Gemini + model fallback chain)
│   ├── prompts/             #   versioned, schema-validated prompt JSON
│   ├── tools/               #   typed adapters over the backend service layer
│   ├── skills/              #   per-capability SKILL.md contracts
│   └── workflows/           #   typed state and the compiled graph
├── backend/
│   ├── app/                 #   API, config, models, migrations, services, seed
│   ├── pipelines/           #   ingestion, indexing, evaluation
│   └── tests/
├── docs/                    # architecture, agents, decisions, implementation plan
├── frontend/                # Next.js application
├── .env.example             # safe configuration template
├── pyproject.toml
└── README.md
```

`dataset/`, `tmp/`, `.env`, `.venv/`, `node_modules/`, and generated output stay local and
are excluded by `.gitignore`.

---

## Prerequisites

- **Python** 3.12 or 3.13
- **Node.js** 22 or newer, with npm
- **PostgreSQL** 16 or 17, installed locally and running
- **Git**

Every command below is given for both **Windows (Command Prompt)** and **Linux / macOS
(bash/zsh)**. Run them from the repository root unless noted. PostgreSQL's port may be
`5432` or a custom value such as `5433`; substitute yours throughout.

> If `psql` is not on your `PATH`, call it by full path — e.g.
> `"C:\Program Files\PostgreSQL\17\bin\psql.exe"` on Windows, or
> `/usr/lib/postgresql/17/bin/psql` on Linux.

---

## Quick start

### 1. Clone

```bash
git clone https://github.com/Arwa-Abbas/Shopora.git
cd Shopora
```

### 2. Create the database and role

Connect as the PostgreSQL administrator (the `postgres` superuser):

**Windows**
```bat
psql -h localhost -p 5432 -U postgres -d postgres
```
**Linux / macOS**
```bash
psql -h localhost -p 5432 -U postgres -d postgres
```

At the `postgres=#` prompt, run each statement separately, then `\q`:

```sql
CREATE ROLE shopora WITH LOGIN PASSWORD 'shopora_dev';
CREATE DATABASE shopora OWNER shopora;
```

This creates a dedicated development user and leaves the `postgres` account untouched. If
the role or database already exists, skip its `CREATE`. If connecting to `postgres` fails,
connect with `-d template1` and run the same SQL there.

### 3. Configure environment and install dependencies

**Windows**
```bat
copy .env.example .env
python -m venv .venv
.venv\Scripts\activate.bat
python -m pip install -e ".[dev]"
```
**Linux / macOS**
```bash
cp .env.example .env
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
```

Edit **only your local `.env`** so `DATABASE_URL` points at the right port and password.
For a server on port `5433`:

```dotenv
DATABASE_URL=postgresql+psycopg://shopora:shopora_dev@localhost:5433/shopora
```

`.env` is git-ignored; `.env.example` stays a generic template.

### 4. Apply the schema and seed

The migration chain is `… → 0003 → 0005 (chat) → 0004 (pgvector head)`. If pgvector has not
been enabled in this database yet, upgrade to the **chat** revision first:

**Windows**
```bat
python -m alembic -c backend\alembic.ini upgrade 20261109_0005
python -m backend.app.db.seed
```
**Linux / macOS**
```bash
python -m alembic -c backend/alembic.ini upgrade 20261109_0005
python -m backend.app.db.seed
```

> **When to use `upgrade head`:** After a database superuser enables pgvector, run it to apply
> the vector table and index. Before that, `20261109_0005` brings up chat and catalog search.
> See [Optional: vector retrieval](#optional-vector-retrieval).

The seed is safe to rerun. It inserts system metadata and three clearly marked demo
products without prices. The raw dataset import is a separate, explicit step.

### 5. Configure the agent workflow

The workflow runs in two modes, selected in `.env`:

```dotenv
# Deterministic: no API key, no network. Routing and replies still work.
LLM_PROVIDER=none

# Gemini: the LLM normalizes intent and writes the reply prose.
LLM_PROVIDER=gemini
LLM_MODEL=gemini-3.1-flash-lite
LLM_FALLBACK_MODELS=gemini-2.5-flash,gemini-2.5-flash-lite,gemini-2.0-flash
LLM_API_KEY=your-key-here
```

Gemini model IDs change between releases, so `LLM_FALLBACK_MODELS` is tried in order when
the primary model is unavailable for your key. A stale primary id therefore falls back to a
working model instead of silently dropping the whole turn onto the deterministic path, and
the first model that answers is reused for the rest of the process.

Confirm what your key accepts before starting the API:

```bash
python -m agentic.models.check
```

It prints the model chain, lists every model your key can call, flags the configured one,
and sends a one-word test prompt, reporting which model actually answered.

> **Design note.** Deterministic code always owns filtering, constraints, scoring, and
> ranking. Budget arithmetic, review quality, and the final top-k order are computed in
> `agentic/analysis/` with no model involved, so the same state always produces the same
> ranking and a hard constraint can never be outweighed by a soft score. The LLM only
> classifies intent and writes prose grounded in those computed facts, so a provider outage
> degrades the wording rather than breaking the turn, reordering results, or inventing
> products.

### 6. Start the backend and frontend

Use two terminals.

**Terminal 1 — API**

Windows
```bat
.venv\Scripts\activate.bat
python -m uvicorn backend.app.main:app --reload --port 8000
```
Linux / macOS
```bash
source .venv/bin/activate
python -m uvicorn backend.app.main:app --reload --port 8000
```

**Terminal 2 — frontend** (same on every platform)
```bash
cd frontend
npm ci
npm run dev
```

Open the app at **http://localhost:3000**, the readiness probe at
**http://localhost:8000/api/health**, or the interactive docs at
**http://localhost:8000/docs**. The dashboard loads without a dataset, but the health
indicator needs a working database connection.

### 7. Try the assistant

In the chat, start with `hi` (routes to small talk), then try
`running shoes under $40 with good reviews` to see grounded product cards and the agent
trace panel populate. For a full walkthrough of every feature, follow
[the demo script](docs/demo-script.md).

Then ask `which running shoes should I buy under $60?`. That phrasing routes to
`recommend` instead of `search`, so the Budget and Review agents run in parallel and the
Recommendation agent returns a ranked shortlist: each pick shows the four weighted score
components behind its position, what reviewers praised or complained about with the review
count it was read from, and a collapsible list of anything a hard constraint ruled out.
Compare the trace panel between the two questions to see the Router activating only the
agents each query needs. Or call the API directly:

**Windows**
```bat
curl.exe -X POST http://localhost:8000/api/chat -H "Content-Type: application/json" -d "{\"message\":\"running shoes under $40 with good reviews\"}"
```
**Linux / macOS**
```bash
curl -X POST http://localhost:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"message":"running shoes under $40 with good reviews"}'
```

The response carries the reply, grounded candidates, the route taken, and the full agent
trace for that run.

---

## Amazon Fashion dataset and import

The importer reads **two JSONL files** from the
[Amazon Reviews 2023 dataset](https://huggingface.co/datasets/McAuley-Lab/Amazon-Reviews-2023).
Download them into the git-ignored `dataset/` directory:

**Windows**
```bat
mkdir dataset
curl.exe -L "https://huggingface.co/datasets/McAuley-Lab/Amazon-Reviews-2023/resolve/main/raw/meta_categories/meta_Amazon_Fashion.jsonl?download=true" -o "dataset\meta_Amazon_Fashion.jsonl"
curl.exe -L "https://huggingface.co/datasets/McAuley-Lab/Amazon-Reviews-2023/resolve/main/raw/review_categories/Amazon_Fashion.jsonl?download=true" -o "dataset\Amazon_Fashion.jsonl"
```
**Linux / macOS**
```bash
mkdir -p dataset
curl -L "https://huggingface.co/datasets/McAuley-Lab/Amazon-Reviews-2023/resolve/main/raw/meta_categories/meta_Amazon_Fashion.jsonl?download=true" -o "dataset/meta_Amazon_Fashion.jsonl"
curl -L "https://huggingface.co/datasets/McAuley-Lab/Amazon-Reviews-2023/resolve/main/raw/review_categories/Amazon_Fashion.jsonl?download=true" -o "dataset/Amazon_Fashion.jsonl"
```

| Stage | Input file | Destination |
| --- | --- | --- |
| Metadata | `meta_Amazon_Fashion.jsonl` | `products`, `product_images` |
| Reviews | `Amazon_Fashion.jsonl` | `reviews`, linked by `parent_asin` |

**Run metadata to completion before reviews** (paths differ only by separator):

**Windows**
```bat
python -m backend.pipelines.ingestion.amazon_fashion --stage metadata
python -m backend.pipelines.ingestion.amazon_fashion --stage reviews --report data\evaluation\results\review-ingestion.json
```
**Linux / macOS**
```bash
python -m backend.pipelines.ingestion.amazon_fashion --stage metadata
python -m backend.pipelines.ingestion.amazon_fashion --stage reviews --report data/evaluation/results/review-ingestion.json
```

Wait for `"complete": true` after each stage. The importer commits batches of 500 lines
with a byte-offset checkpoint and resumes after the last committed batch on rerun. Use
`--limit 500` for a small trial or `--batch-size 100` to change batch size. `--restart-stage`
re-reads from the start with idempotent upserts. Orphan reviews (no matching product) are
counted and skipped; the report also records invalid rows and missing fields. The full
import takes significant time and disk space and never runs during API startup.

---

## Inspect the database

Use your `.env` port (examples use `5433`). `psql` is identical across platforms:

```bash
psql -h localhost -p 5433 -U shopora -d shopora -c "SELECT version_num FROM alembic_version;"
psql -h localhost -p 5433 -U shopora -d shopora -c "SELECT source, count(*) FROM products GROUP BY source;"
psql -h localhost -p 5433 -U shopora -d shopora -c "SELECT count(*) AS reviews FROM reviews;"
psql -h localhost -p 5433 -U shopora -d shopora -c "SELECT count(*) AS chat_sessions FROM chat_sessions;"
```

Open an interactive session with
`psql -h localhost -p 5433 -U shopora -d shopora`; `\dt` lists tables and `\q` exits.

---

## Optional: vector retrieval

Semantic and hybrid retrieval need the **pgvector** extension in the same PostgreSQL server.
Everything else works without it, and the retrieval endpoint returns `503` until it is enabled.
On the verified Windows PostgreSQL 17 setup, pgvector 0.8.7 is activated, migration
`20261109_0004` is applied, and 1,000 products are embedded. Each new database still needs
its own one-time superuser activation and indexing run.

**1. Enable the extension (superuser, once).** Connect as `postgres` to the `shopora`
database and run:

```sql
CREATE EXTENSION IF NOT EXISTS vector;
```

For Windows **Command Prompt**, use:

```bat
"C:\Program Files\PostgreSQL\17\bin\psql.exe" -h localhost -p 5433 -U postgres -d shopora -c "CREATE EXTENSION IF NOT EXISTS vector;"
```

For **PowerShell**, use:

```powershell
& 'C:\Program Files\PostgreSQL\17\bin\psql.exe' -h localhost -p 5433 -U postgres -d shopora -c 'CREATE EXTENSION IF NOT EXISTS vector;'
```

If pgvector is not yet installed in the server, install it first:

- **Linux** — `sudo apt install postgresql-17-pgvector` (Debian/Ubuntu) or build from
  [pgvector/pgvector](https://github.com/pgvector/pgvector) with `make && sudo make install`.
- **macOS** — `brew install pgvector`, or build from source against your PostgreSQL.
- **Windows** — build from `tmp/pgvector-v0.8.7` with MSVC:
  ```bat
  call "C:\Program Files\Microsoft Visual Studio\18\Community\VC\Auxiliary\Build\vcvars64.bat"
  set "PGROOT=C:\Program Files\PostgreSQL\17"
  cd /d tmp\pgvector-v0.8.7
  nmake /F Makefile.win install
  ```
  Note: some managed Windows machines block PostgreSQL from loading `vector.dll` via
  Application Control; an administrator must allow it.

**2. Apply the vector migration and index a slice.**

**Windows**
```bat
python -m alembic -c backend\alembic.ini upgrade head
python -m pip install -e ".[retrieval]"
python -m backend.pipelines.indexing.product_embeddings --limit 1000
```
**Linux / macOS**
```bash
python -m alembic -c backend/alembic.ini upgrade head
python -m pip install -e ".[retrieval]"
python -m backend.pipelines.indexing.product_embeddings --limit 1000
```

The first run downloads the pinned CPU embedding model and skips unchanged vectors on
rerun. `--limit 1000` is a bounded first slice; raise the limit to expand coverage.
To compare retrieval modes, pass a JSON array of
`{"query": "walking shoe", "relevant_asins": ["..."]}` judgments to
`python -m backend.pipelines.indexing.evaluate_retrieval judgments.json --k 10`.
The verified local run and its limitations are recorded in
[`docs/evaluation/phase4-local.md`](docs/evaluation/phase4-local.md).

---

## Quality checks

**Backend** (repo root, venv active)

Windows
```bat
python -m pytest
python -m ruff check backend agentic
python -m alembic -c backend\alembic.ini heads
```
Linux / macOS
```bash
python -m pytest
python -m ruff check backend agentic
python -m alembic -c backend/alembic.ini heads
```

**Frontend** (from `frontend/`, same on every platform)
```bash
npm run lint
npm run build
```

---

## Status

Checked items describe code in this repository and verification on the local PostgreSQL 17
setup. Dataset import and pgvector activation must be repeated on each developer's machine.

- [x] **Foundation:** FastAPI, Next.js dashboard, local PostgreSQL, Alembic, seed, LangGraph readiness workflow.
- [x] **Catalog foundation:** relational schema, streaming importer, checkpoints, upserts, quality reporting, demo seed.
- [x] **Catalog search:** filters, PostgreSQL full-text search, REST endpoints, data-backed Discover page.
- [x] **Retrieval:** versioned embeddings, activated pgvector, hybrid search, and a recorded local evaluation across three retrieval modes.
- [x] **Baseline agents:** provider abstraction (Gemini), routed LangGraph chat, grounded responses, real trace events, persisted multi-turn context, and wired dashboard.
- [x] **Recommendations:** deterministic budget eligibility and value signals, composite review-quality scoring that separates products sharing a star rating, and hard-constraint-first top-k ranking with explainable score components, fanned out in parallel behind a dedicated `recommend` route.
- [x] **MCP:** an MCP server (`backend/mcp/`) with five bounded read-only catalog tools backed by the same service layer as REST, plus user-scoped preference and approval-gated cart tools. The Catalog and Review agents call this tool layer.
- [x] **Personal workflows:** account sign-up and sign-in (plus two demo accounts), explicit memory (also saved from chat), the approval-gated cart with a human-in-the-loop Cart agent, saved items, missions, and the matching dashboard pages.
- [x] **Product Discovery (live web):** the shopper chooses catalog or live web; web results go through the Budget and Recommendation agents.
- [~] **Product polish:** comparison in chat is done. SSE traces and a responsive/accessibility pass remain.
- [~] **Evaluation and release:** the evaluation harness is built; run it on the full catalog. Docker packaging is out of scope.
- [ ] **Visual search (optional, not started).**

## Accounts, memory and the approval-gated cart

Sign in, save preferences, and let the assistant propose cart changes that only take effect
after you approve them. Apply the new migration first:

```bat
python -m alembic -c backend\alembic.ini upgrade head
```

Set `AUTH_SECRET` in `.env` to a long random value anywhere other than local development (see
`.env.example`); the API refuses to start otherwise.

| Endpoint | Purpose |
| --- | --- |
| `POST /api/auth/login`, `GET /api/auth/me` | Demo sign-in (Guest: `guestlocal@gmail.com`, and Arwa: `arwa@gmail.com`; passwords are in `.env.example`) and current user |
| `GET/PUT/DELETE /api/memory[/{key}]` | View, set and forget saved preferences |
| `GET /api/cart` | The signed-in user's cart, with historical totals |
| `POST /api/cart/actions` | Propose a change; returns a one-time approval token and changes nothing |
| `POST /api/cart/actions/{id}/confirm`, `/cancel` | Apply with the token, or discard |
| `POST /api/chat/{session_id}/approval` | Approve or decline the change the assistant proposed in chat |

In chat, a signed-in user can say "add the second one to my cart". The response carries
`pending_approval` and the cart is untouched until `/approval` is called with `approve`. See
[Agents](docs/agents.md) and ADR-020 to ADR-024 in [Decisions](docs/decisions.md).

Limits worth knowing: a paused approval is held in server memory, so restarting the API while a
change is waiting cancels it and you ask again. Prices are historical and there is no checkout.

## Live web discovery

For a plain product search the assistant asks where to look: the Amazon dataset catalog or live
web stores. The web path uses the `ddgs` metasearch library (no API key), so install the
dependencies again after pulling:

```bash
python -m pip install -e ".[dev]"
```

Web results go through the Budget and Recommendation agents (over-budget results are dropped).
They have no review text, so the star rating shown in the search listing is used and results
without one are labelled "No rating found". Prices come from search snippets and can be missing.
Set `WEB_SEARCH_ENABLED=false` in `.env` to turn the web option off.

## Evaluation

```bash
python -m backend.pipelines.evaluation.run                  # deterministic, no LLM needed
python -m backend.pipelines.evaluation.run --llm --web      # Gemini router + live web task
```

It scores retrieval (Precision@K, Recall@K), recommendation constraints, routing, MCP tool
execution, memory consistency, task completion and latency, writes
`docs/evaluation/results.md`, and rolls back everything it touches. See
[Evaluation](docs/evaluation.md).

## MCP server

Shopora exposes its catalog to any MCP client (Claude Desktop, an IDE, another agent) through
five read-only tools (`search_products`, `get_product_details`, `get_product_reviews`,
`semantic_search_products`, `get_catalog_filters`) and, for a signed-in user, preference and
approval-gated cart tools (`get_user_preferences`, `set_user_preference`, `view_cart`,
`prepare_cart_action`, `commit_cart_action`, `cancel_cart_action`). They call the same service
layer as the REST API. See [MCP](docs/mcp.md) for the contracts and client configuration.

```bash
python -m backend.mcp.server                    # stdio, for local MCP clients
python -m backend.mcp.server --transport http   # streamable HTTP on 127.0.0.1:8765
```

The account tools need `SHOPORA_MCP_TOKEN` set to a token from `POST /api/auth/login`.

## Documentation

- [Architecture](docs/architecture.md) — system design, data flow, layer ownership, agentic core.
- [Agents](docs/agents.md) — agent roles, shared state, routing, data contracts.
- [Decisions](docs/decisions.md) — the architecture decision record.
- [MCP](docs/mcp.md) — tool contracts, limits and client setup.
- [Implementation plan](docs/implementation-plan.md) — build plan and exit criteria.
- [Evaluation](docs/evaluation.md) — how the seven proposal criteria are measured.
- [Demo script](docs/demo-script.md) — a step-by-step walkthrough of every feature.

## Authors

Arwa Abbas (23K-0721) and Batool Kazmi (23K-0672) — Agentic AI course project, Fall 2026.
