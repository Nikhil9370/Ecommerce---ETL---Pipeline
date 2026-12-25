"""Unit tests for transform, cleaning, deduplication, validation & reject routing."""

from __future__ import annotations

import logging

import pandas as pd
import pytest

from src.extract import RawBatch
from src.transform import transform_batch


def _make_logger() -> logging.Logger:
    logger = logging.getLogger("test_transform")
    logger.addHandler(logging.NullHandler())
    return logger


def test_transform_cleans_deduplicates_and_rejects_bad_rows() -> None:
    products = pd.DataFrame(
        [
            {
                "product_id": "1",
                "title": "  Laptop  ",
                "category": "Electronics ",
                "price": "999.5",
                "rating_rate": "4.5",
                "rating_count": "10",
            },
            {
                "product_id": "1",
                "title": "Laptop Dup",
                "category": "electronics",
                "price": "999.5",
                "rating_rate": "4.5",
                "rating_count": "10",
            },
            {
                "product_id": "2",
                "title": "Negative Item",
                "category": "electronics",
                "price": "-5",
                "rating_rate": "2.0",
                "rating_count": "1",
            },
            {
                "product_id": "3",
                "title": "   ",
                "category": "books",
                "price": "20",
                "rating_rate": "",
                "rating_count": "",
            },
        ]
    )
    customers = pd.DataFrame(
        [
            {
                "customer_id": "10",
                "username": "alice",
                "first_name": "alice",
                "last_name": "smith",
                "email": "ALICE@EXAMPLE.COM",
                "city": "pune",
                "zipcode": "411001",
            },
            {
                "customer_id": "11",
                "username": "dup_email",
                "first_name": "bob",
                "last_name": "doe",
                "email": "alice@example.com",
                "city": "mumbai",
                "zipcode": "400001",
            },
            {
                "customer_id": "12",
                "username": "bad_mail",
                "first_name": "carol",
                "last_name": "lee",
                "email": "not-an-email",
                "city": "delhi",
                "zipcode": "110001",
            },
        ]
    )
    orders = pd.DataFrame(
        [
            {
                "order_id": "100",
                "customer_id": "10",
                "product_id": "1",
                "order_date": "2026-03-07",
                "quantity": "2",
            },
            {
                "order_id": "100",
                "customer_id": "10",
                "product_id": "1",
                "order_date": "2026-03-07",
                "quantity": "2",
            },
            {
                "order_id": "101",
                "customer_id": "10",
                "product_id": "1",
                "order_date": "bad-date",
                "quantity": "1",
            },
            {
                "order_id": "102",
                "customer_id": "10",
                "product_id": "999",
                "order_date": "2026-03-08",
                "quantity": "1",
            },
            {
                "order_id": "103",
                "customer_id": "999",
                "product_id": "1",
                "order_date": "2026-03-08",
                "quantity": "1",
            },
            {
                "order_id": "104",
                "customer_id": "10",
                "product_id": "1",
                "order_date": "2026-03-08",
                "quantity": "0",
            },
        ]
    )

    batch = RawBatch(products=products, customers=customers, orders=orders, source_name="test")
    result = transform_batch(batch, run_id="run-1", logger=_make_logger())

    assert len(result.dim_product) == 1
    assert result.dim_product.iloc[0]["title"] == "Laptop"
    assert result.dim_product.iloc[0]["category"] == "electronics"

    assert len(result.dim_customer) == 1
    assert result.dim_customer.iloc[0]["email"] == "alice@example.com"
    assert result.dim_customer.iloc[0]["full_name"] == "Alice Smith"
    assert result.dim_customer.iloc[0]["city"] == "Pune"

    assert len(result.fact_sales) == 1
    assert result.fact_sales.iloc[0]["line_total"] == 1999.0
    assert result.fact_sales.iloc[0]["date_key"] == 20260307

    assert len(result.dim_date) == 1
    assert bool(result.dim_date.iloc[0]["is_weekend"]) is True  # 2026-03-07 is Saturday

    reasons = {r["reason"] for r in result.rejected_records}
    assert reasons == {
        "duplicate_product_id",
        "invalid_unit_price",
        "missing_title",
        "duplicate_email",
        "invalid_email",
        "duplicate_order_line",
        "invalid_order_date",
        "unknown_product_id",
        "unknown_customer_id",
        "invalid_quantity",
    }


def test_transform_raises_on_missing_required_column() -> None:
    bad_products = pd.DataFrame([{"product_id": "1", "title": "Only Title"}])
    empty = pd.DataFrame()
    batch = RawBatch(products=bad_products, customers=empty, orders=empty, source_name="test")

    with pytest.raises(ValueError, match="missing columns"):
        transform_batch(batch, run_id="run-2", logger=_make_logger())
