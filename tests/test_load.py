"""Unit tests for load layer SQL generation and mocked DB execution."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from src.config import Settings
from src.load import build_upsert_sql, initialize_database, load_batch, record_failed_run
from src.transform import TransformedBatch


def _make_logger() -> logging.Logger:
    logger = logging.getLogger("test_load")
    logger.addHandler(logging.NullHandler())
    return logger


def _make_mock_engine() -> tuple[MagicMock, MagicMock]:
    mock_conn = MagicMock()
    mock_ctx = MagicMock()
    mock_ctx.__enter__.return_value = mock_conn
    mock_ctx.__exit__.return_value = False
    mock_engine = MagicMock()
    mock_engine.begin.return_value = mock_ctx
    return mock_engine, mock_conn


def test_build_upsert_sql_updates_non_key_columns() -> None:
    sql = build_upsert_sql(
        table_name="fact_sales",
        columns=["order_id", "product_id", "quantity", "line_total"],
        key_columns=["order_id", "product_id"],
    )
    assert "INSERT INTO fact_sales (order_id, product_id, quantity, line_total)" in sql
    assert "VALUES (:order_id, :product_id, :quantity, :line_total)" in sql
    assert (
        "ON DUPLICATE KEY UPDATE quantity = VALUES(quantity), line_total = VALUES(line_total)"
        in sql
    )
    assert "order_id = VALUES(order_id)" not in sql


def test_build_upsert_sql_handles_all_key_columns() -> None:
    sql = build_upsert_sql(
        table_name="bridge_keys",
        columns=["a_id", "b_id"],
        key_columns=["a_id", "b_id"],
    )
    assert "ON DUPLICATE KEY UPDATE a_id = VALUES(a_id)" in sql


def test_initialize_database_executes_statements_and_skips_comments(tmp_path: Path) -> None:
    schema_file = tmp_path / "schema.sql"
    schema_file.write_text(
        "-- comment only;\nCREATE TABLE t1 (id INT);\nCREATE TABLE t2 (id INT);\n",
        encoding="utf-8",
    )
    settings = Settings(schema_sql_path=schema_file)
    mock_engine, mock_conn = _make_mock_engine()

    with patch("src.load.create_mysql_engine", return_value=mock_engine):
        initialize_database(settings, _make_logger())

    assert mock_conn.execute.call_count == 2
    mock_engine.dispose.assert_called_once()


def test_initialize_database_missing_file_raises(tmp_path: Path) -> None:
    settings = Settings(schema_sql_path=tmp_path / "missing.sql")
    with pytest.raises(FileNotFoundError):
        initialize_database(settings, _make_logger())


def test_load_batch_upserts_star_schema_rejects_and_run_log() -> None:
    batch = TransformedBatch(
        dim_date=pd.DataFrame([{"date_key": 20260307, "is_weekend": True}]),
        dim_product=pd.DataFrame([{"product_id": 1, "title": "Watch", "unit_price": 150.0}]),
        dim_customer=pd.DataFrame([{"customer_id": 10, "email": "a@example.com"}]),
        fact_sales=pd.DataFrame(
            [{"order_id": 100, "product_id": 1, "quantity": 2, "line_total": 300.0}]
        ),
        rejected_records=[
            {
                "run_id": "run-1",
                "entity_name": "orders",
                "record_key": "101:1",
                "reason": "invalid_quantity",
                "raw_payload": "{}",
            }
        ],
    )
    mock_engine, mock_conn = _make_mock_engine()
    started = datetime(2026, 3, 7, 10, 0, tzinfo=timezone.utc)

    with patch("src.load.create_mysql_engine", return_value=mock_engine):
        loaded = load_batch(
            batch=batch,
            settings=Settings(),
            run_id="run-1",
            source_mode="csv",
            rows_extracted=5,
            started_at=started,
            logger=_make_logger(),
        )

    assert loaded == 4
    # 4 star schema upserts + 1 rejected_records insert + 1 etl_run_log insert
    assert mock_conn.execute.call_count == 6
    mock_engine.dispose.assert_called_once()


def test_load_batch_handles_empty_dataframes() -> None:
    empty_batch = TransformedBatch(
        dim_date=pd.DataFrame(),
        dim_product=pd.DataFrame(),
        dim_customer=pd.DataFrame(),
        fact_sales=pd.DataFrame(),
        rejected_records=[],
    )
    mock_engine, mock_conn = _make_mock_engine()
    started = datetime(2026, 3, 7, 10, 0, tzinfo=timezone.utc)

    with patch("src.load.create_mysql_engine", return_value=mock_engine):
        loaded = load_batch(
            batch=empty_batch,
            settings=Settings(),
            run_id="run-empty",
            source_mode="csv",
            rows_extracted=0,
            started_at=started,
            logger=_make_logger(),
        )

    assert loaded == 0
    # Only etl_run_log insert
    assert mock_conn.execute.call_count == 1
    mock_engine.dispose.assert_called_once()


def test_record_failed_run_writes_audit_row() -> None:
    mock_engine, mock_conn = _make_mock_engine()
    started = datetime(2026, 3, 7, 10, 0, tzinfo=timezone.utc)

    with patch("src.load.create_mysql_engine", return_value=mock_engine):
        record_failed_run(
            settings=Settings(),
            run_id="run-fail",
            source_mode="api",
            rows_extracted=12,
            started_at=started,
            error_message="boom",
            logger=_make_logger(),
        )

    assert mock_conn.execute.call_count == 1
    mock_engine.dispose.assert_called_once()
