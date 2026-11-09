# Shopora

**An agentic fashion shopping assistant, built one runnable phase at a time.**

Shopora is designed to help people find and compare fashion products using a catalog grounded in the Amazon Reviews 2023 Fashion dataset. The application pairs a Next.js dashboard with a FastAPI service, PostgreSQL, and LangGraph workflows. It runs locally without Docker.

> **Current scope:** The dashboard, database foundation, ingestion pipeline, PostgreSQL catalog search, the data-backed Discover experience, and the Phase 5 agent workflow behind `POST /api/chat` are implemented. The chat *page* is not wired to that endpoint yet, and account features come later. Dataset prices are historical observations, not current offers or inventory.

## Features and status

| Area | Available now | Planned |
| --- | --- | --- |
| Dashboard | Chat preview, data-backed Discover catalog, product/review details, collapsible navigation, Settings, light/dark mode, chat-only agent trace panel | Agent-backed shopping flows |
| API | FastAPI health/readiness, catalog search, filters, product details, reviews, chat, and API docs | Missions and cart endpoints |
| Data | PostgreSQL schema, migrations, demo seed, streaming Amazon Fashion import, weighted full-text index | Embeddings and evaluation data |
| Agents | Router/Catalog/Response agents on LangGraph with conditional routing, Gemini provider, typed catalog tools, and per-run trace events | Budget, review, recommendation and cart agents; memory; MCP |

The chat UI is currently a preview. It saves conversations in the browser; it does not generate product recommendations yet.

## Stack and repository layout

- **Frontend:** Next.js, React, TypeScript
- **Backend:** Python, FastAPI, SQLAlchemy, Alembic
- **Agents:** LangChain and LangGraph where orchestration is needed
- **Database:** local PostgreSQL; pgvector is planned for Phase 4

```text
Shopora/
├── agentic/                 # Graph state and workflows
├── backend/
│   ├── app/                 # API, configuration, models, migrations, seed
│   ├── pipelines/           # Ingestion, preprocessing, indexing
│   └── tests/
├── database/                # Database notes
├── docs/                    # Architecture and implementation plan
├── frontend/                # Next.js application
├── .env.example             # Safe configuration template
├── pyproject.toml
└── README.md
```

`dataset/`, `tmp/`, `.env`, `.venv/`, installed packages, and generated output stay local and are excluded by `.gitignore`.

## Local setup (Windows Command Prompt)

### 1. Install prerequisites

- Python 3.12 or 3.13
- Node.js 22 or newer, with npm
- PostgreSQL 16 or 17 installed locally and running
- Git

Use **Command Prompt (`cmd.exe`)** from the repository root for the commands below. If `psql` is not on PATH, use its full path, such as `"C:\Program Files\PostgreSQL\17\bin\psql.exe"`. PostgreSQL's port may be `5432` or a custom value such as `5433`.

### 2. Create the Shopora database

Connect as the PostgreSQL administrator using the password you chose when installing PostgreSQL. Replace `5432` with your server's port:

```bat
psql -h localhost -p 5432 -U postgres -d postgres
```

At the `postgres=#` prompt, run these statements separately:

```sql
CREATE ROLE shopora WITH LOGIN PASSWORD 'shopora_dev';
CREATE DATABASE shopora OWNER shopora;
\q
```

This creates a separate development user. It does not change the `postgres` account. If the role or database already exists, skip its `CREATE` statement. If connecting to `postgres` fails because that database does not exist, connect with `-d template1` and run the same SQL there.

### 3. Configure environment and install dependencies

```bat
copy .env.example .env
python -m venv .venv
.venv\Scripts\activate.bat
python -m pip install -e ".[dev]"
```

Edit **only your local `.env`** so `DATABASE_URL` uses the correct PostgreSQL port and the `shopora` role password. For a server on port `5433`:

```dotenv
DATABASE_URL=postgresql+psycopg://shopora:shopora_dev@localhost:5433/shopora
```

Keep `.env` out of Git. `.env.example` remains a generic template for new clones.

### 4. Apply schema and seed

From the repository root with the virtual environment active:

```bat
python -m alembic -c backend\alembic.ini upgrade head
python -m backend.app.db.seed
```

The seed is safe to rerun. It adds system metadata and three clearly marked demo products without prices. Raw dataset import is a separate step.

### 5. Start backend and frontend

In **Command Prompt 1**, from the repository root:

```bat
.venv\Scripts\activate.bat
python -m uvicorn backend.app.main:app --reload --port 8000
```

In **Command Prompt 2**, from the repository root:

```bat
cd frontend
npm ci
npm run dev
```

Open [Shopora](http://localhost:3000), the [API readiness endpoint](http://localhost:8000/api/health), or the [interactive API docs](http://localhost:8000/docs). The dashboard can load without a dataset, but the backend health indicator needs a working database connection.

## Configure the agent workflow

The agent workflow runs in two modes, chosen in `.env`:

```dotenv
# Deterministic: no API key, no network calls. Routing and replies still work.
LLM_PROVIDER=none

# Gemini: the LLM normalizes intent and writes replies.
LLM_PROVIDER=gemini
LLM_MODEL=gemini-3.1-flash-lite
LLM_API_KEY=your-key-here
```

Model IDs change between Gemini releases, so confirm the one your key accepts before
starting the API:

```bat
python -m agentic.models.check
```

That lists every model your key can call, flags the configured one, and sends a one-word
test prompt. If `LLM_MODEL` is wrong the command says so; set it to an ID from the list.

Deterministic code always owns filters, constraints and ranking. The LLM only classifies
intent and writes prose grounded in retrieved facts, so a provider outage degrades the
wording rather than breaking the turn or inventing products.

Try it once the API is running:

```bat
curl.exe -X POST http://localhost:8000/api/chat -H "Content-Type: application/json" -d "{\"message\":\"running shoes under $40 with good reviews\"}"
```

The response carries the reply, grounded candidates, the route taken, and the full agent
trace for that run.

## Amazon Fashion dataset and import

The importer reads **two separate JSONL files** from the [Amazon Reviews 2023 dataset](https://huggingface.co/datasets/McAuley-Lab/Amazon-Reviews-2023). Download them into the ignored `dataset/` directory if they are not already present:

```bat
mkdir dataset
curl.exe -L "https://huggingface.co/datasets/McAuley-Lab/Amazon-Reviews-2023/resolve/main/raw/meta_categories/meta_Amazon_Fashion.jsonl?download=true" -o "dataset\meta_Amazon_Fashion.jsonl"
curl.exe -L "https://huggingface.co/datasets/McAuley-Lab/Amazon-Reviews-2023/resolve/main/raw/review_categories/Amazon_Fashion.jsonl?download=true" -o "dataset\Amazon_Fashion.jsonl"
```

| Stage | Input file | Destination |
| --- | --- | --- |
| Metadata | `meta_Amazon_Fashion.jsonl` | `products`, `product_images` |
| Reviews | `Amazon_Fashion.jsonl` | `reviews`, linked to products by `parent_asin` |

**Run metadata to completion before reviews.** In Command Prompt from the repository root, with the virtual environment active:

```bat
python -m backend.pipelines.ingestion.amazon_fashion --stage metadata
python -m backend.pipelines.ingestion.amazon_fashion --stage reviews --report data\evaluation\results\review-ingestion.json
```

Wait for `"complete": true` after each stage. The importer commits batches of 500 lines with a byte-offset checkpoint; rerunning the same command resumes after the last committed batch. Use `--limit 500` for a small metadata trial or `--batch-size 100` to change batch size. If the source file has changed, `--restart-stage` rereads it from the start with idempotent upserts. Reviews without a matching product are counted as orphans and skipped; the report also records invalid rows and missing metadata fields. The full import can take substantial time and disk space. It never runs during API startup.

## Check the database

Use the port from your `.env` in each `psql` command. These examples use **5433**:

```bat
psql -h localhost -p 5433 -U shopora -d shopora -c "SELECT version_num FROM alembic_version;"
psql -h localhost -p 5433 -U shopora -d shopora -c "SELECT stage, line_number, next_offset, source_size, stats->>'invalid' AS invalid, stats->>'orphaned' AS orphaned FROM ingestion_checkpoints ORDER BY stage;"
psql -h localhost -p 5433 -U shopora -d shopora -c "SELECT source, count(*) FROM products GROUP BY source;"
psql -h localhost -p 5433 -U shopora -d shopora -c "SELECT count(*) AS reviews FROM reviews;"
```

For a completed stage, `next_offset` equals `source_size`. Use `psql -h localhost -p 5433 -U shopora -d shopora` for an interactive session; `\dt` lists tables and `\q` exits. A Command Prompt import already running when `.env` changes keeps its original connection until restarted.

## Verify the project

### Vector retrieval setup

The vector migration requires pgvector in the same PostgreSQL server that hosts Shopora. The current local server is PostgreSQL 17 on port 5433. The official v0.8.7 source was built and installed from `tmp/pgvector-v0.8.7`, but Windows Application Control currently blocks PostgreSQL from loading its `vector.dll`. Have an authorized system administrator resolve the policy decision before continuing. The installation command, if needed on another machine, is:

```bat
call "C:\Program Files\Microsoft Visual Studio\18\Community\VC\Auxiliary\Build\vcvars64.bat"
set "PGROOT=C:\Program Files\PostgreSQL\17"
cd /d "C:\Arwa\FAST\Semester 7 (Fall 2026)\Agentic AI\shopping assistant\tmp\pgvector-v0.8.7"
nmake /F Makefile.win install
```

Then from the repository root, enable the extension in the Shopora database using a PostgreSQL administrator connection if the application role lacks extension privileges, and run:

```bat
.venv\Scripts\python.exe -m alembic -c backend\alembic.ini upgrade head
.venv\Scripts\python.exe -m pip install -e ".[retrieval]"
.venv\Scripts\python.exe -m backend.pipelines.indexing.product_embeddings --limit 1000
```

The first embedding run downloads the pinned model. The indexer scans a bounded number of products and skips unchanged vectors on rerun. Full catalog indexing is an explicit longer job. To compare retrieval modes, provide a JSON array of `{"query": "walking shoe", "relevant_asins": ["..."]}` judgments to `python -m backend.pipelines.indexing.evaluate_retrieval judgments.json --k 10`.

From the repository root with the virtual environment active:

```bat
python -m alembic -c backend\alembic.ini check
python -m pytest
python -m ruff check backend agentic
```

From `frontend/`:

```bat
npm run lint
npm run build
```

## Roadmap

Checked items describe code in this repository. Data import completion is tracked separately because it runs on each developer's local database.

- [x] **Phase 1 — foundation:** FastAPI, Next.js dashboard, local PostgreSQL, Alembic, seed, LangGraph readiness workflow.
- [x] **Phase 2 — catalog foundation:** relational schema, streaming metadata/review importer, checkpoints, upserts, quality reporting, demo catalog seed.
- [x] **Phase 3 — catalog search:** filters, PostgreSQL full-text search, REST endpoints, data-backed Discover page.
- [ ] **Phase 4 — retrieval:** embeddings, pgvector, hybrid search, evaluation.
- [x] **Phase 5 — baseline agents:** provider abstraction (Gemini), routed LangGraph chat, grounded responses, real trace events, persisted chat sessions.
- [ ] **Phase 6 — recommendations:** budget, review, and recommendation agents.
- [ ] **Phase 7 — MCP:** bounded tools backed by the same service layer as REST.
- [ ] **Phase 8 — personal workflows:** accounts, persistent sessions, missions, memory, approval-gated cart.
- [ ] **Phase 9 — product polish:** comparisons, SSE traces, responsive and accessibility work.
- [ ] **Phase 10 — evaluation and release:** metrics, reproducible demos, deployment packaging including Docker.
- [ ] **Phase 11 — optional visual search.**

For phase acceptance details, see [the implementation plan](docs/implementation-plan.md) and [architecture notes](docs/architecture.md).
