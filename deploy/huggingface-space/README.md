---
title: SmartAMR Backend
emoji: 🦠
colorFrom: blue
colorTo: green
sdk: gradio
sdk_version: 6.20.0
app_file: app.py
python_version: "3.12"
pinned: false
license: mit
short_description: SmartAMR FastAPI backend API
preload_from_hub:
  - abhishek-3740/SmartAMR model.pkl
  - sentence-transformers/all-MiniLM-L6-v2
---

# SmartAMR Backend

FastAPI backend for the SmartAMR clinical decision-support app, deployed as a
free Hugging Face Gradio SDK Space from the GitHub repository via
`.github/workflows/deploy-hf-space.yml`.

- API routes (`/auth`, `/predict`, `/chat`, `/health`, `/ready`, `/docs`) are
  served at the Space root URL.
- A minimal Gradio page is mounted at `/gradio`.
- The model artifact and embedding model are preloaded into the Hugging Face
  cache at build time.

Runtime secrets (Space **Settings → Variables and secrets**):

- `SECRET_KEY`
- `MYSQL_HOST`, `MYSQL_PORT` (`4000`), `MYSQL_USER`, `MYSQL_PASSWORD`, `MYSQL_DATABASE`
- `FRONTEND_URL` (deployed frontend origin, for example your Vercel URL)
- `GROQ_API_KEY`, `GOOGLE_API_KEY`, `OPENROUTER_API_KEY`, `HUGGINGFACEHUB_API_TOKEN`

Do not set `MYSQL_SSL_CA` for TiDB Cloud; TLS automatically uses the bundled
`certifi` CA bundle.
