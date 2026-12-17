# Development Guide

## Prerequisites

| Tool | Verified version | Notes |
|---|---|---|
| Python | 3.12.7 | Use 3.12 to match `requirements.txt` pins and Docker/Render configs |
| Node.js / npm | 22.12.0 / 10.9.0 | Minimum Node `>=20.19` required by Vite 8 (`.nvmrc` pins `20.20.2`) |
| MySQL | 8.0.44 | Local service or Docker Compose; tests use temporary SQLite |
| Docker (optional) | 29.x + Compose v2 | For the local container stack (see `DEPLOYMENT.md`) |

## 1. Backend setup

```bash
cd backend

python -m venv .venv
# Windows (PowerShell):
.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate

pip install -r requirements.txt
# For tests:
pip install -r requirements-dev.txt
```

### Environment configuration

Copy the template and edit the copy:

```bash
cp .env.example .env
# Windows PowerShell: Copy-Item .env.example .env
```

Never commit `backend/.env`. It is ignored by Git and excluded from Docker images.

Required for a normal local run:

- `SECRET_KEY` — generate with `python -c "import secrets; print(secrets.token_hex(32))"`
- MySQL connection: either set `DATABASE_URL` (takes precedence) or set `MYSQL_USER`, `MYSQL_PASSWORD`, `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_DATABASE`

Recommended for full functionality:

- At least one of `GROQ_API_KEY`, `GOOGLE_API_KEY`, or `OPENROUTER_API_KEY` for RAG explanations and chat.

### Database setup

Create the database (tables are created automatically by `init_db()` on backend startup):

```sql
CREATE DATABASE smartamr CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

`init_db()` calls `Base.metadata.create_all()` and then runs idempotent `ALTER TABLE ... ADD COLUMN` checks for prediction/chat columns added after earlier schemas. There is no migration framework; back up data before changing ORM models.

### Start the backend

```bash
# from backend/, virtual environment active
uvicorn main:app --host 127.0.0.1 --port 8000
```

Check:

| URL | Expected |
|---|---|
| `http://127.0.0.1:8000/health` | `200 {"status": "ok"}` (process liveness) |
| `http://127.0.0.1:8000/ready` | `200 {"status": "ready", ...}` when database, model, RAG index, and LLM config are all ready |
| `http://127.0.0.1:8000/docs` | Interactive Swagger UI |
| `http://127.0.0.1:8000/openapi.json` | OpenAPI schema |

Startup loads the ML model and checks the RAG index. If a dependency is missing, `/health` still responds while `/ready` returns 503 with per-check errors.

## 2. ML model provisioning

The trained pipeline `backend/model.pkl` (~264 MB) is **not tracked in Git** and is excluded from Docker builds.

Options:

1. **Local file:** place it at `backend/model.pkl`, or set `MODEL_PATH` to an existing path.
2. **Startup download:** if `MODEL_PATH` does not exist, the loader downloads it from `MODEL_URL` (default in `.env.example`/`config.py` is a Google Drive link handled by `gdown`; other URLs use `urllib`).

At load time the artifact must:

- expose `predict()` and `predict_proba()`;
- successfully process a valid 8-column input row;
- return exactly **15** antibiotic outputs.

On Google Drive quota/rate-limit failures, supply the model file directly via `MODEL_PATH`. Do not commit the artifact (GitHub blocks files over 100 MB).

## 3. RAG index

The validated index is tracked at `backend/data/faiss_amr_index/`:

- `index.faiss` (~9.5 MB)
- `index.pkl` (~2.85 MB)
- `index_metadata.json` (schema 1, 6,483 chunks, embedding `sentence-transformers/all-MiniLM-L6-v2`, 3 sources: CARD 6,463, WHO 17, EUCAST 3)

It works out of the box when `EMBEDDING_MODEL` matches the metadata (`sentence-transformers/all-MiniLM-L6-v2`) and the index metadata validates.

### Rebuilding the index

```bash
# from backend/
python scripts/build_index.py --fetch
```

What `--fetch` does:

1. Downloads the WHO AMR fact sheet HTML into `backend/data/raw_docs/` (if missing).
2. Downloads the CARD latest data archive and extracts `aro_index.tsv` (if missing).
3. Downloads the EUCAST clinical breakpoints overview page (if missing).
4. Writes `.meta.json` provenance sidecars, chunks documents (default 800 chars, overlap 100), embeds them with normalized embeddings, writes the FAISS index atomically, and updates `index_metadata.json`.

Other options:

| Flag | Meaning |
|---|---|
| `--raw-docs <dir>` | Source documents directory (default `backend/data/raw_docs`) |
| `--index-dir <dir>` | Output index directory (default `backend/data/faiss_amr_index`) |
| `--dataset <path>` | Validated AMR dataset CSV/TSV to ingest; repeatable; requires a matching `<path>.meta.json` provenance sidecar |
| `--fetch` | Download WHO/EUCAST/CARD public sources first |
| `--chunk-size <n>` | Default `800` |
| `--chunk-overlap <n>` | Default `100` |

Notes:

- `backend/data/raw_docs/` and local datasets are gitignored. No clinical dataset is bundled in the repository.
- The builder refuses to create an empty or synthetic index: it fails if no valid documents are available.
- Index provenance and license notes are stored in metadata. CARD data has academic/non-commercial terms; EUCAST restricts redistribution of breakpoint tables/PDFs—verify terms before redistributing sources or an index built from them.
- First embedding run downloads the Sentence-Transformers model into the local Hugging Face cache (`HF_HOME` if set). Automatic downloads use `token=False` unless `HF_TOKEN`/`HUGGINGFACEHUB_API_TOKEN` is set, avoiding stale cached-token failures.

## 4. Frontend setup

```bash
cd frontend
npm install
npm run dev -- --host 127.0.0.1
```

Open `http://127.0.0.1:5173` (or `http://localhost:5173`).

### Frontend environment

| Variable | Where | Purpose |
|---|---|---|
| `VITE_API_URL` | `.env.development` / `.env.production` / build arg | Backend base URL. Dev: `http://localhost:8000`. Production: empty for same-origin/proxy or a full backend HTTPS URL. Vite embeds it at build time. |
| `VITE_API_TIMEOUT` | same | Default Axios timeout in ms (`30000`). Prediction and chat start/message calls override this with `AI_REQUEST_TIMEOUT_MS = 180000`. |

`.env.development`, `.env.production`, and `.env.example` are safe templates with no secrets and are tracked. Local overrides such as `.env.local` are ignored.

### Scripts

| Command | Purpose |
|---|---|
| `npm run dev` | Vite dev server with HMR |
| `npm run build` | Type-check (`tsc -b`) + production bundle |
| `npm run build:prod` | Type-check + production mode bundle (used by Docker) |
| `npm run preview` | Preview built `dist/` |
| `npm run lint` | ESLint |
| `npm run type-check` | `tsc --noEmit` |
| `npm test` | Vitest run (once) |
| `npm run test:watch` | Vitest watch mode |

## 5. Backend environment reference

| Variable | Default | Notes |
|---|---|---|
| `FRONTEND_URL` | `http://localhost:5173,http://127.0.0.1:5173` | Comma-separated CORS origins; trailing slashes stripped. Set to deployed HTTPS frontend origin(s) in production. |
| `DATABASE_URL` | empty | Full SQLAlchemy URL; takes precedence over `MYSQL_*`. Example: `mysql+pymysql://USER:PASSWORD@HOST:3306/DATABASE`. SQLite URLs work for tests. |
| `MYSQL_USER` | empty | Used when `DATABASE_URL` is empty |
| `MYSQL_PASSWORD` | empty | Used when `DATABASE_URL` is empty |
| `MYSQL_HOST` | `localhost` | Used when `DATABASE_URL` is empty |
| `MYSQL_PORT` | `3306` | Used when `DATABASE_URL` is empty |
| `MYSQL_DATABASE` | empty | Must be set (with host) when `DATABASE_URL` is empty |
| `SECRET_KEY` | required | JWT signing secret; startup/config validation fails if missing |
| `ALGORITHM` | `HS256` | JWT algorithm |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `60` | Token lifetime |
| `LLM_PROVIDER_ORDER` | `groq,google,openrouter` in `.env.example`; when unset all three in that order | Comma-separated allowed groups: `groq`, `google`, `openrouter`; invalid entries raise a configuration error |
| `LLM_ENABLED` | `true` | When `false`, `/ready` does not require an LLM key and RAG explanations use a disabled message |
| `LLM_MAX_RETRIES` | `3` | Allowed 1–10; retries on rate-limit errors per provider |
| `LLM_RETRY_DELAY` | `5.0` | Seconds between rate-limit retries |
| `LLM_TIMEOUT_SECONDS` | `60.0` | Per-request LLM timeout |
| `GROQ_API_KEY` | empty | Groq provider key |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | Groq model |
| `GOOGLE_API_KEY` | empty | Google AI Studio key (priority) |
| `GOOGLE_AI_KEY` | empty | Legacy alias used if `GOOGLE_API_KEY` is unset |
| `GOOGLE_MODEL` | `gemini-3.1-flash-lite` | Google model |
| `OPENROUTER_API_KEY` | empty | OpenRouter key |
| `OPENROUTER_MODEL` | `openrouter/free` | OpenRouter model |
| `OPENROUTER_SITE_URL` | first `FRONTEND_URL` origin | Optional `HTTP-Referer` header for OpenRouter |
| `HUGGINGFACEHUB_API_TOKEN` | empty | Optional; public embedding model works without it |
| `MODEL_PATH` | `<backend>/model.pkl` | Local ML artifact path |
| `MODEL_URL` | configured Drive URL | Download source if `MODEL_PATH` is missing |
| `RAG_ENABLED` | `true` | Enables RAG explanation and requires the RAG index for `/ready` |
| `RAG_INDEX_DIR` | `<backend>/data/faiss_amr_index` | FAISS index directory |
| `EMBEDDING_MODEL` | `sentence-transformers/all-MiniLM-L6-v2` | Must match index metadata |
| `RAG_MIN_RELEVANCE` | `0.15` | Read from environment directly by `services/langchain_rag.py`; minimum fused relevance score |
| `SMARTAMR_DISABLE_ENV_FILE` | unset | Set to `true` by tests to avoid loading `backend/.env` |

## 6. Project conventions

- **Frontend source layout:** `src/api` (typed Axios modules), `src/components`, `src/constants`, `src/hooks`, `src/pages`, `src/store`, `src/types`, `src/utils`.
- **Backend layout:** `core/` (settings/security/model/explainability/LLM), `db/`, `models/` (ORM), `schemas/` (Pydantic), `routes/`, `services/`, `scripts/`, `tests/`.
- **Species and antibiotic codes are part of the model contract.** Keep `backend/core/species.py` and `frontend/src/constants/index.ts` aligned with the trained pipeline categories.
- **No secrets in source or logs.** Use `.env.example` templates with empty secret fields; never commit `.env`.

## 7. Docker Compose (alternative local run)

```bash
# from repository root; create an untracked root .env or export variables
docker compose up --build
```

Required variables: `MYSQL_ROOT_PASSWORD`, `MYSQL_PASSWORD`, `SECRET_KEY`. Optional: `GROQ_API_KEY`, `GOOGLE_API_KEY`, `OPENROUTER_API_KEY`, `HUGGINGFACEHUB_API_TOKEN`, `FRONTEND_URL`, `VITE_API_URL`, port overrides. Compose runs MySQL 8, backend (port 8000), and frontend (port 5173) with named volumes for MySQL data, `/models`, and Hugging Face cache. See `DEPLOYMENT.md` for details and verification status.

## 8. Troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| `/ready` returns 503 with `database` error | MySQL not running, wrong credentials/database, or `MYSQL_DATABASE`/`DATABASE_URL` unset |
| `/ready` returns 503 with `model` error | `backend/model.pkl` missing and download failed; set `MODEL_PATH` to a valid 15-output artifact |
| `/ready` returns 503 with `rag_index` error | Index missing/stale or `EMBEDDING_MODEL` mismatch; restore tracked index or rebuild with `scripts/build_index.py` |
| `/ready` returns 503 with `llm` error | No provider key configured while `LLM_ENABLED=true`; set a key or set `LLM_ENABLED=false` |
| Browser CORS errors | Add the exact frontend origin to `FRONTEND_URL` (comma-separated; scheme/host/port must match) |
| Prediction/chat request times out in browser | AI calls already use 180 s; check backend logs and LLM provider availability, or raise `AI_REQUEST_TIMEOUT_MS` |
| Model download fails | Google Drive quota/rate-limit or network; download manually and provide `MODEL_PATH` |
| First prediction/explanation is slow | Model + embedding model load lazily and Hugging Face model may download on first RAG use; give the process memory/time |
| `npm run dev` rejects Node version | Upgrade to Node `>=20.19` (recommended 20.20.x or 22.x) |
