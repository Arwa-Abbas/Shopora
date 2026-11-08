# Shopora

Shopora is an agentic fashion shopping assistant. Phase 1 provides a local FastAPI backend, Next.js frontend, PostgreSQL schema and seed, and a small executable LangGraph readiness check. The product catalog and reviews will be loaded in Phase 2.

## Prerequisites on Windows

- Python 3.12 or 3.13
- Node.js 22 or newer and npm
- PostgreSQL 16 installed locally, with its Windows service running
- Git

Install PostgreSQL from the [official Windows download page](https://www.postgresql.org/download/windows/). During setup, remember the `postgres` administrator password and keep port `5432`. If `psql` is not on PATH, run `set "PATH=C:\Program Files\PostgreSQL\16\bin;%PATH%"` in each Command Prompt that uses it (adjust `16` to your installed version).

## First-time setup (Windows Command Prompt)

Open **Command Prompt** in the repository root. If an earlier Shopora Docker database is using port 5432, stop it first with `docker stop shopora-db-1` before starting the local PostgreSQL service.

Create the database user and database. The first command prompts for the `postgres` password chosen at installation:

```bat
psql -h localhost -U postgres -d postgres
```

In the `psql` prompt, run these SQL statements separately:

```sql
CREATE ROLE shopora WITH LOGIN PASSWORD 'shopora_dev';
CREATE DATABASE shopora OWNER shopora;
\q
```

Copy the environment template and change its development password if you chose a different one:

```bat
copy .env.example .env
```

Install the backend dependencies and prepare the schema and seed:

```bat
python -m venv .venv
.venv\Scripts\activate.bat
python -m pip install -e ".[dev]"
alembic -c backend\alembic.ini upgrade head
python -m backend.app.db.seed
```

The seed is repeatable. Phase 1 stores only two system metadata rows, so the catalog is still empty.

## Start the application

In Command Prompt 1, from the repository root:

```bat
.venv\Scripts\activate.bat
uvicorn backend.app.main:app --reload --port 8000
```

In Command Prompt 2, from the repository root:

```bat
cd frontend
npm ci
npm run dev
```

Open the dashboard at <http://localhost:3000> and the API readiness endpoint at <http://localhost:8000/api/health>. API documentation is at <http://localhost:8000/docs>.

## Inspect PostgreSQL

Run these commands in another Command Prompt (the password is `shopora_dev` unless you changed it):

```bat
psql -h localhost -U shopora -d shopora -c "SELECT version_num FROM alembic_version;"
psql -h localhost -U shopora -d shopora -c "SELECT key, value FROM system_metadata ORDER BY key;"
```

To explore interactively, run `psql -h localhost -U shopora -d shopora`, then `\dt` to list tables and `\q` to exit. If connection is refused, confirm the PostgreSQL Windows service is running and port 5432 is available.

## Dataset for Phase 2

The raw Amazon Fashion dataset is not required to run Phase 1. When Phase 2 begins, download the two files into the ignored `dataset/` folder:

```bat
mkdir dataset
curl.exe -L "https://huggingface.co/datasets/McAuley-Lab/Amazon-Reviews-2023/resolve/main/raw/meta_categories/meta_Amazon_Fashion.jsonl?download=true" -o "dataset\meta_Amazon_Fashion.jsonl"
curl.exe -L "https://huggingface.co/datasets/McAuley-Lab/Amazon-Reviews-2023/resolve/main/raw/review_categories/Amazon_Fashion.jsonl?download=true" -o "dataset\Amazon_Fashion.jsonl"
```

These large files are ignored by Git. Phase 2 will add separate streaming ingestion commands; placing the files in `dataset/` does not import them.

## Verification

From the repository root with the virtual environment active:

```bat
python -m pytest
python -m ruff check backend agentic
```

From `frontend/`:

```bat
npm run lint
npm run build
```

## Repository and phase status

The tracked source lives in `backend/`, `frontend/`, `agentic/`, `database/`, and `docs/`, alongside root configuration files. `tmp/`, `dataset/`, `.venv/`, `.env`, installed packages, generated builds, and local database files are ignored. Offline ingestion, preprocessing, and indexing belong in `backend/pipelines/`.

- [~] Phase 0: core conventions and setup documented; backlog and user stories remain.
- [~] Phase 1: code, migrations, seed, tests, and frontend build complete; local PostgreSQL runtime check remains.
- [ ] Phase 2: product/review schema and streaming ingestion.
- [ ] Phase 3: catalog search and Discover UI.
- [ ] Phase 4: embeddings, pgvector, and hybrid retrieval.
- [ ] Phase 5: chat, router, catalog/response agents, and traces.
- [ ] Phase 6: budget, review, and recommendation agents.
- [ ] Phase 7: MCP tools.
- [ ] Phase 8: missions, memory, and approval-gated cart.
- [ ] Phase 9: comparisons, SSE traces, and UI polish.
- [ ] Phase 10: evaluation and deployment packaging, including Docker.
- [ ] Phase 11: optional visual search.

See [docs/implementation-plan.md](docs/implementation-plan.md) for details. Historical Amazon Fashion prices must not be represented as live offers or current inventory.
