# services/sql_stats.py
import logging

from sqlalchemy import text
from sqlalchemy.orm import Session

from db.database import SessionLocal

logger = logging.getLogger(__name__)


def get_historical_stats(souches: str, db: Session | None = None) -> str:
    """
    Return a short summary of historical prediction outcomes for a species.

    Supports MySQL (JSON_EXTRACT) and SQLite (json_extract, used by tests) so
    local verification does not silently degrade to "unavailable".
    """
    own_session = db is None
    session = db or SessionLocal()
    try:
        dialect = session.get_bind().dialect.name
        if dialect == "sqlite":
            species_expr = "LOWER(json_extract(input_data, '$.Souches'))"
        else:
            species_expr = "LOWER(JSON_UNQUOTE(JSON_EXTRACT(input_data, '$.Souches')))"

        result = session.execute(
            text(
                f"""
                SELECT
                    COUNT(*) AS total,
                    SUM(CASE WHEN prediction = 'Resistant' THEN 1 ELSE 0 END) AS resistant,
                    SUM(CASE WHEN prediction = 'Susceptible' THEN 1 ELSE 0 END) AS susceptible
                FROM predictions
                WHERE {species_expr} = LOWER(:souches)
                """
            ),
            {"souches": souches},
        ).fetchone()

        total = result.total or 0
        resistant = result.resistant or 0
        susceptible = result.susceptible or 0

        if total == 0:
            return (
                f"No historical cases for '{souches}' found in the local database yet. "
                f"Rely on retrieved guidelines only."
            )

        res_pct = round(resistant / total * 100, 1)
        sus_pct = round(susceptible / total * 100, 1)

        return (
            f"Local database ({total} recorded cases of {souches}): "
            f"{res_pct}% predicted Resistant, "
            f"{sus_pct}% predicted Susceptible."
        )

    except Exception:
        logger.exception("[SQL STATS] Failed to query historical statistics")
        return "Local statistics temporarily unavailable."
    finally:
        if own_session:
            session.close()
