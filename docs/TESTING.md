# Testing Guide

## Automated tests

### Backend (pytest)

From `backend/`:

```bash
pip install -r requirements-dev.txt
python -m pytest -v
```

- Pytest configuration lives in `backend/pytest.ini` (`testpaths = tests`, `-ra`).
- `tests/conftest.py` configures the environment **before** importing backend modules:
  - sets `SMARTAMR_DISABLE_ENV_FILE=true` so `backend/.env` and its real secrets are never loaded;
  - uses a fresh temporary SQLite database per test (`DATABASE_URL=sqlite:///...`);
  - sets `LLM_ENABLED=false` and `RAG_ENABLED=false`, removes ambient LLM/Hugging Face key env vars, and points `RAG_INDEX_DIR` at a missing directory;
  - sets `MODEL_PATH` to `backend/model.pkl` and `MODEL_URL=""`.
- Tests using the real model artifact are skipped when `backend/model.pkl` is absent; when present they validate the real pipeline (15 antibiotic outputs for all 9 species, species encoding, finite SHAP values).
- Test cases use FastAPI `TestClient` with unique users and temporary SQLite; they do not touch local MySQL data.

Coverage areas:

| File | Focus |
|---|---|
| `test_auth.py` | Signup/login validation, duplicate users, JWT protection |
| `test_species_and_schemas.py` | Species normalization/aliases/rejections, request schema bounds |
| `test_ml_model.py` | Model loader validation/errors, real artifact loading, 9 species × 15 outputs, SHAP |
| `test_predict_and_history.py` | Single/batch prediction, persistence, history/latest batching and isolation |
| `test_chat_api.py` | Session start/message/history/list/delete, context isolation, error paths |
| `test_health_and_stats.py` | `/health`, `/ready` checks, SQL historical stats (MySQL/SQLite JSON) |
| `test_rag.py` | Provenance sidecars/manifests, ingestion, splitting, dataset validation, hybrid retrieval with fake embeddings, citation/relevance gating, index metadata validation, committed index check |
| `test_llm_providers.py` | Provider order, key handling, retry/failover, secret redaction, error reporting |

Latest verified run on the working tree: **231 passed in 109.91 s**.

### Frontend (Vitest + ESLint + build)

From `frontend/`:

```bash
npm test          # Vitest run
npm run lint      # ESLint flat config
npm run type-check
npm run build     # tsc -b && vite build
```

- Vitest uses `jsdom` with `src/test/setup.ts`.
- Test files: `src/api/client.test.ts`, `src/utils/batch.test.ts`, `src/store/stores.test.ts`, `src/pages/PredictPage.test.tsx`, `src/pages/ResultsPage.test.tsx`, `src/pages/SignupPage.test.tsx`.
- Focus: API client timeout/error normalization (including 180 s AI timeout), batch result helpers, auth/prediction/chat stores, form validation and protected flows with mocked API requests.

Latest verified local run:

- `npm test`: **6 files passed, 24 tests passed** (38.30 s)
- `npm run lint`: clean (exit 0)
- `npm run build`: successful Vite production build (exit 0)

## Manual verification checklist

Run both servers locally (`uvicorn` on `127.0.0.1:8000`, `npm run dev` on `127.0.0.1:5173`) and confirm:

### Backend health and config

- [ ] `GET /health` → 200 `{"status":"ok"}`
- [ ] `GET /ready` → 200 `status: ready` with `database`, `model`, `rag_index`, `llm` checks all ok
- [ ] `GET /docs` and `GET /openapi.json` → 200
- [ ] CORS preflight from the frontend origin succeeds
- [ ] No secrets appear in backend/frontend logs; no startup tracebacks

### Auth and guards

- [ ] Signup validation errors, successful signup/login, refresh keeps session, logout clears token
- [ ] Protected routes redirect to `/login` when signed out
- [ ] Wrong password and duplicate username show clear errors

### Prediction and results

- [ ] Predict form validates required fields and age/infection-frequency bounds
- [ ] Batch prediction for multiple organisms succeeds (may take several seconds for the first call due to model/embedding loading and LLM calls)
- [ ] Results show overall verdict, confidence, all 15 antibiotic rows, SHAP factors, LLM explanation, suggestions, and sources
- [ ] Second prediction replaces results rather than merging organisms
- [ ] Refreshing `/results` restores the latest saved batch from `GET /predict/history/latest`
- [ ] Empty history shows a graceful "no results" state

### Chat and failures

- [ ] Starting chat from results returns an opening summary and persists a session
- [ ] Multiple follow-ups persist and reload after refresh; deleting a session keeps it deleted
- [ ] A new session uses only its own prediction context (no cross-session leakage)
- [ ] Simulated LLM failure (e.g. 503 on `/chat/message`) shows an error, restores input, and does not add partial message bubbles

### Responsive UI

- [ ] Pages: `/`, `/signup`, `/login`, `/predict`, `/results`, `/chat`, and an unknown route (404) render without console errors/page exceptions
- [ ] No horizontal overflow at desktop and mobile widths (tested locally at 1440×900, 1366×768, 768×1024, 390×844)
- [ ] Public/authenticated mobile navigation works; chat session delete is reachable on touch screens

### Data cleanup after manual/browser tests

- [ ] Remove any temporary test accounts/predictions/chat sessions you created
- [ ] Confirm no orphaned predictions or chat rows remain
- [ ] Preserve any real local account data

The local verification performed during development deleted its temporary test account and verified zero orphan rows; it did not alter existing real user data.

## Notes

- The backend suite is deterministic/offline by default (no live LLM calls). Live provider behavior is exercised manually or by provider tests that mock failures.
- Browser-level checks were performed locally with headless Chrome/CDP; there is no committed end-to-end browser test suite yet. CI automation can be added after the repository is pushed.
- Running tests must not require `backend/.env` or real API keys.
