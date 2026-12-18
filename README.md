# SmartAMR — AI-Based Antibiotic Resistance & Treatment Recommendation

SmartAMR is a full-stack clinical decision-support application for antimicrobial resistance (AMR). It combines a multi-label machine-learning model, SHAP explainability, hybrid retrieval-augmented generation (RAG) over curated resistance/guideline sources, and a context-aware AMR chatbot.

Given a patient profile and one or more bacterial species, SmartAMR:

1. Predicts **Resistant / Susceptible** outcomes for **15 antibiotics**.
2. Explains the prediction with the top **SHAP** contributing features.
3. Retrieves relevant evidence from a versioned **FAISS + BM25** knowledge index (CARD, WHO, EUCAST) and generates a grounded explanation with source citations using an LLM.
4. Persists prediction history and per-user chat sessions in MySQL.

> **Medical disclaimer:** SmartAMR is a clinical decision-support tool. Predictions and AI-generated explanations are model estimates, not medical advice, and must not replace professional medical judgment, clinical guidelines, or confirmatory laboratory testing.

---

## Features

- **Authentication:** signup/login with JWT bearer tokens (`python-jose`) and bcrypt password hashing.
- **Single and batch prediction:** shared patient profile across up to 20 selected organisms, persisted with a batch ID.
- **Explainable ML:** per-antibiotic predictions and confidences, overall verdict, and real SHAP risk factors (no fabricated values on failure).
- **Grounded RAG explanations:** hybrid dense (FAISS, 60%) + sparse (BM25, 40%) retrieval with relevance gating, metadata provenance, deterministic citations, and multi-provider LLM failover (Groq, Google AI Studio, OpenRouter).
- **AMR chatbot:** starts from a prediction context, keeps full server-side session history, isolates sessions per user, and supports reopening/deleting past sessions.
- **History restore:** latest prediction batch (including profile and results) can be restored from MySQL after refresh.
- **Health/readiness probes:** `/health` for liveness and `/ready` for database, model, RAG index, and LLM configuration.
- **Responsive React frontend:** React 19 + TypeScript + Vite + Tailwind CSS + Zustand.

---

## Tech stack

| Layer | Technology |
|---|---|
| Frontend | React 19, TypeScript, Vite 8, React Router 7, Zustand, Axios, Tailwind CSS 4, lucide-react |
| Backend | FastAPI, Uvicorn, Pydantic v2, SQLAlchemy 2 |
| ML / Explainability | scikit-learn pipeline with a tree-based multi-label estimator (XGBoost), SHAP `TreeExplainer` |
| RAG | LangChain, FAISS (`faiss-cpu`), BM25 (`rank-bm25`), `sentence-transformers/all-MiniLM-L6-v2` |
| LLM providers | Groq, Google AI Studio (Gemini), OpenRouter (OpenAI-compatible clients) |
| Database | MySQL 8 (`PyMySQL`); SQLite is used by the backend test suite |
| Auth | JWT (`HS256`) + bcrypt |
| Tests | pytest (backend), Vitest + Testing Library (frontend) |

Verified local environment: Python 3.12.7, Node 22.12.0 / npm 10.9.0, MySQL 8.0.44.

---

## Repository layout

```text
.
├── README.md
├── LICENSE
├── docker-compose.yml          # Local MySQL + backend + frontend stack
├── render.yaml                 # Render Blueprint for the backend
├── docs/
│   ├── ARCHITECTURE.md         # Components, data flow, API, model/RAG details
│   ├── DEVELOPMENT.md          # Local setup, configuration, model/index workflows
│   ├── DEPLOYMENT.md           # Render, Vercel, Docker and production checklist
│   └── TESTING.md              # Automated tests and manual verification
├── backend/
│   ├── main.py                 # FastAPI app, lifespan, CORS, /health, /ready
│   ├── Dockerfile
│   ├── .dockerignore
│   ├── .env.example            # Backend environment template (no real secrets)
│   ├── requirements.txt        # Runtime dependencies
│   ├── requirements-dev.txt    # Runtime + pytest
│   ├── pytest.ini
│   ├── core/                   # Config, auth security, model loader, SHAP, species, LLM providers
│   ├── db/                     # SQLAlchemy engine/session + startup table/column init
│   ├── models/                 # User, Prediction, ChatSession, ChatMessage ORM models
│   ├── schemas/                # Pydantic request/response schemas
│   ├── routes/                 # /auth, /predict, /chat routers
│   ├── services/               # RAG retrieval/ingestion, chatbot, SQL stats
│   ├── scripts/build_index.py  # Rebuild the FAISS RAG index with provenance
│   ├── tests/                  # Backend pytest suite
│   └── data/
│       ├── faiss_amr_index/    # Tracked validated FAISS index + metadata
│       └── raw_docs/           # Ignored; local/fetched RAG sources
└── frontend/
    ├── README.md               # Frontend-specific quick reference
    ├── Dockerfile
    ├── vercel.json             # Vercel build + SPA rewrite config
    ├── .env.example            # Frontend environment template
    ├── .env.development        # Local dev API URL (safe to track)
    ├── .env.production         # Production defaults (safe to track)
    └── src/                    # api, components, constants, hooks, pages, store, test, types, utils
```

---

## Quick start (local)

### Prerequisites

- **Python 3.12** (verified with 3.12.7)
- **Node.js >= 20.19** (Vite 8 requirement; `.nvmrc` pins 20.20.2; verified with 22.12.0)
- **MySQL 8** running locally (verified with 8.0.44)
- At least one LLM API key is recommended for RAG explanations and chat (prediction itself works without one).

### 1. Clone and configure the backend

```bash
git clone <your-new-repository-url>
cd SmartAMR-AI-Based-Antibiotic-Resistance-Treatment-Recommendation/backend

python -m venv .venv
# Windows (PowerShell): .venv\Scripts\Activate.ps1
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt
```

Copy `backend/.env.example` to `backend/.env` and fill in the required values:

```ini
FRONTEND_URL=http://localhost:5173,http://127.0.0.1:5173
MYSQL_HOST=localhost
MYSQL_PORT=3306
MYSQL_USER=smartamr
MYSQL_PASSWORD=<your-mysql-password>
MYSQL_DATABASE=smartamr
SECRET_KEY=<generate with: python -c "import secrets; print(secrets.token_hex(32))">
```

Optionally set one or more of `GROQ_API_KEY`, `GOOGLE_API_KEY`, or `OPENROUTER_API_KEY` for LLM-generated explanations and chat. See [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md) for every environment variable and provider option.

Create the database (tables are created automatically on backend startup):

```sql
CREATE DATABASE smartamr CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

### 2. Provision the ML model artifact

`backend/model.pkl` is intentionally **not committed to Git** because it is about 264 MB (above GitHub's 100 MB file limit).

- Put the trained artifact at `backend/model.pkl`, **or**
- Set `MODEL_PATH` to its location, **or**
- Let the backend download it at startup from `MODEL_URL` (defaults to the configured Google Drive URL; `gdown` is used for Google Drive links, `urllib` otherwise).

The loader validates that the artifact exposes `predict()` and `predict_proba()` and produces **15 antibiotic outputs** before serving traffic.

### 3. Start the backend

```bash
# from backend/ with the virtual environment active
uvicorn main:app --host 127.0.0.1 --port 8000
```

Verify:

- API root: http://127.0.0.1:8000/
- Swagger UI: http://127.0.0.1:8000/docs
- Liveness: http://127.0.0.1:8000/health
- Readiness (DB, model, RAG index, LLM config): http://127.0.0.1:8000/ready

### 4. Start the frontend

```bash
# from frontend/
npm install
npm run dev -- --host 127.0.0.1
```

Open http://127.0.0.1:5173 (or http://localhost:5173). `frontend/.env.development` points `VITE_API_URL` to `http://localhost:8000`, and the backend's default CORS configuration allows both common Vite origins.

---

## Knowledge base and RAG index

The validated FAISS index is tracked in `backend/data/faiss_amr_index/` so retrieval works out of the box:

| File | Purpose |
|---|---|
| `index.faiss` | Dense embedding index (~9.5 MB) |
| `index.pkl` | Serialized document store |
| `index_metadata.json` | Provenance/schema metadata (6,483 chunks, `all-MiniLM-L6-v2`) |

Current indexed sources: **CARD** `aro_index.tsv` (6,463 chunks), **WHO** AMR fact sheet (17 chunks), and **EUCAST** clinical breakpoints overview page (3 chunks). Raw source documents are not tracked (`backend/data/raw_docs/` is ignored).

To rebuild the index with provenance:

```bash
cd backend
python scripts/build_index.py --fetch
```

Useful options: `--raw-docs`, `--index-dir`, repeatable `--dataset <file>` (requires `<file>.meta.json` provenance), `--chunk-size 800`, `--chunk-overlap 100`. The builder refuses to create a dummy/empty index. See [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md).

---

## Configuration summary

### Backend (`backend/.env`)

| Variable | Default / notes |
|---|---|
| `FRONTEND_URL` | `http://localhost:5173,http://127.0.0.1:5173` — comma-separated CORS origins |
| `DATABASE_URL` | Optional full SQLAlchemy URL; takes precedence over `MYSQL_*` |
| `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_USER`, `MYSQL_PASSWORD`, `MYSQL_DATABASE` | Used when `DATABASE_URL` is empty. TiDB Cloud uses port `4000`. |
| `MYSQL_SSL_CA` | Optional CA bundle path (`certifi` accepted); TiDB Cloud hosts auto-use `certifi`'s CA for TLS. |
| `SECRET_KEY` | **Required**; long random JWT signing secret |
| `ALGORITHM` | `HS256` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `60` |
| `LLM_PROVIDER_ORDER` | `groq,google,openrouter` |
| `LLM_ENABLED` | `true`; set to `false` to run without LLM requirements |
| `GROQ_API_KEY`, `GOOGLE_API_KEY`, `OPENROUTER_API_KEY` | Optional provider keys (at least one needed for explanations/chat) |
| `HUGGINGFACEHUB_API_TOKEN` | Optional; public embedding model works without it |
| `MODEL_PATH` | Defaults to `backend/model.pkl` |
| `MODEL_URL` | Download source when `MODEL_PATH` is missing |
| `RAG_ENABLED` | `true` |
| `RAG_INDEX_DIR` | Defaults to `backend/data/faiss_amr_index` |
| `EMBEDDING_MODEL` | `sentence-transformers/all-MiniLM-L6-v2` |

### Frontend (`frontend/.env.development` / `.env.production`)

| Variable | Notes |
|---|---|
| `VITE_API_URL` | Dev: `http://localhost:8000`. Production: empty by default for same-origin/proxy, or the full backend HTTPS URL. Embedded at build time. |
| `VITE_API_TIMEOUT` | Default request timeout in ms (`30000`). Prediction and chat requests use `AI_REQUEST_TIMEOUT_MS = 180000` in code because RAG/LLM calls can take longer. |

---

## API overview

Full request/response schemas are available at `/docs` and `/openapi.json`. All `/predict/*` and `/chat/*` endpoints require `Authorization: Bearer <token>`.

| Method | Path | Auth | Purpose |
|---|---|---|---|
| `GET` | `/` | No | Backend status message |
| `GET` | `/health` | No | Liveness (always 200 while process is alive) |
| `GET` | `/ready` | No | Readiness: checks DB, model, RAG index, LLM config (503 if not ready) |
| `POST` | `/auth/signup` | No | Create account (`{ username, password }`) |
| `POST` | `/auth/login` | No | OAuth2 password form login; returns `{ access_token, token_type }` |
| `POST` | `/predict/` | Yes | Single-organism prediction for 15 antibiotics + SHAP + RAG |
| `POST` | `/predict/batch` | Yes | Batch prediction for 1–20 organisms sharing one patient profile |
| `GET` | `/predict/history` | Yes | Recent saved predictions (`limit` 1–100, default 20) |
| `GET` | `/predict/history/latest` | Yes | Latest saved prediction batch for the current user |
| `POST` | `/chat/start` | Yes | Start a chat session from a batch `prediction_context` |
| `POST` | `/chat/message` | Yes | Continue a session by `session_id` (history loaded from DB) |
| `GET` | `/chat/sessions` | Yes | List the current user's chat sessions |
| `GET` | `/chat/sessions/{id}` | Yes | Load a session's full message history |
| `DELETE` | `/chat/sessions/{id}` | Yes | Delete a session and its messages |

Supported species: *Acinetobacter baumannii*, *Citrobacter spp*, *Enterobacteria spp*, *Escherichia coli*, *Klebsiella pneumoniae*, *Morganella morganii*, *Proteus mirabilis*, *Pseudomonas aeruginosa*, *Serratia marcescens* (case-insensitive input, common aliases accepted, canonical lowercase keys returned).

Antibiotic outputs: `AMX/AMP`, `AMC`, `CZ`, `FOX`, `CTX/CRO`, `IPM`, `GEN`, `AN`, `Acide nalidixique`, `ofx`, `CIP`, `C`, `Co-trimoxazole`, `Furanes`, `colistine`.

See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for request/response shapes, data flow, and implementation details.

---

## Testing

From `backend/`:

```bash
pip install -r requirements-dev.txt
python -m pytest -v
```

From `frontend/`:

```bash
npm test
npm run lint
npm run build
```

The backend tests isolate themselves from `backend/.env`, use a temporary SQLite database, and disable live LLM/RAG calls by default. See [`docs/TESTING.md`](docs/TESTING.md) for coverage details and manual smoke checks.

---

## Documentation

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — system design, endpoints, ML/SHAP, RAG, chatbot, database, frontend flow
- [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md) — local setup, environment reference, model provisioning, RAG index rebuilding
- [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) — Docker Compose, Render, Vercel, secrets, and production checklist
- [`docs/TESTING.md`](docs/TESTING.md) — automated tests, isolation, and manual verification
- [`frontend/README.md`](frontend/README.md) — frontend-specific quick reference

---

## Deployment

Deployment configuration is included but not yet automated with CI/CD:

- **Backend:** `backend/Dockerfile` and `render.yaml` (Render Python 3.12.7 web service with persistent disk for `model.pkl`/HF cache; `/health` check; single worker).
- **Frontend:** `frontend/Dockerfile` (multi-stage Node 22 build served on port 5173) and `frontend/vercel.json` (Vite build + SPA rewrites).
- **Local stack:** `docker compose up --build` with MySQL 8, backend, and frontend services.

Secrets (`SECRET_KEY`, MySQL credentials, LLM keys) must be supplied through environment variables or the hosting platform's secret manager, never committed to Git. See [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) before deploying.

---

## License

MIT — see [`LICENSE`](LICENSE).
