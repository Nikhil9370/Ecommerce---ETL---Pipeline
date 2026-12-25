"""Unit tests for extract layer (CSV + mocked REST API)."""

from __future__ import annotations

import logging
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from src.config import Settings
from src.extract import extract_batch, extract_from_api, extract_from_csv


def _make_logger() -> logging.Logger:
    logger = logging.getLogger("test_extract")
    logger.addHandler(logging.NullHandler())
    return logger


def test_extract_from_csv_reads_sample_files() -> None:
    raw_dir = Path(__file__).resolve().parent.parent / "data" / "raw"
    batch = extract_from_csv(raw_dir, _make_logger())

    assert batch.source_name == "local_csv"
    assert not batch.products.empty
    assert not batch.customers.empty
    assert not batch.orders.empty


def test_extract_from_csv_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        extract_from_csv(tmp_path, _make_logger())


def test_extract_batch_invalid_source_raises() -> None:
    with pytest.raises(ValueError, match="Unsupported ETL source"):
        extract_batch("ftp", Settings(), _make_logger())


def test_extract_batch_dispatches_csv(tmp_path: Path) -> None:
    for name in ("sample_products.csv", "sample_customers.csv", "sample_orders.csv"):
        (tmp_path / name).write_text("a\n1\n", encoding="utf-8")
    settings = Settings(raw_data_dir=tmp_path)
    batch = extract_batch("csv", settings, _make_logger())
    assert batch.source_name == "local_csv"


def test_extract_from_api_flattens_and_archives_json(tmp_path: Path) -> None:
    fake_payloads = [
        [
            {
                "id": 1,
                "title": "Watch",
                "category": "jewelery",
                "price": 150.0,
                "rating": {"rate": 4.7, "count": 50},
            }
        ],
        [
            {
                "id": 10,
                "username": "aarav",
                "name": {"firstname": "aarav", "lastname": "sharma"},
                "email": "aarav@example.com",
                "address": {"city": "pune", "zipcode": "411001"},
            }
        ],
        [
            {
                "id": 100,
                "userId": 10,
                "date": "2026-03-01T00:00:00.000Z",
                "products": [
                    {"productId": 1, "quantity": 2},
                ],
            }
        ],
    ]

    mock_responses = []
    for payload in fake_payloads:
        resp = MagicMock()
        resp.json.return_value = payload
        resp.raise_for_status.return_value = None
        mock_responses.append(resp)

    mock_session = MagicMock()
    mock_session.get.side_effect = mock_responses

    settings = Settings(raw_data_dir=tmp_path, api_base_url="https://example.test")
    with patch("src.extract._build_http_session", return_value=mock_session):
        batch = extract_batch("api", settings, _make_logger())

    assert batch.source_name == "fakestore_api"
    assert len(batch.products) == 1
    assert batch.products.iloc[0]["rating_rate"] == 4.7
    assert len(batch.customers) == 1
    assert batch.customers.iloc[0]["city"] == "pune"
    assert len(batch.orders) == 1
    assert batch.orders.iloc[0]["quantity"] == 2

    archived_files = sorted(p.name for p in tmp_path.glob("api_*.json"))
    assert len(archived_files) == 3


def test_extract_from_api_rejects_non_list_response(tmp_path: Path) -> None:
    resp = MagicMock()
    resp.json.return_value = {"error": "unexpected object"}
    resp.raise_for_status.return_value = None

    mock_session = MagicMock()
    mock_session.get.return_value = resp

    settings = Settings(raw_data_dir=tmp_path, api_base_url="https://example.test")
    with patch("src.extract._build_http_session", return_value=mock_session):
        with pytest.raises(ValueError, match="Expected JSON list"):
            extract_from_api(settings, _make_logger())
