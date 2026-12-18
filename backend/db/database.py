
import logging
from pathlib import Path
from urllib.parse import urlparse

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

from core.config import BASE_DIR, DATABASE_URL, settings

logger = logging.getLogger(__name__)
_engine_kwargs = {}


def _is_tidb_cloud_host() -> bool:
    parsed = urlparse(DATABASE_URL)
    host = (parsed.hostname or settings.MYSQL_HOST or "").lower()
    return host == "tidbcloud.com" or host.endswith(".tidbcloud.com")


def _resolve_ssl_ca() -> str | None:
    """Return the CA bundle path for MySQL/TiDB TLS connections, if needed."""
    ca = (settings.MYSQL_SSL_CA or "").strip()

    if ca.lower() in {"certifi", "default", "system"}:
        import certifi

        return certifi.where()

    if ca:
        ca_path = Path(ca)
        if not ca_path.is_absolute():
            ca_path = BASE_DIR / ca_path
        if ca_path.exists():
            return str(ca_path)
        # A local developer path (for example a Windows path) may be copied
        # into a hosted environment where it does not exist. On TiDB Cloud,
        # fall back to certifi's trusted CA bundle rather than crashing boot.
        if _is_tidb_cloud_host():
            logger.warning(
                "[DB] MYSQL_SSL_CA '%s' not found at %s; using certifi CA bundle for TiDB Cloud",
                ca,
                ca_path,
            )
            import certifi

            return certifi.where()
        raise RuntimeError(f"MYSQL_SSL_CA file not found: {ca_path}")

    # TiDB Cloud serverless requires TLS. certifi ships in requirements.txt
    # and its bundle includes the ISRG Root X1 CA used by TiDB Cloud, so no
    # machine-specific certificate file is needed in production.
    if _is_tidb_cloud_host():
        import certifi

        return certifi.where()
    return None


if DATABASE_URL.startswith("sqlite"):
    _engine_kwargs["connect_args"] = {"check_same_thread": False}
else:
    _engine_kwargs["pool_pre_ping"] = True
    _engine_kwargs["pool_recycle"] = 280

    _ssl_ca = _resolve_ssl_ca()
    if _ssl_ca:
        _engine_kwargs["connect_args"] = {
            "ssl": {
                "ca": _ssl_ca,
                "check_hostname": True,
            }
        }

engine = create_engine(DATABASE_URL, **_engine_kwargs)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)

Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
