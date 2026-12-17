# main.py
from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from core.config import settings
from core.llm_providers import is_llm_configured
from core.model_loader import is_model_loaded, load_model
from db.database import engine
from db.init_db import init_db
from routes import auth, chat, predict
from services.rag_index import index_status

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.startup_errors = {}

    # Database initialization happens here (not at module import time).
    try:
        init_db()
        logger.info("[STARTUP] Database initialized")
    except Exception as exc:
        logger.exception("[STARTUP] Database initialization failed")
        app.state.startup_errors["database"] = str(exc)

    # Load and validate the ML model. Failure is logged and reflected by /ready.
    try:
        load_model()
    except Exception as exc:
        logger.exception("[STARTUP] ML model failed to load")
        app.state.startup_errors["model"] = str(exc)

    if settings.RAG_ENABLED:
        rag = index_status()
        if rag["available"]:
            logger.info(
                "[STARTUP] RAG index available (%s chunks, %s)",
                rag["chunk_count"],
                rag["embedding_model"],
            )
        else:
            logger.warning("[STARTUP] RAG index unavailable: %s", rag["error"])

    if settings.LLM_ENABLED and not is_llm_configured():
        logger.warning(
            "[STARTUP] No LLM provider configured; chat and guideline-grounded "
            "suggestions will return clear errors until a provider key is set."
        )

    yield


app = FastAPI(title="SmartAMR API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(OperationalError)
async def database_unavailable_handler(request: Request, exc: OperationalError):
    logger.error("[DB] OperationalError on %s %s: %s", request.method, request.url.path, exc)
    return JSONResponse(
        status_code=503,
        content={"detail": "Database unavailable. Please try again later."},
    )


app.include_router(auth.router)
app.include_router(predict.router)
app.include_router(chat.router)


@app.get("/")
def root():
    return {"message": "Backend running 🚀"}


@app.get("/health")
def health_check():
    """
    Liveness endpoint. Independent of DB, ML model, RAG index and LLM keys.
    Always returns 200 while the process is alive.
    """
    return {"status": "ok"}


@app.get("/ready")
def readiness_check():
    """
    Readiness endpoint checking essential dependencies. Returns 503 when a
    required dependency is unavailable so traffic is not routed to an unusable
    instance.
    """
    checks: dict = {}

    # Live database check
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        checks["database"] = {"ok": True, "required": True, "error": None}
    except Exception as exc:
        logger.warning("[READY] Database check failed: %s", exc)
        checks["database"] = {
            "ok": False,
            "required": True,
            "error": "Database connection failed",
        }

    # Model check (loaded during startup)
    model_ok = is_model_loaded()
    checks["model"] = {
        "ok": model_ok,
        "required": True,
        "error": None if model_ok else "ML model is not loaded",
    }

    # RAG index check (metadata validation only; no embedding model load)
    if settings.RAG_ENABLED:
        rag = index_status()
        checks["rag_index"] = {
            "ok": rag["available"],
            "required": True,
            "error": rag["error"],
            "chunk_count": rag.get("chunk_count"),
            "embedding_model": rag.get("embedding_model"),
        }
    else:
        checks["rag_index"] = {
            "ok": True,
            "required": False,
            "disabled": True,
            "error": None,
        }

    # LLM provider configuration check
    if settings.LLM_ENABLED:
        llm_ok = is_llm_configured()
        checks["llm"] = {
            "ok": llm_ok,
            "required": True,
            "error": (
                None
                if llm_ok
                else "No LLM provider configured (set GROQ_API_KEY, GOOGLE_API_KEY, or OPENROUTER_API_KEY)"
            ),
        }
    else:
        checks["llm"] = {
            "ok": True,
            "required": False,
            "disabled": True,
            "error": None,
        }

    ready = all(
        check["ok"] for check in checks.values() if check.get("required", True)
    )
    return JSONResponse(
        status_code=200 if ready else 503,
        content={"status": "ready" if ready else "not_ready", "checks": checks},
    )
