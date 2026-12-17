# SmartAMR — Frontend

React + TypeScript single-page app for the SmartAMR antimicrobial-resistance prediction platform. It talks to the FastAPI backend in [`../backend`](../backend).

For full project setup, architecture, deployment, and testing details, see the [root README](../README.md) and [`../docs/`](../docs).

## Tech stack

| Concern | Choice |
|---|---|
| Framework | React 19 + TypeScript |
| Build tool | Vite 8 |
| Routing | React Router 7 |
| State | Zustand (`persist` for auth) |
| HTTP | Axios (typed wrapper) |
| Styling | Tailwind CSS 4 |
| Icons | lucide-react |
| Tests | Vitest + Testing Library (jsdom) |

## Requirements

- **Node.js >= 20.19** (Vite 8 requirement; `engines` and `.nvmrc` enforce/pin it). Verified locally with Node 22.12.0 / npm 10.9.0.

## Getting started

```bash
npm install
npm run dev -- --host 127.0.0.1   # http://127.0.0.1:5173
```

The backend must be running at the API URL configured in `.env.development`:

```ini
VITE_API_URL=http://localhost:8000
VITE_API_TIMEOUT=30000
```

## Environment variables

| Variable | Notes |
|---|---|
| `VITE_API_URL` | Backend base URL. `.env.development` uses `http://localhost:8000`; `.env.production` leaves it empty for same-origin/proxy or set the full backend HTTPS URL. Embedded at build time. |
| `VITE_API_TIMEOUT` | Default Axios timeout in ms (`30000`). Prediction and chat start/message calls override this with `AI_REQUEST_TIMEOUT_MS = 180000` because RAG/LLM work can exceed 30 s. |

`.env.development`, `.env.production`, and `.env.example` contain no secrets and are tracked. Put local overrides in `.env.local` (ignored).

## Scripts

| Script | Purpose |
|---|---|
| `npm run dev` | Vite dev server with HMR |
| `npm run build` | Type-check (`tsc -b`) + production build |
| `npm run build:prod` | Production-mode build (used by Docker) |
| `npm run preview` | Preview `dist/` |
| `npm run lint` | ESLint |
| `npm run lint:fix` | ESLint auto-fix |
| `npm run format` | Prettier |
| `npm run type-check` | `tsc --noEmit` |
| `npm test` | Vitest run |
| `npm run test:watch` | Vitest watch mode |

## Routes and application flow

| Route | Access | Page |
|---|---|---|
| `/` | Public | Home |
| `/login` | Public | Login |
| `/signup` | Public | Signup |
| `/predict` | Protected | Patient profile + organism selection |
| `/results` | Protected | Per-organism results, antibiotic panel, SHAP, explanation, sources |
| `/chat` | Protected | Prediction-grounded AMR co-pilot with session history |
| `*` | Public | 404 Not Found |

1. **Auth:** `POST /auth/signup` then OAuth2 password form `POST /auth/login`; the JWT is stored in the persisted auth store and sent as `Authorization: Bearer ...` by the Axios interceptor. A `401` clears the session and redirects to `/login`.
2. **Predict:** collects the model's 7 patient fields (diabetes, hypertension, prior hospitalization, prior-infection count, age, gender, sample month) plus one or more bacterial species, then calls `POST /predict/batch`.
3. **Results:** renders each organism's verdict, confidence, 15-antibiotic susceptibility panel, SHAP risk factors, LLM explanation, suggestions, and source citations. On refresh, the latest batch is restored via `GET /predict/history/latest`.
4. **Chat:** starts from the batch result (`POST /chat/start` with `prediction_context`), sends follow-ups to `POST /chat/message`, and lists/reopens/deletes past sessions.

The backend Pydantic schemas in `backend/schemas/*.py` are the source of truth; frontend types in [`src/types/index.ts`](src/types/index.ts) mirror them. Species and antibiotic names must stay aligned with `backend/core/species.py` and `backend/routes/predict.py`.

## Project structure

```text
src/
├── api/         Typed Axios client + auth/predictions/chat modules
├── components/  Layout, Navbar, ProtectedRoute, common UI primitives
├── constants/   Species, antibiotic labels, options, disclaimer
├── hooks/       useAuth, usePrediction, useChat
├── pages/       Home, Login, Signup, Predict, Results, Chat, NotFound
├── store/       Zustand stores (auth persisted, prediction, chat)
├── test/        Vitest setup
├── types/       Backend-mirrored TypeScript interfaces
└── utils/       Token storage, error normalization, formatting, batch helpers
```

## Testing

```bash
npm test
npm run lint
npm run build
```

See [`../docs/TESTING.md`](../docs/TESTING.md) for coverage and manual checks, and [`../docs/DEPLOYMENT.md`](../docs/DEPLOYMENT.md) for Vercel/Docker deployment.
