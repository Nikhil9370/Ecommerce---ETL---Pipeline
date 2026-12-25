#!/bin/sh
set -e

echo "Running initial ETL batch..."
python -m src.pipeline --source "${ETL_SOURCE:-csv}" --init-db

echo "Starting cron daemon for scheduled runs..."
exec cron -f
