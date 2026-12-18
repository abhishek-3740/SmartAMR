---
title: SmartAMR Backend
emoji: 🦠
colorFrom: blue
colorTo: green
sdk: docker
app_port: 7860
pinned: false
license: mit
short_description: SmartAMR FastAPI backend API
---

# SmartAMR Backend

FastAPI backend for the SmartAMR clinical decision-support app, deployed from
the GitHub repository via `.github/workflows/deploy-hf-space.yml`.

Runtime secrets (Space **Settings → Variables and secrets**):

- `SECRET_KEY`
- `MYSQL_HOST`, `MYSQL_PORT` (`4000`), `MYSQL_USER`, `MYSQL_PASSWORD`, `MYSQL_DATABASE`
- `FRONTEND_URL` (deployed frontend origin, for example your Vercel URL)
- `GROQ_API_KEY`, `GOOGLE_API_KEY`, `OPENROUTER_API_KEY`, `HUGGINGFACEHUB_API_TOKEN`

Do not set `MYSQL_SSL_CA` for TiDB Cloud; TLS automatically uses the bundled
`certifi` CA bundle. The model and embedding model are baked into the image.
