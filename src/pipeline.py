"""CLI entrypoint for the E-Commerce Batch ETL pipeline."""

from __future__ import annotations

import argparse
import sys
import uuid
from datetime import datetime, timezone

from src.config import Settings
from src.extract import extract_batch
from src.load import initialize_database, load_batch, record_failed_run
from src.logger import get_logger
from src.transform import transform_batch


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="E-Commerce Batch ETL Pipeline (Pandas -> MySQL)")
    parser.add_argument(
        "--source",
        choices=["csv", "api"],
        default=None,
        help="Data source mode: 'csv' (local sample CSVs) or 'api' (FakeStore REST API).",
    )
    parser.add_argument(
        "--init-db",
        action="store_true",
        help="Create the MySQL database and star schema tables before loading.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run Extract and Transform only (skip writing to MySQL).",
    )
    return parser.parse_args(argv)


def run_pipeline(
    source: str | None = None,
    init_db: bool = False,
    dry_run: bool = False,
) -> int:
    settings = Settings()
    selected_source = source or settings.etl_source
    logger = get_logger("etl_pipeline", log_dir=settings.log_dir, level=settings.log_level)

    run_id = str(uuid.uuid4())
    started_at = datetime.now(timezone.utc)
    rows_extracted = 0

    logger.info(
        "Starting ETL run | run_id=%s | source=%s | dry_run=%s",
        run_id,
        selected_source,
        dry_run,
    )

    try:
        if init_db and not dry_run:
            initialize_database(settings, logger)

        raw_batch = extract_batch(selected_source, settings, logger)
        rows_extracted = len(raw_batch.products) + len(raw_batch.customers) + len(raw_batch.orders)

        transformed = transform_batch(raw_batch, run_id, logger)

        if dry_run:
            logger.info("DRY RUN complete — skipped MySQL load.")
            if transformed.rejected_records:
                logger.info(
                    "Sample rejected reasons: %s",
                    sorted({r["reason"] for r in transformed.rejected_records}),
                )
            return 0

        load_batch(
            batch=transformed,
            settings=settings,
            run_id=run_id,
            source_mode=selected_source,
            rows_extracted=rows_extracted,
            started_at=started_at,
            logger=logger,
        )
        logger.info("ETL run succeeded | run_id=%s", run_id)
        return 0

    except Exception as exc:
        logger.exception("ETL run failed | run_id=%s | error=%s", run_id, exc)
        if not dry_run:
            record_failed_run(
                settings=settings,
                run_id=run_id,
                source_mode=selected_source,
                rows_extracted=rows_extracted,
                started_at=started_at,
                error_message=str(exc),
                logger=logger,
            )
        return 1


def main() -> None:
    args = parse_args()
    sys.exit(run_pipeline(source=args.source, init_db=args.init_db, dry_run=args.dry_run))


if __name__ == "__main__":
    main()
