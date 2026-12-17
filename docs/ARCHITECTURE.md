# Architecture

SmartAMR is a three-tier application:

```text
Browser (React 19 SPA, Vite)
        │  HTTPS / JSON + JWT Bearer
        ▼
FastAPI backend (Python 3.12, single Uvicorn worker)
        ├── ML pipeline (joblib model.pkl) + SHAP TreeExplainer
        ├── RAG: FAISS dense (60%) + BM25 sparse (40%) → relevance gate → LLM
        ├── Chatbot: prediction-context system prompt + DB-backed session history → LLM
        ├── LLM failover: Groq → Google AI Studio → OpenRouter
        └── SQLAlchemy ORM
                ▼
        MySQL 8 (tests use temporary SQLite)
```

## Components

### Frontend (`frontend/`)

- **Stack:** React 19, TypeScript, Vite 8, React Router 7, Zustand, Axios, Tailwind CSS 4.
- **Routes:**
  - Public: `/` (home), `/login`, `/signup`, `*` (404 page)
  - Protected (`ProtectedRoute`): `/predict`, `/results`, `/chat`
- **Auth state:** Zustand store persisted to storage. The Axios interceptor attaches `Authorization: Bearer <token>`; a `401` response clears the session and redirects to `/login`.
- **Prediction flow:** patient profile form (7 fields) + multi-select species → `POST /predict/batch`. Batch results and profile are kept in the prediction store and persisted to MySQL via the backend.
- **Results page:** per-organism verdict/confidence, 15-antibiotic panel, SHAP factors, LLM explanation, suggested antibiotics, and source citations. On refresh, it restores the latest batch from `GET /predict/history/latest`.
- **Chat page:** starts a session from the batch `prediction_context` (`POST /chat/start`), sends follow-ups (`POST /chat/message`), lists/reopens/deletes past sessions.
- **API client:** default timeout from `VITE_API_TIMEOUT` (30 s). Prediction and chat start/message calls explicitly use `AI_REQUEST_TIMEOUT_MS = 180000` (3 minutes) because embedding + LLM work can exceed 30 s.
- **Environment:** `VITE_API_URL` is embedded at build time (`.env.development` → `http://localhost:8000`; `.env.production` → empty for same-origin/proxy or full backend URL).

### Backend (`backend/`)

- **Framework:** FastAPI with lifespan startup (`main.py`).
- **Startup sequence:**
  1. `init_db()` creates missing tables and adds any missing columns idempotently.
  2. `load_model()` loads and validates the ML pipeline (downloading from `MODEL_URL` if missing).
  3. If `RAG_ENABLED`, validates index metadata and logs availability.
  4. If `LLM_ENABLED` and no provider key is configured, logs a warning.
  - Failures are captured and reported by `/ready`; the process still starts so `/health` works for orchestration.
- **CORS:** `FRONTEND_URL` is a comma-separated list of allowed origins (default: `http://localhost:5173,http://127.0.0.1:5173`).
- **Global error handling:** SQLAlchemy `OperationalError` returns HTTP 503 with a generic database-unavailable message; route-level persistence/LLM failures also return clear 503/400/404 errors.

### ML prediction and explainability

- **Model artifact:** `backend/model.pkl` (not tracked in Git; ~264 MB). The loader requires an estimator with `predict()` and `predict_proba()` and dry-run validates that it outputs **15** antibiotic labels.
- **Input features (8 columns):** `Diabetes`, `Hypertension`, `Hospital_before` (0/1), `Infection_Freq` (0–50), `Age` (0–120), `Gender` (0/1), `Month` (1–12), `Souches` (canonical lowercase species). A fitted scikit-learn pipeline handles one-hot encoding internally.
- **Supported species (9):** `acinetobacter baumannii`, `citrobacter spp`, `enterobacteria spp`, `escherichia coli`, `klebsiella pneumoniae`, `morganella morganii`, `proteus mirabilis`, `pseudomonas aeruginosa`, `serratia marcescens`. Input is normalized case-insensitively; common aliases (for example `E. coli`) are accepted; unknown species are rejected with 422.
- **Outputs:** for each of the 15 antibiotics, `Resistant` if predicted class is 1 else `Susceptible`, with confidence = predicted-class probability rounded to 4 decimals.
  - Overall `prediction` is `Resistant` when resistant antibiotics ≥ susceptible antibiotics (i.e. ≥ 8 of 15), otherwise `Susceptible`.
  - Overall `confidence` is the mean of the 15 per-antibiotic confidences.
- **SHAP:** `core/explainability.py` transforms the input through the pipeline and runs `shap.TreeExplainer` on the final estimator, returning the top 3 absolute mean contributions. If SHAP fails, it logs the error and returns `{}` rather than inventing values.
- **Antibiotic output order:** `AMX/AMP`, `AMC`, `CZ`, `FOX`, `CTX/CRO`, `IPM`, `GEN`, `AN`, `Acide nalidixique`, `ofx`, `CIP`, `C`, `Co-trimoxazole`, `Furanes`, `colistine`.

### RAG pipeline (`services/langchain_rag.py`, `services/rag_index.py`, `services/rag_ingest.py`)

- **Knowledge index:** tracked in `backend/data/faiss_amr_index/` (`index.faiss`, `index.pkl`, `index_metadata.json`).
  - Current metadata: schema version 1, 6,483 chunks, document count 3, embedding model `sentence-transformers/all-MiniLM-L6-v2`, normalized embeddings, chunk size 800 / overlap 100.
  - Sources: CARD `aro_index.tsv` (6,463 chunks), WHO AMR fact sheet (17 chunks), EUCAST clinical breakpoints overview page (3 chunks). Each source retains provenance metadata (title, publisher, URL, version/retrieval date, license note).
- **Index validation:** before use, files must exist and be non-empty and metadata must have the supported schema version, a valid `chunk_count`, an `embedding_model`, and source provenance. Configured `EMBEDDING_MODEL` must match the index metadata.
- **Hybrid retrieval:**
  - Dense FAISS search with cosine-like normalized embeddings, top `K_DENSE = 6`.
  - Sparse BM25 search (`BM25Retriever`), top `K_BM25 = 6`.
  - Fused reciprocal-rank scoring weighted 60% dense / 40% BM25 (`RRF k = 60`), with metadata filtering and a minimum relevance gate (`RAG_MIN_RELEVANCE`, default `0.15`).
  - If no sufficiently relevant chunks are found, the pipeline refuses to fabricate context.
- **Generation:** retrieved blocks are formatted with deterministic citations and passed with the species, predicted resistance pattern, top SHAP features, and local historical prediction stats to an LLM using a Pydantic-structured output (`explanation`, `suggestions`). Responses include `sources` citations. On failure, prediction still returns with a clear fallback explanation and no suggestions.
- **Local stats:** `services/sql_stats.py` summarizes existing `predictions` rows for the species (MySQL JSON functions, or `json_extract` under SQLite tests) and includes the summary in the RAG prompt.
- **Index builder:** `scripts/build_index.py` reads `backend/data/raw_docs/` (PDF/HTML/TXT/MD/CARD TSV with sidecar/manifest provenance), optional validated datasets (`--dataset path` + `path.meta.json` sidecar), or fetches public WHO/EUCAST pages and the CARD release (`--fetch`). It refuses to build an empty/dummy index and writes metadata atomically with index files.

### LLM provider failover (`core/llm_providers.py`)

- **Order:** `LLM_PROVIDER_ORDER` (default `groq,google,openrouter`); providers without an API key are skipped.
- **Defaults:**
  - Groq: `openai/gpt-oss-120b` (`GROQ_API_KEY`)
  - Google AI Studio: `gemini-3.1-flash-lite` (`GOOGLE_API_KEY`, legacy `GOOGLE_AI_KEY`)
  - OpenRouter: `openrouter/free` (`OPENROUTER_API_KEY`)
- **Retries/failover:** rate-limit errors retry up to `LLM_MAX_RETRIES` (default 3, allowed 1–10) with `LLM_RETRY_DELAY` (default 5 s); other errors fail over immediately to the next configured provider. Per-call timeout is `LLM_TIMEOUT_SECONDS` (default 60 s). If all configured providers fail, callers return a clear error/fallback.
- **Secret hygiene:** configured API keys are redacted from logged provider errors.

### Chatbot (`services/chatbot.py`, `routes/chat.py`)

- Starting a session requires a non-empty `prediction_context.results` object from a batch prediction. The backend generates an LLM opening summary and a deterministic session title (organism names + month), then persists the session and opening assistant message.
- Follow-up messages require a `session_id` owned by the current user; conversation history is loaded from the database (not trusted from the client) and combined with the stored prediction context in the system prompt.
- Sessions and messages are scoped by `user_id`; deleting a session removes its messages too.
- If the LLM call fails, the API returns 503 and does not persist partial messages.

### Database schema (SQLAlchemy)

| Table | Key columns |
|---|---|
| `users` | `id`, unique `username`, `hashed_password` |
| `predictions` | `id`, `user_id`, `batch_id`, `input_data` JSON, `prediction`, `confidence`, `created_at`, `top_features` JSON, `llm_explanation` TEXT, `suggested_antibiotics` JSON, `antibiotic_predictions` JSON, `antibiotic_confidences` JSON, `sources` JSON |
| `chat_sessions` | `id`, `user_id`, optional `prediction_id`, `title`, `prediction_context` JSON, `created_at` |
| `chat_messages` | `id`, `session_id`, `role` (`user`/`assistant`), `content`, `created_at` |

`init_db()` uses `Base.metadata.create_all()` plus idempotent `ALTER TABLE ... ADD COLUMN` checks for columns added after initial deployment. There is no Alembic migration setup.

---

## API reference

Full OpenAPI documentation is served at `/docs` and `/openapi.json`.

### Health

| Method | Path | Auth | Response |
|---|---|---|---|
| `GET` | `/` | No | `{"message": "Backend running 🚀"}` |
| `GET` | `/health` | No | `200 {"status": "ok"}` — liveness only, independent of dependencies |
| `GET` | `/ready` | No | `200 {"status": "ready", "checks": {...}}` when all required checks pass; `503 {"status": "not_ready", "checks": {...}}` otherwise |

`/ready` checks:

- `database`: live `SELECT 1` (required)
- `model`: ML model loaded (required)
- `rag_index`: metadata/index validation; reports `chunk_count` and `embedding_model`; required when `RAG_ENABLED=true`, otherwise marked disabled/not required
- `llm`: at least one configured provider key; required when `LLM_ENABLED=true`, otherwise marked disabled/not required

### Auth

| Method | Path | Auth | Request | Response |
|---|---|---|---|---|
| `POST` | `/auth/signup` | No | JSON `{ "username": "...", "password": "..." }` | `200 { "message": "User created successfully" }` |
| `POST` | `/auth/login` | No | `application/x-www-form-urlencoded` `username`, `password` (OAuth2 password flow) | `200 { "access_token": "...", "token_type": "bearer" }` |

Validation: username 3–100 characters (trimmed), password at least 6 characters and at most 72 UTF-8 bytes. Duplicate username returns 400; invalid credentials return 401. JWT payload contains `sub` (username) and expiry based on `ACCESS_TOKEN_EXPIRE_MINUTES`.

### Predictions (Bearer token required)

**`POST /predict/`** — single organism

```json
{
  "diabetes": 0,
  "hypertension": 1,
  "hospital_before": 0,
  "infection_freq": 1,
  "age": 45,
  "gender": 1,
  "month": 6,
  "souches": "escherichia coli"
}
```

Response (`PredictionResponse`):

```json
{
  "prediction": "Resistant",
  "confidence": 0.84,
  "explanation": "Grounded clinical explanation...",
  "top_features": { "num__Age": 0.21, "...": 0.0 },
  "suggestions": ["..."],
  "antibiotic_predictions": { "AMX/AMP": "Resistant", "IPM": "Susceptible" },
  "antibiotic_confidences": { "AMX/AMP": 0.91, "IPM": 0.88 },
  "sources": ["CARD — ... — ... (url)"]
}
```

The prediction row is persisted for the authenticated user.

**`POST /predict/batch`** — same patient profile, 1–20 organisms

```json
{
  "diabetes": 0,
  "hypertension": 1,
  "hospital_before": 0,
  "infection_freq": 1,
  "age": 45,
  "gender": 1,
  "month": 6,
  "souches_list": ["escherichia coli", "klebsiella pneumoniae"]
}
```

Response: `{ "batch_id": "<hex>", "results": { "<canonical species>": PredictionResponse } }`. All rows are saved with the same `batch_id`.

**`GET /predict/history?limit=20`** — list of saved rows (`limit` 1–100), newest first, each containing `id`, `batch_id`, `created_at`, `input_data`, and the prediction fields.

**`GET /predict/history/latest`** — latest row's batch (all rows sharing its `batch_id`, or just the single row), returning `{ "batch_id", "profile", "created_at", "results": { "<species>": PredictionResponse } }`; 404 if no usable history exists.

### Chat (Bearer token required)

| Method | Path | Request | Response |
|---|---|---|---|
| `POST` | `/chat/start` | `{ "prediction_context": { "results": { ... } } }` | `{ "reply": "...", "history": [{ "role": "assistant", "content": "..." }], "session_id": 1 }` |
| `POST` | `/chat/message` | `{ "session_id": 1, "message": "..." }` | `{ "reply": "...", "history": [...], "session_id": 1 }` |
| `GET` | `/chat/sessions` | — | `{ "sessions": [{ "id", "title", "created_at" }] }` |
| `GET` | `/chat/sessions/{id}` | — | `{ "reply": "<last assistant reply>", "history": [...], "session_id": id }` |
| `DELETE` | `/chat/sessions/{id}` | — | `{ "message": "Session <id> deleted successfully." }` |

Chat `message` max length is 4,000 characters; each stored message content max is 10,000 characters. `ChatRequest` also accepts optional `history` for compatibility, but follow-ups load authoritative history from the database. Starting without a non-empty `prediction_context.results` returns 400; missing sessions or sessions owned by another user return 404.

---

## Security and clinical-safety notes

- Passwords are bcrypt-hashed; JWT signing uses `SECRET_KEY` from environment (never committed).
- All per-user resources (predictions, chat sessions/messages) are filtered by the authenticated user.
- LLM API keys and database passwords are read from environment variables or the hosting platform's secret manager; `.env` files are gitignored and backend logs redact configured LLM keys from provider errors.
- RAG never creates a synthetic/dummy index and deterministic citations are returned alongside generated text; low-relevance retrieval is rejected.
- The app is decision support only. It does not diagnose patients, and its output must be confirmed by a clinician and laboratory testing.
