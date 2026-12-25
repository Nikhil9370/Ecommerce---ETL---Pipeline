"""Extract layer supporting public REST API (FakeStore) and local CSV files."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from src.config import Settings


@dataclass
class RawBatch:
    products: pd.DataFrame
    customers: pd.DataFrame
    orders: pd.DataFrame
    source_name: str


def _build_http_session(retries: int = 3, backoff_factor: float = 0.5) -> requests.Session:
    session = requests.Session()
    retry_strategy = Retry(
        total=retries,
        backoff_factor=backoff_factor,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
    )
    adapter = HTTPAdapter(max_retries=retry_strategy)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


def _fetch_json(
    session: requests.Session,
    url: str,
    timeout: int,
    logger: logging.Logger,
) -> list[dict[str, Any]]:
    logger.info("Fetching REST endpoint: %s", url)
    response = session.get(url, timeout=timeout)
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, list):
        raise ValueError(f"Expected JSON list from {url}, got {type(payload).__name__}")
    return payload


def _archive_json(raw_dir: Path, name: str, data: list[dict[str, Any]], stamp: str) -> Path:
    raw_dir.mkdir(parents=True, exist_ok=True)
    path = raw_dir / f"api_{name}_{stamp}.json"
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return path


def extract_from_api(settings: Settings, logger: logging.Logger) -> RawBatch:
    """Extract products, users, and carts from FakeStore REST API."""
    session = _build_http_session()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    raw_products = _fetch_json(
        session, f"{settings.api_base_url}/products", settings.api_timeout_seconds, logger
    )
    raw_users = _fetch_json(
        session, f"{settings.api_base_url}/users", settings.api_timeout_seconds, logger
    )
    raw_carts = _fetch_json(
        session, f"{settings.api_base_url}/carts", settings.api_timeout_seconds, logger
    )

    _archive_json(settings.raw_data_dir, "products", raw_products, stamp)
    _archive_json(settings.raw_data_dir, "customers", raw_users, stamp)
    _archive_json(settings.raw_data_dir, "orders", raw_carts, stamp)

    products_df = pd.DataFrame(
        [
            {
                "product_id": p.get("id"),
                "title": p.get("title"),
                "category": p.get("category"),
                "price": p.get("price"),
                "rating_rate": (p.get("rating") or {}).get("rate"),
                "rating_count": (p.get("rating") or {}).get("count"),
            }
            for p in raw_products
        ]
    )

    customers_df = pd.DataFrame(
        [
            {
                "customer_id": u.get("id"),
                "username": u.get("username"),
                "first_name": (u.get("name") or {}).get("firstname"),
                "last_name": (u.get("name") or {}).get("lastname"),
                "email": u.get("email"),
                "city": (u.get("address") or {}).get("city"),
                "zipcode": (u.get("address") or {}).get("zipcode"),
            }
            for u in raw_users
        ]
    )

    order_rows: list[dict[str, Any]] = []
    for cart in raw_carts:
        for item in cart.get("products") or []:
            order_rows.append(
                {
                    "order_id": cart.get("id"),
                    "customer_id": cart.get("userId"),
                    "product_id": item.get("productId"),
                    "order_date": cart.get("date"),
                    "quantity": item.get("quantity"),
                }
            )
    orders_df = pd.DataFrame(order_rows)

    logger.info(
        "API extract complete | products=%d, customers=%d, order_lines=%d",
        len(products_df),
        len(customers_df),
        len(orders_df),
    )
    return RawBatch(
        products=products_df,
        customers=customers_df,
        orders=orders_df,
        source_name="fakestore_api",
    )


def extract_from_csv(raw_dir: Path, logger: logging.Logger) -> RawBatch:
    """Extract products, customers, and orders from local CSV files."""
    files = {
        "products": raw_dir / "sample_products.csv",
        "customers": raw_dir / "sample_customers.csv",
        "orders": raw_dir / "sample_orders.csv",
    }
    for name, path in files.items():
        if not path.exists():
            raise FileNotFoundError(f"Missing CSV input file for '{name}': {path}")

    products_df = pd.read_csv(files["products"], dtype=str, keep_default_na=False)
    customers_df = pd.read_csv(files["customers"], dtype=str, keep_default_na=False)
    orders_df = pd.read_csv(files["orders"], dtype=str, keep_default_na=False)

    logger.info(
        "CSV extract complete | products=%d, customers=%d, order_lines=%d",
        len(products_df),
        len(customers_df),
        len(orders_df),
    )
    return RawBatch(
        products=products_df,
        customers=customers_df,
        orders=orders_df,
        source_name="local_csv",
    )


def extract_batch(source: str, settings: Settings, logger: logging.Logger) -> RawBatch:
    mode = source.lower().strip()
    if mode == "api":
        return extract_from_api(settings, logger)
    if mode == "csv":
        return extract_from_csv(settings.raw_data_dir, logger)
    raise ValueError(f"Unsupported ETL source '{source}'. Use 'csv' or 'api'.")
