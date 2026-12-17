import os
from pathlib import Path
from typing import Optional
from urllib.parse import quote_plus

from dotenv import load_dotenv
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[1]
ENV_FILE = BASE_DIR / ".env"

# Tests can set SMARTAMR_DISABLE_ENV_FILE=true to avoid loading local secrets.
_DISABLE_ENV_FILE = os.getenv("SMARTAMR_DISABLE_ENV_FILE", "").strip().lower() in {
    "1",
    "true",
    "yes",
}

if not _DISABLE_ENV_FILE:
    load_dotenv(ENV_FILE)

DEFAULT_MODEL_URL = "https://drive.google.com/uc?id=1tLgDcskXXGJb6D02gyOZmIfb3uOHoRi5"


class Settings(BaseSettings):
    # Optional explicit SQLAlchemy URL (takes precedence over MYSQL_* values).
    DATABASE_URL: Optional[str] = None

    # Database (used when DATABASE_URL is not set)
    MYSQL_USER: str = ""
    MYSQL_PASSWORD: str = ""
    MYSQL_HOST: str = "localhost"
    MYSQL_PORT: int = 3306
    MYSQL_DATABASE: str = ""
    MYSQL_SSL_CA: Optional[str] = None

    # JWT Auth
    SECRET_KEY: str
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    # LLM providers (all optional — prediction works without any LLM key)
    OPENROUTER_API_KEY: Optional[str] = None
    GROQ_API_KEY: Optional[str] = None
    GOOGLE_API_KEY: Optional[str] = None
    # Legacy name kept for backward compatibility; GOOGLE_API_KEY takes priority.
    GOOGLE_AI_KEY: Optional[str] = None
    HUGGINGFACEHUB_API_TOKEN: Optional[str] = None

    GROQ_MODEL: str = "openai/gpt-oss-120b"
    # Google's catalog changes frequently; override with GOOGLE_MODEL if needed.
    GOOGLE_MODEL: str = "gemini-3.1-flash-lite"
    OPENROUTER_MODEL: str = "openrouter/free"

    # Comma-separated provider order, e.g. "groq,google,openrouter".
    # When set, only the listed providers are used.
    LLM_PROVIDER_ORDER: Optional[str] = None
    LLM_MAX_RETRIES: int = Field(default=3, ge=1, le=10)
    LLM_RETRY_DELAY: float = Field(default=5.0, ge=0.0)
    LLM_TIMEOUT_SECONDS: float = Field(default=60.0, gt=0)
    LLM_ENABLED: bool = True

    # Frontend/CORS — comma-separated list supported (both common local origins)
    FRONTEND_URL: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Model loading
    MODEL_PATH: Optional[str] = None
    MODEL_URL: Optional[str] = DEFAULT_MODEL_URL

    # RAG settings
    RAG_ENABLED: bool = True
    RAG_INDEX_DIR: Optional[str] = None
    EMBEDDING_MODEL: str = "sentence-transformers/all-MiniLM-L6-v2"

    model_config = SettingsConfigDict(
        env_file=None if _DISABLE_ENV_FILE else str(ENV_FILE),
        extra="ignore",
    )

    @property
    def cors_origins(self) -> list[str]:
        urls = [u.strip().rstrip("/") for u in self.FRONTEND_URL.split(",") if u.strip()]
        return urls or ["http://localhost:5173", "http://127.0.0.1:5173"]

    @property
    def google_api_key(self) -> str:
        return (self.GOOGLE_API_KEY or self.GOOGLE_AI_KEY or "").strip()

    @property
    def database_configured(self) -> bool:
        if self.DATABASE_URL and self.DATABASE_URL.strip():
            return True
        return bool(self.MYSQL_HOST and self.MYSQL_DATABASE)


def build_database_url(config: Settings) -> str:
    if config.DATABASE_URL and config.DATABASE_URL.strip():
        return config.DATABASE_URL.strip()

    user = quote_plus(config.MYSQL_USER or "")
    password = quote_plus(config.MYSQL_PASSWORD or "")
    host = config.MYSQL_HOST or "localhost"
    port = config.MYSQL_PORT
    database = config.MYSQL_DATABASE or ""
    return f"mysql+pymysql://{user}:{password}@{host}:{port}/{database}"


settings = Settings()

DATABASE_URL = build_database_url(settings)
