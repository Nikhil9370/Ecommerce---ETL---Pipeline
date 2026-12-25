"""Load layer: MySQL 8.0 star schema setup and idempotent upsert loads."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
from sqlalchemy import Engine, create_engine, text

from src.config import Settings
from src.transform import TransformedBatch


def create_mysql_engine(settings: Settings, include_database: bool = True) -> Engine:
    return create_engine(
        settings.mysql_url(include_database=include_database),
        pool_pre_ping=True,
        future=True,
    )


def build_upsert_sql(table_name: str, columns: list[str], key_columns: list[str]) -> str:
    """Generate MySQL INSERT ... ON DUPLICATE KEY UPDATE statement for idempotent loads."""
    col_list = ", ".join(columns)
    val_list = ", ".join(f":{col}" for col in columns)
    update_cols = [col for col in columns if col not in key_columns]
    if update_cols:
        update_clause = ", ".join(f"{col} = VALUES({col})" for col in update_cols)
    else:
        update_clause = f"{key_columns[0]} = VALUES({key_columns[0]})"
    return (
        f"INSERT INTO {table_name} ({col_list}) "
        f"VALUES ({val_list}) "
        f"ON DUPLICATE KEY UPDATE {update_clause}"
    )


def _df_to_records(df: pd.DataFrame) -> list[dict[str, Any]]:
    cleaned = df.astype(object).where(pd.notna(df), None)
    return cleaned.to_dict(orient="records")


def initialize_database(settings: Settings, logger: logging.Logger) -> None:
    """Create database and star schema tables from sql/01_schema.sql."""
    schema_path: Path = settings.schema_sql_path
    if not schema_path.exists():
        raise FileNotFoundError(f"Schema SQL file not found: {schema_path}")

    raw_sql = schema_path.read_text(encoding="utf-8")
    statements = [stmt.strip() for stmt in raw_sql.split(";") if stmt.strip()]

    server_engine = create_mysql_engine(settings, include_database=False)
    try:
        with server_engine.begin() as conn:
            for stmt in statements:
                # Skip comment-only blocks
                lines = [ln for ln in stmt.splitlines() if not ln.strip().startswith("--")]
                if not "\n".join(lines).strip():
                    continue
                conn.execute(text(stmt))
        logger.info("Database schema initialized from %s", schema_path.name)
    finally:
        server_engine.dispose()


def _upsert_dataframe(
    conn: Any,
    table_name: str,
    df: pd.DataFrame,
    key_columns: list[str],
) -> int:
    if df.empty:
        return 0
    columns = list(df.columns)
    stmt = text(build_upsert_sql(table_name, columns, key_columns))
    records = _df_to_records(df)
    conn.execute(stmt, records)
    return len(records)


def load_batch(
    batch: TransformedBatch,
    settings: Settings,
    run_id: str,
    source_mode: str,
    rows_extracted: int,
    started_at: datetime,
    logger: logging.Logger,
) -> int:
    """Load dimensions, facts, rejected records, and run metadata atomically."""
    engine = create_mysql_engine(settings, include_database=True)
    total_loaded = 0
    try:
        with engine.begin() as conn:
            total_loaded += _upsert_dataframe(conn, "dim_date", batch.dim_date, ["date_key"])
            total_loaded += _upsert_dataframe(
                conn, "dim_product", batch.dim_product, ["product_id"]
            )
            total_loaded += _upsert_dataframe(
                conn, "dim_customer", batch.dim_customer, ["customer_id"]
            )
            total_loaded += _upsert_dataframe(
                conn, "fact_sales", batch.fact_sales, ["order_id", "product_id"]
            )

            if batch.rejected_records:
                reject_sql = text(
                    "INSERT INTO rejected_records "
                    "(run_id, entity_name, record_key, reason, raw_payload) "
                    "VALUES (:run_id, :entity_name, :record_key, :reason, :raw_payload)"
                )
                conn.execute(reject_sql, batch.rejected_records)

            log_sql = text(
                "INSERT INTO etl_run_log "
                "(run_id, source_mode, status, rows_extracted, rows_loaded, rows_rejected, "
                "started_at, finished_at, error_message) "
                "VALUES (:run_id, :source_mode, :status, :rows_extracted, :rows_loaded, "
                ":rows_rejected, :started_at, :finished_at, :error_message)"
            )
            conn.execute(
                log_sql,
                {
                    "run_id": run_id,
                    "source_mode": source_mode,
                    "status": "SUCCESS",
                    "rows_extracted": rows_extracted,
                    "rows_loaded": total_loaded,
                    "rows_rejected": len(batch.rejected_records),
                    "started_at": started_at.replace(tzinfo=None),
                    "finished_at": datetime.now(timezone.utc).replace(tzinfo=None),
                    "error_message": None,
                },
            )

        logger.info(
            "Load complete | run_id=%s, upserted=%d, rejected_logged=%d",
            run_id,
            total_loaded,
            len(batch.rejected_records),
        )
        return total_loaded
    finally:
        engine.dispose()


def record_failed_run(
    settings: Settings,
    run_id: str,
    source_mode: str,
    rows_extracted: int,
    started_at: datetime,
    error_message: str,
    logger: logging.Logger,
) -> None:
    """Best-effort audit log entry when a pipeline run fails."""
    engine = create_mysql_engine(settings, include_database=True)
    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO etl_run_log "
                    "(run_id, source_mode, status, rows_extracted, rows_loaded, rows_rejected, "
                    "started_at, finished_at, error_message) "
                    "VALUES (:run_id, :source_mode, 'FAILED', :rows_extracted, 0, 0, "
                    ":started_at, :finished_at, :error_message)"
                ),
                {
                    "run_id": run_id,
                    "source_mode": source_mode,
                    "rows_extracted": rows_extracted,
                    "started_at": started_at.replace(tzinfo=None),
                    "finished_at": datetime.now(timezone.utc).replace(tzinfo=None),
                    "error_message": error_message[:2000],
                },
            )
    except Exception as exc:  # pragma: no cover - secondary audit failure guard
        logger.warning("Could not write FAILED run log to MySQL: %s", exc)
    finally:
        engine.dispose()
