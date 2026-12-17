# db/init_db.py
import logging
from sqlalchemy import inspect, text

from db.database import engine, Base
from models.user import User
from models.prediction import Prediction
from models.chat_history import ChatSession, ChatMessage

logger = logging.getLogger(__name__)


def _add_column_if_missing(connection, table: str, column: str, col_type: str):
    """
    Safely adds a column to an existing table only if it doesn't already exist.
    This handles the case where create_all() was run before new columns were added
    to the model — SQLAlchemy's create_all() never ALTERs existing tables.
    """
    inspector = inspect(connection)
    existing_cols = [c["name"] for c in inspector.get_columns(table)]
    if column not in existing_cols:
        logger.info("[init_db] Adding missing column '%s' to '%s'...", column, table)
        connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {col_type}"))
        logger.info("[init_db] Column '%s' added successfully.", column)
    else:
        logger.debug(
            "[init_db] Column '%s' already exists in '%s' — skipping.", column, table
        )


def init_db():
    # 1. Create any tables that don't exist yet (no-op for existing tables)
    Base.metadata.create_all(bind=engine)

    # 2. Safe column migrations — runs ALTER TABLE only for columns that are
    #    missing from already-existing tables (e.g. after a model update).
    #    This is idempotent: safe to run on every startup.
    with engine.begin() as conn:
        _add_column_if_missing(conn, "predictions", "top_features",          "JSON")
        _add_column_if_missing(conn, "predictions", "llm_explanation",       "TEXT")
        _add_column_if_missing(conn, "predictions", "suggested_antibiotics", "JSON")
        _add_column_if_missing(conn, "predictions", "batch_id",              "VARCHAR(64)")
        _add_column_if_missing(conn, "predictions", "antibiotic_predictions", "JSON")
        _add_column_if_missing(conn, "predictions", "antibiotic_confidences", "JSON")
        _add_column_if_missing(conn, "predictions", "sources",               "JSON")
        _add_column_if_missing(conn, "chat_sessions", "title",               "VARCHAR(200)")
        _add_column_if_missing(conn, "chat_sessions", "prediction_context",  "JSON")
