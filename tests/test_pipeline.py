"""Unit tests for logger and pipeline CLI orchestration."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from src.logger import get_logger
from src.pipeline import parse_args, run_pipeline


def test_get_logger_creates_log_file_and_reuses_handlers(tmp_path: Path) -> None:
    logger_name = "test_logger_unique_file"
    logger = get_logger(name=logger_name, log_dir=tmp_path, level="INFO")
    logger.info("hello log")

    same_logger = get_logger(name=logger_name, log_dir=tmp_path, level="DEBUG")
    assert same_logger is logger
    assert len(same_logger.handlers) == 2
    assert (tmp_path / "etl.log").exists()

    for handler in list(logger.handlers):
        handler.close()
        logger.removeHandler(handler)


def test_parse_args_flags() -> None:
    args = parse_args(["--source", "api", "--init-db", "--dry-run"])
    assert args.source == "api"
    assert args.init_db is True
    assert args.dry_run is True


def test_run_pipeline_csv_dry_run_returns_zero() -> None:
    exit_code = run_pipeline(source="csv", init_db=False, dry_run=True)
    assert exit_code == 0


def test_run_pipeline_init_and_load_success() -> None:
    with (
        patch("src.pipeline.initialize_database") as mock_init,
        patch("src.pipeline.load_batch", return_value=37) as mock_load,
    ):
        exit_code = run_pipeline(source="csv", init_db=True, dry_run=False)

    assert exit_code == 0
    mock_init.assert_called_once()
    mock_load.assert_called_once()


def test_run_pipeline_failure_records_failed_run() -> None:
    with (
        patch("src.pipeline.extract_batch", side_effect=RuntimeError("api down")),
        patch("src.pipeline.record_failed_run") as mock_record_fail,
    ):
        exit_code = run_pipeline(source="api", init_db=False, dry_run=False)

    assert exit_code == 1
    mock_record_fail.assert_called_once()
